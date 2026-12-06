#!/usr/bin/env python3
"""
Localiza el addon opcional ``llm`` sin importarlo (aecb_llm_locate.py, RF-15, CA-15).

Los plugins de harness funcionan sin ``llm``: el doctor, la barra de estado y
``gemini_deep_ops`` lo buscan aquí y, si está, lo ejecutan como proceso aparte
(``aecb_llm.py <subcomando>``). Nunca se importa su código en el proceso del harness.

Orden de búsqueda (el primero con ``scripts/py/aecb_llm_mcp.py`` gana):

1. ``AECB_LLM_ROOT``.
2. Carpeta hermana: ``llm`` junto al repo o junto al plugin instalado.
3. Registro de Antigravity (``mcp_config.json``, servidor ``llm``).
4. Instalación de Antigravity (``~/.gemini/config/plugins/llm``).
5. Caché de plugins de Claude Code (``~/.claude/plugins/cache/*/llm/*``).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess  # nosec B404 - lanza aecb_llm.py sin shell
import sys
from typing import Any, Dict, Iterator, List, Mapping, Optional, Sequence

ADDON = "aecb-llm"
ROOT_VAR = "AECB_LLM_ROOT"
SERVER_SCRIPT = Path("scripts") / "py" / "aecb_llm_mcp.py"
CLI_SCRIPT = Path("scripts") / "py" / "aecb_llm.py"
AGY_CONFIG = Path(".gemini") / "antigravity" / "mcp_config.json"
AGY_PLUGINS = Path(".gemini") / "config" / "plugins"
CLAUDE_CACHE = Path(".claude") / "plugins" / "cache"
CLAUDE_JSON = Path(".claude.json")
CLI_TIMEOUT_S = 20.0
ENCODING = "utf-8"
_HERE = Path(__file__).resolve().parent


def is_addon(folder: Path) -> bool:
    return (folder / SERVER_SCRIPT).is_file()


def _home(environ: Mapping[str, str]) -> Path:
    raw = environ.get("HOME") or environ.get("USERPROFILE") or ""
    return Path(raw).expanduser() if raw else Path.home()


def _entry(config: Path) -> Dict[str, Any]:
    """Registro ``llm`` de un fichero de configuración MCP, o ``{}``."""
    try:
        data = json.loads(config.read_text(encoding=ENCODING) or "{}")
    except (OSError, ValueError):
        return {}
    servers = data.get("mcpServers") if isinstance(data, dict) else None
    entry = servers.get(ADDON) if isinstance(servers, dict) else None
    return entry if isinstance(entry, dict) else {}


def remote_url(environ: Optional[Mapping[str, str]] = None) -> str:
    """URL del conector remoto registrado (Antigravity ``serverUrl`` o Claude Code ``url``), o ``""``."""
    home = _home(os.environ if environ is None else environ)
    for config in (home / AGY_CONFIG, home / CLAUDE_JSON):
        entry = _entry(config)
        url = str(entry.get("serverUrl") or entry.get("url") or "").strip()
        if url:
            return url
    return ""


def registered_agy_path(environ: Optional[Mapping[str, str]] = None) -> Optional[Path]:
    """Carpeta del addon según el ``mcp_config.json`` de Antigravity, o ``None``."""
    env = os.environ if environ is None else environ
    args = _entry(_home(env) / AGY_CONFIG).get("args")
    if not isinstance(args, list) or not args:
        return None
    script = Path(str(args[0]))
    return script.parents[2] if len(script.parents) > 2 else None


def _claude_cache(home: Path) -> List[Path]:
    base = home / CLAUDE_CACHE
    if not base.is_dir():
        return []
    found = [p for p in base.glob(f"*/{ADDON}/*") if p.is_dir()]
    return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)


def candidates(environ: Optional[Mapping[str, str]] = None, here: Optional[Path] = None) -> Iterator[Path]:
    env = os.environ if environ is None else environ
    origin = (here or _HERE).resolve()
    explicit = (env.get(ROOT_VAR) or "").strip()
    if explicit:
        yield Path(explicit).expanduser()
    for parent in origin.parents[:3]:
        yield parent / ADDON
    registered = registered_agy_path(env)
    if registered is not None:
        yield registered
    home = _home(env)
    yield home / AGY_PLUGINS / ADDON
    yield from _claude_cache(home)


def find(environ: Optional[Mapping[str, str]] = None, here: Optional[Path] = None) -> Optional[Path]:
    """Carpeta del addon ``llm`` instalado o en el repo; ``None`` si no está."""
    return next((c.resolve() for c in candidates(environ, here) if is_addon(c)), None)


def run_cli(root: Path, args: Sequence[str], cwd: Optional[Path] = None, timeout: float = CLI_TIMEOUT_S,
            environ: Optional[Mapping[str, str]] = None) -> Optional[Dict[str, Any]]:
    """Ejecuta ``aecb_llm.py <args>`` y devuelve su salida JSON; ``None`` si falla o no es JSON."""
    env = dict(os.environ if environ is None else environ)
    try:
        proc = subprocess.run([sys.executable or "python", str(root / CLI_SCRIPT), *args],  # noqa: S603
                              cwd=str(cwd) if cwd else None, env=env, capture_output=True, text=True,
                              encoding=ENCODING, errors="replace", timeout=timeout, check=False)
        data = json.loads(proc.stdout or "null")
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return data if isinstance(data, dict) else None
