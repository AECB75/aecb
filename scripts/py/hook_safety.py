#!/usr/bin/env python3
"""
Safety gate (hook_safety.py), PreToolUse de los dos plugins con un solo motor.

Bloquea comandos de riesgo catastrófico (``rm -rf /``, ``mkfs``, ``DROP DATABASE``,
escritura directa a discos) y los comandos git que crean o publican ramas fuera
de ``<tipo>/<proyecto>/<nombre>`` (validate_branch.py), se saltan los hooks con
``--no-verify`` o publican directamente una rama protegida (push_guard.py).

- ``--format claude``: lee ``tool_input.command``; responde ``permissionDecision=deny``.
- ``--format agy``: lee ``toolCall.args.CommandLine``; responde ``{"decision": "allow|deny"}``.

Solo stdlib. Si el payload no es JSON, aplica los patrones al texto en bruto;
ante un error de infraestructura deja pasar (fail-open) para no bloquear la sesión. Se espeja en
claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import sys
from typing import Any
from collections.abc import Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from validate_branch import command_rejection
except ImportError:  # fail-open: sin validador no se bloquea nada
    def command_rejection(command: str, current_branch=None) -> str:  # type: ignore[misc]
        return ""
try:
    from push_guard import command_rejection as push_rejection
except ImportError:  # fail-open: instalación parcial sin push_guard.py
    def push_rejection(command: str, environ=None, cwd=None) -> str:  # type: ignore[misc]
        return ""

FMT_CLAUDE = "claude"
FMT_AGY = "agy"
# Defensa en profundidad, no frontera de seguridad: una regex se puede evadir
# (``base64 -d | sh``). Cubre los errores catastróficos más probables de un agente.
DB_CLIENTS = r"(?:psql|mysql|mariadb|sqlite3|sqlcmd|mongosh?|duckdb|clickhouse(?:-client)?|cockroach)"
DANGEROUS_PATTERNS = (
    r"--no-preserve-root",
    r"mkfs(\.[a-zA-Z0-9]+)?\s+",
    r"DROP\s+(?:DATABASE|SCHEMA)\b",
    r"\b" + DB_CLIENTS + r"\b.*\b(?:DROP\s+TABLE|TRUNCATE(?:\s+TABLE)?)\b",
    r">\s*/dev/(?:sd[a-z]|nvme\d|disk\d|hd[a-z])",
    r"\bdd\b.*\bof=/dev/(?:sd[a-z]|nvme\d|disk\d|hd[a-z])",
    r"\b(?:Format-Volume|Clear-Disk|Initialize-Disk)\b",
    r"\biptables\s+(?:-[a-zA-Z]*\s+\S+\s+)*(?:-F|--flush)\b",
    r"\bnft\s+flush\s+ruleset\b",
    r"\bufw\s+(?:disable|reset)\b",
    r"\bnetsh\s+advfirewall\s+set\s+\w+\s+state\s+off\b",
    r"\bSet-NetFirewallProfile\b.*-Enabled\s+\$?False\b",
)
SEGMENT_SPLIT = re.compile(r"\s*(?:&&|\|\||;|\||\r?\n)\s*")
# Raíces que nunca se borran en recursivo: /, ~, $HOME, %USERPROFILE%, unidades de Windows.
ROOT_TARGET = re.compile(
    r"^(?:/\*?|~[/\\]?\*?|\$\{?HOME\}?[/\\]?\*?|\$env:(?:USERPROFILE|HOMEDRIVE|SystemRoot)[/\\]?\*?|"
    r"%USERPROFILE%[/\\]?\*?|[A-Za-z]:[/\\]?\*?|/(?:bin|boot|etc|home|lib|opt|root|sbin|srv|usr|var|Users)/?\*?)$",
    re.IGNORECASE,
)
PS_REMOVE = frozenset({"remove-item", "ri", "rm", "rmdir", "del", "erase", "rd"})


def _words(segment: str) -> list[str]:
    try:
        return [w.strip("\"'") for w in shlex.split(segment, posix=False)]
    except ValueError:
        return segment.split()


PS_RECURSE = "-recurse"
LONG_RECURSIVE = frozenset({"--recursive", PS_RECURSE})
LONG_FORCE = frozenset({"--force", "-force"})


def _rm_flags(words: list[str]) -> tuple[bool, bool]:
    """(recursivo, forzado) de un ``rm`` POSIX (``-rf``, ``-r -f``, ``--recursive``) o de ``Remove-Item``."""
    recursive = force = False
    for word in (w.lower() for w in words[1:]):
        short = word[1:] if word.startswith("-") and not word.startswith("--") and len(word) <= 4 else ""
        recursive = recursive or word in LONG_RECURSIVE or "r" in short
        force = force or word in LONG_FORCE or "f" in short
    return recursive, force


def _destroys_root(segment: str) -> bool:
    words = _words(segment.strip())
    if words and words[0].lower() == "sudo":
        words = words[1:]
    tool = words[0].lower().rsplit("/", 1)[-1] if words else ""
    if tool not in PS_REMOVE:
        return False
    recursive, force = _rm_flags(words)
    is_posix_rm = tool == "rm" and PS_RECURSE not in (w.lower() for w in words)
    if not recursive or (is_posix_rm and not force):
        return False
    return any(ROOT_TARGET.match(t) for t in words[1:] if not t.startswith("-"))


def find_dangerous(command: str) -> str | None:
    """El patrón que casa con el comando, o None si es seguro."""
    found = next((p for p in DANGEROUS_PATTERNS if re.search(p, command, flags=re.IGNORECASE)), None)
    if found is not None:
        return found
    if any(_destroys_root(seg) for seg in SEGMENT_SPLIT.split(command) if seg.strip()):
        return "borrado recursivo de una raíz (/, ~, $HOME, unidad)"
    return None


ONE_LINE_MAX = 160
VERBOSE_VAR = "AECB_HOOK_VERBOSE"


def one_line(text: str, limit: int = ONE_LINE_MAX) -> str:
    """Mensaje de hook en una sola línea y corto (#107); el detalle va con --verbose."""
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 3].rstrip() + "..."


