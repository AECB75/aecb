#!/usr/bin/env python3
"""
Métricas de cambio de fase de llm (aecb_llm_metrics.py, RF-17, KISS).

Salen de lo que ya se guarda, sin contenido:

- ``tokens_per_session``: media de tokens (entrada + salida) por sesión ``.json``.
- ``searches_per_call``: ``search_tools`` por cada ``call_tool`` (aproxima búsquedas por tarea).
- ``top5_hit_rate``: parte de los ``call_tool`` cuya herramienta salió entre los 5 primeros
  resultados del ``search_tools`` anterior.
- ``call_error_rate``: parte de los ``call_tool`` que acabaron en error.

Sirven para decidir si el catálogo necesita búsqueda híbrida (REQ, P-05): con
``top5_hit_rate`` bajo y muchas búsquedas por llamada, BM25 se queda corto.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any, Dict, Iterator, List, Mapping, Optional

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_llm_env  # noqa: E402
import aecb_llm_telemetry as telemetry  # noqa: E402

AUDIT_FILE = "mcp-audit.jsonl"
SEARCH = "search_tools"
CALL = "call_tool"
OUTCOME_ERROR = "error"


def _rate(part: int, total: int) -> Optional[float]:
    return round(part / total, 3) if total else None


def audit_rows(path: Path) -> Iterator[Dict[str, Any]]:
    try:
        lines = path.read_text(encoding=aecb_llm_env.ENCODING, errors="replace").splitlines()
    except OSError:
        return
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            yield row


def proxy_metrics(rows: List[Mapping[str, Any]]) -> Dict[str, Any]:
    searches = calls = errors = hits = 0
    last_hits: List[str] = []
    for row in rows:
        if row.get("meta_tool") == SEARCH:
            searches += 1
            last_hits = [str(h) for h in row.get("hits") or []]
        elif row.get("meta_tool") == CALL:
            calls += 1
            errors += 1 if row.get("outcome") == OUTCOME_ERROR else 0
            hits += 1 if f"{row.get('server')}.{row.get('tool')}" in last_hits else 0
    return {"searches": searches, "calls": calls, "searches_per_call": _rate(searches, calls),
            "top5_hit_rate": _rate(hits, calls), "call_error_rate": _rate(errors, calls)}


def session_tokens(root: Optional[Path] = None) -> Optional[float]:
    directory = telemetry.sessions_dir(root)
    files = list(directory.glob("*.json")) if directory is not None and directory.is_dir() else []
    totals: List[int] = []
    for path in files:
        try:
            data = json.loads(path.read_text(encoding=aecb_llm_env.ENCODING, errors="replace"))
        except (OSError, ValueError):
            continue
        summary = telemetry.aggregate(data.get(telemetry.K_PROMPTS) or []) if isinstance(data, dict) else {}
        totals.append(int(summary.get("total_prompt_tokens") or 0) + int(summary.get("total_completion_tokens") or 0))
    return round(sum(totals) / len(totals), 1) if totals else None


def phase_metrics(root: Optional[Path] = None) -> Dict[str, Any]:
    """Las 4 métricas de cambio de fase (``None`` = sin datos todavía)."""
    rows = list(audit_rows(aecb_llm_env.state_dir(root) / AUDIT_FILE))
    return {"tokens_per_session": session_tokens(root), **proxy_metrics(rows)}
