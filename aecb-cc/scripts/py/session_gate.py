#!/usr/bin/env python3
"""
Compuerta anti-victoria prematura y handoff automático (session_gate.py, Bloque A: RF-03, RF-04).

- En modo ``auto`` o con épica activa (``AECB_EPIC_ACTIVE=1``, ``session.epic_active`` o
  tarea activa con épica en ``.git/aecb-backlog/state.json``): bloquea en ``Stop`` si
  existen características ``passes: false`` o falla ``session.stop_check_cmd``.
- En sesiones normales (``manual`` sin épica activa): avisa (``warn``) sin bloquear.
- Sin ``feature_list.json``, ``stop_check_cmd`` ni épica activa en backlog: no-op rápido
  que no crea ``.agents/progress.md``.
- Cuando aplica (o vía ``handoff``): escribe atómicamente ``.agents/progress.md``.

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_config  # noqa: E402
import feature_list as fl  # noqa: E402
from file_lock import file_lock, write_atomic  # noqa: E402
import hook_safety  # noqa: E402
import workflow_mode  # noqa: E402

ENCODING = "utf-8"
DECISION_ALLOW = "allow"
DECISION_WARN = "warn"
DECISION_BLOCK = "block"
DECISION_CONTINUE = "continue"
FMT_AGY = "agy"
FMT_CLAUDE = "claude"

AGENTS_DIR = ".agents"
PROGRESS_REL = Path(AGENTS_DIR) / "progress.md"
STOP_COUNT_REL = Path(AGENTS_DIR) / ".stop_block_count"
STOP_COUNTS_DIR_REL = Path(AGENTS_DIR) / ".stop_counts"
ENV_EPIC_ACTIVE = "AECB_EPIC_ACTIVE"
ENV_STOP_BLOCK_CAP = "CLAUDE_CODE_STOP_HOOK_BLOCK_CAP"
DEFAULT_STOP_BLOCK_CAP = 8
CONFIG_EPIC_ACTIVE = "session.epic_active"
CONFIG_STOP_CHECK = "session.stop_check_cmd"
ONE_LINE_MAX = 160
MAX_STOP_CHECK_TIMEOUT_S = 4.0
GATE_PREFIX = "[SESSION-GATE]"
EVENT_STOP = "stop"
EVENT_TEAMMATE_IDLE = "teammate_idle"
EVENT_TASK_COMPLETED = "task_completed"
EVENT_CHOICES = (EVENT_STOP, EVENT_TEAMMATE_IDLE, EVENT_TASK_COMPLETED)
ENV_AGENT_TEAMS = "CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS"
VERIFY_HINT = "Ejecuta 'python scripts/py/feature_list.py verify'."
TRUE_VALUES = frozenset({"1", "true", "yes", "si", "sí"})
FALSE_VALUES = frozenset({"0", "false", "no"})
ACTIVE_BACKLOG_STATES = frozenset({"in_progress", "review"})
AGY_TERMINAL_STOP_REASONS = frozenset({"ERROR", "USER_CANCELED", "MAX_TOKEN_BUDGET_EXCEEDED"})
_SAFE_CONV_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def resolve_stop_block_cap(environ: Optional[Mapping[str, str]] = None) -> int:
    """Devuelve el máximo de bloqueos consecutivos en Stop (default 8 ante ausencia o valor inválido)."""
    env = os.environ if environ is None else environ
    raw = str(env.get(ENV_STOP_BLOCK_CAP, "")).strip()
    if not raw:
        return DEFAULT_STOP_BLOCK_CAP
    try:
        parsed = int(raw)
    except ValueError:
        return DEFAULT_STOP_BLOCK_CAP
    return parsed if parsed > 0 else DEFAULT_STOP_BLOCK_CAP


@dataclass(frozen=True)
class GateResult:
    decision: str
    strict: bool
    reason: str
    pending_ids: Tuple[str, ...]
    progress_path: Optional[Path]

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["pending_ids"] = list(self.pending_ids)
        data["progress_path"] = str(self.progress_path) if self.progress_path else None
        return data


def _git_output(root: Path, *args: str) -> str:
    try:
        proc = subprocess.run(
            ["git", *args], cwd=str(root), capture_output=True, text=True,
            encoding=ENCODING, errors="replace", timeout=2.0, check=False,
        )
        return proc.stdout.strip() if proc.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _backlog_state_path(root: Path) -> Optional[Path]:
    common = _git_output(root, "rev-parse", "--git-common-dir")
    if common:
        base = Path(common) if Path(common).is_absolute() else (root / common)
        candidate = base.resolve() / "aecb-backlog" / "state.json"
        if candidate.is_file():
            return candidate
    fallback = root / ".git" / "aecb-backlog" / "state.json"
    return fallback if fallback.is_file() else None


def _has_active_backlog_epic(root: Path) -> bool:
    state_path = _backlog_state_path(root)
    if state_path is None:
        return False
    try:
        data = json.loads(state_path.read_text(encoding=ENCODING))
    except (OSError, ValueError):
        return False
    tasks = data.get("tasks") if isinstance(data, dict) else None
    if not isinstance(tasks, dict):
        return False
    return any(
        isinstance(t, dict) and t.get("status") in ACTIVE_BACKLOG_STATES and str(t.get("epic") or "").strip()
        for t in tasks.values()
    )


def has_active_epic(root: Path, loaded: Optional[fl.FeatureList] = None,
                    environ: Optional[Mapping[str, str]] = None) -> bool:
    env = dict(environ) if environ is not None else dict(os.environ)
    raw_env = env.get(ENV_EPIC_ACTIVE, "").strip().lower()
    if raw_env in TRUE_VALUES:
        return True
    if raw_env in FALSE_VALUES:
        return False
    cfg_val: Any = None
    try:
        cfg_val = aecb_config.load(root, env).get(CONFIG_EPIC_ACTIVE)
    except (aecb_config.ConfigError, OSError, ValueError):
        cfg_val = None
    if isinstance(cfg_val, bool):
        return cfg_val
    _ = loaded
    return _has_active_backlog_epic(root)


def is_strict(root: Path, loaded: Optional[fl.FeatureList] = None,
              environ: Optional[Mapping[str, str]] = None) -> bool:
    return workflow_mode.is_auto(root, environ) or has_active_epic(root, loaded, environ)


def _run_stop_check(root: Path, environ: Optional[Mapping[str, str]]) -> str:
    try:
        raw = aecb_config.load(root, environ).get(CONFIG_STOP_CHECK)
    except (aecb_config.ConfigError, OSError, ValueError):
        return ""
    if isinstance(raw, list):
        cmd = tuple(str(x).strip() for x in raw if str(x).strip())
    elif isinstance(raw, str) and raw.strip():
        cmd = tuple(shlex.split(raw.strip(), posix=(sys.platform != "win32")))
    else:
        return ""
    if not cmd:
        return ""
    rejected = hook_safety.deny_reason(" ".join(cmd))
    if rejected:
        return f"stop_check_cmd bloqueado: {rejected}"
    try:
        proc = subprocess.run(
            list(cmd), cwd=str(root), capture_output=True, text=True,
            encoding=ENCODING, errors="replace", timeout=MAX_STOP_CHECK_TIMEOUT_S, check=False,
        )
        if proc.returncode != 0:
            msg = fl.redact_evidence((proc.stderr or proc.stdout or "").strip(), 120)
            return f"stop_check_cmd falló (exit {proc.returncode}){': ' + msg if msg else ''}"
        return ""
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"stop_check_cmd falló: {exc}"


def _build_progress_lines(root: Path, loaded: Optional[fl.FeatureList],
                          check_error: str, extra_note: str) -> List[str]:
    branch = _git_output(root, "rev-parse", "--abbrev-ref", "HEAD") or "(sin rama git)"
    commit = _git_output(root, "log", "-1", "--oneline") or "(sin commits)"
    status_lines = _git_output(root, "status", "--short").splitlines()[:15]
    lines: List[str] = [
        "# Handoff de Sesión (`progress.md`)",
        "",
        f"- **Actualizado (UTC)**: `{fl.utc_iso()}`",
        f"- **Rama**: `{branch}` | **Último commit**: `{commit}`",
    ]
    if loaded is not None:
        summary = fl.summary_dict(loaded)
        lines.append(f"- **Feature List (`{summary[fl.K_EPIC]}`)**: `{summary['passing']}/{summary['total']}` passing")
        pending = fl.pending_features(loaded)
        if pending:
            nxt = pending[0]
            lines.append(f"- **Siguiente criterio pendiente**: `{nxt.id}` — {nxt.description} (`{' '.join(nxt.verify_cmd)}`)")
        else:
            lines.append("- **Siguiente acción**: Todos los criterios de `feature_list.json` están en `passes: true`.")
    if check_error:
        lines.append(f"- **Check en error**: {fl.redact_evidence(check_error, 200)}")
    if extra_note.strip():
        lines.append(f"- **Nota**: {fl.redact_evidence(extra_note, 300)}")
    lines.extend(["", "## Estado de trabajo (`git status --short`)", ""])
    lines.extend([f"- `{item}`" for item in status_lines] if status_lines else ["- Limpio (sin cambios sin confirmar)."])
    lines.append("")
    return lines


def write_progress(root: Path, loaded: Optional[fl.FeatureList],
                   check_error: str = "", extra_note: str = "") -> Path:
    repo_root = root.resolve()
    target = repo_root / PROGRESS_REL
    target.parent.mkdir(parents=True, exist_ok=True)
    content = "\n".join(_build_progress_lines(repo_root, loaded, check_error, extra_note))
    with file_lock(target.with_suffix(".lock")):
        write_atomic(target, content)
    return target


def _one_line(text: str) -> str:
    compact = " ".join(text.split())
    if len(compact) <= ONE_LINE_MAX:
        return compact
    return compact[: max(0, ONE_LINE_MAX - 3)].rstrip() + "..."


def evaluate(root: Path, write_handoff: bool = True,
             environ: Optional[Mapping[str, str]] = None, extra_note: str = "") -> GateResult:
    repo_root = root.resolve()
    loaded: Optional[fl.FeatureList] = None
    fl_error = ""
    try:
        fl_path = fl.resolve_path(repo_root, environ=environ)
        loaded = fl.load(fl_path)
    except fl.FeatureListError as exc:
        fl_error = str(exc)

    stop_err = _run_stop_check(repo_root, environ)
    epic_in_backlog = _has_active_backlog_epic(repo_root)
    if loaded is None and not fl_error and not stop_err and not epic_in_backlog:
        return GateResult(DECISION_ALLOW, False, "", (), None)

    progress = write_progress(repo_root, loaded, fl_error or stop_err, extra_note) if write_handoff else None
    pending_ids = tuple(item.id for item in fl.pending_features(loaded)) if loaded else ()
    if not pending_ids and not fl_error and not stop_err:
        return GateResult(DECISION_ALLOW, is_strict(repo_root, loaded, environ), "", (), progress)

    strict = is_strict(repo_root, loaded, environ)
    if fl_error:
        raw_reason = f"{GATE_PREFIX} {fl_error}"
    elif pending_ids:
        shown = ", ".join(pending_ids[:4]) + ("..." if len(pending_ids) > 4 else "")
        raw_reason = f"{GATE_PREFIX} {len(pending_ids)} pendientes ({shown}). {VERIFY_HINT}"
    else:
        raw_reason = f"{GATE_PREFIX} {stop_err}"
    return GateResult(
        decision=DECISION_BLOCK if strict else DECISION_WARN,
        strict=strict,
        reason=_one_line(raw_reason),
        pending_ids=pending_ids,
        progress_path=progress,
    )


def _read_hook_stdin() -> Dict[str, Any]:
    try:
        raw = sys.stdin.read() if sys.stdin is not None and not sys.stdin.isatty() else ""
        data = json.loads(raw) if raw.strip() else {}
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compuerta Stop anti-victoria prematura y handoff.")
    parser.add_argument("action", nargs="?", choices=("check", "handoff"), default="check")
    parser.add_argument("--repo", type=Path, default=None, help="Raíz del repositorio.")
    parser.add_argument("--hook", action="store_true", help="Modo hook para Stop.")
    parser.add_argument("--format", choices=(FMT_AGY, FMT_CLAUDE), default=FMT_AGY)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--no-progress", action="store_true")
    parser.add_argument("--note", default="")
    parser.add_argument(
        "--event",
        choices=EVENT_CHOICES,
        default=EVENT_STOP,
        help="Evento de compuerta: stop, teammate_idle o task_completed.",
    )
    return parser.parse_args(argv)


def _stop_count_path(repo: Path, root_conv_id: str = "") -> Path:
    if root_conv_id and _SAFE_CONV_ID_RE.match(root_conv_id):
        return repo / STOP_COUNTS_DIR_REL / root_conv_id
    return repo / STOP_COUNT_REL


def _read_stop_block_count(repo: Path, root_conv_id: str = "") -> int:
    target = _stop_count_path(repo, root_conv_id)
    try:
        val = int(target.read_text(encoding=ENCODING).strip())
        return val if val >= 0 else 0
    except (OSError, ValueError):
        return 0


def _write_stop_block_count(repo: Path, count: int, root_conv_id: str = "") -> None:
    target = _stop_count_path(repo, root_conv_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(target.with_suffix(".lock")):
        write_atomic(target, f"{max(0, count)}\n")


def _increment_stop_block_count(repo: Path, root_conv_id: str = "") -> int:
    target = _stop_count_path(repo, root_conv_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(target.with_suffix(".lock")):
        try:
            current = int(target.read_text(encoding=ENCODING).strip())
        except (OSError, ValueError):
            current = 0
        nxt = max(0, current) + 1
        write_atomic(target, f"{nxt}\n")
    return nxt


def _reset_stop_block_count(repo: Path, root_conv_id: str = "") -> None:
    target = _stop_count_path(repo, root_conv_id)
    if not target.exists() and not target.parent.is_dir():
        return
    _write_stop_block_count(repo, 0, root_conv_id)


def _agy_is_terminal_stop(payload: Mapping[str, Any]) -> bool:
    reason = str(payload.get("terminationReason") or "").strip().upper()
    if reason in AGY_TERMINAL_STOP_REASONS:
        return True
    return payload.get("fullyIdle") is False


def _agy_should_continue(repo: Path, payload: Mapping[str, Any], root_conv_id: str) -> bool:
    cap = resolve_stop_block_cap()
    raw_exec = payload.get("executionNum")
    if isinstance(raw_exec, int) and not isinstance(raw_exec, bool):
        return 0 <= raw_exec < cap
    if payload.get("stop_hook_active"):
        return False
    if payload.get("continuationActive"):
        return _read_stop_block_count(repo, root_conv_id) < cap
    return True


def _run_hook_agy(repo: Path, res: GateResult, payload: Mapping[str, Any]) -> int:
    raw_conv = str(payload.get("rootConversationId") or "").strip()
    root_conv_id = raw_conv if _SAFE_CONV_ID_RE.match(raw_conv) else ""
    if res.decision == DECISION_ALLOW:
        _reset_stop_block_count(repo, root_conv_id)
        return 0
    if res.decision == DECISION_BLOCK and _agy_should_continue(repo, payload, root_conv_id):
        _increment_stop_block_count(repo, root_conv_id)
        print(json.dumps({"decision": DECISION_CONTINUE, "reason": res.reason}, ensure_ascii=True))
        return 0
    if res.reason:
        print(res.reason, file=sys.stderr)
    return 0


def _run_hook_claude(repo: Path, res: GateResult, payload: Mapping[str, Any]) -> int:
    if res.decision == DECISION_ALLOW:
        _reset_stop_block_count(repo)
        return 0
    if res.decision == DECISION_BLOCK:
        count = _read_stop_block_count(repo)
        cap = resolve_stop_block_cap()
        if payload.get("stop_hook_active") and count >= cap:
            if res.reason:
                print(res.reason, file=sys.stderr)
            return 0
        _increment_stop_block_count(repo)
        if res.reason:
            print(res.reason, file=sys.stderr)
        return 2
    if res.decision == DECISION_WARN and res.reason:
        print(res.reason, file=sys.stderr)
    return 0


def _team_event_label(event: str, payload: Mapping[str, Any]) -> str:
    tag = "TEAMMATE-IDLE" if event == EVENT_TEAMMATE_IDLE else "TASK-COMPLETED"
    parts = [tag]
    teammate = str(payload.get("teammate_name") or "").strip()
    task_id = str(payload.get("task_id") or "").strip()
    if teammate:
        parts.append(f"teammate={teammate}")
    if task_id:
        parts.append(f"task={task_id}")
    return f"[{' '.join(parts)}]"


def evaluate_team_event(
    root: Path,
    event: str,
    payload: Mapping[str, Any],
    environ: Optional[Mapping[str, str]] = None,
) -> GateResult:
    """Evalúa TeammateIdle o TaskCompleted para Agent Teams sin modificar progress.md."""
    env = os.environ if environ is None else environ
    base = evaluate(root, write_handoff=False, environ=env)
    if base.decision == DECISION_ALLOW:
        return base
    teams_on = str(env.get(ENV_AGENT_TEAMS, "")).strip().lower() in TRUE_VALUES
    task_id = str(payload.get("task_id") or "").strip()
    task_pending = bool(task_id and task_id in base.pending_ids)
    # Bloquea siempre ante error/stop_check_cmd, task_id pendiente, modo estricto o Agent Teams activo.
    has_non_pending_err = bool(base.reason) and not base.pending_ids
    should_block = base.strict or teams_on or task_pending or has_non_pending_err
    label = _team_event_label(event, payload)
    clean_base = base.reason.removeprefix(GATE_PREFIX).strip()
    reason = _one_line(f"{label} {clean_base}") if clean_base else label
    return GateResult(
        decision=DECISION_BLOCK if should_block else DECISION_WARN,
        strict=should_block,
        reason=reason,
        pending_ids=base.pending_ids,
        progress_path=None,
    )


def _run_team_event(args: argparse.Namespace, repo: Path, payload: Mapping[str, Any]) -> int:
    res = evaluate_team_event(repo, args.event, payload)
    if args.json:
        print(json.dumps(res.to_dict(), ensure_ascii=False))
    if res.decision == DECISION_BLOCK:
        if res.reason:
            print(res.reason, file=sys.stderr)
        return 2
    if res.decision == DECISION_WARN and res.reason:
        print(res.reason, file=sys.stderr)
    return 0


def _run_hook(args: argparse.Namespace) -> int:
    payload = _read_hook_stdin()
    repo = (args.repo or (Path(str(payload["cwd"])) if payload.get("cwd") else Path.cwd())).resolve()
    if args.event in (EVENT_TEAMMATE_IDLE, EVENT_TASK_COMPLETED):
        return _run_team_event(args, repo, payload)
    if args.format == FMT_AGY and _agy_is_terminal_stop(payload):
        return 0
    res = evaluate(repo, write_handoff=not args.no_progress, extra_note=args.note)
    if args.format == FMT_CLAUDE:
        return _run_hook_claude(repo, res, payload)
    return _run_hook_agy(repo, res, payload)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    if args.hook:
        return _run_hook(args)
    repo = (args.repo or Path.cwd()).resolve()
    if args.event in (EVENT_TEAMMATE_IDLE, EVENT_TASK_COMPLETED):
        return _run_team_event(args, repo, {})
    if args.action == "handoff":
        try:
            loaded = fl.load(fl.resolve_path(repo))
        except fl.FeatureListError:
            loaded = None
        out = write_progress(repo, loaded, extra_note=args.note)
        print(f"[OK] Handoff actualizado en {out}")
        return 0
    res = evaluate(repo, write_handoff=not args.no_progress, extra_note=args.note)
    if args.json:
        print(json.dumps(res.to_dict(), ensure_ascii=False))
    elif res.reason:
        print(res.reason)
    return 1 if res.decision == DECISION_BLOCK else 0


if __name__ == "__main__":
    sys.exit(main())
