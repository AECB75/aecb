#!/usr/bin/env python3
"""Pruebas de la búsqueda BM25 del proxy MCP opcional (RF-17, #177; CA-21, CA-23)."""

from __future__ import annotations

from pathlib import Path
import statistics
import sys
import time
from typing import Any, Dict, List

import pytest

_PY_DIR = Path(__file__).resolve().parent.parent
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

from mcp_catalog_cache import CatalogCache, ToolMetadata  # noqa: E402
import mcp_registry as reg  # noqa: E402
import mcp_search as search  # noqa: E402

NOW = 1000.0


def _server(server_id: str, **extra: Any) -> Dict[str, Any]:
    return {"id": server_id, "description": f"Servidor {server_id}",
            "transport": {"type": "stdio", "command": "srv"}, **extra}


def _tool(name: str, description: str = "", **props: Any) -> Dict[str, Any]:
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "properties": {k: {"type": "string"} for k in props}}}


@pytest.fixture(autouse=True)
def _fresh_memo() -> None:
    search.clear_memo()


@pytest.fixture
def setup(tmp_path: Path):
    registry = reg.parse_registry({"servers": [
        _server("tracker"),
        _server("ops", roles=["ops"]),
        _server("git", denied_tools=["delete_*"]),
    ]})
    cache = CatalogCache(tmp_path / "cache.json", ttl_s=60)
    cache.put("tracker", [
        _tool("create_issue", "Abre una incidencia nueva", title=1),
        _tool("get_issue", "Lee una incidencia por id", issueId=1),
        _tool("listComments", "Comentarios de una incidencia"),
    ], now=NOW)
    cache.put("ops", [_tool("restart_service", "Reinicia un servicio en producción")], now=NOW)
    cache.put("git", [
        _tool("delete_branch", "Borra una rama"),
        _tool("list_branches", "Lista ramas del repositorio"),
    ], now=NOW)
    return registry, cache


def _names(hits) -> List[str]:
    return [f"{h.server}.{h.tool}" for h in hits]


def test_tokenize_handles_camel_case_accents_and_stopwords() -> None:
    assert search.tokenize("listComments de la Incidencia") == ["list", "comments", "incidencia"]
    assert search.tokenize("de la", drop_stopwords=False) == ["de", "la"]
    assert search.tokenize("") == []


def test_synonyms_are_narrow_and_extendable() -> None:
    mapping = search.build_synonym_map([("pedido", "order")])
    assert "order" in mapping["pedido"]
    assert "issue" in mapping["incidencia"]
    assert "list" not in mapping.get("get", ())
    assert "user" not in mapping.get("login", ())


def test_phrase_synonyms_expand() -> None:
    expanded = dict(search.expand_query("merge request", search.build_synonym_map()))
    assert expanded["merge"] == 1.0
    assert expanded["pr"] == search.SYNONYM_WEIGHT


def test_spanish_query_finds_english_tool(setup) -> None:
    registry, cache = setup
    hits = search.search_tools(registry, cache, "crear incidencia", role="", now=NOW)
    assert _names(hits)[0] == "tracker.create_issue"


def test_parameters_are_indexed(setup) -> None:
    registry, cache = setup
    assert _names(search.search_tools(registry, cache, "issueId", role="", now=NOW))[0] == "tracker.get_issue"


def test_hits_are_untrusted_and_summarized(setup) -> None:
    registry, cache = setup
    hit = search.search_tools(registry, cache, "incidencia", role="", limit=1, now=NOW)[0]
    data = hit.to_dict()
    assert data["untrusted"] is True
    assert data["defer_loading"] is True
    assert "inputSchema" not in data
    long = search.ToolSearchHit("s", "t", "x" * 500, {}, 1.0).to_dict()
    assert len(long["description"]) == search.MAX_SUMMARY_CHARS
    eager = search.ToolSearchHit("s", "t", "d", {}, 1.0, defer_loading=False).to_dict()
    assert eager["defer_loading"] is False


