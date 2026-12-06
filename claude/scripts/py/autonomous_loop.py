#!/usr/bin/env python3
"""
Runner CLI de loop autónomo acotado (autonomous_loop.py, Bloque D: RF-12, CA-07).

Encadena de forma determinista:
  session_init -> siguiente feature pending -> agent_cmd (opcional) ->
  feature_list verify -> actualización atómica de .agents/progress.md.

Se detiene ante: todos los criterios en `passes: true`, tope de iteraciones o
minutos, circuit breaker tras fallos consecutivos repetidos, fallo de `init`, o
violación de seguridad detectada por `hook_safety`.

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import shlex
import subprocess
import sys
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import feature_list as fl  # noqa: E402
import hook_safety  # noqa: E402
import session_gate as sg  # noqa: E402
import session_init as si  # noqa: E402

ENCODING = "utf-8"
ERRORS_REPLACE = "replace"
VERIFY_BLOCKED_MARKER = "bloqueado"

STOP_ALL_PASSED = "all_passed"
STOP_MAX_ITERS = "max_iters"
STOP_MAX_MINUTES = "max_minutes"
STOP_CIRCUIT_BREAKER = "circuit_breaker"
STOP_INIT_FAILED = "init_failed"
STOP_SECURITY = "security_violation"
STOP_NO_MANIFEST = "no_manifest"
STOP_INVALID_MANIFEST = "invalid_manifest"

DEFAULT_MAX_ITERS = 5
DEFAULT_MAX_MINUTES = 30.0
DEFAULT_MAX_CONSECUTIVE_FAILURES = 2
DEFAULT_TIMEOUT_S = 120.0
ARG_REPO = "--repo"


@dataclass(frozen=True)
class LoopConfig:
    max_iters: int = DEFAULT_MAX_ITERS
    max_minutes: float = DEFAULT_MAX_MINUTES
    max_consecutive_failures: int = DEFAULT_MAX_CONSECUTIVE_FAILURES
    agent_cmd: Tuple[str, ...] = ()
    step_timeout_s: float = DEFAULT_TIMEOUT_S
    run_init_first: bool = True
    feature_list_override: Optional[Path] = None


@dataclass(frozen=True)
class IterationLog:
    iteration: int
    feature_id: str
    agent_rc: int
    verified: bool
    verify_rc: int
    evidence: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class LoopResult:
    stop_reason: str
    iterations_run: int
    passed_count: int
    total_count: int
    progress_path: Optional[str]
    history: Tuple[IterationLog, ...]
    detail: str = ""

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["history"] = [item.to_dict() for item in self.history]
        return data


def _counts(loaded: Optional[fl.FeatureList]) -> Tuple[int, int]:
    if loaded is None:
        return 0, 0
    total = len(loaded.features)
    pending = len(fl.pending_features(loaded))
    return total - pending, total


def _expand_agent_cmd(template: Sequence[str], item: fl.FeatureItem, root: Path) -> List[str]:
    mapping = {
        "{feature_id}": item.id,
        "{title}": item.description,
        "{description}": item.description,
        "{repo}": str(root),
    }
    expanded: List[str] = []
    for token in template:
        out = token
        for placeholder, value in mapping.items():
            out = out.replace(placeholder, value)
        if out:
            expanded.append(out)
    return expanded


def _run_agent_cmd(template: Sequence[str], item: fl.FeatureItem, root: Path,
                   timeout_s: float) -> Tuple[Optional[int], str]:
    if not template:
        return 0, ""
    cmd = _expand_agent_cmd(template, item, root)
    if not cmd:
        return 0, ""
    rejected = hook_safety.deny_reason(" ".join(cmd))
    if rejected:
        return None, f"Comando de agente bloqueado: {rejected}"
    try:
        proc = subprocess.run(
            cmd, cwd=str(root), capture_output=True, text=True,
            encoding=ENCODING, errors=ERRORS_REPLACE, timeout=timeout_s, check=False,
        )
        return proc.returncode, ""
    except subprocess.TimeoutExpired:
        return 124, ""
    except OSError:
        return 127, ""


def _finish(stop_reason: str, root: Path, loaded: Optional[fl.FeatureList],
            history: Sequence[IterationLog], detail: str, check_error: str = "") -> LoopResult:
    prog = sg.write_progress(root, loaded, check_error=check_error, extra_note=detail)
    passed, total = _counts(loaded)
    return LoopResult(stop_reason, len(history), passed, total, str(prog), tuple(history), detail)


def _execute_step(fl_path: Path, loaded: fl.FeatureList, item: fl.FeatureItem,
                  cfg: LoopConfig, root: Path, iteration: int
                  ) -> Tuple[fl.FeatureList, IterationLog, Optional[str]]:
    agent_rc, sec_msg = _run_agent_cmd(cfg.agent_cmd, item, root, cfg.step_timeout_s)
    if agent_rc is None:
        log = IterationLog(iteration, item.id, 126, False, 126, sec_msg)
        return loaded, log, STOP_SECURITY
    try:
        vr = fl.verify_feature(fl_path, item.id, root, timeout_s=cfg.step_timeout_s)
    except fl.FeatureListError as exc:
        msg = str(exc)
        reason = STOP_SECURITY if VERIFY_BLOCKED_MARKER in msg.lower() else ""
        log = IterationLog(iteration, item.id, agent_rc, False, 126 if reason else 1, fl.redact_evidence(msg))
        return loaded, log, reason or None
    reloaded = fl.load(fl_path) or loaded
    log = IterationLog(iteration, item.id, agent_rc, vr.passed, vr.returncode, vr.evidence)
    return reloaded, log, None


MSG_ALL_PASSED = "Todos los criterios superados."


def _run_iterations(fl_path: Path, loaded: fl.FeatureList, cfg: LoopConfig,
                    repo_root: Path, clock: Callable[[], float]) -> LoopResult:
    started = clock()
    history: List[IterationLog] = []
    failures: Dict[str, int] = {}
    max_iters = max(1, cfg.max_iters)
    limit_fails = max(1, cfg.max_consecutive_failures)
    max_seconds = cfg.max_minutes * 60.0

    for iteration in range(1, max_iters + 1):
        pending = fl.pending_features(loaded)
        if not pending:
            return _finish(STOP_ALL_PASSED, repo_root, loaded, history, MSG_ALL_PASSED)
        if (clock() - started) >= max_seconds:
            return _finish(STOP_MAX_MINUTES, repo_root, loaded, history, f"Límite de tiempo ({cfg.max_minutes} min) alcanzado.")

        item = pending[0]
        loaded, log, security_stop = _execute_step(fl_path, loaded, item, cfg, repo_root, iteration)
        history.append(log)
        if security_stop is not None:
            return _finish(security_stop, repo_root, loaded, history, log.evidence, check_error=log.evidence)

        failures[item.id] = 0 if log.verified else failures.get(item.id, 0) + 1
        note = f"Loop iter {iteration}/{max_iters}: {item.id} -> {'PASS' if log.verified else 'FAIL'}"
        sg.write_progress(repo_root, loaded, extra_note=note)

        if not log.verified and failures[item.id] >= limit_fails:
            cb_msg = f"Circuit breaker activado en '{item.id}' tras {failures[item.id]} fallos consecutivos."
            return _finish(STOP_CIRCUIT_BREAKER, repo_root, loaded, history, cb_msg, check_error=log.evidence)
        if not fl.pending_features(loaded):
            return _finish(STOP_ALL_PASSED, repo_root, loaded, history, MSG_ALL_PASSED)

    return _finish(STOP_MAX_ITERS, repo_root, loaded, history, f"Tope de {max_iters} iteraciones alcanzado.")


def run_loop(root: Path, config: Optional[LoopConfig] = None,
             environ: Optional[Mapping[str, str]] = None,
             clock: Callable[[], float] = time.monotonic) -> LoopResult:
    cfg = config or LoopConfig()
    repo_root = root.resolve()
    try:
        fl_path = fl.resolve_path(repo_root, cfg.feature_list_override, environ)
        loaded = fl.load(fl_path)
    except fl.FeatureListError as exc:
        return _finish(STOP_INVALID_MANIFEST, repo_root, None, (), str(exc), check_error=str(exc))
    if loaded is None:
        return LoopResult(STOP_NO_MANIFEST, 0, 0, 0, None, (), "Sin feature_list.json; nada que ejecutar.")

    if cfg.run_init_first:
        init_res = si.run_init(repo_root, environ=environ)
        if init_res.status == si.STATUS_FAIL:
            msg = f"session-init falló (exit {init_res.returncode})."
            return _finish(STOP_INIT_FAILED, repo_root, loaded, (), msg, check_error=init_res.output)

    return _run_iterations(fl_path, loaded, cfg, repo_root, clock)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Runner de loop autónomo acotado (RF-12).")
    sub = parser.add_subparsers(dest="subcommand", required=True)
    p_run = sub.add_parser("run", help="Ejecuta el loop autónomo sobre feature_list.json.")
    p_run.add_argument(ARG_REPO, default=".")
    p_run.add_argument("--feature-list", default=None)
    p_run.add_argument("--max-iters", type=int, default=DEFAULT_MAX_ITERS)
    p_run.add_argument("--max-minutes", type=float, default=DEFAULT_MAX_MINUTES)
    p_run.add_argument("--max-failures", type=int, default=DEFAULT_MAX_CONSECUTIVE_FAILURES)
    p_run.add_argument("--agent-cmd", default="")
    p_run.add_argument("--no-init", action="store_true")
    p_run.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_S)
    p_run.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    agent_tokens = tuple(shlex.split(args.agent_cmd, posix=(sys.platform != "win32"))) if args.agent_cmd.strip() else ()
    cfg = LoopConfig(
        max_iters=args.max_iters,
        max_minutes=args.max_minutes,
        max_consecutive_failures=args.max_failures,
        agent_cmd=agent_tokens,
        step_timeout_s=args.timeout,
        run_init_first=not args.no_init,
        feature_list_override=Path(args.feature_list) if args.feature_list else None,
    )
    res = run_loop(Path(args.repo), config=cfg)
    if args.json:
        print(json.dumps(res.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"[autonomous-loop] {res.stop_reason} ({res.passed_count}/{res.total_count} passing, iters={res.iterations_run}): {res.detail}")
    return 0 if res.stop_reason == STOP_ALL_PASSED else 1


if __name__ == "__main__":
    raise SystemExit(main())
