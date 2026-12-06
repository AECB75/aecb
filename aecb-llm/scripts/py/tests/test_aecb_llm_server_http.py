#!/usr/bin/env python3
"""Pruebas del conector remoto HTTP de llm (RF-16; CA-17, CA-18, CA-19)."""

from __future__ import annotations

import json
from pathlib import Path
import socket
import sys
import threading
from typing import Any, Dict, Iterator, Optional, Tuple
import urllib.error
import urllib.request

import pytest

_PY_DIR = Path(__file__).resolve().parent.parent
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

from aecb_llm_fakes import MODEL, make_repo, start_fake  # noqa: E402
import aecb_llm_mcp as mcp  # noqa: E402
import aecb_llm_server_http as remote  # noqa: E402
import aecb_llm_tools as tools  # noqa: E402

TOKEN_ENV = "AECB_LLM_SERVER_TOKEN"
TOKEN = "t0k-remoto"
ORIGIN = "https://ide.example"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _post(url: str, payload: Any, headers: Optional[Dict[str, str]] = None, raw: Optional[bytes] = None,
          method: str = "POST") -> Tuple[int, Any]:
    body = raw if raw is not None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=body if method == "POST" else None, method=method)
    request.add_header("Content-Type", "application/json")
    for key, value in (headers or {}).items():
        request.add_header(key, value)
    try:
        with urllib.request.urlopen(request, timeout=5) as resp:  # noqa: S310 - servidor local de prueba
            text = resp.read().decode("utf-8")
            return resp.status, json.loads(text) if text else None
    except urllib.error.HTTPError as exc:
        text = exc.read().decode("utf-8")
        return exc.code, json.loads(text) if text else None


AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture()
def running(tmp_path: Path) -> Iterator[Tuple[str, Path, Dict[str, str]]]:
    fake_server, _handler, llm_url = start_fake()
    port = _free_port()
    repo, environ = make_repo(tmp_path, None, {"llm": {"url": llm_url, "tool": MODEL, "server": {
        "transport": "http", "port": port, "token_env": TOKEN_ENV, "rate_per_min": 50,
        "allowed_origins": [ORIGIN], "tokens": [{"token_env": "AECB_LLM_SERVER_TOKEN_RO", "role": "lectura"}]}}})
    environ = {**environ, TOKEN_ENV: TOKEN, "AECB_LLM_SERVER_TOKEN_RO": "otro"}
    (repo / "secreto.txt").write_text("no debe leerse", encoding="utf-8")
    server = mcp.serve_http(environ, repo)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    yield f"http://127.0.0.1:{port}/mcp", repo, environ
    server.shutdown()
    server.server_close()
    fake_server.shutdown()


def _rpc(method: str, params: Optional[Dict[str, Any]] = None, msg_id: Any = 1) -> Dict[str, Any]:
    message: Dict[str, Any] = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if msg_id is not None:
        message["id"] = msg_id
    return message


def test_requests_need_bearer_host_and_origin(running) -> None:
    url, _repo, _env = running
    assert _post(url, _rpc("ping"))[0] == 401
    assert _post(url, _rpc("ping"), {"Authorization": "Bearer malo"})[0] == 401
    assert _post(url, _rpc("ping"), {**AUTH, "Origin": "https://evil.example"})[0] == 403
    assert _post(url, _rpc("ping"), {**AUTH, "Host": "evil.example"})[0] == 403
    assert _post(url, _rpc("ping"), {**AUTH, "Origin": ORIGIN}) == (200, {"jsonrpc": "2.0", "id": 1, "result": {}})
    assert _post(url.replace("/mcp", "/otra"), _rpc("ping"), AUTH)[0] == 404
    assert _post(url, None, AUTH, method="GET")[0] == 405


def test_tools_list_matches_stdio_and_paths_are_rejected(running) -> None:
    url, _repo, _env = running
    status, body = _post(url, _rpc("tools/list"), AUTH)
    assert status == 200 and body["result"]["tools"] == tools.definitions()
    args = {"task": "summarize", "paths": ["secreto.txt"]}
    status, body = _post(url, _rpc("tools/call", {"name": tools.LLM_RUN, "arguments": args}), AUTH)
    payload = json.loads(body["result"]["content"][0]["text"])
    assert status == 200 and body["result"]["isError"] is True and "remoto" in payload["error"]
    args = {"task": "summarize", "text": "hola"}
    status, body = _post(url, _rpc("tools/call", {"name": tools.LLM_RUN, "arguments": args}), AUTH)
    assert json.loads(body["result"]["content"][0]["text"])["untrusted"] is True