def deny_reason(command: str, verbose: bool = False) -> str:
    if not command:
        return ""
    pattern = find_dangerous(command)
    if pattern is not None:
        reason = f"[SAFETY-GUARD] Comando bloqueado por regla de seguridad aecb: {command}"
        return f"{reason} (patrón: {pattern})" if verbose else one_line(reason)
    rejection = push_rejection(command) or command_rejection(command)
    return rejection if verbose else one_line(rejection)


def response(reason: str, fmt: str) -> dict[str, Any]:
    if fmt == FMT_AGY:
        return {"decision": "deny", "reason": reason} if reason else {"decision": "allow"}
    if not reason:
        return {}
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def build_response(command: str, fmt: str = FMT_CLAUDE, verbose: bool = False) -> dict[str, Any]:
    return response(deny_reason(command, verbose), fmt)


def extract_command(payload: Any, fmt: str) -> str:
    if not isinstance(payload, dict):
        return ""
    if fmt == FMT_AGY:
        args = (payload.get("toolCall") or {}).get("args") or {}
        return str(args.get("CommandLine") or "") if isinstance(args, dict) else ""
    tool_input = payload.get("tool_input")
    return str(tool_input.get("command") or "") if isinstance(tool_input, dict) else ""


RAW_COMMAND = re.compile(r'"(?:command|CommandLine)"\s*:\s*"((?:[^"\\]|\\.)*)')


def command_from_raw(raw: str, fmt: str) -> str:
    """El comando del payload; si el JSON no se puede leer, el texto en bruto (los patrones se aplican igual)."""
    if not raw.strip():
        return ""
    try:
        return extract_command(json.loads(raw), fmt)
    except ValueError:
        match = RAW_COMMAND.search(raw)
        if match is None:
            return raw
        try:
            return json.loads(f'"{match.group(1)}"')
        except ValueError:
            return match.group(1)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Safety gate PreToolUse (Claude Code y Antigravity).")
    parser.add_argument("--format", choices=(FMT_CLAUDE, FMT_AGY), default=FMT_CLAUDE)
    parser.add_argument("--verbose", action="store_true", help=f"Mensaje completo (también con {VERBOSE_VAR}=1).")
    args = parser.parse_args(argv)
    verbose = args.verbose or os.environ.get(VERBOSE_VAR, "") == "1"
    raw = ""
    try:
        raw = sys.stdin.read() if not sys.stdin.isatty() else ""
        out = build_response(command_from_raw(raw, args.format), args.format, verbose)
    except Exception:  # noqa: BLE001 - fail-open ante errores de infraestructura (P-02)
        out = response("", args.format)
    if out:
        print(json.dumps(out, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
