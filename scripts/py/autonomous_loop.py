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

import os as _os
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import aecb_config  # noqa: E402
import agent_runner as ar  # noqa: E402
import chaos_loop as cl  # noqa: E402
import skill_router  # noqa: E402

DEFAULT_MAX_ITERS = 5
DEFAULT_MAX_MINUTES = 30.0
DEFAULT_MAX_CONSECUTIVE_FAILURES = 2
DEFAULT_TIMEOUT_S = 120.0
DEFAULT_RUNNER = ar.MODE_CLI
DEFAULT_MODE = cl.MODE_STANDARD

_ENV_ELAPSED = "AECB_LOOP_ELAPSED_S"
_ENV_REMAINING = "AECB_LOOP_REMAINING_S"
_ENV_ITER = "AECB_LOOP_ITER"
_ENV_MAX_ITERS = "AECB_LOOP_MAX_ITERS"
_K_ELAPSED = "elapsed_s"
_K_REMAINING = "remaining_s"
_K_MAX_ITERS = "max_iters"
_K_LAST_USAGE = "last_turn_usage"
_K_TOTAL_USAGE = "total_usage"


def _resolve_loop_defaults(root: Path, environ: Optional[Mapping[str, str]] = None) -> Tuple[int, float, str]:
    max_iters = DEFAULT_MAX_ITERS
    step_timeout = DEFAULT_TIMEOUT_S
    runner = DEFAULT_RUNNER
    try:
        cfg = aecb_config.load(start=root, environ=environ if environ is not None else _os.environ)
    except Exception:
        return max_iters, step_timeout, runner
    raw_iters = cfg.get("autonomous_loop.max_iters")
    if isinstance(raw_iters, (int, float)) and not isinstance(raw_iters, bool) and int(raw_iters) >= 1:
        max_iters = int(raw_iters)
    raw_timeout = cfg.get("autonomous_loop.step_timeout_s")
    if isinstance(raw_timeout, (int, float)) and not isinstance(raw_timeout, bool) and float(raw_timeout) > 0:
        step_timeout = float(raw_timeout)
    raw_runner = str(cfg.get("autonomous_loop.runner") or "").strip().lower()
    if raw_runner in ar.VALID_MODES:
        runner = raw_runner
    return max_iters, step_timeout, runner


def _timing_context(
    elapsed_s: float, max_seconds: float, iteration: int, max_iters: int,
) -> Dict[str, str]:
    rem_s = max(0.0, max_seconds - elapsed_s)
    return {
        _K_ELAPSED: f"{elapsed_s:.1f}",
        _K_REMAINING: f"{rem_s:.1f}",
        "remaining_min": f"{rem_s / 60.0:.1f}",
        "iter": str(iteration),
        _K_MAX_ITERS: str(max_iters),
    }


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
    runner: str = DEFAULT_RUNNER
    cli_backend: str = ar.BACKEND_AGY_CLI
    sdk: Any = None
    mode: str = DEFAULT_MODE
    chaos: Optional[cl.ChaosOptions] = None


@dataclass(frozen=True)
class IterationLog:
    iteration: int
    feature_id: str
    agent_rc: int
    verified: bool
    verify_rc: int
    evidence: str
    routing: Optional[Dict[str, Any]] = None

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
    runner_used: str = DEFAULT_RUNNER
    last_turn_usage: Optional[Dict[str, Any]] = None
    total_usage: Optional[Dict[str, Any]] = None
    chaos_report: Optional[Dict[str, Any]] = None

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


def _build_mapping(
    item: Optional[fl.FeatureItem],
    root: Path,
    timing: Optional[Mapping[str, str]] = None,
) -> Dict[str, str]:
    ctx = dict(timing) if timing is not None else _timing_context(0.0, DEFAULT_MAX_MINUTES * 60.0, 1, DEFAULT_MAX_ITERS)
    return {
        "{feature_id}": item.id if item is not None else "",
        "{title}": item.description if item is not None else "",
        "{description}": item.description if item is not None else "",
        "{repo}": str(root),
        "{elapsed_s}": ctx.get(_K_ELAPSED, "0.0"),
        "{remaining_s}": ctx.get(_K_REMAINING, "0.0"),
        "{remaining_min}": ctx.get("remaining_min", "0.0"),
        "{iter}": ctx.get("iter", "1"),
        "{max_iters}": ctx.get(_K_MAX_ITERS, str(DEFAULT_MAX_ITERS)),
    }


