#!/usr/bin/env python3
"""Pruebas del catálogo RBAC del proxy MCP opcional (RF-17, #177; CA-20, CA-21)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any, Dict

import pytest

_PY_DIR = Path(__file__).resolve().parent.parent
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import aecb_llm_env  # noqa: E402
import mcp_registry as reg  # noqa: E402


def _http_server(server_id: str = "tickets", **extra: Any) -> Dict[str, Any]:
    return {
        "id": server_id,
        "description": "Tickets del equipo",
        "transport": {"type": "http", "url": "https://mcp.example/mcp",
                      "headers": {"Authorization": "Bearer ${AECB_TICKETS_TOKEN}"}},
        **extra,
    }


def _stdio_server(server_id: str = "files", **transport: Any) -> Dict[str, Any]:
    return {"id": server_id, "description": "Ficheros",
            "transport": {"type": "stdio", "command": "python", **transport}}


def _env_with(tmp_path: Path, env_json: Dict[str, Any], registry: Any = None) -> Dict[str, str]:
    folder = tmp_path / "env" / "aecb"
    folder.mkdir(parents=True)
    (folder / "env.json").write_text(json.dumps(env_json), encoding="utf-8")
    if registry is not None:
        (folder / aecb_llm_env.REGISTRY_FILE).write_text(json.dumps(registry), encoding="utf-8")
    return {aecb_llm_env.ENV_DIR_VAR: str(tmp_path / "env")}


# --- activación (CA-20) -------------------------------------------------------

def test_proxy_off_without_registry(tmp_path: Path) -> None:
    assert reg.load_registry(_env_with(tmp_path, {})) is None
    assert reg.load_registry({}) is None


def test_project_layer_never_enables_proxy(tmp_path: Path) -> None:
    project = tmp_path / "repo" / ".governance"
    project.mkdir(parents=True)
    (project / "aecb.json").write_text(json.dumps({"mcp_proxy": {"registry": "x.json"}}), encoding="utf-8")
    assert reg.load_registry(_env_with(tmp_path, {})) is None


def test_loads_default_registry_file(tmp_path: Path) -> None:
    environ = _env_with(tmp_path, {"mcp_proxy": {"catalog_ttl_s": 60}}, {"servers": [_http_server()]})
    registry = reg.load_registry(environ)
    assert registry is not None
    assert [s.server_id for s in registry.servers] == ["tickets"]
    assert registry.config.catalog_ttl_s == 60


@pytest.mark.parametrize("ttl, expected", [("x", 3600), (-1, 3600), (0, 0)])
def test_ttl_is_sanitized(tmp_path: Path, ttl: Any, expected: int) -> None:
    environ = _env_with(tmp_path, {"mcp_proxy": {"catalog_ttl_s": ttl}}, {"servers": []})
    assert reg.load_registry(environ).config.catalog_ttl_s == expected


def test_unreadable_registry_fails_closed(tmp_path: Path) -> None:
    environ = _env_with(tmp_path, {})
    (tmp_path / "env" / "aecb" / aecb_llm_env.REGISTRY_FILE).write_text("{roto", encoding="utf-8")
    with pytest.raises(reg.RegistryError):
        reg.load_registry(environ)


def test_declared_missing_registry_fails_closed(tmp_path: Path) -> None:
    with pytest.raises(reg.RegistryError):
        reg.load_registry(_env_with(tmp_path, {"mcp_proxy": {"registry": "nada.json"}}))


def test_invalid_role_env_is_rejected(tmp_path: Path) -> None:
    environ = _env_with(tmp_path, {"mcp_proxy": {"role_env": "bad-name"}}, {"servers": []})
    with pytest.raises(reg.RegistryError):
        reg.load_registry(environ)


@pytest.mark.parametrize("value, expected", [(None, 300), ("x", 300), (0, 300), (5, 5)])
def test_pool_timeouts_are_sanitized(tmp_path: Path, value: Any, expected: int) -> None:
    block = {} if value is None else {"idle_timeout_s": value, "call_timeout_s": value}
    config = reg.load_registry(_env_with(tmp_path, {"mcp_proxy": block}, {"servers": []})).config
    assert config.idle_timeout_s == expected
    assert config.call_timeout_s == (30 if expected == 300 else expected)


def test_max_output_chars_from_env_layer(tmp_path: Path) -> None:
    environ = _env_with(tmp_path, {"mcp_proxy": {"max_output_chars": 100}}, {"servers": []})
    assert reg.load_registry(environ).config.max_output_chars == 100


# --- validación del registry --------------------------------------------------

@pytest.mark.parametrize("data", [
    [],
    {"servers": "x"},
    {"servers": ["x"]},
    {"servers": [{"id": "bad id", "description": "d", "transport": {"type": "stdio", "command": "c"}}]},
    {"servers": [{"id": "a", "description": " ", "transport": {"type": "stdio", "command": "c"}}]},
    {"servers": [{"id": "a", "description": "d"}]},
    {"servers": [{"id": "a", "description": "d", "transport": {"type": "sse"}}]},
    {"servers": [{"id": "a", "description": "d", "transport": {"type": "stdio"}}]},
    {"servers": [_stdio_server(args="no-lista")]},
    {"servers": [_stdio_server(env=["x"])]},
    {"servers": [_stdio_server(env={"": "x"})]},
    {"servers": [_http_server(), _http_server()]},
    {"servers": [_http_server(roles="ops")]},
    {"servers": [_http_server(allowed_tools=[""])]},
])
def test_invalid_registry_is_rejected(data: Any) -> None:
    with pytest.raises(reg.RegistryError):
        reg.parse_registry(data)


@pytest.mark.parametrize("url", [
    "ftp://mcp.example/x",
    "https://user:pw@mcp.example/x",
    "https://${AECB_HOST}/x",
    "https:///x",
])
def test_invalid_http_urls_are_rejected(url: str) -> None:
    server = _http_server()
    server["transport"]["url"] = url
    with pytest.raises(reg.RegistryError):
        reg.parse_registry({"servers": [server]})


@pytest.mark.parametrize("transport", [
    {"env": {"API_KEY": "literal"}},
    {"env": {"OTHER": "sk-abcdefghijklmnop"}},
    {"args": ["--token", "abc123"]},
    {"args": ["--api-key=abc123"]},
    {"args": ["--header", "ghp_abcdefghijklmnopqrst"]},
    {"args": ["eyJhbGciOi.eyJzdWIiOi.firma"]},
    {"env": {"X": "$HOME"}},
    {"env": {"X": "%USERPROFILE%"}},
    {"env": {"X": "`id`"}},
])
def test_literal_secrets_and_shell_interpolation_are_rejected(transport: Dict[str, Any]) -> None:
    with pytest.raises(reg.RegistryError):
        reg.parse_registry({"servers": [_stdio_server(**transport)]})


def test_literal_header_secret_is_rejected() -> None:
    server = _http_server()
    server["transport"]["headers"] = {"Authorization": "Bearer abc"}
    with pytest.raises(reg.RegistryError):
        reg.parse_registry({"servers": [server]})


def test_placeholders_are_kept_and_resolved_on_demand() -> None:
    data = {"servers": [_stdio_server(args=["--token", "${AECB_T}", "--api-key=${AECB_K}", "-v"],
                                      env={"API_KEY": "${AECB_K}"}, ca_bundle="${AECB_CA}")]}
    spec = reg.parse_registry(data).servers[0]
    assert spec.transport.env_refs() == ("AECB_CA", "AECB_K", "AECB_T")
    resolved = spec.transport.resolve({"AECB_T": "t1", "AECB_K": "k1", "AECB_CA": "/ca.pem"})
    assert resolved.args == ("--token", "t1", "--api-key=k1", "-v")
    assert dict(resolved.env) == {"API_KEY": "k1"}
    assert resolved.ca_bundle == "/ca.pem"
    assert "t1" not in repr(resolved)
    assert "k1" not in repr(resolved)


def test_resolve_fails_closed_without_variable() -> None:
    spec = reg.parse_registry({"servers": [_http_server()]}).servers[0]
    with pytest.raises(reg.RegistryError, match="AECB_TICKETS_TOKEN"):
        spec.transport.resolve({})
    assert dict(spec.transport.resolve({"AECB_TICKETS_TOKEN": "v"}).headers) == {"Authorization": "Bearer v"}


# --- RBAC (CA-21) -------------------------------------------------------------

def _rbac_registry() -> reg.MCPRegistry:
    return reg.parse_registry({"servers": [
        _http_server("public"),
        _http_server("ops-only", roles=["ops"]),
        _http_server("curated", allowed_tools=["get_*", "list_*"], denied_tools=["get_secret"]),
    ]})


def test_server_restricted_to_role_is_invisible_to_others() -> None:
    registry = _rbac_registry()
    assert [s.server_id for s in registry.visible_servers("dev")] == ["public", "curated"]
    assert [s.server_id for s in registry.visible_servers("ops")] == ["public", "ops-only", "curated"]
    assert [s.server_id for s in registry.visible_servers("")] == ["public", "curated"]


def test_authorize_tool_denies_without_revealing_catalog() -> None:
    registry = _rbac_registry()
    with pytest.raises(reg.AccessDeniedError) as denied:
        registry.authorize_tool("ops-only", "restart", "dev")
    with pytest.raises(reg.AccessDeniedError) as missing:
        registry.authorize_tool("nope", "restart", "dev")
    assert str(denied.value).split(":")[0] == str(missing.value).split(":")[0]
    assert registry.authorize_tool("ops-only", "restart", "ops").server_id == "ops-only"


def test_denied_tools_win_over_allowed() -> None:
    registry = _rbac_registry()
    assert registry.can_use_tool("curated", "get_ticket", "dev")
    assert registry.can_use_tool("curated", "list_tickets", "dev")
    assert not registry.can_use_tool("curated", "get_secret", "dev")
    assert not registry.can_use_tool("curated", "delete_ticket", "dev")
    assert not registry.can_use_tool("curated", "", "dev")
    assert not registry.can_use_tool("nope", "get_ticket", "dev")


def test_active_role_is_a_visibility_filter_from_env() -> None:
    registry = _rbac_registry()
    assert registry.active_role({"AECB_MCP_ROLE": " ops "}) == "ops"
    assert registry.active_role({}) == ""


def test_public_dict_and_repr_never_show_secrets() -> None:
    spec = reg.parse_registry({"servers": [_http_server(owner="equipo")]}).servers[0]
    assert spec.public_dict() == {"id": "tickets", "owner": "equipo", "description": "Tickets del equipo"}
    assert "Bearer" not in repr(spec.transport)


# --- sinónimos ----------------------------------------------------------------

def test_synonyms_from_env_layer(tmp_path: Path) -> None:
    environ = _env_with(tmp_path, {"mcp_proxy": {"synonyms": [["pedido", "order"]]}}, {"servers": []})
    assert reg.load_registry(environ).config.synonyms == (("pedido", "order"),)


@pytest.mark.parametrize("raw", [
    "x",
    [["solo"]],
    [["a", ""]],
    [["a", "b" * 41]],
    [["a", "b"]] * 65,
    [["t"] * 17],
])
def test_synonyms_are_bounded(raw: Any) -> None:
    with pytest.raises(reg.RegistryError):
        reg.parse_synonyms(raw)
