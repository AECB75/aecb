#!/usr/bin/env python3
"""Pruebas del pool perezoso stdio/http del proxy MCP opcional (RF-17, #178)."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sys
import threading
import time
from typing import Any, Dict, Iterator, List, Mapping

import pytest

_PY_DIR = Path(__file__).resolve().parent.parent
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import mcp_pool as pool  # noqa: E402
import mcp_registry as reg  # noqa: E402

FAKE_STDIO = r'''
import json, os, sys, time
def send(msg):
    sys.stdout.write(json.dumps(msg) + "\n"); sys.stdout.flush()
for line in sys.stdin:
    msg = json.loads(line)
    method, rid = msg.get("method"), msg.get("id")
    if rid is None:
        continue
    print("ruido que no es json", flush=True)
    send({"jsonrpc": "2.0", "method": "notifications/message", "params": {}})
    send({"jsonrpc": "2.0", "id": rid, "method": "roots/list"})
    if method == "initialize":
        send({"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": "2025-06-18"}})
    elif method == "tools/list":
        cursor = msg["params"].get("cursor")
        if cursor is None:
            send({"jsonrpc": "2.0", "id": rid, "result": {"tools": [{"name": "a"}, "x"], "nextCursor": "p2"}})
        else:
            send({"jsonrpc": "2.0", "id": rid, "result": {"tools": [{"name": "b"}]}})
    elif method == "tools/call":
        name = msg["params"]["name"]
        if name == "env":
            send({"jsonrpc": "2.0", "id": rid, "result": {"env": dict(os.environ)}})
        elif name == "fail":
            send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32000, "message": "x" * 500}})
        elif name == "slow":
            time.sleep(2)
        elif name == "die":
            sys.exit(0)
        elif name == "noresult":
            send({"jsonrpc": "2.0", "id": rid})
        else:
            send({"jsonrpc": "2.0", "id": rid, "result": {"echo": msg["params"]["arguments"], "pid": os.getpid()}})
'''


@pytest.fixture()
def stdio_registry(tmp_path: Path) -> reg.MCPRegistry:
    script = tmp_path / "fake_mcp.py"
    script.write_text(FAKE_STDIO, encoding="utf-8")
    return reg.parse_registry({"servers": [{
        "id": "fake", "description": "Servidor de prueba",
        "transport": {"type": "stdio", "command": sys.executable, "args": [str(script)],
                      "env": {"API_KEY": "${AECB_FAKE_KEY}"}},
    }]}, reg.ProxyConfig(idle_timeout_s=10, call_timeout_s=1))


@pytest.fixture()
def stdio_pool(stdio_registry: reg.MCPRegistry) -> Iterator[pool.MCPPool]:
    environ = {"AECB_FAKE_KEY": "k-1", "PATH": "/usr/bin", "HARNESS_SECRET": "no"}
    mcp = pool.MCPPool(stdio_registry, environ=environ)
    yield mcp
    mcp.close_all()


def test_child_env_is_minimal_plus_declared() -> None:
    env = pool.child_env({"API_KEY": "v"}, {"PATH": "/bin", "AWS_SECRET": "x", "HOME": ""})
    assert env == {"PATH": "/bin", "API_KEY": "v"}


def test_stdio_is_lazy_and_reused(stdio_pool: pool.MCPPool) -> None:
    assert not stdio_pool.is_connected("fake")
    first = stdio_pool.call_tool("fake", "echo", {"q": 1})
    second = stdio_pool.call_tool("fake", "echo", {"q": 2})
    assert first["echo"] == {"q": 1}
    assert first["pid"] == second["pid"]
    assert stdio_pool.is_connected("fake")


def test_stdio_child_gets_only_minimal_env(stdio_pool: pool.MCPPool) -> None:
    env = stdio_pool.call_tool("fake", "env", {})["env"]
    assert env.get("API_KEY") == "k-1"
    assert "HARNESS_SECRET" not in env
    assert "AECB_FAKE_KEY" not in env


def test_stdio_list_tools_follows_cursor(stdio_pool: pool.MCPPool) -> None:
    assert [t["name"] for t in stdio_pool.list_tools("fake")] == ["a", "b"]


def test_rpc_error_keeps_connection_and_is_truncated(stdio_pool: pool.MCPPool) -> None:
    pid = stdio_pool.call_tool("fake", "echo", {})["pid"]
    with pytest.raises(pool.RpcError) as exc:
        stdio_pool.call_tool("fake", "fail", {})
    assert len(str(exc.value)) < pool.MAX_ERROR_CHARS + 40
    assert stdio_pool.call_tool("fake", "echo", {})["pid"] == pid


def test_missing_result_is_protocol_error(stdio_pool: pool.MCPPool) -> None:
    with pytest.raises(pool.PoolError):
        stdio_pool.call_tool("fake", "noresult", {})


def test_timeout_discards_connection(stdio_pool: pool.MCPPool) -> None:
    pid = stdio_pool.call_tool("fake", "echo", {})["pid"]
    with pytest.raises(pool.PoolError, match="no respondió"):
        stdio_pool.call_tool("fake", "slow", {})
    assert not stdio_pool.is_connected("fake")
    assert stdio_pool.call_tool("fake", "echo", {})["pid"] != pid


def test_dead_server_is_discarded(stdio_pool: pool.MCPPool) -> None:
    with pytest.raises(pool.PoolError, match="terminó"):
        stdio_pool.call_tool("fake", "die", {})
    assert not stdio_pool.is_connected("fake")


def test_missing_variable_fails_closed_before_starting(stdio_registry: reg.MCPRegistry) -> None:
    mcp = pool.MCPPool(stdio_registry, environ={})
    with pytest.raises(reg.RegistryError, match="AECB_FAKE_KEY"):
        mcp.call_tool("fake", "echo", {})
    assert not mcp.is_connected("fake")


def test_unknown_server_and_bad_command() -> None:
    registry = reg.parse_registry({"servers": [{
        "id": "bad", "description": "d", "transport": {"type": "stdio", "command": "no-existe-llm"}}]})
    mcp = pool.MCPPool(registry, environ={})
    with pytest.raises(pool.PoolError, match="desconocido"):
        mcp.call_tool("nope", "x", {})
    with pytest.raises(pool.PoolError, match="No se puede arrancar"):
        mcp.call_tool("bad", "x", {})
    assert not mcp.is_connected("bad")


def test_send_without_process_is_error() -> None:
    client = pool.StdioClient(reg.Transport(kind="stdio", command="x"), 1.0)
    with pytest.raises(pool.PoolError):
        client.request("ping", {})
    client.close()


def test_stdio_close_terminates_sleeping_child_promptly(tmp_path: Path) -> None:
    script = tmp_path / "sleeping_mcp.py"
    script.write_text(
        "import json, sys, time\n"
        "msg = json.loads(sys.stdin.readline())\n"
        "sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'id': msg['id'], "
        "'result': {'protocolVersion': '2025-06-18'}}) + '\\n')\n"
        "sys.stdout.flush()\n"
        "time.sleep(10)\n",
        encoding="utf-8",
    )
    client = pool.StdioClient(reg.Transport(kind="stdio", command=sys.executable, args=(str(script),)), 2.0)
    client.start()
    proc = client._proc
    reader = client._reader
    assert proc is not None
    assert reader is not None
    start = time.monotonic()
    client.close()
    elapsed = time.monotonic() - start
    assert elapsed < 1.5
    assert proc.poll() is not None
    assert not reader.is_alive()


def test_pool_call_tool_timeout_recovery_is_bounded(tmp_path: Path) -> None:
    script = tmp_path / "slow_mcp.py"
    script.write_text(
        FAKE_STDIO.replace("time.sleep(2)", "time.sleep(5)"),
        encoding="utf-8",
    )
    registry = reg.parse_registry({"servers": [{
        "id": "slow", "description": "Servidor lento",
        "transport": {"type": "stdio", "command": sys.executable, "args": [str(script)]},
    }]}, reg.ProxyConfig(idle_timeout_s=10, call_timeout_s=1))
    mcp = pool.MCPPool(registry, environ={"PATH": "/usr/bin"})
    try:
        pid = mcp.call_tool("slow", "echo", {})["pid"]
        start = time.monotonic()
        with pytest.raises(pool.PoolError, match="no respondió"):
            mcp.call_tool("slow", "slow", {})
        elapsed = time.monotonic() - start
        assert elapsed < 2.5
        assert not mcp.is_connected("slow")
        assert mcp.call_tool("slow", "echo", {})["pid"] != pid
    finally:
        mcp.close_all()


@pytest.mark.skipif(sys.platform == "win32", reason="SIGTERM ignore is POSIX-specific")
def test_stdio_close_kills_and_reaps_child_ignoring_sigterm(tmp_path: Path) -> None:
    script = tmp_path / "ignore_sigterm_mcp.py"
    script.write_text(
        "import json, signal, sys, time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "msg = json.loads(sys.stdin.readline())\n"
        "sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'id': msg['id'], "
        "'result': {'protocolVersion': '2025-06-18'}}) + '\\n')\n"
        "sys.stdout.flush()\n"
        "time.sleep(30)\n",
        encoding="utf-8",
    )
    client = pool.StdioClient(reg.Transport(kind="stdio", command=sys.executable, args=(str(script),)), 2.0)
    client.start()
    proc = client._proc
    reader = client._reader
    assert proc is not None
    assert reader is not None
    start = time.monotonic()
    client.close()
    elapsed = time.monotonic() - start
    assert elapsed < 4.5
    assert proc.poll() is not None
    assert not reader.is_alive()


def test_pool_closes_clients_outside_slot_lock() -> None:
    lock_states: List[bool] = []
    clock = [0.0]

    class _LockCheckClient:
        def __init__(self, transport: reg.Transport, timeout_s: float) -> None:
            self.fail_request = False

        def start(self) -> None:
            return

        def request(self, method: str, params: Mapping[str, Any]) -> Dict[str, Any]:
            if self.fail_request:
                raise pool.PoolError("fallo simulado")
            return {"ok": True}

        def close(self) -> None:
            lock_states.append(slot_ref[0].lock.locked())

    registry = reg.parse_registry({"servers": [{
        "id": "s", "description": "d", "transport": {"type": "stdio", "command": "ok"},
    }]}, reg.ProxyConfig(idle_timeout_s=10))
    mcp = pool.MCPPool(registry, environ={}, factory=_LockCheckClient, clock=lambda: clock[0])

    # _release on PoolError
    mcp.call_tool("s", "t", {})
    slot_ref = [mcp._slots["s"]]
    assert isinstance(slot_ref[0].client, _LockCheckClient)
    slot_ref[0].client.fail_request = True
    with pytest.raises(pool.PoolError):
        mcp.call_tool("s", "t", {})

    # close_idle
    mcp.call_tool("s", "t", {})
    slot_ref[0] = mcp._slots["s"]
    clock[0] = 20.0
    assert mcp.close_idle() == 1

    # close_all
    mcp.call_tool("s", "t", {})
    slot_ref[0] = mcp._slots["s"]
    mcp.close_all()

    assert lock_states == [False, False, False]


# --- pool con cliente simulado -------------------------------------------------

class _FakeClient:
    started: List["_FakeClient"] = []

    def __init__(self, transport: reg.Transport, timeout_s: float) -> None:
        self.transport = transport
        self.closed = False
        self.fail_start = transport.command == "boom"

    def start(self) -> None:
        time.sleep(0.05)
        type(self).started.append(self)
        if self.fail_start:
            raise pool.PoolError("arranque fallido")

    def request(self, method: str, params: Mapping[str, Any]) -> Dict[str, Any]:
        time.sleep(0.01)
        return {"method": method}

    def close(self) -> None:
        self.closed = True


def _fake_pool(clock: List[float], command: str = "ok") -> pool.MCPPool:
    _FakeClient.started = []
    registry = reg.parse_registry({"servers": [{
        "id": "s", "description": "d", "transport": {"type": "stdio", "command": command}}]},
        reg.ProxyConfig(idle_timeout_s=60))
    return pool.MCPPool(registry, environ={}, factory=_FakeClient, clock=lambda: clock[0])


def test_simultaneous_calls_share_one_connection() -> None:
    mcp = _fake_pool([0.0])
    threads = [threading.Thread(target=mcp.call_tool, args=("s", "t", {})) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(_FakeClient.started) == 1


def test_failed_start_is_discarded_cleanly() -> None:
    mcp = _fake_pool([0.0], command="boom")
    with pytest.raises(pool.PoolError):
        mcp.call_tool("s", "t", {})
    assert _FakeClient.started[0].closed
    assert not mcp.is_connected("s")


def test_idle_connections_close_but_not_in_flight() -> None:
    clock = [0.0]
    mcp = _fake_pool(clock)
    mcp.call_tool("s", "t", {})
    clock[0] = 59.0
    assert mcp.close_idle() == 0
    slot = mcp._slots["s"]
    slot.in_flight = 1
    clock[0] = 120.0
    assert mcp.close_idle() == 0
    slot.in_flight = 0
    assert mcp.close_idle() == 1
    assert not mcp.is_connected("s")
    assert _FakeClient.started[0].closed


def test_close_all() -> None:
    mcp = _fake_pool([0.0])
    mcp.call_tool("s", "t", {})
    mcp.close_all()
    assert _FakeClient.started[0].closed
    assert not mcp.is_connected("s")


def test_default_factory_picks_client_by_transport() -> None:
    assert isinstance(pool.default_factory(reg.Transport(kind="stdio", command="x"), 1), pool.StdioClient)
    assert isinstance(pool.default_factory(reg.Transport(kind="http", url="http://h/x"), 1), pool.HttpClient)


# --- http ------------------------------------------------------------------------

class _McpHandler(BaseHTTPRequestHandler):
    seen: List[Dict[str, Any]] = []
    mode = "json"

    def log_message(self, *_args: Any) -> None:
        return

    def do_POST(self) -> None:  # noqa: N802 - API de http.server
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        type(self).seen.append({"body": body, "headers": {k.lower(): v for k, v in self.headers.items()}})
        if "id" not in body:
            self.send_response(202)
            self.end_headers()
            return
        reply = self._reply(body)
        if type(self).mode == "sse" and body["method"] != "initialize":
            payload = (": comentario\n\ndata: {roto}\n\n"
                       f"data: {json.dumps({'jsonrpc': '2.0', 'method': 'x'})}\n\n"
                       f"data: {json.dumps(reply)}\n\n").encode()
            content_type = "text/event-stream"
        elif type(self).mode == "text":
            payload, content_type = b"no json", "text/plain"
        elif type(self).mode == "other-id":
            payload, content_type = json.dumps({**reply, "id": 999}).encode(), "application/json"
        else:
            payload, content_type = json.dumps(reply).encode(), "application/json"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        if body["method"] == "initialize":
            self.send_header("Mcp-Session-Id", "sess-1")
        self.end_headers()
        self.wfile.write(payload)

    @staticmethod
    def _reply(body: Mapping[str, Any]) -> Dict[str, Any]:
        if body["method"] == "initialize":
            return {"jsonrpc": "2.0", "id": body["id"], "result": {"protocolVersion": "2025-03-26"}}
        return {"jsonrpc": "2.0", "id": body["id"], "result": {"tools": [{"name": "remote"}]}}


@pytest.fixture()
def http_setup() -> Iterator[Any]:
    handler = type("H", (_McpHandler,), {"seen": [], "mode": "json"})
    server = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    registry = reg.parse_registry({"servers": [{
        "id": "remote", "description": "d",
        "transport": {"type": "http", "url": f"http://127.0.0.1:{server.server_port}/mcp",
                      "headers": {"Authorization": "Bearer ${AECB_REMOTE_TOKEN}"}}}]})
    yield registry, handler
    server.shutdown()


def test_http_handshake_session_and_headers(http_setup: Any) -> None:
    http_registry, handler = http_setup
    mcp = pool.MCPPool(http_registry, environ={"AECB_REMOTE_TOKEN": "tok"})
    assert [t["name"] for t in mcp.list_tools("remote")] == ["remote"]
    seen = handler.seen
    assert [s["body"].get("method") for s in seen] == ["initialize", "notifications/initialized", "tools/list"]
    last = seen[-1]["headers"]
    assert last["authorization"] == "Bearer tok"
    assert last["mcp-session-id"] == "sess-1"
    assert last["mcp-protocol-version"] == "2025-03-26"
    assert "text/event-stream" in last["accept"]
    mcp.close_all()


def test_http_sse_response(http_setup: Any) -> None:
    http_registry, handler = http_setup
    handler.mode = "sse"
    mcp = pool.MCPPool(http_registry, environ={"AECB_REMOTE_TOKEN": "tok"})
    assert mcp.call_tool("remote", "remote", {}) == {"tools": [{"name": "remote"}]}


@pytest.mark.parametrize("mode, message", [("text", "no es JSON"), ("other-id", "no devolvió")])
def test_http_bad_replies(http_setup: Any, mode: str, message: str) -> None:
    http_registry, handler = http_setup
    mcp = pool.MCPPool(http_registry, environ={"AECB_REMOTE_TOKEN": "tok"})
    mcp.list_tools("remote")
    handler.mode = mode
    with pytest.raises(pool.PoolError, match=message):
        mcp.call_tool("remote", "remote", {})
    assert not mcp.is_connected("remote")


def test_http_unreachable_is_pool_error() -> None:
    registry = reg.parse_registry({"servers": [{
        "id": "r", "description": "d", "transport": {"type": "http", "url": "http://127.0.0.1:9/mcp"}}]})
    with pytest.raises(pool.PoolError, match="no responde"):
        pool.MCPPool(registry, environ={}).call_tool("r", "x", {})
