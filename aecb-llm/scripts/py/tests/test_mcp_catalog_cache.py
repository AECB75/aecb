#!/usr/bin/env python3
"""Pruebas de la caché TTL de tools/list del proxy MCP opcional (RF-17, #177)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys

import pytest

_PY_DIR = Path(__file__).resolve().parent.parent
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import mcp_catalog_cache as cc  # noqa: E402

TOOL = {
    "name": "get_ticket",
    "description": "  Lee   un ticket ",
    "inputSchema": {"type": "object", "properties": {"ticketId": {"type": "string"}, " ": {}}},
    "annotations": {"readOnlyHint": True, "destructiveHint": "yes", "title": "Ticket"},
}


def test_tool_metadata_is_normalized() -> None:
    tool = cc.ToolMetadata.from_mcp("tickets", TOOL)
    assert tool.description == "Lee un ticket"
    assert tool.parameter_names() == ("ticketId",)
    assert tool.annotations == {"readOnlyHint": True, "title": "Ticket"}


def test_tool_metadata_defaults_and_limits() -> None:
    tool = cc.ToolMetadata.from_mcp("s", {"name": "x", "description": "d" * 5000, "inputSchema": "no"})
    assert len(tool.description) == cc.MAX_DESCRIPTION_CHARS
    assert tool.input_schema == {"type": "object", "properties": {}}
    assert cc.ToolMetadata("s", "x", input_schema={"properties": []}).parameter_names() == ()
    with pytest.raises(cc.CacheError):
        cc.ToolMetadata.from_mcp("s", {"name": " "})


def test_describe_dict_is_marked_untrusted() -> None:
    described = cc.ToolMetadata.from_mcp("tickets", TOOL).to_describe_dict()
    assert described["untrusted"] is True
    assert described["server"] == "tickets"
    assert described["inputSchema"]["properties"]["ticketId"] == {"type": "string"}


def test_default_path_lives_in_git_state_dir(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    assert cc.default_path(tmp_path) == tmp_path / ".git" / "aecb-llm" / cc.CACHE_FILE


def test_put_get_and_ttl(tmp_path: Path) -> None:
    cache = cc.CatalogCache(tmp_path / "c" / "cache.json", ttl_s=60)
    assert cache.get("tickets") is None
    stored = cache.put("tickets", [TOOL], now=1000.0)
    assert cache.get("tickets", now=1059.0) == stored
    assert cache.get("tickets", now=1060.0) is None
    assert cache.get("tickets", now=999.0) is None
    data = json.loads((tmp_path / "c" / "cache.json").read_text(encoding="utf-8"))
    assert data["schema_version"] == cc.SCHEMA_VERSION


def test_ttl_zero_disables_cache(tmp_path: Path) -> None:
    cache = cc.CatalogCache(tmp_path / "cache.json", ttl_s=0)
    cache.put("tickets", [TOOL], now=1.0)
    assert cache.get("tickets", now=1.0) is None


def test_fresh_reads_file_once_and_survives_other_instances(tmp_path: Path) -> None:
    path = tmp_path / "cache.json"
    writer = cc.CatalogCache(path, ttl_s=60)
    writer.put("a", [TOOL], now=100.0)
    writer.put("b", [TOOL], now=10.0)
    reader = cc.CatalogCache(path, ttl_s=60)
    fresh = reader.fresh(["a", "b", "zzz"], now=100.0)
    assert list(fresh) == ["a"]
    writer.put("c", [TOOL], now=100.0)
    os.utime(path, ns=(1, 1))
    assert sorted(reader.fresh(["a", "c"], now=100.0)) == ["a", "c"]


def test_memo_avoids_rereading_unchanged_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cache = cc.CatalogCache(tmp_path / "cache.json", ttl_s=60)
    cache.put("a", [TOOL], now=100.0)
    reads = []
    original = Path.read_text

    def counting(self: Path, *args: object, **kwargs: object) -> str:
        reads.append(self)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", counting)
    for _ in range(5):
        cache.fresh(["a"], now=100.0)
    assert reads == []


def test_corrupt_file_and_entries_are_ignored(tmp_path: Path) -> None:
    path = tmp_path / "cache.json"
    path.write_text("{roto", encoding="utf-8")
    cache = cc.CatalogCache(path, ttl_s=60)
    assert cache.fresh(["a"], now=1.0) == {}
    path.write_text(json.dumps({"servers": {
        "a": {"fetched_at": "x", "tools": []},
        "b": {"fetched_at": 1.0, "tools": "no"},
        "c": {"fetched_at": 1.0, "tools": [{"name": ""}]},
        "d": {"fetched_at": 1.0, "tools": [TOOL, "x"]},
    }}), encoding="utf-8")
    assert list(cc.CatalogCache(path, ttl_s=60).fresh("abcd", now=2.0)) == ["d"]
    path.write_text("[]", encoding="utf-8")
    assert cc.CatalogCache(path, ttl_s=60).fresh(["d"], now=2.0) == {}


def test_invalidate_one_or_all(tmp_path: Path) -> None:
    cache = cc.CatalogCache(tmp_path / "cache.json", ttl_s=60)
    cache.put("a", [TOOL], now=1.0)
    cache.put("b", [TOOL], now=1.0)
    cache.invalidate("a")
    assert list(cache.fresh(["a", "b"], now=2.0)) == ["b"]
    cache.invalidate()
    assert cache.fresh(["a", "b"], now=2.0) == {}


def test_failed_replace_leaves_no_temp_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cache = cc.CatalogCache(tmp_path / "cache.json", ttl_s=60)

    def boom(_src: object, _dst: object) -> None:
        raise OSError("disco lleno")

    monkeypatch.setattr(cc.os, "replace", boom)
    with pytest.raises(OSError):
        cache.put("a", [TOOL], now=1.0)
    assert list(tmp_path.iterdir()) == []


def test_replace_retries_only_on_windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def flaky(_src: object, _dst: object) -> None:
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError("en uso")

    monkeypatch.setattr(cc.os, "replace", flaky)
    monkeypatch.setattr(cc.time, "sleep", lambda _s: None)
    monkeypatch.setattr(cc.sys, "platform", "win32")
    cc._replace(tmp_path / "a", tmp_path / "b")
    assert len(calls) == 3
    monkeypatch.setattr(cc.sys, "platform", "linux")
    calls.clear()
    with pytest.raises(PermissionError):
        cc._replace(tmp_path / "a", tmp_path / "b")
