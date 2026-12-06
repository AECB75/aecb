#!/usr/bin/env python3
"""
Catálogo RBAC del proxy MCP opcional de llm (mcp_registry.py, RF-17, #177).

- Apagado por defecto: solo se carga si la capa de entorno declara un registry
  (``aecb_llm_env.registry_path``). La capa de proyecto nunca lo activa.
- Secretos solo como ``${VAR}``: un valor literal en una clave sensible, tras una
  opción sensible (``--token``) o con forma de token (``sk-``, ``ghp_``, JWT...)
  se rechaza. Si falta la variable, falla cerrado.
- RBAC por servidor (``roles``) y por herramienta (``allowed_tools``,
  ``denied_tools``; ``denied`` gana). Sin rol solo se ven servidores con ``"*"``.
- En local el rol (``AECB_MCP_ROLE``) es un **filtro de visibilidad**, no control
  de acceso: quien controla el entorno elige el rol. En modo ``http`` lo fija el
  token del servidor (RF-16) o el gateway con SSO.
"""

from __future__ import annotations

from dataclasses import dataclass
import fnmatch
import json
import os
from pathlib import Path
import re
from typing import Any, List, Mapping, Optional, Tuple

import aecb_llm_env
import aecb_llm_http

WILDCARD = "*"
DEFAULT_ROLE_ENV = "AECB_MCP_ROLE"
DEFAULT_CATALOG_TTL_S = 3600
DEFAULT_IDLE_TIMEOUT_S = 300
DEFAULT_CALL_TIMEOUT_S = 30
DEFAULT_MAX_OUTPUT_CHARS = 8000
TRANSPORT_STDIO = "stdio"
TRANSPORT_HTTP = "http"
MAX_SYNONYM_GROUPS = 64
MAX_SYNONYM_TERMS = 16
MAX_SYNONYM_CHARS = 40

_SERVER_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_ENV_NAME_RE = re.compile(r"^[A-Z_][A-Z0-9_]*$")
_PLACEHOLDER_RE = re.compile(r"\$\{([A-Z_][A-Z0-9_]*)\}")
_FORBIDDEN_RE = re.compile(r"\$(?!\{[A-Z_][A-Z0-9_]*\})|`|\r|\n|\x00|%[A-Za-z_][A-Za-z0-9_]*%")
_SENSITIVE_RE = re.compile(
    r"(authorization|token|secret|password|passwd|api[_-]?key|apikey|private[_-]?key|credential)",
    re.IGNORECASE,
)
_TOKEN_LIKE_RE = re.compile(
    r"(^|[\s=:])(sk-[A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9]{8,}|github_pat_[A-Za-z0-9_]{8,}"
    r"|xox[abprs]-[A-Za-z0-9-]{8,}|glpat-[A-Za-z0-9_-]{8,}|AKIA[A-Z0-9]{12,}"
    r"|eyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}\.)"
)


class RegistryError(ValueError):
    """Registry inválido o variable de entorno requerida ausente."""


class AccessDeniedError(RegistryError):
    """El rol activo no puede ver o usar el servidor o la herramienta."""


@dataclass(frozen=True)
class ProxyConfig:
    """Ajustes del proxy leídos solo de la capa de entorno."""

    registry_path: Optional[Path] = None
    role_env: str = DEFAULT_ROLE_ENV
    catalog_ttl_s: int = DEFAULT_CATALOG_TTL_S
    idle_timeout_s: int = DEFAULT_IDLE_TIMEOUT_S
    call_timeout_s: int = DEFAULT_CALL_TIMEOUT_S
    max_output_chars: int = DEFAULT_MAX_OUTPUT_CHARS
    synonyms: Tuple[Tuple[str, ...], ...] = ()


