#!/usr/bin/env python3
"""
Despachador único de PreToolUse (hook_pretool.py) para los dos plugins.

Un solo proceso de Python por llamada a herramienta ejecuta, en orden, las
guardas que antes eran hooks separados (#141, P-03; #139):

1. ``safety``: comandos catastróficos y ramas mal nombradas (hook_safety.py).
2. ``supply``: ejecución remota, TLS desactivado, hooks saltados e índices
   inseguros, según la política de seguridad (hook_supply_guard.py).
3. ``worktree``: escrituras fuera del worktree del agente (agent_worktree_guard.py).
4. ``private``: lecturas de ficheros privados del modelo local (aecb_llm_private_guard.py).
5. ``manifest``: manifiestos, workflows, contenedores y configuración MCP o del
   agente antes de escribirlos (hook_manifest_guard.py).
6. ``mode``: confirmación por acción según el modo de operación ``auto``/``manual``
   (hook_mode_guard.py, #175).

La primera denegación gana; si nadie deniega, vale la pregunta de ``private``.
Cada guarda es fail-open por separado: si una falla, avisa por stderr y las
demás siguen, para que un fallo interno nunca bloquee todas las herramientas.

- ``--format claude``: payload de Claude Code; responde ``hookSpecificOutput``.
- ``--format agy``: payload de Antigravity; responde ``{"decision": ...}``.
- ``--guards``: subconjunto por matcher (p. ej. ``private`` en ``read_file``).

Uso::

    python hook_pretool.py --format claude --agent claude
    python hook_pretool.py --format agy --agent agy --guards worktree,private

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

FMT_CLAUDE = "claude"
FMT_AGY = "agy"
GUARD_SAFETY = "safety"
GUARD_WORKTREE = "worktree"
GUARD_PRIVATE = "private"
GUARD_SUPPLY = "supply"
GUARD_MANIFEST = "manifest"
GUARD_MODE = "mode"
ALL_GUARDS: Tuple[str, ...] = (GUARD_SAFETY, GUARD_SUPPLY, GUARD_WORKTREE, GUARD_PRIVATE, GUARD_MANIFEST, GUARD_MODE)
ENV_FAIL_CLOSED_GUARDS = "AECB_FAIL_CLOSED_GUARDS"
FAIL_CLOSED_ALL = "all"
FAIL_CLOSED_NONE = "none"
DENY = "deny"
ALLOW = "allow"
ASK = "ask"
ASK_AGY = "force_ask"
K_DECISION = "decision"

# Una decisión: (decisión, motivo). Vacía si la guarda no tiene nada que decir.
Decision = Tuple[str, str]


def _safety(payload: Dict[str, Any], raw: str, fmt: str, _agent: str) -> Optional[Decision]:
    import hook_safety  # noqa: PLC0415 - carga perezosa por guarda

    command = hook_safety.extract_command(payload, fmt) if payload else hook_safety.command_from_raw(raw, fmt)
    reason = hook_safety.deny_reason(command)
    return (DENY, reason) if reason else None


def _supply(payload: Dict[str, Any], raw: str, fmt: str, agent: str) -> Optional[Decision]:
    import hook_safety  # noqa: PLC0415
    import hook_supply_guard  # noqa: PLC0415

    command = hook_safety.extract_command(payload, fmt) if payload else hook_safety.command_from_raw(raw, fmt)
    return hook_supply_guard.guard(payload, command, agent) if command else None


def _manifest(payload: Dict[str, Any], _raw: str, fmt: str, agent: str) -> Optional[Decision]:
    import hook_manifest_guard  # noqa: PLC0415

    return hook_manifest_guard.guard(payload, fmt, agent) if payload else None


def _worktree(payload: Dict[str, Any], _raw: str, fmt: str, agent: str) -> Optional[Decision]:
    import agent_worktree_guard as guard  # noqa: PLC0415

    reason = guard.guard_payload(agent, payload, fmt)
    return (DENY, reason) if reason else None


def _private(payload: Dict[str, Any], _raw: str, fmt: str, _agent: str) -> Optional[Decision]:
    import aecb_llm_private_guard as private  # noqa: PLC0415

    out = private.handle(payload, fmt)
    if fmt == FMT_AGY:
        decision = str(out.get(K_DECISION) or ALLOW)
        return None if decision == ALLOW else (decision, str(out.get("reason") or ""))
    spec = out.get("hookSpecificOutput") or {}
    if not spec:
        return None
    return str(spec.get("permissionDecision") or ""), str(spec.get("permissionDecisionReason") or "")


def _mode(payload: Dict[str, Any], raw: str, fmt: str, _agent: str) -> Optional[Decision]:
    import hook_mode_guard  # noqa: PLC0415
    import hook_safety  # noqa: PLC0415

    command = hook_safety.extract_command(payload, fmt) if payload else hook_safety.command_from_raw(raw, fmt)
    cwd = payload.get("cwd") if isinstance(payload, dict) else None
    decision = hook_mode_guard.guard(command, Path(str(cwd)) if cwd else None)
    if decision is None:
        return None
    return (ASK_AGY if fmt == FMT_AGY else decision[0]), decision[1]


GUARDS: Dict[str, Callable[[Dict[str, Any], str, str, str], Optional[Decision]]] = {
    GUARD_SAFETY: _safety,
    GUARD_WORKTREE: _worktree,
    GUARD_PRIVATE: _private,
    GUARD_SUPPLY: _supply,
    GUARD_MANIFEST: _manifest,
    GUARD_MODE: _mode,
}


def _normalize(decision: Decision, fmt: str) -> Decision:
    return (ASK_AGY, decision[1]) if fmt == FMT_AGY and decision[0] == ASK else decision


def decide(
    payload: Dict[str, Any],
    raw: str,
    fmt: str,
    agent: str,
    guards: Sequence[str] = ALL_GUARDS,
    fail_closed_guards: Sequence[str] = (),
) -> Optional[Decision]:
    """La decisión combinada: la primera denegación, o la primera pregunta, o None."""
    pending: Optional[Decision] = None
    fail_closed = frozenset(fail_closed_guards)
    for name in guards:
        try:
            decision = GUARDS[name](payload, raw, fmt, agent)
        except Exception as exc:  # noqa: BLE001 - fail-open salvo guardas fail-closed
            if name in fail_closed:
                reason = f"[aecb-hook] guarda '{name}' falló (fail-closed): {exc}"
                print(reason, file=sys.stderr)
                return (DENY, reason)
            print(f"[aecb-hook] guarda '{name}' falló y se omite: {exc}", file=sys.stderr)
            continue
        if decision is None:
            continue
        if decision[0] == DENY:
            return decision
        pending = pending or decision
    return _normalize(pending, fmt) if pending else None


def render(decision: Optional[Decision], fmt: str) -> Dict[str, Any]:
    if fmt == FMT_AGY:
        if not decision:
            return {K_DECISION: ALLOW}
        norm = _normalize(decision, fmt)
        return {K_DECISION: norm[0], "reason": norm[1]}
    if decision is None:
        return {}
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision[0],
                                   "permissionDecisionReason": decision[1]}}


def parse_guards(raw: str) -> List[str]:
    names = [n.strip() for n in raw.split(",") if n.strip()]
    unknown = [n for n in names if n not in GUARDS]
    if unknown:
        raise argparse.ArgumentTypeError(f"Guardas desconocidas: {', '.join(unknown)}")
    return names or list(ALL_GUARDS)


def parse_fail_closed_guards(raw: str) -> Tuple[str, ...]:
    cleaned = (raw or "").strip()
    lowered = cleaned.lower()
    if not cleaned or lowered == FAIL_CLOSED_NONE:
        return ()
    if lowered == FAIL_CLOSED_ALL:
        return ALL_GUARDS
    names = [n.strip() for n in cleaned.split(",") if n.strip()]
    unknown = [n for n in names if n not in GUARDS]
    if unknown:
        raise argparse.ArgumentTypeError(f"Guardas fail-closed desconocidas: {', '.join(unknown)}")
    return tuple(dict.fromkeys(names))


def resolve_fail_closed_guards(
    cli_value: Optional[Sequence[str]],
    environ: Optional[Mapping[str, str]] = None,
) -> Tuple[str, ...]:
    if cli_value is not None:
        return tuple(cli_value)
    env = os.environ if environ is None else environ
    raw = str(env.get(ENV_FAIL_CLOSED_GUARDS, "")).strip()
    if not raw:
        return ()
    try:
        return parse_fail_closed_guards(raw)
    except argparse.ArgumentTypeError as exc:
        print(f"[aecb-hook] {ENV_FAIL_CLOSED_GUARDS} inválido ({exc}); aplicando fail-closed total.", file=sys.stderr)
        return ALL_GUARDS


def _peek_option_value(args: Sequence[str], flag: str) -> Optional[str]:
    prefix = f"{flag}="
    for idx, token in enumerate(args):
        if token == flag and idx + 1 < len(args):
            return args[idx + 1]
        if token.startswith(prefix):
            return token[len(prefix):]
    return None


def _peek_format(args: Sequence[str]) -> str:
    val = _peek_option_value(args, "--format")
    return FMT_AGY if val == FMT_AGY else FMT_CLAUDE


def _peek_fail_closed(args: Sequence[str], environ: Optional[Mapping[str, str]] = None) -> bool:
    cli_raw = _peek_option_value(args, "--fail-closed-guards")
    if cli_raw is not None:
        cleaned = cli_raw.strip().lower()
        return bool(cleaned) and cleaned != FAIL_CLOSED_NONE
    env = os.environ if environ is None else environ
    raw = str(env.get(ENV_FAIL_CLOSED_GUARDS, "")).strip().lower()
    return bool(raw) and raw != FAIL_CLOSED_NONE


def _handle_top_level_error(exc: BaseException, fmt: str, fail_closed_active: bool) -> int:
    reason = f"[aecb-hook] error interno en PreToolUse (fail-closed): {exc}"
    print(reason, file=sys.stderr)
    if not fail_closed_active:
        return 0
    print(json.dumps(render((DENY, reason), fmt), ensure_ascii=True))
    return 0 if fmt == FMT_AGY else 2


def _run_main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Despachador único PreToolUse (Claude Code y Antigravity).")
    parser.add_argument("--format", choices=(FMT_CLAUDE, FMT_AGY), default=FMT_CLAUDE)
    parser.add_argument("--agent", choices=(FMT_CLAUDE, FMT_AGY), default=None, help="Por defecto, el de --format.")
    parser.add_argument("--guards", type=parse_guards, default=list(ALL_GUARDS), help=",".join(ALL_GUARDS))
    parser.add_argument(
        "--fail-closed-guards",
        type=parse_fail_closed_guards,
        default=None,
        help="Guardas en modo fail-closed ante excepción (all, none o lista separada por comas).",
    )
    args = parser.parse_args(argv)
    fail_closed = resolve_fail_closed_guards(args.fail_closed_guards)
    raw = ""
    try:
        raw = sys.stdin.read() if sys.stdin is not None and not sys.stdin.isatty() else ""
    except OSError:
        raw = ""
    try:
        loaded = json.loads(raw) if raw.strip() else {}
    except ValueError:
        loaded = {}
    payload = loaded if isinstance(loaded, dict) else {}
    decision = decide(payload, raw, args.format, args.agent or args.format, args.guards, fail_closed_guards=fail_closed)
    out = render(decision, args.format)
    if out:
        print(json.dumps(out, ensure_ascii=True))
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    raw_args: Sequence[str] = tuple(sys.argv[1:] if argv is None else argv)
    fmt = _peek_format(raw_args)
    fail_closed_active = _peek_fail_closed(raw_args)
    try:
        return _run_main(argv)
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException as exc:  # noqa: BLE001 - fail-closed ante errores inesperados
        return _handle_top_level_error(exc, fmt, fail_closed_active)


if __name__ == "__main__":
    sys.exit(main())