def test_rbac_hides_role_restricted_servers(setup) -> None:
    registry, cache = setup
    assert search.search_tools(registry, cache, "reiniciar servicio restart", role="dev", now=NOW) == ()
    assert search.search_tools(registry, cache, "restart", role="dev", server="ops", now=NOW) == ()
    ops = search.search_tools(registry, cache, "restart", role="ops", now=NOW)
    assert _names(ops) == ["ops.restart_service"]


def test_denied_tools_never_enter_the_index(setup) -> None:
    registry, cache = setup
    assert _names(search.search_tools(registry, cache, "borrar rama", role="", now=NOW)) == ["git.list_branches"]


def test_server_filter_and_limits(setup) -> None:
    registry, cache = setup
    assert set(h.server for h in search.search_tools(registry, cache, "rama incidencia", role="",
                                                     server="git", now=NOW)) == {"git"}
    assert search.search_tools(registry, cache, "incidencia", role="", limit=0, now=NOW) == ()
    assert len(search.search_tools(registry, cache, "incidencia", role="", limit=500, now=NOW)) <= search.MAX_LIMIT
    assert search.search_tools(registry, cache, "de la", role="", now=NOW) == ()


def test_stale_entries_are_not_searched(setup) -> None:
    registry, cache = setup
    assert search.search_tools(registry, cache, "incidencia", role="", now=NOW + 3600) == ()


def test_empty_index() -> None:
    index = search.BM25ToolIndex([])
    assert index.size == 0
    assert index.search("x") == ()


def test_index_is_memoized_and_refreshed_on_change(setup) -> None:
    registry, cache = setup
    first = search.index_for(registry, cache, "", NOW)
    assert search.index_for(registry, cache, "", NOW) is first
    assert search.index_for(registry, cache, "ops", NOW) is not first
    cache.put("tracker", [_tool("other")], now=NOW + 1)
    assert search.index_for(registry, cache, "", NOW + 1) is not first


def test_memo_is_bounded(setup) -> None:
    registry, cache = setup
    for i in range(search.MEMO_SIZE + 3):
        search.index_for(registry, cache, f"role{i}", NOW)
    assert len(search._MEMO) == search.MEMO_SIZE


def test_registry_synonyms_are_used(tmp_path: Path) -> None:
    config = reg.ProxyConfig(synonyms=(("pedido", "order"),))
    registry = reg.parse_registry({"servers": [_server("shop")]}, config)
    cache = CatalogCache(tmp_path / "cache.json", ttl_s=60)
    cache.put("shop", [_tool("get_order", "Gets an order")], now=NOW)
    assert _names(search.search_tools(registry, cache, "pedido", role="", now=NOW)) == ["shop.get_order"]


def test_end_to_end_search_under_5ms_with_500_tools(tmp_path: Path) -> None:
    """CA-23: caché + RBAC + índice, medido de extremo a extremo con el índice ya memorizado."""
    servers = [_server(f"srv{i}") for i in range(20)]
    registry = reg.parse_registry({"servers": servers})
    cache = CatalogCache(tmp_path / "cache.json", ttl_s=3600)
    for i in range(20):
        tools = [_tool(f"tool_{i}_{j}", f"Operación {j} sobre recurso {i} incidencia rama fichero",
                       resourceId=1, mode=1) for j in range(25)]
        cache.put(f"srv{i}", tools, now=NOW)
    assert search.index_for(registry, cache, "", NOW).size == 500
    samples = []
    for _ in range(30):
        start = time.perf_counter()
        hits = search.search_tools(registry, cache, "buscar incidencia rama", role="", now=NOW)
        samples.append((time.perf_counter() - start) * 1000)
    assert hits
    assert all(h.to_dict()["untrusted"] for h in hits)
    assert statistics.median(samples) < 5.0


def test_tool_index_protocol_is_satisfied() -> None:
    index: search.ToolIndex = search.BM25ToolIndex([ToolMetadata("s", "t")])
    assert index.search("t")[0].tool == "t"
