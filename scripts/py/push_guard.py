#!/usr/bin/env python3
"""
Guarda de comandos git para PreToolUse (push_guard.py, ADR-0010, #324).

Rechaza dos evasiones de los hooks locales aunque el clon no los tenga instalados:

- ``--no-verify`` en ``commit``, ``push``, ``merge``, ``rebase`` y ``am`` (y ``-n`` en ``commit``).
- publicar o borrar una rama declarada en ``git.protected_branches`` de ``.governance/aecb.json``.
  Solo se admite la promoción fast-forward con ``AECB_PROMOTE_FF=1``, sin forzar.

Un repositorio que no declara ``git.protected_branches`` no se ve afectado por la segunda regla.
Solo stdlib. Se espeja en aecb-cc/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import validate_branch as vb  # noqa: E402

PROMOTE_VAR = "AECB_PROMOTE_FF"
NO_VERIFY = "--no-verify"
_NO_VERIFY_MIN = len("--no-v")
_NO_VERIFY_COMMANDS = frozenset({"commit", "push", "merge", "rebase", "am"})
_VALUE_OPTIONS = {
    "commit": frozenset({"-m", "-F", "-C", "-c", "-t", "--message", "--file", "--author", "--date", "--template",
                         "--reuse-message", "--reedit-message", "--fixup", "--squash", "--trailer", "--cleanup"}),
    "push": frozenset({"-o", "--push-option", "--repo", "--receive-pack", "--exec"}),
    "merge": frozenset({"-m", "-F", "--file", "-s", "--strategy", "-X", "--strategy-option", "--cleanup"}),
}
_COMMIT_SHORT_WITH_VALUE = frozenset("mFCctuS")
_FORCE_FLAGS = ("-f", "--force", "--force-with-lease", "--force-if-includes")
_ALL_FLAGS = frozenset({"--all", "--branches", "--mirror"})
_DELETE_FLAGS = frozenset({"-d", "--delete"})
_ASSIGNMENT = re.compile(r"^[A-Za-z_]\w*=")
_WRAPPERS = frozenset({"sudo", "env", "command", "exec", "nohup", "time"})
_PROMOTE_IN_COMMAND = re.compile(rf"\b{PROMOTE_VAR}\s*=\s*[\"']?1\b")
_HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1([^\n]*)\n.*?^[ \t]*\2[ \t]*$", re.DOTALL | re.MULTILINE)

MSG_NO_VERIFY = (
    "[PUSH-GUARD] --no-verify salta los hooks de Git. Corrige el fallo que señalan; "
    "en una emergencia, una persona puede usar GIT_HOOKS_BYPASS=1, que queda registrado."
)


@dataclass(frozen=True)
class GitCall:
    """Una llamada a git dentro de un comando de shell, con la carpeta en la que se ejecuta."""

    sub: str
    args: list[str] = field(default_factory=list)
    cwd: Path = Path()


def _split_segments(command: str) -> list[str]:
    """Trocea por ``&&``, ``||``, ``;``, ``|``, ``&`` y salto de línea, sin partir texto entre comillas."""
    text = _HEREDOC.sub(lambda m: "<<" + m.group(3), command).replace("\\\n", " ")
    parts: list[str] = []
    start, quote, idx = 0, "", 0
    while idx < len(text):
        char = text[idx]
        if quote:
            idx += 1 if char == "\\" and quote == '"' else 0
            quote = "" if char == quote else quote
        elif char == "\\":
            idx += 1
        elif char in "\"'":
            quote = char
        elif char in ";|&\n":
            parts.append(text[start:idx])
            start = idx + 1
        idx += 1
    parts.append(text[start:])
    return [part.strip(" \t(){}") for part in parts if part.strip(" \t(){}")]


def _tokens(segment: str) -> list[str]:
    try:
        tokens = shlex.split(segment, posix=True)
    except ValueError:
        return []
    while tokens and (_ASSIGNMENT.match(tokens[0]) or tokens[0] in _WRAPPERS):
        tokens = tokens[1:]
    return tokens


def _git_dir_option(tokens: Sequence[str]) -> str:
    """Valor de ``git -C <ruta>`` ('' si no está)."""
    for idx, token in enumerate(tokens[1:-1], 1):
        if not token.startswith("-") and tokens[idx - 1] not in ("-c", "-C"):
            return ""
        if token == "-C":
            return tokens[idx + 1]
    return ""


def git_calls(command: str, cwd: Path) -> Iterator[GitCall]:
    """Llamadas a git del comando; sigue los ``cd`` para saber en qué repositorio cae cada una."""
    current = cwd
    for segment in _split_segments(command or ""):
        tokens = _tokens(segment)
        if len(tokens) == 2 and tokens[0] in ("cd", "Set-Location", "pushd"):
            current = current / Path(tokens[1]).expanduser()
            continue
        sub, args = vb._git_subcommand(tokens)
        if sub:
            yield GitCall(sub, args, current / Path(_git_dir_option(tokens)).expanduser())


def _is_no_verify(sub: str, arg: str) -> bool:
    if arg.startswith("--"):
        return len(arg) >= _NO_VERIFY_MIN and NO_VERIFY.startswith(arg)
    if sub != "commit" or not arg.startswith("-"):
        return False
    for letter in arg[1:]:
        if letter == "n":
            return True
        if letter in _COMMIT_SHORT_WITH_VALUE:
            return False
    return False


def _takes_next_value(sub: str, arg: str) -> bool:
    if arg in _VALUE_OPTIONS.get(sub, frozenset()):
        return True
    is_cluster = sub == "commit" and re.fullmatch(r"-[a-zA-Z]{2,}", arg) is not None
    return is_cluster and arg[-1] in "mFCct" and not set(arg[1:-1]) & _COMMIT_SHORT_WITH_VALUE


def skips_hooks(call: GitCall) -> bool:
    """True si la llamada lleva ``--no-verify`` (o ``-n`` en commit) como opción, no como texto de un valor."""
    if call.sub not in _NO_VERIFY_COMMANDS:
        return False
    skip = False
    for arg in call.args:
        if skip:
            skip = False
        elif arg == "--":
            return False
        elif _is_no_verify(call.sub, arg):
            return True
        else:
            skip = _takes_next_value(call.sub, arg)
    return False


def _current_branch(cwd: Path) -> str:
    try:
        res = subprocess.run(["git", "-C", str(cwd), "branch", "--show-current"],
                             capture_output=True, text=True, check=False, timeout=3)
    except (subprocess.SubprocessError, OSError):
        return ""
    return res.stdout.strip() if res.returncode == 0 else ""


def _destination(spec: str, cwd: Path) -> str:
    clean = spec.lstrip("+")
    target = clean.split(":", 1)[1] if ":" in clean else clean
    if target in ("HEAD", "@"):
        return _current_branch(cwd)
    return target.removeprefix(vb.REMOTE_HEADS_PREFIX)


def _protected_hits(call: GitCall, protected: frozenset[str]) -> list[str]:
    if any(a in _ALL_FLAGS for a in call.args):
        return sorted(protected)
    specs = vb._push_positional(call.args)[1:]
    if not specs and "--tags" in call.args:
        return []
    targets = [_destination(s, call.cwd) for s in specs] or [_current_branch(call.cwd)]
    return sorted(b for b in protected if any(t and fnmatchcase(b, t) for t in targets))


def _rewrites(call: GitCall) -> bool:
    """True si el push borra o fuerza la rama remota: eso no es una promoción fast-forward."""
    specs = vb._push_positional(call.args)[1:]
    return any(s.startswith(("+", ":")) for s in specs) or any(
        a in _DELETE_FLAGS or a == "--mirror" or a.split("=", 1)[0] in _FORCE_FLAGS for a in call.args
    )


def _protected_push_reason(call: GitCall, promoting: bool) -> str:
    if call.sub != "push" or any(a in ("-n", "--dry-run") for a in call.args):
        return ""
    protected = vb.declared_protected_branches(call.cwd)
    hits = _protected_hits(call, protected) if protected else []
    if not hits or (promoting and not _rewrites(call)):
        return ""
    names = ", ".join(f"'{b}'" for b in hits)
    return (f"[PUSH-GUARD] Push directo a la rama protegida {names}. "
            f"Usa una PR o la promoción fast-forward con {PROMOTE_VAR}=1.")


def command_rejection(command: str, environ: Mapping[str, str] | None = None, cwd: Path | None = None) -> str:
    """Motivo para rechazar el comando, o '' si es válido o no se puede analizar (fail-open)."""
    env = os.environ if environ is None else environ
    promoting = env.get(PROMOTE_VAR) == "1" or bool(_PROMOTE_IN_COMMAND.search(command or ""))
    try:
        for call in git_calls(command, cwd or Path.cwd()):
            reason = MSG_NO_VERIFY if skips_hooks(call) else _protected_push_reason(call, promoting)
            if reason:
                return reason
    except Exception:  # noqa: BLE001 - los hooks son fail-open
        return ""
    return ""
