#!/usr/bin/env python3
"""Pruebas del servidor MCP único de llm (RF-15 a RF-17; CA-16, CA-20, CA-22)."""

from __future__ import annotations

import io
import json
from pathlib import Path
import subprocess
import sys
from typing import Any
from collections.abc import Mapping

import pytest

_PY_DIR = Path(__file__).resolve().parent.parent
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import aecb_llm_env  # noqa: E402
import aecb_llm_mcp as srv  # noqa: E402
from mcp_audit import AuditEvent, AuditLog  # noqa: E402


class Core:
    def __init__(self) -> None:
        self.seen: list[tuple[str, dict[str, Any], str, Any]] = []

    def names(self) -> tuple[str, ...]:
        return ("llm_status",)

    def call(self, name: str, args: Mapping[str, Any], role: str, elicit: Any = None) -> dict[str, Any]:
        self.seen.append((name, dict(args), role, elicit))
        if args.get("ask") and elicit is not None:
            return {"answer": elicit("¿Seguro?", {"type": "object"})}
        return {"error": "x"} if args.get("fail") else {"ok": True}


CORE_DEFS = [{"name": "llm_status", "description": "d", "inputSchema": {"type": "object"}}]


def _env(tmp_path: Path, registry: Any = None, env_json: Any = None) -> dict[str, str]:
    folder = tmp_path / "env" / "aecb"
    folder.mkdir(parents=True)
    (folder / "env.json").write_text(json.dumps(env_json or {}), encoding="utf-8")
    if registry is not None:
        (folder / aecb_llm_env.REGISTRY_FILE).write_text(
            registry if isinstance(registry, str) else json.dumps(registry), encoding="utf-8")
    return {aecb_llm_env.ENV_DIR_VAR: str(tmp_path / "env"), "AECB_MCP_ROLE": "dev"}


def _rpc(server: srv.Server, method: str, params: Any = None, msg_id: Any = 1) -> dict[str, Any]:
    return server.handle({"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params or {}})


REGISTRY = {"servers": [{"id": "tracker", "description": "Tickets",
                         "transport": {"type": "stdio", "command": "srv"}}]}


def test_without_registry_proxy_is_not_imported(tmp_path: Path) -> None:
    """CA-20, en un proceso limpio: sin registry, ni una meta-tool ni el módulo del proxy."""
    code = (
        "import sys, json; sys.path.insert(0, sys.argv[1]); import aecb_llm_mcp as s; "
        "server = s.build_server(); "
        "print(json.dumps([[t['name'] for t in server.tool_definitions()], "
        "[m for m in ('mcp_proxy_tools', 'mcp_registry', 'mcp_pool', 'mcp_search') if m in sys.modules]]))"
    )
    env = {"PATH": "/usr/bin:/bin", aecb_llm_env.ENV_DIR_VAR: str(tmp_path)}
    out = subprocess.run([sys.executable, "-c", code, str(_PY_DIR)], env=env, cwd=tmp_path,  # noqa: S603
                         capture_output=True, text=True, check=True, timeout=30)
    assert json.loads(out.stdout) == [[], []]


def test_core_only_tools_list(tmp_path: Path) -> None:
    server = srv.build_server(tmp_path, _env(tmp_path), core=(CORE_DEFS, Core()))
    assert [t["name"] for t in _rpc(server, "tools/list")["result"]["tools"]] == ["llm_status"]


def test_registry_adds_four_meta_tools_and_role(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    server = srv.build_server(tmp_path, _env(tmp_path, REGISTRY), core=(CORE_DEFS, Core()))
    names = [t["name"] for t in _rpc(server, "tools/list")["result"]["tools"]]
    assert names == ["llm_status", "list_servers", "search_tools", "describe_tool", "call_tool"]
    assert server.role == "dev"
    result = _rpc(server, "tools/call", {"name": "list_servers", "arguments": {}})["result"]
    assert json.loads(result["content"][0]["text"])["servers"][0]["id"] == "tracker"
    assert (tmp_path / ".git" / "aecb-llm" / "mcp-audit.jsonl").is_file()


def test_same_tools_list_for_every_client(tmp_path: Path) -> None:
    """CA-16: el esquema no depende del cliente ni cambia en la sesión."""
    environ = _env(tmp_path, REGISTRY)
    first = srv.build_server(tmp_path, environ)
    second = srv.build_server(tmp_path, environ)
    _rpc(first, "initialize", {"clientInfo": {"name": "claude-code"}})
    _rpc(second, "initialize", {"clientInfo": {"name": "antigravity"}, "capabilities": {"elicitation": {}}})
    assert _rpc(first, "tools/list") == _rpc(second, "tools/list")


@pytest.mark.parametrize("registry", ["{roto", {"servers": [{"id": "bad id"}]}])
def test_broken_registry_starts_without_proxy(tmp_path: Path, registry: Any, capsys) -> None:
    server = srv.build_server(tmp_path, _env(tmp_path, registry))
    assert server.tool_definitions() == []
    assert "proxy MCP apagado" in capsys.readouterr().err


def test_broken_env_layer_starts_without_proxy(tmp_path: Path, capsys) -> None:
    environ = _env(tmp_path, env_json={"mcp_proxy": {"registry": "no-existe.json"}})
    assert srv.load_proxy(tmp_path, environ) is None
    assert "proxy MCP apagado" in capsys.readouterr().err


def test_initialize_ping_and_errors(tmp_path: Path) -> None:
    core = Core()
    server = srv.build_server(tmp_path, _env(tmp_path), core=(CORE_DEFS, core))
    init = _rpc(server, "initialize", {"protocolVersion": "2025-03-26"})["result"]
    assert init["protocolVersion"] == "2025-03-26"
    assert init["capabilities"]["tools"]["listChanged"] is False
    assert init["serverInfo"]["name"] == "aecb-llm"
    assert _rpc(server, "ping")["result"] == {}
    assert _rpc(server, "nope")["error"]["code"] == srv.ERR_METHOD
    assert _rpc(server, "tools/call", {"name": "nope"})["error"]["code"] == srv.ERR_PARAMS
    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert server.handle({"jsonrpc": "2.0", "id": 3, "result": {}}) is None
    failed = _rpc(server, "tools/call", {"name": "llm_status", "arguments": {"fail": True}})["result"]
    assert failed["isError"] is True
    _rpc(server, "tools/call", {"name": "llm_status", "arguments": "no-objeto"})
    assert core.seen[-1][1] == {}


def test_elicit_only_offered_when_client_supports_it(tmp_path: Path) -> None:
    core = Core()
    server = srv.Server([(CORE_DEFS, core)])
    _rpc(server, "initialize", {})
    server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                   "params": {"name": "llm_status", "arguments": {}}}, elicit=lambda *_a: {})
    assert core.seen[-1][3] is None
    _rpc(server, "initialize", {"capabilities": {"elicitation": {}}})
    server.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                   "params": {"name": "llm_status", "arguments": {}}}, elicit=lambda *_a: {})
    assert core.seen[-1][3] is not None


