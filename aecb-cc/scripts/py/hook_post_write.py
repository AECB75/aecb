#!/usr/bin/env python3
"""
Linter Markdown tras escribir (hook_post_write.py), PostToolUse de los dos plugins.

Si el fichero escrito es Markdown, busca el ``.markdownlint.json`` más cercano y
aplica ``markdown_lint.lint_file(..., fix=True)`` *in-process* (stdlib pura, sin
``npx`` ni subprocesos). Si falta la configuración, no hace nada. Nunca bloquea.

- ``--format claude``: ``tool_input.file_path``.
- ``--format agy``: ``toolCall.args`` (``TargetFile``, ``AbsolutePath``, ``Path``, ``FilePath``); responde ``{}``.

Solo stdlib. Se espeja en aecb-cc/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any
from collections.abc import Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import markdown_lint  # noqa: E402

FMT_CLAUDE = "claude"
FMT_AGY = "agy"
CONFIG_NAME = markdown_lint.CONFIG_NAME
AGY_PATH_KEYS = ("TargetFile", "AbsolutePath", "Path", "FilePath")


def find_config(start: Path) -> Path | None:
    """Busca .markdownlint.json desde la carpeta del fichero hacia arriba."""
    return markdown_lint.find_config(start)


def extract_path(payload: Any, fmt: str) -> Path | None:
    if not isinstance(payload, dict):
        return None
    if fmt == FMT_AGY:
        args = (payload.get("toolCall") or {}).get("args") or {}
        raw = next((str(args[k]) for k in AGY_PATH_KEYS if isinstance(args, dict) and args.get(k)), "")
    else:
        tool_input = payload.get("tool_input") or {}
        raw = str(tool_input.get("file_path") or "") if isinstance(tool_input, dict) else ""
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute() and payload.get("cwd"):
        path = Path(str(payload["cwd"])) / path
    return path


def lint_markdown(path: Path) -> bool:
    """Formatea el fichero con markdown_lint in-process si procede. True si se ejecutó."""
    if path.suffix.lower() != ".md" or not path.is_file():
        return False
    config_path = find_config(path.resolve().parent)
    if config_path is None:
        return False
    try:
        config = markdown_lint.load_config(config_path)
        markdown_lint.lint_file(path, config, fix=True)
    except (OSError, ValueError):
        return False
    return True


def redact_tool_result(payload: Any) -> str | None:
    """Devuelve el texto redactado si el campo 'result' contiene secretos, o None."""
    if not isinstance(payload, dict):
        return None
    result = payload.get("result")
    if not isinstance(result, str) or not result:
        return None
    try:
        import instinct_manager  # noqa: PLC0415 - carga perezosa para smoke tests mínimos
    except ImportError:
        return None
    redacted, count = instinct_manager.redact_secrets(result)
    return redacted if count > 0 else None


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Linter Markdown y redacción PostToolUse (Claude Code y Antigravity).")
    parser.add_argument("--format", choices=(FMT_CLAUDE, FMT_AGY), default=FMT_CLAUDE)
    args = parser.parse_args(argv)
    payload: Any = {}
    try:
        raw = sys.stdin.read() if not sys.stdin.isatty() else ""
        payload = json.loads(raw) if raw.strip() else {}
        path = extract_path(payload, args.format)
        if path is not None:
            lint_markdown(path)
    except Exception as exc:  # noqa: BLE001 - nunca bloquea
        print(f"[aecb-lint] hook omitido: {exc}", file=sys.stderr)
    if args.format == FMT_AGY:
        redacted = redact_tool_result(payload)
        print(json.dumps({"overwriteResult": redacted}, ensure_ascii=True) if redacted is not None else "{}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