@dataclass(frozen=True)
class Transport:
    """Transporte declarado. Los valores conservan ``${VAR}``; ``resolve`` los expande."""

    kind: str
    command: str = ""
    args: Tuple[str, ...] = ()
    env: Tuple[Tuple[str, str], ...] = ()
    url: str = ""
    headers: Tuple[Tuple[str, str], ...] = ()
    ca_bundle: str = ""

    def env_refs(self) -> Tuple[str, ...]:
        values = [v for _, v in self.env] + [v for _, v in self.headers] + list(self.args)
        values.append(self.ca_bundle)
        return tuple(sorted({ref for value in values for ref in _PLACEHOLDER_RE.findall(value)}))

    def resolve(self, environ: Mapping[str, str]) -> "Transport":
        """Copia con las variables expandidas. Solo para el pool (#178): nunca se registra."""
        return Transport(
            kind=self.kind,
            command=self.command,
            args=tuple(interpolate(a, environ) for a in self.args),
            env=tuple((k, interpolate(v, environ)) for k, v in self.env),
            url=self.url,
            headers=tuple((k, interpolate(v, environ)) for k, v in self.headers),
            ca_bundle=interpolate(self.ca_bundle, environ),
        )

    def __repr__(self) -> str:
        return f"Transport(kind={self.kind!r}, command={self.command!r}, url={self.url!r}, refs={self.env_refs()!r})"


@dataclass(frozen=True)
class ServerSpec:
    server_id: str
    description: str
    transport: Transport
    owner: str = ""
    roles: Tuple[str, ...] = (WILDCARD,)
    allowed_tools: Optional[Tuple[str, ...]] = None
    denied_tools: Tuple[str, ...] = ()

    def allows_role(self, role: str) -> bool:
        return WILDCARD in self.roles or (bool(role) and role in self.roles)

    def allows_tool(self, tool: str, role: str) -> bool:
        if not tool or not self.allows_role(role):
            return False
        if any(fnmatch.fnmatchcase(tool, pattern) for pattern in self.denied_tools):
            return False
        if self.allowed_tools is None:
            return True
        return any(fnmatch.fnmatchcase(tool, pattern) for pattern in self.allowed_tools)

    def public_dict(self) -> dict:
        """Datos que ve el agente: la descripción viene del registry del entorno."""
        return {"id": self.server_id, "owner": self.owner, "description": self.description}


@dataclass(frozen=True)
class MCPRegistry:
    servers: Tuple[ServerSpec, ...] = ()
    config: ProxyConfig = ProxyConfig()

    def get(self, server_id: str) -> Optional[ServerSpec]:
        return next((s for s in self.servers if s.server_id == server_id), None)

    def visible_servers(self, role: str) -> Tuple[ServerSpec, ...]:
        return tuple(s for s in self.servers if s.allows_role(role))

    def can_use_tool(self, server_id: str, tool: str, role: str) -> bool:
        spec = self.get(server_id)
        return spec is not None and spec.allows_tool(tool, role)

    def authorize_tool(self, server_id: str, tool: str, role: str) -> ServerSpec:
        """El servidor si el rol puede usar la herramienta; si no, ``AccessDeniedError``.

        El mensaje no distingue "no existe" de "no permitido", para no revelar el catálogo.
        """
        spec = self.get(server_id)
        if spec is None or not spec.allows_tool(tool, role):
            raise AccessDeniedError(f"Herramienta no disponible para el rol activo: {server_id}.{tool}")
        return spec

    def active_role(self, environ: Optional[Mapping[str, str]] = None) -> str:
        """Rol local (filtro de visibilidad). Sin variable, rol vacío: solo servidores ``"*"``."""
        env = os.environ if environ is None else environ
        return (env.get(self.config.role_env) or "").strip()


def interpolate(template: str, environ: Mapping[str, str]) -> str:
    """Expande ``${VAR}``. Falla cerrado si la variable no está o está vacía."""
    _check_template(template)

    def _value(match: "re.Match[str]") -> str:
        name = match.group(1)
        value = (environ.get(name) or "").strip()
        if not value:
            raise RegistryError(f"Falta la variable de entorno {name}.")
        return value

    return _PLACEHOLDER_RE.sub(_value, template)


def _check_template(template: str) -> None:
    if _FORBIDDEN_RE.search(template):
        raise RegistryError("Interpolación no permitida: usa solo ${VAR}.")


def _check_literal(value: str, context: str, sensitive: bool) -> None:
    """Rechaza secretos literales: clave sensible sin ``${VAR}`` o valor con forma de token."""
    _check_template(value)
    has_ref = bool(_PLACEHOLDER_RE.search(value))
    literal = _PLACEHOLDER_RE.sub("", value)
    if sensitive and value and not has_ref:
        raise RegistryError(f"Secreto literal en {context}: usa ${{VAR}}.")
    if _TOKEN_LIKE_RE.search(literal):
        raise RegistryError(f"Valor con forma de token en {context}: usa ${{VAR}}.")


