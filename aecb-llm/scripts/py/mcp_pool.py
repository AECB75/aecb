#!/usr/bin/env python3
"""
Pool perezoso de conexiones a servidores MCP de terceros (mcp_pool.py, RF-17, #178).

- Nada arranca hasta la primera llamada a un servidor; después se reutiliza la
  conexión hasta que pasa ``idle_timeout_s`` sin uso ni llamadas en curso.
- Llamadas simultáneas al mismo servidor comparten una sola conexión.
- ``stdio``: proceso hijo con JSON-RPC por líneas. El comando viene del registry
  (solo capa de entorno), sin shell, y el hijo recibe un entorno mínimo más las
  variables que declara su entrada: nunca todo el entorno del harness.
- ``http``: MCP *Streamable HTTP* sobre ``aecb_llm_http`` (ninguna redirección
  se sigue, así las cabeceras con secretos no viajan a otro host). Acepta
  respuesta JSON o SSE y conserva ``Mcp-Session-Id`` si el servidor lo da.
- Errores como ``PoolError``. Los textos que vienen del servidor son de un
  tercero: quien los devuelve al agente los marca como no confiables (#179).
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
import json
import os
import queue
import shutil
import subprocess  # nosec B404 - comando del registry de la capa de entorno, sin shell
import threading
import time
from typing import Any, Protocol
from collections.abc import Callable, Mapping

import aecb_llm_http
from mcp_registry import MCPRegistry, TRANSPORT_STDIO, Transport

PROTOCOL_VERSION = "2025-06-18"
JSONRPC = "jsonrpc"
JSONRPC_VERSION = "2.0"
INITIALIZE = "initialize"
INITIALIZED = "notifications/initialized"
CLIENT_INFO = {"name": "llm", "version": "1"}
MAX_ERROR_CHARS = 200
MAX_PAGES = 20
CHILD_ENV_KEYS = (
    "PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "COMSPEC", "WINDIR", "HOME", "USERPROFILE",
    "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL", "USER", "USERNAME",
)


class PoolError(RuntimeError):
    """Fallo de conexión, de protocolo o de tiempo con un servidor MCP."""


class RpcError(PoolError):
    """El servidor respondió con un error JSON-RPC: la conexión sigue sirviendo."""


class Client(Protocol):
    def start(self) -> None: ...

    def request(self, method: str, params: Mapping[str, Any]) -> dict[str, Any]: ...

    def close(self) -> None: ...


def _result(message: Mapping[str, Any]) -> dict[str, Any]:
    error = message.get("error")
    if error is not None:
        detail = error if isinstance(error, Mapping) else {}
        text = str(detail.get("message") or "")[:MAX_ERROR_CHARS]
        raise RpcError(f"Error JSON-RPC {detail.get('code')}: {text}")
    result = message.get("result")
    if not isinstance(result, dict):
        raise PoolError("Respuesta JSON-RPC sin 'result'.")
    return result


def _initialize_params() -> dict[str, Any]:
    return {"protocolVersion": PROTOCOL_VERSION, "capabilities": {}, "clientInfo": dict(CLIENT_INFO)}


def child_env(declared: Mapping[str, str], base: Mapping[str, str] | None = None) -> dict[str, str]:
    """Entorno mínimo del sistema más las variables declaradas en el registry."""
    source = os.environ if base is None else base
    env = {key: source[key] for key in CHILD_ENV_KEYS if source.get(key)}
    env.update(declared)
    return env


class StdioClient:
    """Servidor MCP como proceso hijo, JSON-RPC por líneas en stdin/stdout."""

    def __init__(self, transport: Transport, timeout_s: float, base_env: Mapping[str, str] | None = None) -> None:
        self._transport = transport
        self._timeout = timeout_s
        self._env = child_env(dict(transport.env), base_env)
        self._lock = threading.Lock()
        self._waiters: dict[int, "queue.Queue[dict[str, Any] | None]"] = {}
        self._closed = False
        self._proc: subprocess.Popen | None = None
        self._reader: threading.Thread | None = None
        self._next_id = 0

    def start(self) -> None:
        command = shutil.which(self._transport.command, path=self._env.get("PATH")) or self._transport.command
        try:
            self._proc = subprocess.Popen(  # noqa: S603  # nosec B603 - sin shell
                [command, *self._transport.args],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=self._env,
            )
        except OSError as exc:
            raise PoolError(f"No se puede arrancar {self._transport.command}: {type(exc).__name__}") from None
        self._reader = threading.Thread(target=self._pump, args=(self._proc,), daemon=True)
        self._reader.start()
        self.request(INITIALIZE, _initialize_params())
        with self._lock:
            self._send({JSONRPC: JSONRPC_VERSION, "method": INITIALIZED})

    def _close_waiters(self) -> None:
        with self._lock:
            self._closed = True
            waiters = list(self._waiters.values())
            self._waiters.clear()
        for waiter in waiters:
            waiter.put(None)

    def _pump(self, proc: subprocess.Popen) -> None:
        stdout = proc.stdout
        try:
            if stdout is not None:
                with contextlib.suppress(OSError, ValueError):
                    for line in stdout:
                        self._dispatch(line)
        finally:
            if stdout is not None:
                with contextlib.suppress(OSError):
                    stdout.close()
            self._close_waiters()

    def _dispatch(self, line: bytes) -> None:
        """Entrega una respuesta JSON-RPC a quien espera su ``id``; ignora ruido y notificaciones."""
        try:
            message = json.loads(line)
        except ValueError:
            return
        if not isinstance(message, dict) or "method" in message:
            return
        request_id = message.get("id")
        if not isinstance(request_id, int) or isinstance(request_id, bool):
            return
        with self._lock:
            waiter = self._waiters.pop(request_id, None)
        if waiter is not None:
            waiter.put(message)

    def _send(self, message: Mapping[str, Any]) -> None:
        if self._proc is None or self._proc.stdin is None:
            raise PoolError("El servidor MCP no está arrancado.")
        try:
            self._proc.stdin.write(json.dumps(message).encode(aecb_llm_http.ENCODING) + b"\n")
            self._proc.stdin.flush()
        except OSError:
            raise PoolError("El servidor MCP cerró su entrada.") from None

    def request(self, method: str, params: Mapping[str, Any]) -> dict[str, Any]:
        waiter: "queue.Queue[dict[str, Any] | None]" = queue.Queue()
        with self._lock:
            if self._closed:
                raise PoolError("El servidor MCP terminó.")
            self._next_id += 1
            request_id = self._next_id
            self._waiters[request_id] = waiter
            try:
                self._send({JSONRPC: JSONRPC_VERSION, "id": request_id, "method": method, "params": dict(params)})
            except BaseException:
                self._waiters.pop(request_id, None)
                raise
        try:
            try:
                message = waiter.get(timeout=max(0.0, self._timeout))
            except queue.Empty:
                raise PoolError(f"El servidor MCP no respondió en {self._timeout:g} s.") from None
            if message is None:
                raise PoolError("El servidor MCP terminó.")
            return _result(message)
        finally:
            with self._lock:
                self._waiters.pop(request_id, None)

    def close(self) -> None:
        with self._lock:
            proc = self._proc
            self._proc = None
            reader = self._reader
            self._reader = None
        self._close_waiters()
        if proc is None:
            return
        if proc.stdin is not None:
            with contextlib.suppress(OSError):
                proc.stdin.close()
        with contextlib.suppress(OSError):
            proc.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(OSError):
                proc.kill()
            with contextlib.suppress(subprocess.TimeoutExpired, OSError):
                proc.wait(timeout=2)
        if reader is not None and reader is not threading.current_thread():
            reader.join(timeout=1)


def _loads(text: str) -> Any:
    """JSON de ``text``, o ``None`` si no es JSON (se descarta al buscar la respuesta)."""
    try:
        return json.loads(text)
    except ValueError:
        return None


def _sse_messages(body: bytes) -> list[Any]:
    """Mensajes JSON de los eventos ``data:`` de un cuerpo ``text/event-stream``."""
    messages: list[Any] = []
    data: list[str] = []
    for raw in body.decode(aecb_llm_http.ENCODING, errors="replace").splitlines() + [""]:
        if raw.startswith("data:"):
            data.append(raw[5:].lstrip())
        elif not raw and data:
            messages.append(_loads("\n".join(data)))
            data = []
    return messages


class HttpClient:
    """Servidor MCP remoto por *Streamable HTTP*, una petición POST por mensaje."""

    def __init__(self, transport: Transport, timeout_s: float) -> None:
        self._transport = transport
        self._timeout = timeout_s
        self._lock = threading.Lock()
        self._session = ""
        self._protocol = ""
        self._next_id = 0

    def _headers(self) -> dict[str, str]:
        headers = dict(self._transport.headers)
        headers["Accept"] = "application/json, text/event-stream"
        if self._session:
            headers["Mcp-Session-Id"] = self._session
        if self._protocol:
            headers["MCP-Protocol-Version"] = self._protocol
        return headers

    def _post(self, message: Mapping[str, Any], headers: Mapping[str, str] | None = None) -> aecb_llm_http.Response:
        req_headers = self._headers() if headers is None else headers
        try:
            return aecb_llm_http.request(self._transport.url, message, self._timeout,
                                         headers=req_headers, ca_bundle=self._transport.ca_bundle)
        except aecb_llm_http.HttpError as exc:
            raise PoolError(str(exc)) from None

    def start(self) -> None:
        result = self.request(INITIALIZE, _initialize_params())
        with self._lock:
            self._protocol = str(result.get("protocolVersion") or PROTOCOL_VERSION)
            headers = self._headers()
        self._post({JSONRPC: JSONRPC_VERSION, "method": INITIALIZED}, headers=headers)

    def request(self, method: str, params: Mapping[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._next_id += 1
            request_id = self._next_id
            headers = self._headers()
        message = {JSONRPC: JSONRPC_VERSION, "id": request_id, "method": method, "params": dict(params)}
        response = self._post(message, headers=headers)
        if method == INITIALIZE:
            with self._lock:
                self._session = response.headers.get("mcp-session-id", "")
        if response.content_type == "text/event-stream":
            messages = _sse_messages(response.body)
        else:
            try:
                messages = [json.loads(response.body.decode(aecb_llm_http.ENCODING))]
            except ValueError:
                raise PoolError("El servidor MCP devolvió una respuesta que no es JSON.") from None
        for message in messages:
            if isinstance(message, dict) and message.get("id") == request_id:
                return _result(message)
        raise PoolError("El servidor MCP no devolvió respuesta para la petición.")

    def close(self) -> None:
        with self._lock:
            self._session = ""


def default_factory(transport: Transport, timeout_s: float) -> Client:
    if transport.kind == TRANSPORT_STDIO:
        return StdioClient(transport, timeout_s)
    return HttpClient(transport, timeout_s)


@dataclass
class _Slot:
    lock: threading.Lock = field(default_factory=threading.Lock)
    client: Client | None = None
    in_flight: int = 0
    last_used: float = 0.0


class MCPPool:
    """Conexiones perezosas y deduplicadas por servidor del registry. No aplica RBAC (#179)."""

    def __init__(self, registry: MCPRegistry, environ: Mapping[str, str] | None = None,
                 factory: Callable[[Transport, float], Client] = default_factory,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._registry = registry
        self._environ = os.environ if environ is None else environ
        self._factory = factory
        self._clock = clock
        self._lock = threading.Lock()
        self._slots: dict[str, _Slot] = {}

    def _acquire(self, server_id: str) -> _Slot:
        spec = self._registry.get(server_id)
        if spec is None:
            raise PoolError(f"Servidor MCP desconocido: {server_id}")
        with self._lock:
            slot = self._slots.setdefault(server_id, _Slot())
        with slot.lock:
            if slot.client is None:
                transport = spec.transport.resolve(self._environ)
                client = self._factory(transport, float(self._registry.config.call_timeout_s))
                try:
                    client.start()
                except Exception:
                    client.close()
                    raise
                slot.client = client
            slot.in_flight += 1
        return slot

    def _release(self, slot: _Slot, broken: Client | None) -> None:
        to_close: Client | None = None
        with slot.lock:
            slot.in_flight -= 1
            slot.last_used = self._clock()
            if broken is not None and slot.client is broken:
                slot.client = None
                to_close = broken
        if to_close is not None:
            to_close.close()

    def request(self, server_id: str, method: str, params: Mapping[str, Any]) -> dict[str, Any]:
        slot = self._acquire(server_id)
        client = slot.client
        broken: Client | None = None
        try:
            return client.request(method, params)
        except RpcError:
            raise
        except PoolError:
            broken = client
            raise
        finally:
            self._release(slot, broken)

    def list_tools(self, server_id: str) -> list[dict[str, Any]]:
        """``tools/list`` completo, siguiendo ``nextCursor`` hasta ``MAX_PAGES`` páginas."""
        tools: list[dict[str, Any]] = []
        params: dict[str, Any] = {}
        for _ in range(MAX_PAGES):
            result = self.request(server_id, "tools/list", params)
            tools.extend(t for t in result.get("tools") or [] if isinstance(t, dict))
            cursor = result.get("nextCursor")
            if not cursor:
                break
            params = {"cursor": cursor}
        return tools

    def call_tool(self, server_id: str, name: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
        return self.request(server_id, "tools/call", {"name": name, "arguments": dict(arguments)})

    def close_idle(self) -> int:
        """Cierra las conexiones sin uso durante ``idle_timeout_s`` y sin llamadas en curso."""
        idle = self._registry.config.idle_timeout_s
        to_close: list[Client] = []
        now = self._clock()
        with self._lock:
            slots = list(self._slots.values())
        for slot in slots:
            with slot.lock:
                if slot.client is not None and slot.in_flight == 0 and now - slot.last_used >= idle:
                    to_close.append(slot.client)
                    slot.client = None
        for client in to_close:
            client.close()
        return len(to_close)

    def close_all(self) -> None:
        with self._lock:
            slots = list(self._slots.values())
            self._slots.clear()
        to_close: list[Client] = []
        for slot in slots:
            with slot.lock:
                if slot.client is not None:
                    to_close.append(slot.client)
                    slot.client = None
        for client in to_close:
            client.close()

    def is_connected(self, server_id: str) -> bool:
        slot = self._slots.get(server_id)
        return slot is not None and slot.client is not None
