#!/usr/bin/env python3
"""Utilidades compartidas para resolver y formatear el intérprete Python en manifiestos de aecb.

Solo Python 3.12+ stdlib pura. Se espeja en ``aecb-cc/scripts/py/`` mediante ``sync_harness.py``.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Optional

PYTHON_TOKEN = "${AECB_PYTHON}"
PLUGIN_ROOT_TOKEN = "${AECB_PLUGIN_ROOT}"
DEFAULT_PYTHON_BIN = "python3"


def normalize_python_path(python: Optional[str] = None) -> str:
    """Resuelve el intérprete Python en formato POSIX sin comillas externas."""
    raw = (python or sys.executable or DEFAULT_PYTHON_BIN).strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in ('"', "'"):
        raw = raw[1:-1].strip()
    if not raw:
        raw = sys.executable or DEFAULT_PYTHON_BIN
    return Path(raw.replace("\\", "/")).as_posix()


def quote_command_token(path: str) -> str:
    """Envuelve ``path`` en comillas dobles si contiene espacios."""
    return f'"{path}"' if " " in path else path


def format_python_command(python: Optional[str] = None) -> str:
    """Formatea la ruta POSIX del intérprete lista para un comando (con comillas si hay espacios)."""
    return quote_command_token(normalize_python_path(python))


def json_escape(value: str) -> str:
    """Escapa ``value`` para incrustarlo dentro de una cadena JSON sin comillas envolventes."""
    return json.dumps(value)[1:-1]


def render_hooks_json(template: str, plugin_root: Path, python: Optional[str] = None) -> str:
    """Sustituye ``${AECB_PLUGIN_ROOT}`` y ``${AECB_PYTHON}`` en el texto de ``hooks.json``."""
    root_val = json_escape(plugin_root.as_posix())
    py_val = json_escape(format_python_command(python))
    return template.replace(PLUGIN_ROOT_TOKEN, root_val).replace(PYTHON_TOKEN, py_val)
