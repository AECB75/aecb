#!/usr/bin/env python3
"""
Hooks del addon llm (aecb_llm_hooks.py).

- ``session-start`` (Claude Code): aviso breve (<=160 caracteres) si la capa de
  entorno está rota o si ``llm.mode=tool`` y el endpoint no responde.
- ``stop`` (los dos harness): reenvía la última sesión ``.json`` al sink si está activo.

Fail-open: un hook roto nunca rompe ni bloquea la sesión.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Mapping, Optional, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_llm as core  # noqa: E402
import aecb_llm_telemetry as telemetry  # noqa: E402

TAG = f"[{core.SERVER_NAME}]"
MAX_NOTICE = 160
EVENT_SESSION_START = "session-start"
EVENT_STOP = "stop"


def notice(start: Optional[Path] = None, environ: Optional[Mapping[str, str]] = None) -> str:
    settings = core.load_settings(start, environ)
    message = ""
    if settings.env_error:
        message = f"{TAG} {settings.env_error}"
    elif settings.mode == core.MODE_TOOL:
        status = core.get_status(settings)
        if status.effective != core.MODE_TOOL and status.reason:
            message = f"{TAG} mode=tool sin endpoint disponible: {status.reason}"
    flat = " ".join(message.split())
    return flat if len(flat) <= MAX_NOTICE else flat[:MAX_NOTICE - 3].rstrip() + "..."


def _read_cwd() -> Optional[Path]:
    raw = sys.stdin.read() if not sys.stdin.isatty() else ""
    data = json.loads(raw) if raw.strip() else {}
    cwd = data.get("cwd") if isinstance(data, dict) else None
    return Path(str(cwd)) if cwd else None


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Hooks del addon llm.")
    parser.add_argument("event", choices=(EVENT_SESSION_START, EVENT_STOP))
    args = parser.parse_args(argv)
    try:
        cwd = _read_cwd()
        if args.event == EVENT_STOP:
            telemetry.flush_latest(cwd)
            return 0
        text = notice(cwd)
        if text:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}))
    except Exception:  # noqa: BLE001 - fail-open: un hook no puede romper la sesión
        return 0
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
