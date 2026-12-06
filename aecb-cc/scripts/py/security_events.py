#!/usr/bin/env python3
"""
Registro de eventos de seguridad (security_events.py): ``security-event`` en JSONL.

Cada decisión de un guardarraíl (deny, ask, bypass de un hook git) deja una
línea en ``<git-dir>/aecb-security/events.jsonl`` con un esquema fijo:
``timestamp`` (UTC), ``event_id``, ``event_type``, ``source``, ``actor_type``,
``actor_id``, ``action``, ``resource_type``, ``resource_id``, ``result`` y
``correlation_id``. El mapeo a marcos de referencia (IFCT122 M4) está en la
documentación, no en el código.

- Saneado: sin saltos CR/LF ni NUL (inyección de registros), secretos y correos
  redactados, campos recortados.
- Acotado: rota al pasar de ``MAX_BYTES`` y guarda ``MAX_FILES`` ficheros, bajo
  el lock entre procesos de ``file_lock.py`` cuando está disponible.
- Nunca bloquea ni lanza: ante cualquier error avisa por stderr y sigue.

Uso desde un hook git::

    python security_events.py bypass --source pre-commit

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import uuid
from typing import Any, Dict, Optional, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

ENCODING = "utf-8"
LOG_DIR = "aecb-security"
LOG_NAME = "events.jsonl"
MAX_BYTES = 2 * 1024 * 1024
MAX_FILES = 3
FIELD_MAX = 300
LOCK_WAIT_S = 0.5

RESULTS = ("allowed", "warned", "denied", "passed", "failed", "degraded")
_SECRETS = re.compile(
    r"(ghp_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9_-]{16,}|"
    r"xox[abp]-[A-Za-z0-9-]{10,}|(?i:bearer)\s+[A-Za-z0-9._~+/=-]{12,}|"
    r"(?i:(?:password|passwd|pwd|secret|token|api[_-]?key)\s*[=:]\s*)\S+)"
)
_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")
_CONTROL = re.compile(r"[\r\n\x00\x1b]+")


def sanitize(value: Any, limit: int = FIELD_MAX) -> str:
    """Texto seguro para una línea JSONL: sin control, sin secretos ni correos, recortado."""
    text = _CONTROL.sub(" ", str(value or ""))
    text = _SECRETS.sub("[REDACTED]", text)
    text = _EMAIL.sub("[EMAIL]", text)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def git_dir(start: Path) -> Optional[Path]:
    """El directorio git real (también en worktrees, donde ``.git`` es un fichero)."""
    current = start.resolve()
    for folder in (current, *current.parents):
        dot_git = folder / ".git"
        if dot_git.is_dir():
            return dot_git
        if dot_git.is_file():
            text = dot_git.read_text(encoding=ENCODING, errors="replace").strip()
            if text.startswith("gitdir:"):
                target = Path(text.split(":", 1)[1].strip())
                return target if target.is_absolute() else (folder / target).resolve()
    return None


def log_path(start: Optional[Path] = None) -> Optional[Path]:
    base = git_dir(start or Path.cwd())
    return base / LOG_DIR / LOG_NAME if base else None


def build_event(event_type: str, source: str, action: str, result: str, **fields: str) -> Dict[str, str]:
    """``fields``: ``resource_type`` (por defecto ``command``), ``resource_id``, ``actor_id`` y ``correlation``."""
    resource_type = fields.get("resource_type", "command")
    resource_id = fields.get("resource_id", "")
    actor_id = fields.get("actor_id", "")
    correlation = fields.get("correlation", "")
    return {
        "timestamp": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "event_id": uuid.uuid4().hex[:16],
        "event_type": sanitize(event_type, 40),
        "source": sanitize(source, 40),
        "actor_type": "agent" if actor_id else "user",
        "actor_id": sanitize(actor_id, 40),
        "action": sanitize(action, 120),
        "resource_type": sanitize(resource_type, 40),
        "resource_id": sanitize(resource_id),
        "result": result if result in RESULTS else "warned",
        "correlation_id": hashlib.sha256(correlation.encode(ENCODING)).hexdigest()[:12] if correlation else "",
    }


def _rotate(path: Path) -> None:
    if not path.is_file() or path.stat().st_size < MAX_BYTES:
        return
    for index in range(MAX_FILES - 1, 0, -1):
        older = path.with_name(f"{path.name}.{index}")
        newer = path.with_name(f"{path.name}.{index - 1}") if index > 1 else path
        if newer.exists():
            os.replace(newer, older)


def _append(path: Path, line: str) -> None:
    _rotate(path)
    with path.open("a", encoding=ENCODING) as handle:
        handle.write(line + "\n")


def write_event(event: Dict[str, str], path: Optional[Path]) -> bool:
    """Añade el evento. Nunca lanza: devuelve False si no pudo escribirlo."""
    if path is None:
        return False
    line = json.dumps(event, ensure_ascii=False, sort_keys=True)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            import file_lock  # noqa: PLC0415 - lock común (#142) si está instalado
        except ImportError:
            _append(path, line)
            return True
        with file_lock.file_lock(path.with_name(path.name + ".lock"), wait_seconds=LOCK_WAIT_S):
            _append(path, line)
        return True
    except Exception as exc:  # noqa: BLE001 - el registro nunca bloquea al hook
        print(f"[aecb-security] no se pudo registrar el evento: {exc}", file=sys.stderr)
        return False


def emit(event_type: str, source: str, action: str, result: str, start: Optional[Path] = None,
         **fields: str) -> bool:
    return write_event(build_event(event_type, source, action, result, **fields), log_path(start))


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Registra un security-event.")
    parser.add_argument("kind", choices=("bypass",))
    parser.add_argument("--source", default="git-hook")
    args = parser.parse_args(argv)
    emit("git_hook", args.source, "GIT_HOOKS_BYPASS=1", "warned", resource_type="git-hook",
         resource_id=args.source)
    return 0


if __name__ == "__main__":
    sys.exit(main())
