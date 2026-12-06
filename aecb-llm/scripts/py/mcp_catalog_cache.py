#!/usr/bin/env python3
"""
Caché TTL de ``tools/list`` del proxy MCP opcional (mcp_catalog_cache.py, RF-17, #177).

- Fichero ``.git/aecb-llm/mcp-catalog-cache.json`` (``aecb_llm_env.state_dir``).
- Escritura atómica (temporal + ``os.replace``). Sin bloqueo entre procesos: si dos
  escriben a la vez, como mucho se pierde una entrada y se vuelve a pedir.
- La lectura se memoriza por versión del fichero (``mtime_ns``, tamaño): una
  búsqueda no relee ni reparsea el JSON si no ha cambiado (CA-23).
- Las descripciones vienen de servidores de terceros: se tratan como dato no
  confiable (``untrusted: true``) y se acotan en tamaño.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence, Tuple

import aecb_llm_env

CACHE_FILE = "mcp-catalog-cache.json"
SCHEMA_VERSION = 1
MAX_DESCRIPTION_CHARS = 2000
K_DESCRIPTION = "description"
K_INPUT_SCHEMA = "inputSchema"
K_ANNOTATIONS = "annotations"
BOOL_ANNOTATIONS = ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")

Version = Optional[Tuple[int, int]]


def _replace(src: Path, dst: Path, attempts: int = 20) -> None:
    """``os.replace`` que reintenta si Windows lo rechaza porque un lector tiene ``dst`` abierto."""
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if sys.platform != "win32" or attempt == attempts - 1:
                raise
            time.sleep(0.05)


class CacheError(ValueError):
    """Metadatos de herramienta no válidos."""


def _empty_schema() -> Dict[str, Any]:
    return {"type": "object", "properties": {}}


@dataclass(frozen=True)
class ToolMetadata:
    server: str
    name: str
    description: str = ""
    input_schema: Dict[str, Any] = field(default_factory=_empty_schema)
    annotations: Dict[str, Any] = field(default_factory=dict)

    def parameter_names(self) -> Tuple[str, ...]:
        props = self.input_schema.get("properties")
        if not isinstance(props, Mapping):
            return ()
        return tuple(str(key) for key in props if str(key).strip())

    def to_cache_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            K_DESCRIPTION: self.description,
            K_INPUT_SCHEMA: self.input_schema,
            K_ANNOTATIONS: self.annotations,
        }

    def to_describe_dict(self) -> Dict[str, Any]:
        """Para ``describe_tool`` (#179): el texto es de terceros, nunca instrucciones."""
        return {
            "server": self.server,
            "tool": self.name,
            K_DESCRIPTION: self.description,
            K_INPUT_SCHEMA: self.input_schema,
            K_ANNOTATIONS: dict(self.annotations),
            "untrusted": True,
        }

    @classmethod
    def from_mcp(cls, server: str, raw: Mapping[str, Any]) -> "ToolMetadata":
        name = str(raw.get("name") or "").strip()
        if not name:
            raise CacheError(f"Herramienta sin nombre en {server}.")
        description = " ".join(str(raw.get(K_DESCRIPTION) or "").split())[:MAX_DESCRIPTION_CHARS]
        schema = raw.get(K_INPUT_SCHEMA)
        annotations = raw.get(K_ANNOTATIONS)
        clean_annotations: Dict[str, Any] = {}
        if isinstance(annotations, Mapping):
            for key, value in annotations.items():
                if key not in BOOL_ANNOTATIONS or isinstance(value, bool):
                    clean_annotations[str(key)] = value
        return cls(
            server=server,
            name=name,
            description=description,
            input_schema=dict(schema) if isinstance(schema, Mapping) else _empty_schema(),
            annotations=clean_annotations,
        )


@dataclass(frozen=True)
class _Entry:
    fetched_at: float
    tools: Tuple[ToolMetadata, ...]


def default_path(start: Optional[Path] = None) -> Path:
    return aecb_llm_env.state_dir(start) / CACHE_FILE


def _parse_entry(server_id: str, raw: Any) -> Optional[_Entry]:
    if not isinstance(raw, Mapping) or not isinstance(raw.get("tools"), list):
        return None
    try:
        fetched_at = float(raw.get("fetched_at"))
        tools = tuple(ToolMetadata.from_mcp(server_id, t) for t in raw["tools"] if isinstance(t, Mapping))
    except (TypeError, ValueError):
        return None
    return _Entry(fetched_at, tools)


class CatalogCache:
    """Caché en disco de metadatos por servidor con TTL."""

    def __init__(self, path: Path, ttl_s: int) -> None:
        self.path = path
        self.ttl_s = max(0, int(ttl_s))
        self._memo_version: Version = None
        self._memo: Dict[str, _Entry] = {}

    def version(self) -> Version:
        """Versión del fichero (``mtime_ns``, tamaño), o ``None`` si no existe."""
        try:
            stat = self.path.stat()
        except OSError:
            return None
        return (stat.st_mtime_ns, stat.st_size)

    def _entries(self) -> Dict[str, _Entry]:
        current = self.version()
        if current is None:
            return {}
        if current == self._memo_version:
            return self._memo
        try:
            raw = json.loads(self.path.read_text(encoding=aecb_llm_env.ENCODING))
        except (OSError, ValueError):
            raw = {}
        servers = raw.get("servers") if isinstance(raw, dict) else None
        entries: Dict[str, _Entry] = {}
        for server_id, item in (servers.items() if isinstance(servers, dict) else ()):
            entry = _parse_entry(str(server_id), item)
            if entry is not None:
                entries[str(server_id)] = entry
        self._memo_version = current
        self._memo = entries
        return entries

    def _is_fresh(self, entry: _Entry, now: float) -> bool:
        age = now - entry.fetched_at
        return 0 <= age < self.ttl_s

    def get(self, server_id: str, now: Optional[float] = None) -> Optional[Tuple[ToolMetadata, ...]]:
        """Herramientas de ``server_id`` si la entrada sigue fresca; si no, ``None``."""
        entry = self._entries().get(server_id)
        if entry is None or not self._is_fresh(entry, time.time() if now is None else now):
            return None
        return entry.tools

    def fresh(self, server_ids: Iterable[str], now: Optional[float] = None) -> Dict[str, Tuple[ToolMetadata, ...]]:
        """Servidores con entrada fresca y sus herramientas, leyendo el fichero una sola vez."""
        moment = time.time() if now is None else now
        entries = self._entries()
        result: Dict[str, Tuple[ToolMetadata, ...]] = {}
        for server_id in server_ids:
            entry = entries.get(server_id)
            if entry is not None and self._is_fresh(entry, moment):
                result[server_id] = entry.tools
        return result

    def put(self, server_id: str, tools: Sequence[Mapping[str, Any]],
            now: Optional[float] = None) -> Tuple[ToolMetadata, ...]:
        """Guarda el ``tools/list`` de un servidor y devuelve los metadatos normalizados."""
        parsed = tuple(ToolMetadata.from_mcp(server_id, t) for t in tools)
        entries = dict(self._entries())
        entries[server_id] = _Entry(time.time() if now is None else float(now), parsed)
        self._write(entries)
        return parsed

    def invalidate(self, server_id: Optional[str] = None) -> None:
        """Borra una entrada, o todas si no se indica servidor."""
        entries = {} if server_id is None else dict(self._entries())
        entries.pop(server_id or "", None)
        self._write(entries)

    def _write(self, entries: Mapping[str, _Entry]) -> None:
        payload = {
            "schema_version": SCHEMA_VERSION,
            "servers": {
                sid: {"fetched_at": e.fetched_at, "tools": [t.to_cache_dict() for t in e.tools]}
                for sid, e in entries.items()
            },
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", encoding=aecb_llm_env.ENCODING, dir=str(self.path.parent),
            prefix=f".{self.path.name}.", suffix=".tmp", delete=False,
        ) as handle:
            json.dump(payload, handle, ensure_ascii=False)
            temp = Path(handle.name)
        try:
            _replace(temp, self.path)
        except OSError:
            temp.unlink(missing_ok=True)
            raise
        self._memo_version = self.version()
        self._memo = dict(entries)
