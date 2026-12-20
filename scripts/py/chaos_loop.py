#!/usr/bin/env python3
"""
Helper de modo chaos acotado para autonomous_loop.py (Issue #257).

Encadena de forma determinista y segura:
  escenario de estrés opcional -> sonda runtime_probe redactada ->
  evaluación de brechas SLO -> recomendación/ejecución de rollback
  validada por hook_safety.deny_reason.

Solo stdlib. Se espeja en aecb-cc/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
import subprocess
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import hook_safety  # noqa: E402
from instinct_manager import redact_secrets  # noqa: E402
import runtime_probe as rp  # noqa: E402

ENCODING = "utf-8"
ERRORS_REPLACE = "replace"
MAX_SNIPPET_CHARS = 240

MODE_STANDARD = "standard"
MODE_CHAOS = "chaos"
VALID_MODES: Tuple[str, ...] = (MODE_STANDARD, MODE_CHAOS)

STOP_ALL_PASSED = "all_passed"
STOP_SECURITY = "security_violation"
ROLLBACK_STOP_REASONS = frozenset({"max_iters", "max_minutes", "circuit_breaker"})

DEFAULT_ROLLBACK_HINT = "git diff --stat"
ENV_CHAOS_MODE = "AECB_CHAOS_MODE"
ENV_PROBE_STATUS = "AECB_CHAOS_PROBE_STATUS"

_MSG_RB_SKIP_OK = "Todos los criterios pasaron; rollback no requerido."
_MSG_RB_SKIP_NA = "Rollback no aplica para esta parada."
_MSG_RB_NO_CMD = "Sin --rollback-cmd; revise cambios antes de revertir manualmente."
_MSG_RB_SEC_SKIP = "Rollback automático omitido tras violación de seguridad."


@dataclass(frozen=True)
class ChaosOptions:
    chaos_cmd: Tuple[str, ...] = ()
    probe_urls: Tuple[str, ...] = ()
    probe_logs: Tuple[Path, ...] = ()
    rollback_cmd: Tuple[str, ...] = ()


@dataclass(frozen=True)
class StressEvent:
    iteration: int
    feature_id: str
    returncode: int
    output_sample: str


@dataclass(frozen=True)
class RollbackOutcome:
    recommended: bool
    cmd: str
    executed: bool
    returncode: Optional[int]
    blocked_reason: str
    detail: str


@dataclass
class ChaosState:
    stress_events: List[StressEvent] = field(default_factory=list)
    probes: List[Dict[str, Any]] = field(default_factory=list)
    last_probe_compact: str = ""
    last_probe_status: str = ""
    last_breaches: Tuple[str, ...] = ()
    rollback: Optional[RollbackOutcome] = None


def expand_tokens(template: Sequence[str], mapping: Mapping[str, str]) -> List[str]:
    expanded: List[str] = []
    for token in template:
        out = token
        for placeholder, value in mapping.items():
            out = out.replace(placeholder, value)
        if out:
            expanded.append(out)
    return expanded


def _redact_snippet(text: str, limit: int = MAX_SNIPPET_CHARS) -> str:
    cleaned, _ = redact_secrets((text or "").strip())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(0, limit - 3)].rstrip() + "..."


def _run_safe_cmd(
    cmd: Sequence[str],
    root: Path,
    timeout_s: float,
    env: Mapping[str, str],
) -> Tuple[Optional[int], str, str]:
    rejected = hook_safety.deny_reason(" ".join(cmd))
    if rejected:
        return None, "", rejected
    try:
        proc = subprocess.run(
            list(cmd),
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding=ENCODING,
            errors=ERRORS_REPLACE,
            timeout=timeout_s,
            check=False,
            env=dict(env),
        )
        combined = "\n".join(part for part in (proc.stdout, proc.stderr) if part).strip()
        return proc.returncode, _redact_snippet(combined), ""
    except subprocess.TimeoutExpired:
        return 124, "Comando expirado por timeout.", ""
    except OSError as exc:
        return 127, _redact_snippet(str(exc)), ""


def run_stress_step(
    opts: ChaosOptions,
    root: Path,
    mapping: Mapping[str, str],
    timeout_s: float,
    env: Mapping[str, str],
    state: ChaosState,
) -> Optional[str]:
    if not opts.chaos_cmd:
        return None
    cmd = expand_tokens(opts.chaos_cmd, mapping)
    if not cmd:
        return None
    rc, sample, blocked = _run_safe_cmd(cmd, root, timeout_s, env)
    if rc is None:
        return f"Comando de caos bloqueado: {blocked}"
    raw_iter = mapping.get("iter", "1")
    iteration = int(raw_iter) if raw_iter.isdigit() else 1
    state.stress_events.append(
        StressEvent(iteration, mapping.get("feature_id", ""), rc, sample)
    )
    return None


def collect_probe(
    opts: ChaosOptions,
    root: Path,
    environ: Optional[Mapping[str, str]],
    state: ChaosState,
) -> rp.ProbeReport:
    report = rp.probe(root, urls=opts.probe_urls, log_files=opts.probe_logs, environ=environ)
    state.last_probe_status = report.status
    state.last_probe_compact = rp.render_compact(report)
    state.last_breaches = report.slo_breaches
    state.probes.append(report.to_dict())
    return report


def probe_breach_evidence(state: ChaosState) -> Optional[str]:
    if state.last_probe_status != rp.STATUS_BREACHED:
        return None
    detail = "; ".join(state.last_breaches) or state.last_probe_compact
    return _redact_snippet(f"runtime-probe BREACH: {detail}", limit=400)


def build_chaos_env(base_env: Mapping[str, str], state: ChaosState) -> Dict[str, str]:
    env = dict(base_env)
    env[ENV_CHAOS_MODE] = "1"
    env[ENV_PROBE_STATUS] = state.last_probe_status or rp.STATUS_SKIP
    return env


def evaluate_rollback(
    stop_reason: str,
    opts: ChaosOptions,
    root: Path,
    mapping: Mapping[str, str],
    timeout_s: float,
    env: Mapping[str, str],
) -> RollbackOutcome:
    if stop_reason == STOP_ALL_PASSED:
        return RollbackOutcome(False, "", False, None, "", _MSG_RB_SKIP_OK)
    if stop_reason not in ROLLBACK_STOP_REASONS and stop_reason != STOP_SECURITY:
        return RollbackOutcome(False, "", False, None, "", _MSG_RB_SKIP_NA)
    if not opts.rollback_cmd:
        hint_blocked = hook_safety.deny_reason(DEFAULT_ROLLBACK_HINT)
        safe_hint = "" if hint_blocked else DEFAULT_ROLLBACK_HINT
        return RollbackOutcome(True, safe_hint, False, None, hint_blocked, _MSG_RB_NO_CMD)
    cmd = expand_tokens(opts.rollback_cmd, mapping)
    cmd_str = " ".join(cmd)
    if not cmd:
        return RollbackOutcome(True, DEFAULT_ROLLBACK_HINT, False, None, "", _MSG_RB_NO_CMD)
    if stop_reason == STOP_SECURITY:
        blocked = hook_safety.deny_reason(cmd_str)
        detail = f"Rollback bloqueado por seguridad: {blocked}" if blocked else _MSG_RB_SEC_SKIP
        return RollbackOutcome(True, "" if blocked else cmd_str, False, 126 if blocked else None, blocked, detail)
    rc, sample, blocked = _run_safe_cmd(cmd, root, timeout_s, env)
    if rc is None:
        return RollbackOutcome(True, "", False, 126, blocked, f"Rollback bloqueado por seguridad: {blocked}")
    return RollbackOutcome(True, cmd_str, True, rc, "", sample or f"Rollback ejecutado (exit {rc}).")


def format_chaos_note(state: ChaosState) -> str:
    probe_st = state.last_probe_status or rp.STATUS_SKIP
    parts = [f"chaos_probe={probe_st}"]
    rb = state.rollback
    if rb is not None:
        parts.append(f"rollback_recommended={rb.recommended}")
        if rb.cmd:
            parts.append(f"rollback_cmd={rb.cmd}")
        if rb.executed:
            parts.append(f"rollback_rc={rb.returncode}")
    return " | ".join(parts)


def build_report(state: ChaosState) -> Dict[str, Any]:
    rb = state.rollback
    return {
        "mode": MODE_CHAOS,
        "stress_events": [asdict(ev) for ev in state.stress_events],
        "probes": list(state.probes),
        "last_probe_status": state.last_probe_status or rp.STATUS_SKIP,
        "last_probe_compact": state.last_probe_compact,
        "rollback_recommended": rb.recommended if rb else False,
        "rollback_cmd": rb.cmd if rb else "",
        "rollback_executed": rb.executed if rb else False,
        "rollback_rc": rb.returncode if rb else None,
        "rollback_blocked_reason": rb.blocked_reason if rb else "",
        "rollback_detail": rb.detail if rb else "",
    }