def _lines(*messages: Any) -> io.StringIO:
    return io.StringIO("".join((m if isinstance(m, str) else json.dumps(m)) + "\n" for m in messages))


def test_stdio_serve_with_elicitation_round_trip() -> None:
    core = Core()
    server = srv.Server([(CORE_DEFS, core)])
    stdin = _lines(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"capabilities": {"elicitation": {}}}},
        "no json",
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "llm_status", "arguments": {"ask": 1}}},
        {"jsonrpc": "2.0", "id": 3, "method": "ping"},
        {"jsonrpc": "2.0", "id": "llm-1", "result": {"action": "accept", "content": {"confirm": True}}},
    )
    stdout = io.StringIO()
    srv.serve(stdin, stdout, server)
    out = [json.loads(line) for line in stdout.getvalue().splitlines()]
    assert out[1]["method"] == srv.ELICIT_METHOD
    assert out[1]["params"]["message"] == "¿Seguro?"
    answer = json.loads(out[2]["result"]["content"][0]["text"])["answer"]
    assert answer == {"action": "accept", "content": {"confirm": True}}
    assert out[3] == {"jsonrpc": "2.0", "id": 3, "result": {}}


def test_elicit_returns_none_when_client_goes_away() -> None:
    channel = srv.StdioChannel(_lines({"jsonrpc": "2.0", "id": "llm-1", "result": "x"}), io.StringIO())
    assert channel.elicit("¿?", {}) is None
    assert srv.StdioChannel(io.StringIO(""), io.StringIO()).elicit("¿?", {}) is None


def test_audit_log_never_breaks_and_can_be_disabled(tmp_path: Path) -> None:
    AuditLog(None).record(AuditEvent("list_servers", "dev", "ok"))
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    AuditLog(blocker / "sub" / "audit.jsonl").record(AuditEvent("list_servers", "dev", "ok"))
    log = AuditLog(tmp_path / "a.jsonl")
    log.record(AuditEvent("call_tool", "r" * 300, "ok", server="s", tool="t", duration_ms=3))
    line = json.loads((tmp_path / "a.jsonl").read_text(encoding="utf-8"))
    assert len(line["role"]) == 128
    assert set(line) == {"meta_tool", "role", "outcome", "server", "tool", "duration_ms", "confirmation", "ts"}
