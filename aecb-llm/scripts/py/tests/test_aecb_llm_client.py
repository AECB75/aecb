#!/usr/bin/env python3
"""Pruebas del cliente compatible con OpenAI de llm (RF-01; CA-01 a CA-04)."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sys
import threading
from typing import Any
from collections.abc import Iterator

import pytest

_PY_DIR = Path(__file__).resolve().parent.parent
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import aecb_llm_client as client  # noqa: E402
import aecb_llm_http as http  # noqa: E402

MODEL = "fake-model:1b"
TOKEN_ENV = "AECB_LLM_TOKEN"
TOKEN = "tok-123"


class _FakeOpenAI(BaseHTTPRequestHandler):
    requests: list[dict[str, Any]] = []
    reply: dict[str, Any] = {}

    def log_message(self, *_args: Any) -> None:
        return

    def _send(self, payload: Any) -> None:
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - API de http.server
        type(self).requests.append({"path": self.path, "auth": self.headers.get("Authorization")})
        self._send({"object": "list", "data": [{"id": MODEL}, {"id": "other:7b"}, {"bad": 1}]})

    def do_POST(self) -> None:  # noqa: N802 - API de http.server
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length))
        type(self).requests.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
        self._send(type(self).reply)


@pytest.fixture()
def fake() -> Iterator[tuple[str, type]]:
    handler = type("Handler", (_FakeOpenAI,), {
        "requests": [],
        "reply": {
            "choices": [{"message": {"role": "assistant", "content": "  hola  "}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 3},
        },
    })
    server = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1", handler
    server.shutdown()


def _client(url: str, **kwargs: Any) -> client.LLMClient:
    return client.LLMClient(client.ClientConfig(url=url, **kwargs))


def test_list_models_reads_openai_data(fake: tuple[str, type]) -> None:
    url, handler = fake
    assert _client(url).list_models(1.0) == [MODEL, "other:7b"]
    assert handler.requests[-1]["path"] == "/v1/models"


def test_chat_text_payload_is_plain_openai(fake: tuple[str, type]) -> None:
    url, handler = fake
    result = _client(url).chat(MODEL, "sys", "user", json_format=False, timeout=2.0)
    body = handler.requests[-1]["body"]
    assert handler.requests[-1]["path"] == "/v1/chat/completions"
    assert body["model"] == MODEL
    assert body["stream"] is False
    assert body["messages"] == [{"role": "system", "content": "sys"}, {"role": "user", "content": "user"}]
    for ollama_only in ("think", "options", "format", "keep_alive"):
        assert ollama_only not in body
    assert "response_format" not in body
    assert result.content == "hola"


def test_chat_json_sends_response_format(fake: tuple[str, type]) -> None:
    url, handler = fake
    _client(url).chat(MODEL, "sys", "user", json_format=True, timeout=2.0)
    assert handler.requests[-1]["body"]["response_format"] == {"type": "json_object"}


def test_reasoning_effort_sent_when_configured(fake: tuple[str, type]) -> None:
    url, handler = fake
    _client(url, reasoning_effort="none").chat(MODEL, "s", "u", json_format=False, timeout=2.0)
    assert handler.requests[-1]["body"]["reasoning_effort"] == "none"


def test_reasoning_effort_omitted_when_empty(fake: tuple[str, type]) -> None:
    url, handler = fake
    _client(url, reasoning_effort="").chat(MODEL, "s", "u", json_format=False, timeout=2.0)
    assert "reasoning_effort" not in handler.requests[-1]["body"]


def test_usage_is_normalized(fake: tuple[str, type]) -> None:
    url, _ = fake
    result = _client(url).chat(MODEL, "s", "u", json_format=False, timeout=2.0)
    assert result.prompt_tokens == 12
    assert result.completion_tokens == 3
    assert result.duration_ms >= 0
    assert result.raw["usage"]["completion_tokens"] == 3
    assert result.tokens_per_second() >= 0.0


def test_missing_usage_gives_none(fake: tuple[str, type]) -> None:
    url, handler = fake
    handler.reply = {"choices": [{"message": {"content": "x"}}]}
    result = _client(url).chat(MODEL, "s", "u", json_format=False, timeout=2.0)
    assert result.prompt_tokens is None
    assert result.completion_tokens is None
    assert result.tokens_per_second() == 0.0


def test_reply_without_choices_is_error(fake: tuple[str, type]) -> None:
    url, handler = fake
    handler.reply = {"error": "nope"}
    with pytest.raises(http.HttpError):
        _client(url).chat(MODEL, "s", "u", json_format=False, timeout=2.0)


def test_bearer_from_token_env(fake: tuple[str, type]) -> None:
    url, handler = fake
    cli = _client(url, token_env=TOKEN_ENV, environ={TOKEN_ENV: TOKEN})
    cli.list_models(1.0)
    cli.chat(MODEL, "s", "u", json_format=False, timeout=2.0)
    assert {r["auth"] for r in handler.requests} == {f"Bearer {TOKEN}"}
    assert TOKEN not in repr(cli)
    assert TOKEN not in repr(cli.config)


def test_declared_but_missing_token_makes_no_request(fake: tuple[str, type]) -> None:
    url, handler = fake
    cli = _client(url, token_env=TOKEN_ENV, environ={})
    assert cli.unavailable_reason()
    with pytest.raises(http.HttpError):
        cli.list_models(1.0)
    assert handler.requests == []


def test_unavailable_reason_empty_when_ready(fake: tuple[str, type]) -> None:
    url, _ = fake
    assert _client(url).unavailable_reason() == ""


def test_bad_url_is_unavailable() -> None:
    assert _client("ftp://x/v1").unavailable_reason()


def test_trailing_slash_is_tolerated(fake: tuple[str, type]) -> None:
    url, handler = fake
    _client(url + "/").list_models(1.0)
    assert handler.requests[-1]["path"] == "/v1/models"


def test_non_numeric_usage_is_none(fake: tuple[str, type]) -> None:
    url, handler = fake
    handler.reply = {"choices": [{"message": {"content": "x"}}], "usage": {"prompt_tokens": "n/a"}}
    assert _client(url).chat(MODEL, "s", "u", json_format=False, timeout=2.0).prompt_tokens is None


def test_models_without_data_list_is_empty(fake: tuple[str, type]) -> None:
    url, handler = fake
    cli = _client(url)
    handler.do_GET = lambda self: self._send({"models": []})  # type: ignore[assignment]
    assert cli.list_models(1.0) == []
