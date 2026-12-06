#!/usr/bin/env python3
"""
Conector remoto de llm: MCP *Streamable HTTP* sin sesión (aecb_llm_server_http.py, RF-16).

El mismo ``Server`` de ``aecb_llm_mcp.py`` detrás de ``http.server`` (solo stdlib):

- ``llm.server.*`` solo se lee de la capa de entorno (``env.json``).
- Bearer obligatorio: ``llm.server.token_env`` y/o ``llm.server.tokens: [{token_env, role}]``
  (variables ``AECB_*``). Sin ningún token válido, no arranca (CA-17).
- ``127.0.0.1`` por defecto; otra dirección exige TLS (``tls_cert``/``tls_key``) o
  ``behind_proxy: true`` (CA-19).
- ``Host`` y ``Origin`` contra ``allowed_origins`` (contra *DNS rebinding*).
- Límites por token: ``max_request_bytes`` (256 KB) y ``rate_per_min`` (60).
- ``llm_run`` sin ``paths`` (CA-18); el esquema de ``tools/list`` es el mismo que en ``stdio``.
- Métricas sin contenido en ``<estado>/server-metrics.jsonl``: rol, método, herramienta,
  duración, tamaños y estado. Nunca prompts ni resultados.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
from pathlib import Path
import ssl
import sys
import threading
import time
from typing import Any, Callable, Deque, Dict, List, Mapping, Optional, Tuple
import urllib.parse

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_llm_env  # noqa: E402
import aecb_llm_http as http  # noqa: E402

TRANSPORT_STDIO = "stdio"
TRANSPORT_HTTP = "http"
DEFAULT_BIND = "127.0.0.1"
DEFAULT_PORT = 8765
DEFAULT_PATH = "/mcp"
DEFAULT_MAX_REQUEST_BYTES = 256 * 1024
DEFAULT_RATE_PER_MIN = 60
METRICS_FILE = "server-metrics.jsonl"
LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
JSON_TYPE = "application/json"
BEARER = "bearer "
K_SERVER = "server"
K_ERROR = "error"
K_TOKEN_ENV = "token_env"
H_LENGTH = "Content-Length"
WINDOW_S = 60.0


@dataclass(frozen=True)
class Token:
    env: str
    role: str = ""


@dataclass(frozen=True)
class ServerConfig:
    transport: str = TRANSPORT_STDIO
    bind: str = DEFAULT_BIND
    port: int = DEFAULT_PORT
    path: str = DEFAULT_PATH
    tls_cert: str = ""
    tls_key: str = ""
    behind_proxy: bool = False
    tokens: Tuple[Token, ...] = ()
    allowed_origins: Tuple[str, ...] = ()
    max_request_bytes: int = DEFAULT_MAX_REQUEST_BYTES
    rate_per_min: int = DEFAULT_RATE_PER_MIN

    @property
    def tls(self) -> bool:
        return bool(self.tls_cert and self.tls_key)


def _positive(value: Any, default: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if number > 0 else default


def _tokens(raw: Mapping[str, Any]) -> Tuple[Token, ...]:
    found: List[Token] = []
    for item in [raw, *(raw.get("tokens") or [])]:
        if isinstance(item, Mapping) and str(item.get(K_TOKEN_ENV) or "").strip():
            found.append(Token(str(item[K_TOKEN_ENV]).strip(), str(item.get("role") or "")))
    return tuple(found)


def load_config(environ: Optional[Mapping[str, str]] = None) -> ServerConfig:
    """``llm.server`` de la capa de entorno (nunca del repo consumidor)."""
    raw = aecb_llm_env.section(environ, "llm").get(K_SERVER)
    raw = raw if isinstance(raw, Mapping) else {}
    origins = raw.get("allowed_origins")
    return ServerConfig(
        transport=str(raw.get("transport") or TRANSPORT_STDIO).strip().lower(),
        bind=str(raw.get("bind") or DEFAULT_BIND).strip(),
        port=_positive(raw.get("port"), DEFAULT_PORT),
        path="/" + str(raw.get("path") or DEFAULT_PATH).strip().strip("/"),
        tls_cert=str(raw.get("tls_cert") or "").strip(),
        tls_key=str(raw.get("tls_key") or "").strip(),
        behind_proxy=raw.get("behind_proxy") is True,
        tokens=_tokens(raw),
        allowed_origins=tuple(str(o).rstrip("/") for o in origins if str(o).strip())
        if isinstance(origins, list) else (),
        max_request_bytes=_positive(raw.get("max_request_bytes"), DEFAULT_MAX_REQUEST_BYTES),
        rate_per_min=_positive(raw.get("rate_per_min"), DEFAULT_RATE_PER_MIN),
    )


def is_loopback(host: str) -> bool:
    if host in LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def config_problems(conf: ServerConfig, environ: Mapping[str, str]) -> List[str]:
    """Motivos por los que el modo ``http`` no debe arrancar (vacío = puede)."""
    problems: List[str] = []
    if not conf.tokens:
        problems.append("Falta llm.server.token_env (o llm.server.tokens): el modo http exige Bearer.")
    for token in conf.tokens:
        problem = http.token_env_problem(token.env, environ)
        if problem:
            problems.append(problem)
    if not is_loopback(conf.bind) and not conf.tls and not conf.behind_proxy:
        problems.append(f"llm.server.bind={conf.bind} fuera de 127.0.0.1 exige tls_cert/tls_key o behind_proxy.")
    for path in (conf.tls_cert, conf.tls_key):
        if path and not Path(path).expanduser().is_file():
            problems.append(f"No existe el fichero TLS {path}.")
    return problems


# --------------------------------------------------------------------------- puerta de entrada

@dataclass
class RateLimiter:
    """Ventana deslizante de 60 s por token. ``clock`` inyectable en las pruebas."""
    per_min: int
    clock: Callable[[], float] = time.monotonic
    _hits: Dict[str, Deque[float]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def allow(self, key: str) -> bool:
        now = self.clock()
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] >= WINDOW_S:
                hits.popleft()
            if len(hits) >= self.per_min:
                return False
            hits.append(now)
            return True


@dataclass(frozen=True)
class Verdict:
    """Resultado de la puerta: ``status`` 0 = adelante con ``role``."""
    status: int = 0
    message: str = ""
    role: str = ""
    token: str = ""


def _host_name(value: str) -> str:
    return (urllib.parse.urlsplit(f"//{value}").hostname or "").lower()


class Gate:
    """Host, Origin, Bearer, tamaño y ritmo, en ese orden. Nunca registra el token."""

    def __init__(self, conf: ServerConfig, environ: Mapping[str, str],
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.conf = conf
        self._secrets = [(str(environ.get(t.env) or "").strip(), t) for t in conf.tokens]
        self._secrets = [(value, t) for value, t in self._secrets if value]
        origin_hosts = {_host_name(urllib.parse.urlsplit(o).netloc) for o in conf.allowed_origins}
        self._hosts = LOOPBACK_HOSTS | {conf.bind.lower()} | {h for h in origin_hosts if h}
        self._limiter = RateLimiter(conf.rate_per_min, clock)

    def _token(self, authorization: str) -> Optional[Token]:
        if not authorization.lower().startswith(BEARER):
            return None
        given = authorization[len(BEARER):].strip().encode("utf-8")
        match = None
        for value, token in self._secrets:
            if hmac.compare_digest(given, value.encode("utf-8")):
                match = token
        return match

    def check(self, headers: Mapping[str, str], length: int) -> Verdict:
        if _host_name(str(headers.get("Host") or "")) not in self._hosts:
            return Verdict(403, "Host no permitido.")
        origin = str(headers.get("Origin") or "").rstrip("/")
        if origin and origin not in self.conf.allowed_origins:
            return Verdict(403, "Origin no permitido.")
        token = self._token(str(headers.get("Authorization") or ""))
        if token is None:
            return Verdict(401, "Falta Authorization: Bearer válido.")
        if length > self.conf.max_request_bytes:
            return Verdict(413, f"Petición mayor que max_request_bytes={self.conf.max_request_bytes}.")
        if not self._limiter.allow(token.env):
            return Verdict(429, f"Más de {self.conf.rate_per_min} peticiones por minuto con este token.")
        return Verdict(role=token.role, token=token.env)


# --------------------------------------------------------------------------- métricas

class Metrics:
    """Solo métricas: nada de prompts, argumentos ni resultados. ``path=None`` las apaga."""

    def __init__(self, path: Optional[Path]) -> None:
        self.path = path
        self._lock = threading.Lock()

    @classmethod
    def for_root(cls, root: Optional[Path] = None) -> "Metrics":
        return cls(aecb_llm_env.state_dir(root) / METRICS_FILE)

    def record(self, **fields: Any) -> None:
        if self.path is None:
            return
        line = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **fields}
        try:
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding=aecb_llm_env.ENCODING) as handle:
                    handle.write(json.dumps(line, ensure_ascii=False) + "\n")
        except OSError:
            return


# --------------------------------------------------------------------------- servidor

ServerFactory = Callable[[str], Any]


def _describe(message: Any) -> Tuple[str, str]:
    if not isinstance(message, dict):
        return "", ""
    params = message.get("params") if isinstance(message.get("params"), dict) else {}
    tool = str(params.get("name") or "") if message.get("method") == "tools/call" else ""
    return str(message.get("method") or ""), tool[:128]


def _content_length(raw: Optional[str]) -> int:
    try:
        value = int(raw or 0)
    except ValueError:
        return -1
    return value if value >= 0 else -1


def make_handler(conf: ServerConfig, gate: Gate, factory: ServerFactory, metrics: Metrics) -> type:
    """Clase de ``BaseHTTPRequestHandler`` con la configuración cerrada."""

    class Handler(BaseHTTPRequestHandler):
        server_version = "llm"
        sys_version = ""

        def log_message(self, *_args: Any) -> None:
            return

        def _reply(self, status: int, payload: Optional[Dict[str, Any]] = None) -> int:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else b""
            self.send_response(status)
            if payload is not None:
                self.send_header("Content-Type", JSON_TYPE)
            self.send_header(H_LENGTH, str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return len(body)

        def do_GET(self) -> None:  # noqa: N802 - API de http.server
            self.send_response(405)
            self.send_header("Allow", "POST")
            self.send_header(H_LENGTH, "0")
            self.end_headers()

        do_DELETE = do_GET  # noqa: N815 - sin sesión: no hay nada que cerrar

        def do_POST(self) -> None:  # noqa: N802 - API de http.server
            started = time.monotonic()
            length = _content_length(self.headers.get(H_LENGTH))
            if urllib.parse.urlsplit(self.path).path.rstrip("/") != conf.path.rstrip("/"):
                verdict = Verdict(404, "Ruta desconocida.")
            elif length < 0:
                verdict = Verdict(400, "Content-Length no válido.")
            else:
                verdict = gate.check(self.headers, length)
            if verdict.status:
                self._reply(verdict.status, {K_ERROR: verdict.message})
                metrics.record(status=verdict.status, role=verdict.role, request_bytes=length)
                return
            raw = self.rfile.read(length)
            try:
                message = json.loads(raw.decode("utf-8") or "null")
            except (UnicodeDecodeError, ValueError):
                message = None
            method, tool = _describe(message)
            if not isinstance(message, dict):
                sent = self._reply(400, {"jsonrpc": "2.0", "id": None,
                                         K_ERROR: {"code": -32600, "message": "Un único mensaje JSON-RPC por petición."}})
                status = 400
            else:
                response = factory(verdict.role).handle(message, None)
                sent = self._reply(200, response) if response is not None else self._reply(202)
                status = 200 if response is not None else 202
            metrics.record(status=status, role=verdict.role, method=method, tool=tool, request_bytes=length,
                           response_bytes=sent, duration_ms=int((time.monotonic() - started) * 1000))

    return Handler


def build_http_server(conf: ServerConfig, environ: Mapping[str, str], factory: ServerFactory,
                      metrics: Optional[Metrics] = None) -> ThreadingHTTPServer:
    """Servidor listo para ``serve_forever``. Lanza ``ValueError`` si la configuración no es segura."""
    problems = config_problems(conf, environ)
    if problems:
        raise ValueError(" ".join(problems))
    gate = Gate(conf, environ)
    handler = make_handler(conf, gate, factory, metrics or Metrics(None))
    server = ThreadingHTTPServer((conf.bind, conf.port), handler)
    if conf.tls:
        context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(str(Path(conf.tls_cert).expanduser()), str(Path(conf.tls_key).expanduser()))
        server.socket = context.wrap_socket(server.socket, server_side=True)
    return server
