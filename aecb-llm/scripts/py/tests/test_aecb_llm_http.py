#!/usr/bin/env python3
"""Pruebas del transporte HTTP único de llm (RF-02, RF-18; CA-03, CA-05, CA-24)."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import socketserver
import sys
import threading
from typing import Any
from collections.abc import Iterator

import pytest

_PY_DIR = Path(__file__).resolve().parent.parent
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import aecb_llm_http as http  # noqa: E402

TOKEN = "s3cret-value"
TOKEN_ENV = "AECB_LLM_TOKEN"


class _Recorder(BaseHTTPRequestHandler):
    seen: list[dict[str, Any]] = []
    redirect_to = ""

    def log_message(self, *_args: Any) -> None:
        return

    def _record(self, body: bytes) -> None:
        type(self).seen.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})

    def do_GET(self) -> None:  # noqa: N802 - API de http.server
        self._record(b"")
        if self.path.startswith("/redirect") and type(self).redirect_to:
            self.send_response(302)
            self.send_header("Location", type(self).redirect_to)
            self.end_headers()
            return
        if self.path.startswith("/text"):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"not json")
            return
        if self.path.startswith("/fail"):
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b"boom " + TOKEN.encode())
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"ok": true}')

    def do_POST(self) -> None:  # noqa: N802 - API de http.server
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length)
        self._record(body)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"echo": json.loads(body)}).encode())


class _FastHTTPServer(HTTPServer):
    """Evita socket.getfqdn() en server_bind() (bloqueo DNS ~5 s en Windows con 127.0.0.2)."""

    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = host
        self.server_port = port


def _serve(host: str) -> tuple[HTTPServer, type]:
    handler = type("Handler", (_Recorder,), {"seen": [], "redirect_to": ""})
    server = _FastHTTPServer((host, 0), handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    return server, handler


@pytest.fixture()
def servers() -> Iterator[tuple[str, type, str, type]]:
    first, first_handler = _serve("127.0.0.1")
    second, second_handler = _serve("127.0.0.2")
    yield (f"http://127.0.0.1:{first.server_port}", first_handler,
           f"http://127.0.0.2:{second.server_port}", second_handler)
    first.shutdown()
    first.server_close()
    second.shutdown()
    second.server_close()


def test_url_problem_accepts_http_and_https_with_host() -> None:
    assert http.url_problem("http://localhost:11434/v1") == ""
    assert http.url_problem("https://llm-gateway.example/v1") == ""


@pytest.mark.parametrize("url", ["ftp://host/v1", "file:///etc/passwd", "http:///v1", "localhost:11434", ""])
def test_url_problem_rejects_bad_schemes_and_missing_host(url: str) -> None:
    assert http.url_problem(url)


def test_url_problem_rejects_embedded_credentials() -> None:
    assert "credenciales" in http.url_problem("https://user:pass@host/v1")


def test_auth_headers_empty_without_token_env() -> None:
    assert http.auth_headers("", {}) == {}


def test_auth_headers_reads_token_from_named_variable() -> None:
    assert http.auth_headers(TOKEN_ENV, {TOKEN_ENV: TOKEN}) == {"Authorization": f"Bearer {TOKEN}"}


@pytest.mark.parametrize("name", ["GITHUB_TOKEN", "HOME", "aecb_llm_token", "AECB-LLM", "sk-abc123"])
def test_auth_headers_requires_aecb_prefix(name: str) -> None:
    with pytest.raises(http.HttpError) as exc:
        http.auth_headers(name, {name: TOKEN})
    assert TOKEN not in str(exc.value)


def test_auth_headers_missing_variable_is_error_without_value() -> None:
    with pytest.raises(http.HttpError) as exc:
        http.auth_headers(TOKEN_ENV, {})
    assert TOKEN_ENV in str(exc.value)


def test_token_env_problem_reports_invalid_and_missing() -> None:
    assert http.token_env_problem("", {}) == ""
    assert http.token_env_problem(TOKEN_ENV, {TOKEN_ENV: TOKEN}) == ""
    assert http.token_env_problem("GITHUB_TOKEN", {"GITHUB_TOKEN": TOKEN})
    assert http.token_env_problem(TOKEN_ENV, {})


def test_ssl_context_none_without_bundle() -> None:
    assert http.ssl_context("") is None


def test_ssl_context_bad_bundle_is_error(tmp_path: Path) -> None:
    with pytest.raises(http.HttpError):
        http.ssl_context(str(tmp_path / "missing.pem"))


def test_get_json_sends_bearer(servers: tuple[str, type, str, type]) -> None:
    base, handler, _, _ = servers
    data = http.request_json(f"{base}/models", None, 2.0, token_env=TOKEN_ENV, environ={TOKEN_ENV: TOKEN})
    assert data == {"ok": True}
    assert handler.seen[-1]["auth"] == f"Bearer {TOKEN}"


def test_post_json_round_trip(servers: tuple[str, type, str, type]) -> None:
    base, handler, _, _ = servers
    data = http.request_json(f"{base}/chat/completions", {"a": 1}, 2.0)
    assert data == {"echo": {"a": 1}}
    assert handler.seen[-1]["auth"] is None


def test_redirect_with_authorization_is_not_followed(servers: tuple[str, type, str, type]) -> None:
    base, handler, other, other_handler = servers
    handler.redirect_to = f"{other}/models"
    with pytest.raises(http.HttpError) as exc:
        http.request_json(f"{base}/redirect", None, 2.0, token_env=TOKEN_ENV, environ={TOKEN_ENV: TOKEN})
    assert "redirección" in str(exc.value)
    assert other_handler.seen == []
    assert TOKEN not in str(exc.value)


def test_redirect_without_authorization_is_also_an_error(servers: tuple[str, type, str, type]) -> None:
    base, handler, other, other_handler = servers
    handler.redirect_to = f"{other}/models"
    with pytest.raises(http.HttpError):
        http.request_json(f"{base}/redirect", None, 2.0)
    assert other_handler.seen == []


def test_http_error_message_has_code_but_no_body(servers: tuple[str, type, str, type]) -> None:
    base, _, _, _ = servers
    with pytest.raises(http.HttpError) as exc:
        http.request_json(f"{base}/fail", None, 2.0, token_env=TOKEN_ENV, environ={TOKEN_ENV: TOKEN})
    assert "500" in str(exc.value)
    assert TOKEN not in str(exc.value)


def test_unreachable_host_is_controlled_error() -> None:
    with pytest.raises(http.HttpError):
        http.request_json("http://127.0.0.1:9/models", None, 0.5)


def test_invalid_url_is_rejected_before_any_request() -> None:
    with pytest.raises(http.HttpError):
        http.request_json("file:///etc/passwd", None, 0.5)


def test_safe_url_strips_path_query_and_credentials() -> None:
    assert http.safe_url("https://u:p@host.example:8443/v1/models?x=1") == "https://host.example:8443"


def test_non_json_reply_is_controlled_error(servers: tuple[str, type, str, type]) -> None:
    base, _, _, _ = servers
    with pytest.raises(http.HttpError) as exc:
        http.request_json(f"{base}/text", None, 2.0)
    assert "JSON" in str(exc.value)


def test_ssl_context_with_system_bundle() -> None:
    import ssl
    cafile = ssl.get_default_verify_paths().cafile
    if not cafile:
        pytest.skip("Sin bundle de CA del sistema en esta máquina.")
    assert http.ssl_context(cafile) is not None


def test_request_with_ca_bundle_still_works_over_http(servers: tuple[str, type, str, type]) -> None:
    import ssl
    cafile = ssl.get_default_verify_paths().cafile
    if not cafile:
        pytest.skip("Sin bundle de CA del sistema en esta máquina.")
    base, _, _, _ = servers
    assert http.request_json(f"{base}/models", None, 2.0, ca_bundle=cafile) == {"ok": True}


def test_request_sends_extra_headers_and_returns_response_headers(servers) -> None:
    first_url, first_handler, _, _ = servers
    response = http.request(f"{first_url}/ok", {"a": 1}, timeout=2,
                            headers={"Authorization": "Bearer x", "Accept": "application/json"})
    assert response.content_type == "application/json"
    assert response.headers["content-type"].startswith("application/json")
    assert json.loads(response.body) == {"echo": {"a": 1}}
    assert first_handler.seen[-1]["auth"] == "Bearer x"


def test_request_extra_header_does_not_follow_redirect(servers) -> None:
    first_url, first_handler, second_url, second_handler = servers
    first_handler.redirect_to = f"{second_url}/stolen"
    with pytest.raises(http.HttpError, match="redirecci"):
        http.request(f"{first_url}/redirect", None, timeout=2, headers={"Authorization": "Bearer x"})
    assert second_handler.seen == []


def test_request_rejects_invalid_header_values(servers) -> None:
    first_url, _, _, _ = servers
    with pytest.raises(http.HttpError) as exc:
        http.request(f"{first_url}/ok", None, timeout=2, headers={"X-Bad": "a\r\nInjected: 1"})
    assert "Injected" not in str(exc.value)


def test_request_rejects_bad_url() -> None:
    with pytest.raises(http.HttpError):
        http.request("ftp://x/y", None, timeout=1)