def test_notifications_bad_json_and_metrics_have_no_content(running) -> None:
    url, repo, _env = running
    assert _post(url, _rpc("notifications/initialized", msg_id=None), AUTH) == (202, None)
    status, body = _post(url, None, AUTH, raw=b"[1, 2]")
    assert status == 400 and body["error"]["code"] == -32600
    assert _post(url, None, AUTH, raw=b"{roto")[0] == 400
    _post(url, _rpc("tools/call", {"name": tools.LLM_RUN, "arguments": {"task": "summarize", "text": "PROMPT-X"}}),
          AUTH)
    metrics = (repo / ".git" / "aecb-llm" / remote.METRICS_FILE).read_text(encoding="utf-8")
    assert "PROMPT-X" not in metrics and TOKEN not in metrics
    rows = [json.loads(line) for line in metrics.splitlines()]
    assert {"status", "role", "method", "tool", "duration_ms", "request_bytes", "response_bytes"} <= set(rows[-1])


def test_size_and_rate_limits() -> None:
    conf = remote.ServerConfig(tokens=(remote.Token(TOKEN_ENV, "r"),), max_request_bytes=10, rate_per_min=2)
    now = [0.0]
    gate = remote.Gate(conf, {TOKEN_ENV: TOKEN}, clock=lambda: now[0])
    headers = {"Host": "127.0.0.1:1", **AUTH}
    assert gate.check(headers, 11).status == 413
    assert gate.check(headers, 1) == remote.Verdict(role="r", token=TOKEN_ENV)
    assert gate.check(headers, 1).status == 0
    assert gate.check(headers, 1).status == 429
    now[0] = 61.0
    assert gate.check(headers, 1).status == 0


def test_config_problems_block_unsafe_start(tmp_path: Path) -> None:
    env = {TOKEN_ENV: TOKEN}
    assert remote.config_problems(remote.ServerConfig(), env)[0].startswith("Falta llm.server.token_env")
    with pytest.raises(ValueError, match="token_env"):
        remote.build_http_server(remote.ServerConfig(), env, lambda _role: None)
    token = (remote.Token(TOKEN_ENV),)
    assert remote.config_problems(remote.ServerConfig(tokens=token), env) == []
    assert remote.config_problems(remote.ServerConfig(tokens=(remote.Token("HOME"),)), env)
    assert remote.config_problems(remote.ServerConfig(tokens=(remote.Token("AECB_NOPE"),)), env)
    exposed = remote.ServerConfig(tokens=token, bind="0.0.0.0")
    assert "tls_cert" in remote.config_problems(exposed, env)[0]
    assert remote.config_problems(remote.ServerConfig(tokens=token, bind="0.0.0.0", behind_proxy=True), env) == []
    missing = remote.ServerConfig(tokens=token, bind="0.0.0.0", tls_cert=str(tmp_path / "c"), tls_key=str(tmp_path / "k"))
    assert len(remote.config_problems(missing, env)) == 2
    assert remote.is_loopback("::1") and not remote.is_loopback("10.0.0.1") and not remote.is_loopback("host")


def test_load_config_reads_only_env_layer(tmp_path: Path) -> None:
    repo, environ = make_repo(tmp_path, {"llm": {"server": {"transport": "http", "bind": "0.0.0.0"}}},
                              {"llm": {"server": {"port": "x", "max_request_bytes": -1, "path": "api/",
                                                  "allowed_origins": [ORIGIN + "/", ""], "behind_proxy": "yes"}}})
    conf = remote.load_config(environ)
    assert conf.transport == remote.TRANSPORT_STDIO and conf.bind == remote.DEFAULT_BIND
    assert conf.port == remote.DEFAULT_PORT and conf.max_request_bytes == remote.DEFAULT_MAX_REQUEST_BYTES
    assert conf.path == "/api" and conf.allowed_origins == (ORIGIN,) and conf.behind_proxy is False
    assert repo.is_dir()


def test_server_with_role_keeps_toolsets() -> None:
    base = mcp.Server([(tools.definitions(), tools.CoreTools())], "defecto")
    assert base.with_role("lectura").role == "lectura"
    assert base.with_role("").role == "defecto"
    assert base.with_role("x").tool_definitions() == base.tool_definitions()


def test_bad_content_length_is_rejected() -> None:
    assert remote._content_length("x") == -1
    assert remote._content_length("-3") == -1
    assert remote._content_length(None) == 0
    assert remote._content_length("12") == 12
