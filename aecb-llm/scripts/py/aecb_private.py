#!/usr/bin/env python3
"""
Motor único de ficheros privados y destino del endpoint (aecb_private.py, RF-06, CA-15).

Lo usan la guarda ``aecb_llm_private_guard.py`` de los plugins de harness y el
addon ``llm``, que recibe una copia gestionada por ``sync_harness.py``.
Solo stdlib: no importa nada de ``llm``, para que la guarda funcione sin él.

- ``llm.private_globs``: unión de todas las capas; ninguna quita lo que otra protege.
- ``llm.private_policy``: la más estricta gana (``block`` sobre ``ask``).
- Destino ``local`` si el host de ``llm.url`` es de bucle local; si no, ``remote``.
- Los privados solo van a destino local, salvo ``llm.allow_private_remote``
  (clave solo de la capa de entorno).
"""

from __future__ import annotations

import fnmatch
import ipaddress
import os
from pathlib import Path
import re
from typing import Any
from collections.abc import Sequence
import urllib.parse

SECTION = "llm"
POLICY_ASK = "ask"
POLICY_BLOCK = "block"
DEST_LOCAL = "local"
DEST_REMOTE = "remote"
_TRUE = ("1", "true", "yes", "si", "sí")


def within(path: Path, root: Path) -> bool:
    try:
        resolved_path = Path(os.path.normcase(str(path.resolve())))
        resolved_root = Path(os.path.normcase(str(root.resolve())))
        resolved_path.relative_to(resolved_root)
    except ValueError:
        return False
    return True


def glob_to_regex(pattern: str) -> "re.Pattern[str]":
    """``**/`` = cero o más carpetas, ``**`` = cualquier cosa, ``*`` y ``?`` sin cruzar ``/``."""
    norm = pattern.replace("\\", "/").lstrip("/")
    parts: list[str] = ["^"]
    idx = 0
    while idx < len(norm):
        if norm[idx:idx + 3] == "**/":
            parts.append("(?:.+/)?")
            idx += 3
        elif norm[idx:idx + 2] == "**":
            parts.append(".*")
            idx += 2
        elif norm[idx] == "*":
            parts.append("[^/]*")
            idx += 1
        elif norm[idx] == "?":
            parts.append("[^/]")
            idx += 1
        else:
            parts.append(re.escape(norm[idx]))
            idx += 1
    parts.append("$")
    return re.compile("".join(parts))


def is_private(path: str, globs: Sequence[str], root: Path) -> bool:
    """True si ``path`` casa con algún patrón de ``globs`` (relativo a ``root``)."""
    if not globs:
        return False
    candidate = Path(path)
    resolved = candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
    rel = resolved.relative_to(root).as_posix() if within(resolved, root) else resolved.as_posix()
    return any(glob_to_regex(p).match(rel) or fnmatch.fnmatch(rel, p) for p in globs)


def _all_values(cfg: Any, key: str) -> list[Any]:
    return [value for value, _layer in cfg.values(f"{SECTION}.{key}")]


def merged_globs(cfg: Any) -> tuple[str, ...]:
    """Unión de ``llm.private_globs`` de todas las capas de un ``aecb_config.Config``."""
    globs: list[str] = []
    for value in _all_values(cfg, "private_globs"):
        if isinstance(value, list):
            globs.extend(str(g) for g in value if str(g).strip())
    return tuple(dict.fromkeys(globs))


def strictest_policy(cfg: Any) -> str:
    values = [str(v or "").strip().lower() for v in _all_values(cfg, "private_policy")]
    return POLICY_BLOCK if POLICY_BLOCK in values else POLICY_ASK


def destination(url: str) -> str:
    """``local`` si el host es ``localhost`` o una IP de bucle local; ``remote`` en otro caso."""
    host = (urllib.parse.urlsplit((url or "").strip()).hostname or "").lower()
    if host == "localhost":
        return DEST_LOCAL
    try:
        return DEST_LOCAL if ipaddress.ip_address(host).is_loopback else DEST_REMOTE
    except ValueError:
        return DEST_REMOTE


def flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in _TRUE


def private_allowed(dest: str, allow_private_remote: bool) -> bool:
    """Si se pueden enviar ficheros privados a ese destino."""
    return dest == DEST_LOCAL or bool(allow_private_remote)
