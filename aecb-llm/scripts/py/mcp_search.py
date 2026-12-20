#!/usr/bin/env python3
"""
Búsqueda de herramientas del proxy MCP opcional (mcp_search.py, RF-17, #177).

- ``BM25ToolIndex``: BM25 Okapi determinista sobre servidor, nombre, parámetros y
  descripción, con sinónimos ES/EN acotados (ampliables con ``mcp_proxy.synonyms``).
- ``search_tools``: camino completo (caché + RBAC + índice). El índice se memoriza
  por versión de la caché, rol y servidores frescos, así una búsqueda repetida no
  relee la caché ni reconstruye el índice (< 5 ms con 500 herramientas, CA-23).
- RBAC antes de indexar: lo que el rol no puede usar nunca entra en el índice.
- Cada resultado lleva ``untrusted: true``: la descripción es de un tercero.
"""

from __future__ import annotations

from collections import Counter, OrderedDict
from dataclasses import dataclass
import math
import re
from typing import Any, Dict, List, Mapping, Optional, Protocol, Sequence, Set, Tuple
import unicodedata

from mcp_catalog_cache import CatalogCache, ToolMetadata
from mcp_registry import MCPRegistry

SYNONYM_WEIGHT = 0.75
MAX_SUMMARY_CHARS = 200
MAX_LIMIT = 20
MEMO_SIZE = 8

_CAMEL_RE = re.compile(r"([a-z0-9])([A-Z])")
_TOKEN_RE = re.compile(r"[a-z0-9]+")

STOPWORDS = frozenset({
    "de", "del", "la", "las", "el", "los", "un", "una", "en", "por", "para", "con",
    "sin", "al", "lo", "se", "que", "the", "a", "an", "of", "for", "to", "in", "on",
    "by", "with", "from", "at",
})

# Grupos estrechos: misma entidad o misma acción, nunca "cualquier lectura".
DEFAULT_SYNONYMS: Tuple[Tuple[str, ...], ...] = (
    ("ticket", "tickets", "issue", "issues", "incidencia", "incidencias"),
    ("pr", "prs", "pull request", "merge request"),
    ("borrar", "eliminar", "delete", "remove"),
    ("crear", "create", "alta"),
    ("buscar", "search", "find"),
    ("listar", "list"),
    ("actualizar", "editar", "update", "edit"),
    ("log", "logs", "traza", "trazas", "trace", "traces"),
    ("desplegar", "despliegue", "deploy", "deployment"),
    ("alerta", "alertas", "alert", "alerts"),
    ("metrica", "metricas", "metric", "metrics"),
    ("rama", "ramas", "branch", "branches"),
    ("repositorio", "repo", "repository"),
    ("fichero", "ficheros", "archivo", "archivos", "file", "files"),
)


DEFER_LOADING_KEY = "defer_loading"


@dataclass(frozen=True)
class ToolSearchHit:
    server: str
    tool: str
    description: str
    annotations: Dict[str, Any]
    score: float
    defer_loading: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "server": self.server,
            "tool": self.tool,
            "description": self.description[:MAX_SUMMARY_CHARS],
            "annotations": dict(self.annotations),
            "score": round(self.score, 4),
            "untrusted": True,
            DEFER_LOADING_KEY: self.defer_loading,
        }


class ToolIndex(Protocol):
    """Contrato del índice: BM25 hoy; un híbrido mañana sin cambiar a quien llama (P-05)."""

    def search(self, query: str, limit: int = 5, server: Optional[str] = None) -> Tuple[ToolSearchHit, ...]:
        ...


def _strip_accents(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))


def tokenize(text: str, drop_stopwords: bool = True) -> List[str]:
    tokens = _TOKEN_RE.findall(_strip_accents(_CAMEL_RE.sub(r"\1 \2", text or "")).lower())
    if not drop_stopwords:
        return tokens
    return [tok for tok in tokens if tok not in STOPWORDS]


def build_synonym_map(extra: Sequence[Sequence[str]] = ()) -> Dict[str, Tuple[str, ...]]:
    """Cada término (o frase) apunta al resto de términos de su grupo."""
    mapping: Dict[str, Set[str]] = {}
    for group in (*DEFAULT_SYNONYMS, *extra):
        phrases = [" ".join(tokenize(term)) for term in group]
        phrases = [p for p in phrases if p]
        terms = {tok for phrase in phrases for tok in phrase.split()}
        for key in terms | set(phrases):
            mapping.setdefault(key, set()).update(t for t in terms if t != key)
    return {key: tuple(sorted(values)) for key, values in mapping.items() if values}


