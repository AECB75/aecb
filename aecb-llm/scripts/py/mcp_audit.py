#!/usr/bin/env python3
"""
Auditoría sin PII del proxy MCP opcional (mcp_audit.py, RF-17).

Una línea JSON por llamada a una meta-tool en ``.git/aecb-llm/mcp-audit.jsonl``:
momento, meta-tool, rol, servidor, herramienta, resultado y duración; en
``search_tools``, los ids ``servidor.herramienta`` de los 5 primeros resultados
(para ``top5_hit_rate``). Nunca argumentos, consultas, resultados ni cabeceras. Escribir la auditoría nunca
rompe la llamada: si falla, se descarta la línea.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
import time
from typing import List, Optional

import aecb_llm_env

AUDIT_FILE = "mcp-audit.jsonl"
MAX_FIELD_CHARS = 128
TOP_HITS = 5

OUTCOME_OK = "ok"
OUTCOME_DENIED = "denied"
OUTCOME_NOT_CONFIRMED = "not_confirmed"
OUTCOME_ERROR = "error"


@dataclass(frozen=True)
class AuditEvent:
    meta_tool: str
    role: str
    outcome: str
    server: str = ""
    tool: str = ""
    duration_ms: int = 0
    confirmation: str = ""
    hits: List[str] = field(default_factory=list)


class AuditLog:
    """Registro de solo añadir. ``path=None`` lo desactiva (pruebas o sin estado)."""

    def __init__(self, path: Optional[Path]) -> None:
        self.path = path

    @classmethod
    def for_root(cls, root: Optional[Path] = None) -> "AuditLog":
        return cls(aecb_llm_env.state_dir(root) / AUDIT_FILE)

    def record(self, event: AuditEvent) -> None:
        if self.path is None:
            return
        line = {key: (value[:MAX_FIELD_CHARS] if isinstance(value, str) else value)
                for key, value in asdict(event).items()}
        line["hits"] = [str(h)[:MAX_FIELD_CHARS] for h in event.hits[:TOP_HITS]]
        if not line["hits"]:
            line.pop("hits")
        line["ts"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding=aecb_llm_env.ENCODING) as handle:
                handle.write(json.dumps(line, ensure_ascii=False) + "\n")
        except OSError:
            return
