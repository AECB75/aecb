#!/usr/bin/env python3
"""
Servidor MCP único de llm (aecb_llm_mcp.py, RF-15 a RF-17).

Un solo servidor que registran los dos harness (paridad por construcción):

- Herramientas del núcleo (``llm_status``, ``llm_run``, ``aecb_llm_tools``).
- Meta-tools del proxy MCP opcional, solo si al arrancar la capa de entorno
  declara un registry. Si no, el módulo del proxy ni se importa (CA-20).

El esquema de ``tools/list`` queda fijo toda la sesión: sin ``tools/list_changed``.
Transporte ``stdio`` (JSON-RPC 2.0, un mensaje por línea), solo stdlib.
Con ``llm.server.transport=http`` sirve el mismo ``Server`` por HTTP (``aecb_llm_server_http.py``).
"""

from __future__ import annotations

from collections import deque
import json
import os
from pathlib import Path
import sys
from typing import Any, Deque, Dict, List, Mapping, Optional, Protocol, TextIO, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_llm_env  # noqa: E402

SERVER_NAME = "aecb-llm"
SERVER_VERSION = "0.1.0"
PROTOCOL_VERSION = "2025-06-18"
JSONRPC = "jsonrpc"
JSONRPC_VERSION = "2.0"
ERR_METHOD = -32601
ERR_PARAMS = -32602
ELICIT_METHOD = "elicitation/create"


class Tools(Protocol):
    """Conjunto de herramientas: definiciones fijas y una llamada que nunca lanza."""

    def names(self) -> Tuple[str, ...]: ...

    def call(self, name: str, args: Mapping[str, Any], role: str, elicit: Any = None) -> Dict[str, Any]: ...


def load_proxy(root: Optional[Path] = None, environ: Optional[Mapping[str, str]] = None) -> Optional[Any]:
    """``ProxyTools`` si hay registry en la capa de entorno; ``None`` (sin importar nada) si no."""
    env = os.environ if environ is None else environ
    try:
        if aecb_llm_env.registry_path(env) is None:
            return None
    except aecb_llm_env.EnvLayerError as exc:
        sys.stderr.write(f"[aecb-llm] proxy MCP apagado: {exc}\n")
        return None
    import mcp_proxy_tools  # noqa: PLC0415 - solo con registry (CA-20)
    from mcp_audit import AuditLog  # noqa: PLC0415
    from mcp_catalog_cache import CatalogCache, default_path  # noqa: PLC0415
    from mcp_pool import MCPPool  # noqa: PLC0415
    from mcp_registry import RegistryError, load_registry  # noqa: PLC0415

    try:
        registry = load_registry(env)
    except RegistryError as exc:
        sys.stderr.write(f"[aecb-llm] proxy MCP apagado: {exc}\n")
        return None
    cache = CatalogCache(default_path(root), registry.config.catalog_ttl_s)
    return mcp_proxy_tools.ProxyTools(registry, MCPPool(registry, env), cache, AuditLog.for_root(root), env)


def _text_result(payload: Mapping[str, Any]) -> Dict[str, Any]:
    return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
            "isError": "error" in payload}


class Server:
    """Despacho JSON-RPC independiente del transporte."""

    def __init__(self, toolsets: List[Tuple[List[Dict[str, Any]], Tools]], role: str = "") -> None:
        self._toolsets = toolsets
        self.role = role
        self.client_can_elicit = False

    def with_role(self, role: str) -> "Server":
        """Mismo conjunto de herramientas con otro rol (modo http: el rol lo fija el token)."""
        return Server(self._toolsets, role or self.role)

    def tool_definitions(self) -> List[Dict[str, Any]]:
        return [definition for definitions, _ in self._toolsets for definition in definitions]

    def _owner(self, name: str) -> Optional[Tools]:
        return next((tools for _, tools in self._toolsets if name in tools.names()), None)

    def dispatch(self, method: str, params: Mapping[str, Any], elicit: Any = None) -> Dict[str, Any]:
        if method == "initialize":
            self.client_can_elicit = isinstance((params.get("capabilities") or {}).get("elicitation"), dict)
            return {"protocolVersion": str(params.get("protocolVersion") or PROTOCOL_VERSION),
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION}}
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": self.tool_definitions()}
        if method == "tools/call":
            name = str(params.get("name") or "")
            owner = self._owner(name)
            if owner is None:
                raise KeyError(name)
            args = params.get("arguments") or {}
            if not isinstance(args, Mapping):
                args = {}
            return _text_result(owner.call(name, args, self.role, elicit if self.client_can_elicit else None))
        raise KeyError(method)

    def handle(self, message: Mapping[str, Any], elicit: Any = None) -> Optional[Dict[str, Any]]:
        """Respuesta a una petición, o ``None`` para notificaciones y respuestas del cliente."""
        method = message.get("method")
        if not isinstance(method, str) or "id" not in message:
            return None
        msg_id = message.get("id")
        try:
            result = self.dispatch(method, message.get("params") or {}, elicit)
        except KeyError as exc:
            code = ERR_PARAMS if method == "tools/call" else ERR_METHOD
            return {JSONRPC: JSONRPC_VERSION, "id": msg_id, "error": {"code": code, "message": f"No soportado: {exc}"}}
        return {JSONRPC: JSONRPC_VERSION, "id": msg_id, "result": result}