def _pairs(raw: Any, context: str) -> Tuple[Tuple[str, str], ...]:
    if raw is None:
        return ()
    if not isinstance(raw, Mapping):
        raise RegistryError(f"{context} debe ser un objeto.")
    items: List[Tuple[str, str]] = []
    for raw_key, raw_value in raw.items():
        key = str(raw_key).strip()
        if not key or any(ch in key for ch in "\r\n\x00"):
            raise RegistryError(f"Clave no válida en {context}.")
        value = "" if raw_value is None else str(raw_value)
        _check_literal(value, f"{context}.{key}", bool(_SENSITIVE_RE.search(key)))
        items.append((key, value))
    return tuple(items)


def _args(raw: Any, server_id: str) -> Tuple[str, ...]:
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        raise RegistryError(f"Servidor {server_id}: 'args' debe ser una lista de textos.")
    previous = ""
    for item in raw:
        option, _, inline = item.partition("=")
        inline_sensitive = item.startswith("-") and bool(inline) and bool(_SENSITIVE_RE.search(option))
        after_option = previous.startswith("-") and "=" not in previous and bool(_SENSITIVE_RE.search(previous))
        _check_literal(inline if inline_sensitive else item, f"{server_id}.args", inline_sensitive or after_option)
        previous = item
    return tuple(raw)


def _stdio(server_id: str, raw: Mapping[str, Any], ca_bundle: str) -> Transport:
    command = str(raw.get("command") or "").strip()
    if not command or any(ch in command for ch in "\r\n\x00"):
        raise RegistryError(f"Servidor {server_id}: falta 'command' (stdio).")
    _check_literal(command, f"{server_id}.command", False)
    return Transport(
        kind=TRANSPORT_STDIO,
        command=command,
        args=_args(raw.get("args") or [], server_id),
        env=_pairs(raw.get("env"), f"{server_id}.env"),
        ca_bundle=ca_bundle,
    )


def _http(server_id: str, raw: Mapping[str, Any], ca_bundle: str) -> Transport:
    url = str(raw.get("url") or "").strip()
    problem = aecb_llm_http.url_problem(url)
    if problem or "${" in url or any(ch in url for ch in " \r\n\x00"):
        raise RegistryError(f"Servidor {server_id}: URL no válida. {problem}".strip())
    return Transport(
        kind=TRANSPORT_HTTP,
        url=url,
        headers=_pairs(raw.get("headers"), f"{server_id}.headers"),
        ca_bundle=ca_bundle,
    )


def _transport(server_id: str, raw: Any) -> Transport:
    if not isinstance(raw, Mapping):
        raise RegistryError(f"Servidor {server_id}: falta el objeto 'transport'.")
    kind = str(raw.get("type") or "").strip().lower()
    ca_bundle = str(raw.get("ca_bundle") or "").strip()
    _check_template(ca_bundle)
    if kind == TRANSPORT_STDIO:
        return _stdio(server_id, raw, ca_bundle)
    if kind == TRANSPORT_HTTP:
        return _http(server_id, raw, ca_bundle)
    raise RegistryError(f"Servidor {server_id}: transporte no soportado {kind!r} (stdio o http).")


def _names(raw: Any, field: str, server_id: str) -> Tuple[str, ...]:
    if not isinstance(raw, list) or not all(isinstance(x, str) and x.strip() for x in raw):
        raise RegistryError(f"Servidor {server_id}: '{field}' debe ser una lista de textos no vacíos.")
    return tuple(x.strip() for x in raw)


def _server(raw: Any) -> ServerSpec:
    if not isinstance(raw, Mapping):
        raise RegistryError("Cada entrada de 'servers' debe ser un objeto.")
    server_id = str(raw.get("id") or "").strip()
    if not _SERVER_ID_RE.match(server_id):
        raise RegistryError(f"Id de servidor no válido: {server_id!r}.")
    description = " ".join(str(raw.get("description") or "").split())
    if not description:
        raise RegistryError(f"Servidor {server_id}: falta 'description'.")
    roles = _names(raw["roles"], "roles", server_id) if "roles" in raw else (WILDCARD,)
    allowed = raw.get("allowed_tools")
    denied = raw.get("denied_tools")
    return ServerSpec(
        server_id=server_id,
        description=description,
        transport=_transport(server_id, raw.get("transport")),
        owner=str(raw.get("owner") or "").strip(),
        roles=roles,
        allowed_tools=None if allowed is None else _names(allowed, "allowed_tools", server_id),
        denied_tools=() if denied is None else _names(denied, "denied_tools", server_id),
    )