def _expand_agent_cmd(
    template: Sequence[str],
    item: fl.FeatureItem,
    root: Path,
    timing: Optional[Mapping[str, str]] = None,
) -> List[str]:
    return cl.expand_tokens(template, _build_mapping(item, root, timing))


def _build_subprocess_env(timing: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    env = _os.environ.copy()
    if timing is not None:
        env[_ENV_ELAPSED] = timing.get(_K_ELAPSED, "0.0")
        env[_ENV_REMAINING] = timing.get(_K_REMAINING, "0.0")
        env[_ENV_ITER] = timing.get("iter", "1")
        env[_ENV_MAX_ITERS] = timing.get(_K_MAX_ITERS, str(DEFAULT_MAX_ITERS))
    return env


def _run_agent_cmd(
    template: Sequence[str],
    item: fl.FeatureItem,
    root: Path,
    timeout_s: float,
    timing: Optional[Mapping[str, str]] = None,
) -> Tuple[Optional[int], str]:
    if not template:
        return 0, ""
    cmd = _expand_agent_cmd(template, item, root, timing)
    if not cmd:
        return 0, ""
    rejected = hook_safety.deny_reason(" ".join(cmd))
    if rejected:
        return None, f"Comando de agente bloqueado: {rejected}"
    try:
        proc = subprocess.run(
            cmd, cwd=str(root), capture_output=True, text=True,
            encoding=ENCODING, errors=ERRORS_REPLACE, timeout=timeout_s, check=False,
            env=_build_subprocess_env(timing),
        )
        return proc.returncode, ""
    except subprocess.TimeoutExpired:
        return 124, ""
    except OSError:
        return 127, ""


def _format_usage_note(detail: str, last_usage: Optional[Dict[str, Any]], total_usage: Optional[Dict[str, Any]]) -> str:
    parts = [detail] if detail else []
    if last_usage:
        parts.append(f"{_K_LAST_USAGE}={json.dumps(last_usage, ensure_ascii=False, sort_keys=True)}")
    if total_usage:
        parts.append(f"{_K_TOTAL_USAGE}={json.dumps(total_usage, ensure_ascii=False, sort_keys=True)}")
    return " | ".join(parts)


@dataclass
class _RunState:
    runner_used: str = DEFAULT_RUNNER
    runner_obj: Any = None
    last_usage: Optional[Dict[str, Any]] = None
    total_usage: Optional[Dict[str, Any]] = None
    chaos_state: Optional[cl.ChaosState] = None
    chaos_opts: Optional[cl.ChaosOptions] = None
    timeout_s: float = DEFAULT_TIMEOUT_S
    environ: Optional[Mapping[str, str]] = None
    last_mapping: Optional[Mapping[str, str]] = None


def _finalize_chaos(stop_reason: str, root: Path, state: _RunState) -> Tuple[str, Optional[Dict[str, Any]]]:
    if state.chaos_state is None:
        return "", None
    mapping = dict(state.last_mapping or _build_mapping(None, root))
    opts = state.chaos_opts or cl.ChaosOptions()
    env = cl.build_chaos_env(_build_subprocess_env(), state.chaos_state)
    state.chaos_state.rollback = cl.evaluate_rollback(stop_reason, opts, root, mapping, state.timeout_s, env)
    return cl.format_chaos_note(state.chaos_state), cl.build_report(state.chaos_state)


def _finish(stop_reason: str, root: Path, loaded: Optional[fl.FeatureList],
            history: Sequence[IterationLog], detail: str, check_error: str = "",
            state: Optional[_RunState] = None) -> LoopResult:
    st = state or _RunState()
    chaos_note, chaos_report = _finalize_chaos(stop_reason, root, st)
    merged = " | ".join(part for part in (detail, chaos_note) if part)
    note = _format_usage_note(merged, st.last_usage, st.total_usage)
    prog = sg.write_progress(root, loaded, check_error=check_error, extra_note=note)
    passed, total = _counts(loaded)
    return LoopResult(
        stop_reason, len(history), passed, total, str(prog), tuple(history),
        detail, st.runner_used, st.last_usage, st.total_usage, chaos_report,
    )


def _feature_prompt(item: fl.FeatureItem, timing: Mapping[str, str], state: Optional[_RunState] = None) -> str:
    base = (
        f"Feature {item.id}: {item.description}. "
        f"iter={timing.get('iter', '1')}/{timing.get(_K_MAX_ITERS, str(DEFAULT_MAX_ITERS))} "
        f"elapsed_s={timing.get(_K_ELAPSED, '0.0')} remaining_s={timing.get(_K_REMAINING, '0.0')}."
    )
    if state is not None and state.chaos_state is not None and state.chaos_state.last_probe_compact:
        return f"{base}\n{state.chaos_state.last_probe_compact}"
    return base


def _record_usage(state: _RunState, usage: Mapping[str, Any]) -> None:
    last_u = usage.get(_K_LAST_USAGE)
    total_u = usage.get(_K_TOTAL_USAGE)
    if isinstance(last_u, Mapping) and last_u:
        state.last_usage = dict(last_u)
    elif usage and not isinstance(usage.get("response_usage"), Mapping):
        state.last_usage = dict(usage)
    if isinstance(total_u, Mapping) and total_u:
        state.total_usage = dict(total_u)
    elif state.last_usage and not state.total_usage:
        state.total_usage = dict(state.last_usage)


def _run_agent_step(
    item: fl.FeatureItem, cfg: LoopConfig, root: Path,
    timing: Mapping[str, str], state: _RunState,
) -> Tuple[Optional[int], str]:
    if state.runner_obj is not None and state.runner_obj.backend == ar.BACKEND_AGY_SDK:
        res = state.runner_obj.run_turn(_feature_prompt(item, timing, state))
        if isinstance(res.usage, Mapping):
            _record_usage(state, res.usage)
        return res.returncode, res.error
    return _run_agent_cmd(cfg.agent_cmd, item, root, cfg.step_timeout_s, timing)


def _safe_route(task_text: str, root: Path) -> Optional[Dict[str, Any]]:
    try:
        return skill_router.route_task(task_text, repo_root=root).to_dict()
    except Exception:  # noqa: BLE001 - routing fail-open en loop
        return None


def _run_chaos_prelude(
    item: fl.FeatureItem, cfg: LoopConfig, root: Path,
    timing: Mapping[str, str], state: _RunState,
) -> Optional[str]:
    if state.chaos_state is None:
        return None
    mapping = _build_mapping(item, root, timing)
    state.last_mapping = mapping
    opts = state.chaos_opts or cl.ChaosOptions()
    env = cl.build_chaos_env(_build_subprocess_env(timing), state.chaos_state)
    blocked = cl.run_stress_step(opts, root, mapping, cfg.step_timeout_s, env, state.chaos_state)
    if blocked is not None:
        return blocked
    cl.collect_probe(opts, root, state.environ, state.chaos_state)
    return None


def _chaos_breach_after_agent(
    cfg: LoopConfig, root: Path, state: _RunState,
) -> Optional[str]:
    if state.chaos_state is None:
        return None
    agent_ran = bool(cfg.agent_cmd) or (state.runner_obj is not None and state.runner_obj.backend == ar.BACKEND_AGY_SDK)
    if agent_ran and state.chaos_state.last_probe_status == cl.rp.STATUS_BREACHED:
        cl.collect_probe(state.chaos_opts or cl.ChaosOptions(), root, state.environ, state.chaos_state)
    return cl.probe_breach_evidence(state.chaos_state)


def _execute_step(fl_path: Path, loaded: fl.FeatureList, item: fl.FeatureItem,
                  cfg: LoopConfig, root: Path, timing: Mapping[str, str],
                  state: _RunState) -> Tuple[fl.FeatureList, IterationLog, Optional[str]]:
    iteration = int(timing.get("iter", "1"))
    routing = _safe_route(f"{item.id} {item.description}", root)
    chaos_blocked = _run_chaos_prelude(item, cfg, root, timing, state)
    if chaos_blocked is not None:
        log = IterationLog(iteration, item.id, 126, False, 126, chaos_blocked, routing)
        return loaded, log, STOP_SECURITY
    agent_rc, sec_msg = _run_agent_step(item, cfg, root, timing, state)
    if agent_rc is None:
        log = IterationLog(iteration, item.id, 126, False, 126, sec_msg, routing)
        return loaded, log, STOP_SECURITY
    breach = _chaos_breach_after_agent(cfg, root, state)
    if breach is not None:
        return loaded, IterationLog(iteration, item.id, agent_rc, False, 1, breach, routing), None
    try:
        vr = fl.verify_feature(fl_path, item.id, root, timeout_s=cfg.step_timeout_s)
    except fl.FeatureListError as exc:
        msg = str(exc)
        reason = STOP_SECURITY if VERIFY_BLOCKED_MARKER in msg.lower() else ""
        log = IterationLog(iteration, item.id, agent_rc, False, 126 if reason else 1, fl.redact_evidence(msg), routing)
        return loaded, log, reason or None
    reloaded = fl.load(fl_path) or loaded
    log = IterationLog(iteration, item.id, agent_rc, vr.passed, vr.returncode, vr.evidence, routing)
    return reloaded, log, None


MSG_ALL_PASSED = "Todos los criterios superados."


def _init_runner_state(cfg: LoopConfig, root: Path, environ: Optional[Mapping[str, str]]) -> _RunState:
    chaos_state = cl.ChaosState() if cfg.mode == cl.MODE_CHAOS else None
    chaos_opts = cfg.chaos if cfg.mode == cl.MODE_CHAOS else None
    if cfg.runner == ar.MODE_CLI:
        return _RunState(
            runner_used=ar.MODE_CLI, chaos_state=chaos_state,
            chaos_opts=chaos_opts, timeout_s=cfg.step_timeout_s, environ=environ,
        )
    opts = ar.RunnerOptions(
        repo_root=root, cli_backend=cfg.cli_backend,
        timeout_s=cfg.step_timeout_s, sdk=cfg.sdk, environ=environ,
    )
    selected = ar.select_runner(cfg.runner, opts)
    used = ar.BACKEND_AGY_SDK if selected.backend == ar.BACKEND_AGY_SDK else ar.MODE_CLI
    return _RunState(
        runner_used=used, runner_obj=selected, chaos_state=chaos_state,
        chaos_opts=chaos_opts, timeout_s=cfg.step_timeout_s, environ=environ,
    )


def _run_iterations(fl_path: Path, loaded: fl.FeatureList, cfg: LoopConfig,
                    repo_root: Path, clock: Callable[[], float], state: _RunState) -> LoopResult:
    started = clock()
    history: List[IterationLog] = []
    failures: Dict[str, int] = {}
    max_iters = max(1, cfg.max_iters)
    limit_fails = max(1, cfg.max_consecutive_failures)
    max_seconds = cfg.max_minutes * 60.0

    for iteration in range(1, max_iters + 1):
        pending = fl.pending_features(loaded)
        if not pending:
            return _finish(STOP_ALL_PASSED, repo_root, loaded, history, MSG_ALL_PASSED, state=state)
        elapsed_s = max(0.0, clock() - started)
        if elapsed_s >= max_seconds:
            return _finish(STOP_MAX_MINUTES, repo_root, loaded, history, f"Límite de tiempo ({cfg.max_minutes} min) alcanzado.", state=state)

        item = pending[0]
        timing = _timing_context(elapsed_s, max_seconds, iteration, max_iters)
        loaded, log, security_stop = _execute_step(fl_path, loaded, item, cfg, repo_root, timing, state)
        history.append(log)
        if security_stop is not None:
            return _finish(security_stop, repo_root, loaded, history, log.evidence, check_error=log.evidence, state=state)

        failures[item.id] = 0 if log.verified else failures.get(item.id, 0) + 1
        note = f"Loop iter {iteration}/{max_iters} (t={timing['elapsed_s']}s): {item.id} -> {'PASS' if log.verified else 'FAIL'}"
        sg.write_progress(repo_root, loaded, extra_note=_format_usage_note(note, state.last_usage, state.total_usage))

        if not log.verified and failures[item.id] >= limit_fails:
            cb_msg = f"Circuit breaker activado en '{item.id}' tras {failures[item.id]} fallos consecutivos."
            return _finish(STOP_CIRCUIT_BREAKER, repo_root, loaded, history, cb_msg, check_error=log.evidence, state=state)
        if not fl.pending_features(loaded):
            return _finish(STOP_ALL_PASSED, repo_root, loaded, history, MSG_ALL_PASSED, state=state)

    return _finish(STOP_MAX_ITERS, repo_root, loaded, history, f"Tope de {max_iters} iteraciones alcanzado.", state=state)


def run_loop(root: Path, config: Optional[LoopConfig] = None,
             environ: Optional[Mapping[str, str]] = None,
             clock: Callable[[], float] = time.monotonic) -> LoopResult:
    repo_root = root.resolve()
    def_iters, def_timeout, def_runner = _resolve_loop_defaults(repo_root, environ)
    if config is None:
        cfg = LoopConfig(max_iters=def_iters, step_timeout_s=def_timeout, runner=def_runner)
    else:
        cfg = LoopConfig(
            max_iters=def_iters if config.max_iters == DEFAULT_MAX_ITERS else config.max_iters,
            max_minutes=config.max_minutes,
            max_consecutive_failures=config.max_consecutive_failures,
            agent_cmd=config.agent_cmd,
            step_timeout_s=def_timeout if config.step_timeout_s == DEFAULT_TIMEOUT_S else config.step_timeout_s,
            run_init_first=config.run_init_first,
            feature_list_override=config.feature_list_override,
            runner=def_runner if config.runner == DEFAULT_RUNNER else config.runner,
            cli_backend=config.cli_backend,
            sdk=config.sdk,
            mode=config.mode,
            chaos=config.chaos,
        )
    if cfg.mode not in cl.VALID_MODES:
        raise ValueError(f"Modo inválido '{cfg.mode}'; esperados: {', '.join(cl.VALID_MODES)}.")
    state = _init_runner_state(cfg, repo_root, environ)
    try:
        fl_path = fl.resolve_path(repo_root, cfg.feature_list_override, environ)
        loaded = fl.load(fl_path)
    except fl.FeatureListError as exc:
        return _finish(STOP_INVALID_MANIFEST, repo_root, None, (), str(exc), check_error=str(exc), state=state)
    if loaded is None:
        return LoopResult(STOP_NO_MANIFEST, 0, 0, 0, None, (), "Sin feature_list.json; nada que ejecutar.", state.runner_used)

    if cfg.run_init_first:
        init_res = si.run_init(repo_root, environ=environ)
        if init_res.status == si.STATUS_FAIL:
            msg = f"session-init falló (exit {init_res.returncode})."
            return _finish(STOP_INIT_FAILED, repo_root, loaded, (), msg, check_error=init_res.output, state=state)

    return _run_iterations(fl_path, loaded, cfg, repo_root, clock, state)


def _split_cmd(raw: str) -> Tuple[str, ...]:
    return tuple(shlex.split(raw, posix=(sys.platform != "win32"))) if raw.strip() else ()


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Runner de loop autónomo acotado (RF-12).")
    sub = parser.add_subparsers(dest="subcommand", required=True)
    p_run = sub.add_parser("run", help="Ejecuta el loop autónomo sobre feature_list.json.")
    p_run.add_argument(ARG_REPO, default=".")
    p_run.add_argument("--feature-list", default=None)
    p_run.add_argument("--max-iters", type=int, default=None)
    p_run.add_argument("--max-minutes", type=float, default=DEFAULT_MAX_MINUTES)
    p_run.add_argument("--max-failures", type=int, default=DEFAULT_MAX_CONSECUTIVE_FAILURES)
    p_run.add_argument("--agent-cmd", default="")
    p_run.add_argument("--runner", choices=ar.VALID_MODES, default=None)
    p_run.add_argument("--mode", choices=cl.VALID_MODES, default=DEFAULT_MODE)
    p_run.add_argument("--chaos-cmd", default="")
    p_run.add_argument("--probe-url", action="append", default=[])
    p_run.add_argument("--probe-log", action="append", type=Path, default=[])
    p_run.add_argument("--rollback-cmd", default="")
    p_run.add_argument("--no-init", action="store_true")
    p_run.add_argument("--timeout", type=float, default=None)
    p_run.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    repo_root = Path(args.repo).resolve()
    def_iters, def_timeout, def_runner = _resolve_loop_defaults(repo_root)
    chaos = (
        cl.ChaosOptions(
            chaos_cmd=_split_cmd(args.chaos_cmd),
            probe_urls=tuple(args.probe_url),
            probe_logs=tuple(args.probe_log),
            rollback_cmd=_split_cmd(args.rollback_cmd),
        )
        if args.mode == cl.MODE_CHAOS
        else None
    )
    cfg = LoopConfig(
        max_iters=args.max_iters if args.max_iters is not None else def_iters,
        max_minutes=args.max_minutes,
        max_consecutive_failures=args.max_failures,
        agent_cmd=_split_cmd(args.agent_cmd),
        step_timeout_s=args.timeout if args.timeout is not None else def_timeout,
        run_init_first=not args.no_init,
        feature_list_override=Path(args.feature_list) if args.feature_list else None,
        runner=args.runner if args.runner is not None else def_runner,
        mode=args.mode,
        chaos=chaos,
    )
    res = run_loop(repo_root, config=cfg)
    if args.json:
        print(json.dumps(res.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"[autonomous-loop] {res.stop_reason} ({res.passed_count}/{res.total_count} passing, iters={res.iterations_run}): {res.detail}")
    return 0 if res.stop_reason == STOP_ALL_PASSED else 1


if __name__ == "__main__":
    raise SystemExit(main())