class StdioChannel:
    """Lee y escribe mensajes por líneas; permite pedir algo al cliente a mitad de una llamada."""

    def __init__(self, stdin: TextIO, stdout: TextIO) -> None:
        self._stdin = stdin
        self._stdout = stdout
        self._pending: Deque[Dict[str, Any]] = deque()
        self._next_id = 0

    def _read_line(self) -> Optional[Dict[str, Any]]:
        for line in self._stdin:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if isinstance(message, dict):
                return message
        return None

    def next_message(self) -> Optional[Dict[str, Any]]:
        return self._pending.popleft() if self._pending else self._read_line()

    def send(self, message: Mapping[str, Any]) -> None:
        self._stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
        self._stdout.flush()

    def elicit(self, text: str, schema: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Pide confirmación a la persona (``elicitation/create``) y espera su respuesta."""
        self._next_id += 1
        request_id = f"llm-{self._next_id}"
        self.send({JSONRPC: JSONRPC_VERSION, "id": request_id, "method": ELICIT_METHOD,
                   "params": {"message": text, "requestedSchema": schema}})
        while True:
            message = self._read_line()
            if message is None:
                return None
            if message.get("id") == request_id and "method" not in message:
                result = message.get("result")
                return result if isinstance(result, dict) else None
            self._pending.append(message)


def serve(stdin: TextIO, stdout: TextIO, server: Server) -> None:
    channel = StdioChannel(stdin, stdout)
    while True:
        message = channel.next_message()
        if message is None:
            return
        response = server.handle(message, channel.elicit)
        if response is not None:
            channel.send(response)


def build_server(root: Optional[Path] = None, environ: Optional[Mapping[str, str]] = None,
                 core: Optional[Tuple[List[Dict[str, Any]], Tools]] = None) -> Server:
    """Núcleo (si lo hay) más el proxy si la capa de entorno lo activa al arrancar."""
    toolsets: List[Tuple[List[Dict[str, Any]], Tools]] = [core] if core is not None else []
    proxy = load_proxy(root, environ)
    role = ""
    if proxy is not None:
        import mcp_proxy_tools  # noqa: PLC0415 - ya importado por load_proxy

        toolsets.append((mcp_proxy_tools.definitions(), proxy))
        role = proxy.registry.active_role(environ)
    return Server(toolsets, role)


def core_tools(root: Optional[Path] = None, environ: Optional[Mapping[str, str]] = None,
               allow_paths: bool = True) -> Tuple[List[Dict[str, Any]], Tools]:
    """``llm_status`` y ``llm_run`` del núcleo."""
    import aecb_llm_tools  # noqa: PLC0415 - evita cargar el núcleo en pruebas del proxy

    return aecb_llm_tools.definitions(), aecb_llm_tools.CoreTools(root, environ, allow_paths)


def serve_http(environ: Optional[Mapping[str, str]] = None, root: Optional[Path] = None) -> Any:
    """Servidor HTTP (RF-16) listo para ``serve_forever``: núcleo sin ``paths`` más el proxy si lo hay."""
    import aecb_llm_server_http as remote  # noqa: PLC0415 - solo en modo http

    env = os.environ if environ is None else environ
    conf = remote.load_config(env)
    base = build_server(root, environ, core_tools(root, environ, allow_paths=False))
    return remote.build_http_server(conf, env, base.with_role, remote.Metrics.for_root(root))


def main() -> int:  # pragma: no cover - punto de entrada
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding=aecb_llm_env.ENCODING)
    import aecb_llm_server_http as remote  # noqa: PLC0415

    if remote.load_config().transport == remote.TRANSPORT_HTTP:
        try:
            server = serve_http()
        except ValueError as exc:
            sys.stderr.write(f"[aecb-llm] modo http no arranca: {exc}\n")
            return 2
        sys.stderr.write(f"[aecb-llm] escuchando en {server.server_address[0]}:{server.server_address[1]}\n")
        server.serve_forever()
        return 0
    serve(sys.stdin, sys.stdout, build_server(core=core_tools()))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
