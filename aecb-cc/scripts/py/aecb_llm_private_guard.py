#!/usr/bin/env python3
"""
Guarda de ficheros privados (aecb_llm_private_guard.py), hook PreToolUse (CA-15).

Si el agente va a leer un fichero que casa con ``llm.private_globs`` (cualquier
capa de ``aecb_config``), ya sea con una herramienta de fichero, con ``Grep`` /
``grep_search`` sobre una carpeta que lo contiene o con un comando de shell que
lo nombra (#141), avisa de que es privado. Si el addon ``llm`` está
instalado y su destino admite privados, propone ``llm_run`` con ``paths``.

Funciona sin ``llm``: solo usa ``aecb_config``, ``aecb_private`` y
``aecb_llm_locate``, sin red ni importar código del addon.

- Claude Code (``--format claude``): decisión ``ask``; el usuario confirma o no.
- Antigravity (``--format agy``): decisión ``force_ask``, que pregunta siempre aunque
  haya un "Always Allow" guardado (un fichero privado no debe pasar por un permiso viejo).

Sin ``private_globs`` no hace nada. Ante cualquier error deja pasar (fail-open).
Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import shlex
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_config  # noqa: E402
import aecb_llm_locate as locate  # noqa: E402
import aecb_private as private  # noqa: E402

DEFAULT_URL = "http://localhost:11434/v1"

FMT_CLAUDE = "claude"
FMT_AGY = "agy"
CONFIRM_SUFFIX = " ¿Lo lee el agente en la nube de todos modos?"
BLOCK_SUFFIX = " Acceso bloqueado por llm.private_policy=block."
TAG = "[llm]"
CLAUDE_READ_TOOLS = frozenset({"Read", "NotebookRead", "NotebookEdit", "Edit", "MultiEdit", "Write"})
CLAUDE_SEARCH_TOOLS = frozenset({"Grep"})
CLAUDE_SHELL_TOOLS = frozenset({"Bash", "PowerShell"})
CLAUDE_PATH_KEYS = ("file_path", "notebook_path")
AGY_PATH_KEYS = ("AbsolutePath", "TargetFile", "Path", "FilePath")
AGY_SEARCH_KEYS = ("SearchPath", "SearchDirectory", "DirectoryPath")
SEARCH_COMMANDS = frozenset({"grep", "egrep", "rg", "ag", "ack", "findstr", "select-string", "sls"})
SKIP_DIRS = frozenset({".git", "node_modules", "__pycache__", ".venv", "venv"})
WALK_LIMIT = 5000
_WILDCARD = re.compile(r"[*?\[]")


@dataclass
class Targets:
    """Lo que la herramienta va a leer: ficheros concretos y carpetas en las que busca contenido."""
    files: List[str] = field(default_factory=list)
    search_dirs: List[str] = field(default_factory=list)


def _shell_words(command: str) -> List[str]:
    try:
        words = shlex.split(command, posix=False)
    except ValueError:
        words = command.split()
    return [w.strip("\"'") for w in words]


def shell_targets(command: str) -> Targets:
    """Rutas que menciona un comando de shell; si busca contenido (grep, rg...), también sus carpetas."""
    targets = Targets()
    segments = re.split(r"\s*(?:&&|\|\||;|\||\r?\n)\s*", command)
    for segment in filter(str.strip, segments):
        words = _shell_words(segment)
        if not words:
            continue
        searches = words[0].lower().rsplit("/", 1)[-1].removesuffix(".exe") in SEARCH_COMMANDS
        for word in words[1:]:
            if not word or word.startswith("-"):
                continue
            path = word.replace("\\", "/")
            targets.files.append(path)
            if searches:
                targets.search_dirs.append(path)
    return targets


def targets_of(payload: Dict[str, Any], fmt: str) -> Targets:
    if fmt == FMT_AGY:
        args = (payload.get("toolCall") or {}).get("args") or {}
        if args.get("CommandLine"):
            return shell_targets(str(args["CommandLine"]))
        found = Targets(files=[str(args[k]) for k in AGY_PATH_KEYS if args.get(k)][:1])
        found.search_dirs.extend(str(args[k]) for k in AGY_SEARCH_KEYS if args.get(k))
        return found
    name = str(payload.get("tool_name") or "")
    tool_input = payload.get("tool_input") or {}
    if name in CLAUDE_SHELL_TOOLS:
        return shell_targets(str(tool_input.get("command") or ""))
    if name in CLAUDE_SEARCH_TOOLS:
        path = str(tool_input.get("path") or ".")
        return Targets(files=[path], search_dirs=[path])
    if name in CLAUDE_READ_TOOLS:
        return Targets(files=[str(tool_input[k]) for k in CLAUDE_PATH_KEYS if tool_input.get(k)][:1])
    return Targets()


def target_of(payload: Dict[str, Any], fmt: str) -> Optional[str]:
    """Compatibilidad: el primer fichero que se va a leer, o None."""
    found = targets_of(payload, fmt)
    return found.files[0] if found.files else None


def _static_prefix(pattern: str) -> str:
    parts: List[str] = []
    for part in pattern.replace("\\", "/").split("/"):
        if _WILDCARD.search(part):
            break
        parts.append(part)
    return "/".join(p for p in parts if p)


def _walk_has_private(folder: Path, globs: Sequence[str], cwd: Path) -> bool:
    seen = 0
    for current, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            seen += 1
            if private.is_private(str(Path(current) / name), globs, cwd):
                return True
            if seen >= WALK_LIMIT:
                return False
    return False


def search_reaches_private(raw: str, globs: Sequence[str], cwd: Path) -> bool:
    """True si buscar contenido en ``raw`` (carpeta) puede devolver texto de un fichero privado."""
    folder = (cwd / raw).resolve() if not Path(raw).is_absolute() else Path(raw).resolve()
    if not folder.is_dir():
        return False
    for pattern in globs:
        prefix = _static_prefix(pattern)
        if not prefix:
            return _walk_has_private(folder, globs, cwd)
        private_root = (cwd / prefix).resolve()
        if private.within(folder, private_root) or (private.within(private_root, folder) and private_root.exists()):
            return True
    return False


def reason_for(target: str, cwd: Path, environ: Optional[Dict[str, str]] = None) -> Tuple[Optional[str], str]:
    """Compatibilidad: motivo para un único fichero."""
    return reason_for_targets(Targets(files=[target]), cwd, environ)


def advice(cfg: Any, environ: Optional[Mapping[str, str]] = None) -> str:
    """Qué hacer con el fichero según haya ``llm`` y adónde apunte ``llm.url``."""
    if locate.find(environ) is None:
        return "no lo pegues en el contexto; con el addon llm y un modelo local podrías delegarlo con llm_run"
    dest = private.destination(str(cfg.get("llm.url") or DEFAULT_URL))
    if not private.private_allowed(dest, private.flag(cfg.get("llm.allow_private_remote"))):
        return ("el endpoint de llm es remoto y llm.allow_private_remote no está activo, "
                "así que tampoco se puede delegar")
    where = "no salga del equipo" if dest == private.DEST_LOCAL else "no pase por el contexto del agente"
    return f"usa llm_run(task, paths=[...]) del servidor llm para que el contenido {where}"


def reason_for_targets(targets: Targets, cwd: Path, environ: Optional[Dict[str, str]] = None
                       ) -> Tuple[Optional[str], str]:
    cfg = aecb_config.load(cwd, environ)
    globs = private.merged_globs(cfg)
    if not globs:
        return None, private.POLICY_ASK
    root = cwd.resolve()
    hit = next((f for f in targets.files if private.is_private(f, globs, root)), None)
    if hit is None:
        hit = next((d for d in targets.search_dirs if search_reaches_private(d, globs, root)), None)
    if hit is None:
        return None, private.POLICY_ASK
    message = f"{TAG} {hit} es privado o contiene ficheros privados (llm.private_globs): {advice(cfg, environ)}."
    return message, private.strictest_policy(cfg)


def response(reason: Optional[str], fmt: str, policy: str = "ask") -> Dict[str, Any]:
    is_block = policy == "block"
    if fmt == FMT_AGY:
        if not reason:
            return {"decision": "allow"}
        decision = "deny" if is_block else "force_ask"
        suffix = BLOCK_SUFFIX if is_block else CONFIRM_SUFFIX
        return {"decision": decision, "reason": reason + suffix}
    if not reason:
        return {}
    decision = "deny" if is_block else "ask"
    suffix = BLOCK_SUFFIX if is_block else CONFIRM_SUFFIX
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": reason + suffix,
    }}


def handle(payload: Dict[str, Any], fmt: str) -> Dict[str, Any]:
    targets = targets_of(payload, fmt)
    if not targets.files and not targets.search_dirs:
        return response(None, fmt)
    cwd = Path(str(payload.get("cwd") or os.getcwd()))
    reason, policy = reason_for_targets(targets, cwd)
    return response(reason, fmt, policy)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Guarda de ficheros privados (PreToolUse).")
    parser.add_argument("--format", choices=(FMT_CLAUDE, FMT_AGY), default=FMT_CLAUDE)
    args = parser.parse_args(argv)
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        out = handle(payload if isinstance(payload, dict) else {}, args.format)
    except Exception:  # noqa: BLE001 - fail-open: un hook roto no puede bloquear al agente
        out = response(None, args.format)
    if out:
        print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
