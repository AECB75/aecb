#!/usr/bin/env python3
"""
Capa de entorno y directorio de estado de llm (aecb_llm_env.py, RF-17).

El plugin no depende de los módulos de los plugins de harness: lee aquí solo lo
que necesita de ``<AECB_ENV_DIR>/aecb/env.json`` (repo privado, sin secretos).

- ``registry_path``: el proxy MCP opcional se activa solo si la capa de entorno
  declara ``mcp_proxy.registry`` o existe ``<AECB_ENV_DIR>/aecb/mcp-registry.json``.
  La capa de proyecto (``.governance/aecb.json``) nunca lo activa.
- ``state_dir``: ``.git/llm/`` del repo (común a los worktrees). Fuera de
  git usa una carpeta temporal: nunca escribe en el proyecto.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any, Dict, Mapping, Optional

ENCODING = "utf-8"
ENV_DIR_VAR = "AECB_ENV_DIR"
ENV_FILE = Path("aecb") / "env.json"
REGISTRY_FILE = "mcp-registry.json"
STATE_SUBDIR = "aecb-llm"
PROXY_KEY = "mcp_proxy"
REGISTRY_KEY = "registry"


class EnvLayerError(ValueError):
    """La capa de entorno existe pero no se puede usar (JSON roto o ruta inexistente)."""


def _user_env_dir() -> str:  # pragma: no cover - solo Windows
    """En Windows lee AECB_ENV_DIR del registro de usuario si la sesión no lo heredó."""
    if sys.platform != "win32" or "PYTEST_CURRENT_TEST" in os.environ:
        return ""
    try:
        import winreg  # noqa: PLC0415 - solo Windows

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            value, _ = winreg.QueryValueEx(key, ENV_DIR_VAR)
            return str(value).strip()
    except OSError:
        return ""


def _resolve_env_dir(environ: Optional[Mapping[str, str]] = None) -> str:
    """Resuelve AECB_ENV_DIR: entorno del proceso, o HKCU si falta o apunta a un directorio inexistente."""
    env = os.environ if environ is None else environ
    raw = (env.get(ENV_DIR_VAR) or "").strip()
    if environ is None and (not raw or not Path(raw).expanduser().is_dir()):
        user_dir = _user_env_dir()
        if user_dir and Path(user_dir).expanduser().is_dir():
            return user_dir
        if not raw:
            return user_dir
    return raw


def env_file(environ: Optional[Mapping[str, str]] = None) -> Optional[Path]:
    """Ruta de ``env.json`` según ``AECB_ENV_DIR``, o ``None`` si la variable no está."""
    raw = _resolve_env_dir(environ)
    if not raw:
        return None
    return Path(raw).expanduser() / ENV_FILE


def load_env_layer(environ: Optional[Mapping[str, str]] = None) -> Dict[str, Any]:
    """Contenido de ``env.json``; ``{}`` si no hay. Un fichero roto es error, no se ignora."""
    path = env_file(environ)
    if path is None or not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding=ENCODING))
    except (OSError, ValueError) as exc:
        raise EnvLayerError(f"No se puede leer {path}: {type(exc).__name__}") from None
    if not isinstance(data, dict):
        raise EnvLayerError(f"{path} debe ser un objeto JSON.")
    return data


def section(environ: Optional[Mapping[str, str]], key: str) -> Dict[str, Any]:
    """Bloque ``key`` de la capa de entorno, o ``{}`` si no es un objeto."""
    block = load_env_layer(environ).get(key)
    return dict(block) if isinstance(block, Mapping) else {}


def registry_path(environ: Optional[Mapping[str, str]] = None) -> Optional[Path]:
    """Registry del proxy MCP, o ``None`` si el proxy está apagado (por defecto)."""
    path = env_file(environ)
    if path is None:
        return None
    declared = str(section(environ, PROXY_KEY).get(REGISTRY_KEY) or "").strip()
    if declared:
        target = Path(declared).expanduser()
        if not target.is_absolute():
            target = path.parent / target
        if not target.is_file():
            raise EnvLayerError(f"mcp_proxy.registry apunta a un fichero que no existe: {target}")
        return target
    default = path.parent / REGISTRY_FILE
    return default if default.is_file() else None


def _gitdir_from_file(folder: Path, git_file: Path) -> Optional[Path]:
    text = git_file.read_text(encoding=ENCODING, errors="replace").strip()
    if not text.startswith("gitdir:"):
        return None
    gitdir = (folder / text.split(":", 1)[1].strip()).resolve()
    common = gitdir / "commondir"
    if common.is_file():
        return (gitdir / common.read_text(encoding=ENCODING).strip()).resolve()
    return gitdir


def git_common_dir(start: Path) -> Optional[Path]:
    """``.git`` común del repo que contiene ``start`` (también desde un worktree)."""
    for folder in (start, *start.parents):
        git = folder / ".git"
        if git.is_dir():
            return git
        if git.is_file():
            return _gitdir_from_file(folder, git)
    return None


def state_dir(start: Optional[Path] = None) -> Path:
    """``.git/llm/``; fuera de git, una carpeta temporal por proyecto."""
    base = (start or Path.cwd()).resolve()
    common = git_common_dir(base)
    if common is not None:
        return common / STATE_SUBDIR
    digest = hashlib.sha256(str(base).encode(ENCODING)).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / f"{STATE_SUBDIR}-{digest}"
