#!/usr/bin/env python3
"""
Auditor de ConfigChange y helper seguro de CwdChanged/CLAUDE_ENV_FILE (Issue #254).

- ``config_change``: registra cambios en ``.claude/settings*`` o ``skills/``
  en ``.agents/config-changes.jsonl`` con redacción de secretos mediante
  ``instinct_manager.redact_secrets`` y bloqueo de fichero con ``file_lock``.
- ``cwd_changed``: escribe exportaciones seguras (``shlex.quote`` y validación
  estricta de nombres y caracteres de control) en ``CLAUDE_ENV_FILE`` cuando
  está definido, sin ``eval``, ``shell=True`` ni inyección shell.

Solo stdlib. Se espeja en aecb-cc/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shlex
import sys
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from file_lock import file_lock  # noqa: E402
from instinct_manager import redact_secrets  # noqa: E402

ENCODING = "utf-8"
EVENT_CONFIG_CHANGE = "config_change"
EVENT_CWD_CHANGED = "cwd_changed"
EVENT_CHOICES = (EVENT_CONFIG_CHANGE, EVENT_CWD_CHANGED)
LABEL_CONFIG_CHANGE = "ConfigChange"
LABEL_CWD_CHANGED = "CwdChanged"
LOG_REL = Path(".agents") / "config-changes.jsonl"
ENV_CLAUDE_ENV_FILE = "CLAUDE_ENV_FILE"
ENV_AECB_CWD = "AECB_CWD"
KEY_FILE_PATH = "file_path"
MAX_FIELD_LEN = 500
TRACKED_SOURCES = frozenset({
    "user_settings",
    "project_settings",
    "local_settings",
    "policy_settings",
    "skills",
})
_SETTINGS_RE = re.compile(r"(?:^|/)\.claude/settings[^/]*$|(?:^|/)settings(?:\.local)?\.json$", re.IGNORECASE)
_SKILLS_RE = re.compile(r"(?:^|/)skills(?:/|$)", re.IGNORECASE)
_SAFE_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_FORBIDDEN_CHARS = ("\x00", "\r", "\n")


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _normalize_rel(raw_path: str) -> str:
    return raw_path.strip().replace("\\", "/")


def _extract_file_path(payload: Mapping[str, Any]) -> str:
    for key in (KEY_FILE_PATH, "path", "filePath"):
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    tool_input = payload.get("tool_input")
    if isinstance(tool_input, Mapping):
        for key in (KEY_FILE_PATH, "path"):
            val = tool_input.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return ""


def is_tracked_config_change(payload: Mapping[str, Any]) -> bool:
    """True si el evento afecta a .claude/settings*, skills/ o una fuente rastreada."""
    source = str(payload.get("source") or "").strip().lower()
    if source in TRACKED_SOURCES:
        return True
    norm = _normalize_rel(_extract_file_path(payload))
    if not norm:
        return False
    return bool(_SETTINGS_RE.search(norm) or _SKILLS_RE.search(norm))


def _sanitize_field(value: Any, max_len: int = MAX_FIELD_LEN) -> Tuple[str, int]:
    text = str(value or "").strip()
    if not text:
        return "", 0
    redacted, count = redact_secrets(text)
    if len(redacted) > max_len:
        redacted = redacted[: max_len - 3].rstrip() + "..."
    return redacted, count


def build_config_record(payload: Mapping[str, Any]) -> Dict[str, Any]:
    """Construye un registro JSONL acotado y redactado para ConfigChange."""
    total_redactions = 0
    source, n_src = _sanitize_field(payload.get("source") or "")
    file_path, n_path = _sanitize_field(_extract_file_path(payload))
    summary_raw = payload.get("summary") or payload.get("change") or payload.get("diff") or ""
    summary, n_sum = _sanitize_field(summary_raw)
    total_redactions = n_src + n_path + n_sum

    record: Dict[str, Any] = {
        "ts": _utc_iso(),
        "event": LABEL_CONFIG_CHANGE,
        "source": source,
        KEY_FILE_PATH: _normalize_rel(file_path),
        "redacted_count": total_redactions,
    }
    if summary:
        record["summary"] = summary
    return record


def record_config_change(repo_root: Path, payload: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """Persiste el evento ConfigChange en .agents/config-changes.jsonl si es relevante."""
    if not is_tracked_config_change(payload):
        return None
    record = build_config_record(payload)
    target = repo_root.resolve() / LOG_REL
    target.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with file_lock(target.with_suffix(".lock")):
        with target.open("a", encoding=ENCODING) as handle:
            handle.write(line)
    return record


def format_env_export(key: str, value: str) -> Optional[str]:
    """Devuelve 'export KEY=...' escapado con shlex.quote, o None si es inseguro."""
    if not _SAFE_ENV_KEY_RE.match(key):
        return None
    if any(ch in value for ch in _FORBIDDEN_CHARS):
        return None
    return f"export {key}={shlex.quote(value)}"


def write_claude_env(env_file: Path, vars_map: Mapping[str, str]) -> int:
    """Añade exportaciones validadas a CLAUDE_ENV_FILE; devuelve cuántas se escribieron."""
    lines = []
    for key, val in vars_map.items():
        line = format_env_export(str(key), str(val))
        if line is not None:
            lines.append(line)
    if not lines:
        return 0
    env_file.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(env_file.with_suffix(".lock")):
        with env_file.open("a", encoding=ENCODING) as handle:
            for line in lines:
                handle.write(f"{line}\n")
    return len(lines)


def handle_cwd_changed(
    payload: Mapping[str, Any],
    env_file: Optional[Path] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> int:
    """Maneja CwdChanged exportando AECB_CWD de forma segura en CLAUDE_ENV_FILE."""
    env = os.environ if environ is None else environ
    raw_env_file = str(env.get(ENV_CLAUDE_ENV_FILE, "")).strip() if env_file is None else str(env_file).strip()
    if not raw_env_file or any(ch in raw_env_file for ch in _FORBIDDEN_CHARS):
        return 0
    raw_cwd = str(payload.get("cwd") or "").strip()
    if not raw_cwd or any(ch in raw_cwd for ch in _FORBIDDEN_CHARS):
        return 0
    cwd_path = Path(raw_cwd)
    if not cwd_path.is_dir():
        return 0
    return write_claude_env(Path(raw_env_file), {ENV_AECB_CWD: str(cwd_path.resolve())})


def _read_stdin_json() -> Dict[str, Any]:
    try:
        raw = sys.stdin.read() if sys.stdin is not None and not sys.stdin.isatty() else ""
        data = json.loads(raw) if raw.strip() else {}
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Auditor de ConfigChange y helper seguro de CwdChanged.")
    parser.add_argument("--event", choices=EVENT_CHOICES, default=EVENT_CONFIG_CHANGE)
    parser.add_argument("--repo", type=Path, default=None, help="Raíz del repositorio.")
    parser.add_argument("--env-file", type=Path, default=None, help="Ruta opcional para CLAUDE_ENV_FILE.")
    parser.add_argument("--json", action="store_true", help="Emite resumen JSON en stdout.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    payload = _read_stdin_json()
    try:
        if args.event == EVENT_CWD_CHANGED:
            written = handle_cwd_changed(payload, env_file=args.env_file)
            if args.json:
                print(json.dumps({"event": LABEL_CWD_CHANGED, "written": written}))
            return 0
        repo = (args.repo or (Path(str(payload["cwd"])) if payload.get("cwd") else Path.cwd())).resolve()
        record = record_config_change(repo, payload)
        if args.json:
            print(json.dumps({"event": LABEL_CONFIG_CHANGE, "recorded": record is not None, "record": record}, ensure_ascii=False))
    except OSError:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