def expand_query(query: str, synonyms: Mapping[str, Tuple[str, ...]]) -> List[Tuple[str, float]]:
    """Términos de la consulta con peso 1 y sus sinónimos con ``SYNONYM_WEIGHT``."""
    base = tokenize(query)
    weights: Dict[str, float] = dict.fromkeys(base, 1.0)
    joined = f" {' '.join(base)} "
    for key, targets in synonyms.items():
        matched = key in weights if " " not in key else f" {key} " in joined
        if matched:
            for term in targets:
                weights.setdefault(term, SYNONYM_WEIGHT)
    return list(weights.items())


def _document_tokens(tool: ToolMetadata) -> List[str]:
    """Nombre ×3, servidor y parámetros ×2, descripción ×1."""
    params = [tok for name in tool.parameter_names() for tok in tokenize(name)]
    name = tokenize(tool.name, drop_stopwords=False)
    server = tokenize(tool.server, drop_stopwords=False)
    return name * 3 + server * 2 + params * 2 + tokenize(tool.description)


class BM25ToolIndex:
    """Índice invertido BM25 en memoria."""

    def __init__(self, tools: Sequence[ToolMetadata], synonyms: Sequence[Sequence[str]] = (),
                 k1: float = 1.5, b: float = 0.75) -> None:
        self._k1 = k1
        self._b = b
        self._synonyms = build_synonym_map(synonyms)
        self._docs = tuple(tools)
        postings: Dict[str, List[Tuple[int, int]]] = {}
        lengths: List[int] = []
        for index, tool in enumerate(self._docs):
            tokens = _document_tokens(tool)
            lengths.append(max(1, len(tokens)))
            for term, freq in Counter(tokens).items():
                postings.setdefault(term, []).append((index, freq))
        total = len(self._docs)
        self._lengths = tuple(lengths)
        self._avgdl = (sum(lengths) / total) if total else 1.0
        self._postings = {term: tuple(items) for term, items in postings.items()}
        self._idf = {
            term: math.log(1.0 + (total - len(items) + 0.5) / (len(items) + 0.5))
            for term, items in postings.items()
        }

    @property
    def size(self) -> int:
        return len(self._docs)

    def _scores(self, expanded: Sequence[Tuple[str, float]]) -> Dict[int, float]:
        scores: Dict[int, float] = {}
        for term, weight in expanded:
            idf = self._idf.get(term, 0.0) * weight
            for doc, freq in self._postings.get(term, ()):
                norm = freq + self._k1 * (1.0 - self._b + self._b * self._lengths[doc] / self._avgdl)
                scores[doc] = scores.get(doc, 0.0) + idf * freq * (self._k1 + 1.0) / norm
        return scores

    def search(self, query: str, limit: int = 5, server: Optional[str] = None) -> Tuple[ToolSearchHit, ...]:
        limit = min(max(0, int(limit)), MAX_LIMIT)
        if not limit or not self._docs:
            return ()
        hits = []
        for doc, score in self._scores(expand_query(query, self._synonyms)).items():
            tool = self._docs[doc]
            if server and tool.server != server:
                continue
            hits.append(ToolSearchHit(tool.server, tool.name, tool.description, dict(tool.annotations), score))
        hits.sort(key=lambda hit: (-round(hit.score, 6), hit.server, hit.tool))
        return tuple(hits[:limit])


_MEMO: "OrderedDict[Tuple[Any, ...], BM25ToolIndex]" = OrderedDict()


def clear_memo() -> None:
    _MEMO.clear()


def index_for(registry: MCPRegistry, cache: CatalogCache, role: str,
              now: Optional[float] = None) -> BM25ToolIndex:
    """Índice de lo que ``role`` puede usar, memorizado por versión de caché, rol y frescura."""
    visible = [spec.server_id for spec in registry.visible_servers(role)]
    fresh = cache.fresh(visible, now)
    key = (str(cache.path), cache.version(), role, tuple(sorted(fresh)), registry)
    index = _MEMO.get(key)
    if index is not None:
        _MEMO.move_to_end(key)
        return index
    allowed = [t for tools in fresh.values() for t in tools if registry.can_use_tool(t.server, t.name, role)]
    index = BM25ToolIndex(allowed, registry.config.synonyms)
    _MEMO[key] = index
    while len(_MEMO) > MEMO_SIZE:
        _MEMO.popitem(last=False)
    return index


def search_tools(registry: MCPRegistry, cache: CatalogCache, query: str, role: str,
                 limit: int = 5, server: Optional[str] = None,
                 now: Optional[float] = None) -> Tuple[ToolSearchHit, ...]:
    """Búsqueda completa. Un servidor que el rol no ve da cero resultados, sin error."""
    clean_server = (server or "").strip() or None
    if clean_server and not any(s.server_id == clean_server for s in registry.visible_servers(role)):
        return ()
    return index_for(registry, cache, role, now).search(query, limit, clean_server)