def parse_registry(data: Any, config: Optional[ProxyConfig] = None) -> MCPRegistry:
    """Valida el registry completo. Cualquier error invalida todo (falla cerrado)."""
    if not isinstance(data, Mapping) or not isinstance(data.get("servers"), list):
        raise RegistryError("El registry debe ser un objeto con la lista 'servers'.")
    servers: List[ServerSpec] = []
    for item in data["servers"]:
        spec = _server(item)
        if any(s.server_id == spec.server_id for s in servers):
            raise RegistryError(f"Id de servidor duplicado: {spec.server_id}.")
        servers.append(spec)
    return MCPRegistry(servers=tuple(servers), config=config or ProxyConfig())


def _seconds(raw: Any, default: int, minimum: int) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return value if value >= minimum else default


def parse_synonyms(raw: Any) -> Tuple[Tuple[str, ...], ...]:
    """Grupos extra de sinónimos (``mcp_proxy.synonyms``), acotados en número y tamaño."""
    if raw is None:
        return ()
    if not isinstance(raw, list) or len(raw) > MAX_SYNONYM_GROUPS:
        raise RegistryError(f"mcp_proxy.synonyms: lista de hasta {MAX_SYNONYM_GROUPS} grupos.")
    groups: List[Tuple[str, ...]] = []
    for group in raw:
        valid = isinstance(group, list) and 2 <= len(group) <= MAX_SYNONYM_TERMS
        if not valid or not all(isinstance(t, str) and 0 < len(t.strip()) <= MAX_SYNONYM_CHARS for t in group):
            raise RegistryError(
                f"mcp_proxy.synonyms: cada grupo tiene de 2 a {MAX_SYNONYM_TERMS} términos "
                f"de hasta {MAX_SYNONYM_CHARS} caracteres."
            )
        groups.append(tuple(t.strip() for t in group))
    return tuple(groups)


def load_config(environ: Optional[Mapping[str, str]] = None) -> ProxyConfig:
    """Ajustes del proxy desde la capa de entorno (``mcp_proxy``)."""
    block = aecb_llm_env.section(environ, aecb_llm_env.PROXY_KEY)
    role_env = str(block.get("role_env") or DEFAULT_ROLE_ENV).strip()
    if not _ENV_NAME_RE.match(role_env):
        raise RegistryError(f"mcp_proxy.role_env no válido: {role_env!r}.")
    return ProxyConfig(
        registry_path=aecb_llm_env.registry_path(environ),
        role_env=role_env,
        catalog_ttl_s=_seconds(block.get("catalog_ttl_s"), DEFAULT_CATALOG_TTL_S, 0),
        idle_timeout_s=_seconds(block.get("idle_timeout_s"), DEFAULT_IDLE_TIMEOUT_S, 1),
        call_timeout_s=_seconds(block.get("call_timeout_s"), DEFAULT_CALL_TIMEOUT_S, 1),
        max_output_chars=_seconds(block.get("max_output_chars"), DEFAULT_MAX_OUTPUT_CHARS, 1),
        synonyms=parse_synonyms(block.get("synonyms")),
    )


def load_registry(environ: Optional[Mapping[str, str]] = None) -> Optional[MCPRegistry]:
    """Registry activo, o ``None`` si el proxy está apagado (no hay registry en el entorno)."""
    try:
        config = load_config(environ)
    except aecb_llm_env.EnvLayerError as exc:
        raise RegistryError(str(exc)) from None
    if config.registry_path is None:
        return None
    try:
        data = json.loads(config.registry_path.read_text(encoding=aecb_llm_env.ENCODING))
    except (OSError, ValueError) as exc:
        raise RegistryError(f"Registry ilegible ({config.registry_path}): {type(exc).__name__}") from None
    return parse_registry(data, config)

