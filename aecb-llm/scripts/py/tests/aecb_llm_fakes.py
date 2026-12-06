#!/usr/bin/env python3
"""Endpoint compatible con OpenAI simulado y repo de prueba para los tests de llm."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple

MODEL = "fake-model:1b"
CODE_MODEL = "fake-coder:1b"


class FakeOpenAI(BaseHTTPRequestHandler):
    """``GET /v1/models`` y ``POST /v1/chat/completions``. ``reply`` decide el contenido."""

    requests: List[Dict[str, Any]] = []
    models: List[str] = [MODEL, CODE_MODEL]
    reply: Optional[Callable[[Dict[str, Any]], str]] = None
    usage = True

    def log_message(self, *_args: Any) -> None:
        return

    def _send(self, payload: Dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - API de http.server
        type(self).requests.append({"path": self.path, "auth": self.headers.get("Authorization")})
        self._send({"object": "list", "data": [{"id": m} for m in type(self).models]})

    def do_POST(self) -> None:  # noqa: N802 - API de http.server
        payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        payload["_path"] = self.path
        payload["_auth"] = self.headers.get("Authorization")
        type(self).requests.append(payload)
        reply = type(self).reply
        if reply is not None:
            content = reply(payload)
        else:
            user = payload["messages"][1]["content"]
            json_mode = payload.get("response_format", {}).get("type") == "json_object"
            content = json.dumps({"ok": len(user)}) if json_mode else f"OK:{len(user)}"
        body: Dict[str, Any] = {"choices": [{"message": {"role": "assistant", "content": content}}]}
        if type(self).usage:
            body["usage"] = {"prompt_tokens": 11, "completion_tokens": 7}
        self._send(body)


def start_fake() -> Tuple[HTTPServer, type, str]:
    handler = type("Fake", (FakeOpenAI,), {"requests": [], "models": [MODEL, CODE_MODEL], "reply": None,
                                           "usage": True})
    server = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    return server, handler, f"http://127.0.0.1:{server.server_port}/v1"


def make_repo(tmp_path: Path, project: Optional[Dict[str, Any]] = None, env: Optional[Dict[str, Any]] = None
              ) -> Tuple[Path, Dict[str, str]]:
    """Repo git vacío con capa de proyecto y de entorno. Devuelve (raíz, entorno)."""
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    if project is not None:
        (repo / ".governance").mkdir()
        (repo / ".governance" / "aecb.json").write_text(json.dumps(project), encoding="utf-8")
    env_dir = tmp_path / "envrepo"
    (env_dir / "aecb").mkdir(parents=True)
    (env_dir / "aecb" / "env.json").write_text(json.dumps(env or {}), encoding="utf-8")
    return repo, {"AECB_ENV_DIR": str(env_dir), "PATH": "/usr/bin"}
