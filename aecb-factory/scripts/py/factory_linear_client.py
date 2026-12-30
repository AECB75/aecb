#!/usr/bin/env python3
"""Cliente GraphQL opcional y acotado para Linear en modo headless/CI (aecb-factory, $0 stdlib).

Solo se usa bajo opt-in explícito (``--apply``) cuando no hay servidor MCP de Linear
(por ejemplo Woodpecker CI o Claude Code). En Antigravity se prefiere siempre el MCP oficial.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import json
import os
from pathlib import Path
import random
import sys
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import factory_core_bridge as bridge  # noqa: E402
import factory_linear_outbox as lob  # noqa: E402

DEFAULT_API_URL = "https://api.linear.app/graphql"
DEFAULT_TIMEOUT_S = 5.0
MAX_TIMEOUT_S = 5.0
MIN_TIMEOUT_S = 1.0
MAX_RETRIES = 2
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
Transport = Callable[[str, Mapping[str, str], bytes, float], tuple[int, str]]

_Q_ISSUE = (
    "query($id: String!) { issue(id: $id) { id identifier "
    "team { id key states { nodes { id name type } } labels { nodes { id name } } } "
    "labels { nodes { id name } } } }"
)
_Q_TEAM = "query($key: String!) { teams(filter: { key: { eq: $key } }) { nodes { id key } } }"
_M_UPDATE = "mutation($id: String!, $input: IssueUpdateInput!) { issueUpdate(id: $id, input: $input) { success } }"
_M_COMMENT = "mutation($input: CommentCreateInput!) { commentCreate(input: $input) { success } }"
_M_LINK = "mutation($issueId: String!, $url: String!, $title: String!) { attachmentLinkURL(issueId: $issueId, url: $url, title: $title) { success } }"
_M_CREATE = "mutation($input: IssueCreateInput!) { issueCreate(input: $input) { success issue { identifier } } }"
_M_PROJECT_UPDATE = "mutation($input: ProjectUpdateCreateInput!) { projectUpdateCreate(input: $input) { success } }"
_SUCCESS = "success"
_KEY_PRIORITY = "priority"


@dataclass(frozen=True)
class ApplyResult:
    op_id: str
    ok: bool
    detail: str


class LinearApiError(RuntimeError):
    """Error controlado y saneado al invocar la API GraphQL de Linear."""


def validate_api_url(url: str) -> str:
    raw = (url or DEFAULT_API_URL).strip()
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("La URL de la API de Linear debe usar https y host válido.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("URL de API con credenciales embebidas prohibida.")
    return raw


def _http_post(url: str, headers: Mapping[str, str], body: bytes, timeout_s: float) -> tuple[int, str]:
    req = urllib.request.Request(url, data=body, method="POST", headers=dict(headers))
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310 - https validado
            return int(resp.status), resp.read(65536).decode(bridge.ENCODING, errors="replace")
    except urllib.error.HTTPError as exc:
        text = exc.read(4096).decode(bridge.ENCODING, errors="replace") if exc.fp else ""
        return int(exc.code), text
    except (urllib.error.URLError, OSError) as exc:
        redacted, _ = bridge.redact_sensitive(str(exc))
        raise LinearApiError(f"Error de red: {bridge.sanitize_text(redacted)}") from exc


def _backoff(attempt: int) -> float:
    return min(2.0, 0.25 * (2**attempt) + random.uniform(0.0, 0.15))


class LinearClient:
    """Cliente GraphQL mínimo con timeout <= 5s, backoff acotado y caché de metadatos."""

    def __init__(
        self,
        token: str,
        api_url: str = DEFAULT_API_URL,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        transport: Transport | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        clean_token = (token or "").strip()
        if not clean_token:
            raise ValueError("Falta el token de Linear en la variable de entorno configurada.")
        if not MIN_TIMEOUT_S <= timeout_s <= MAX_TIMEOUT_S:
            raise ValueError(f"timeout_s fuera de rango ({MIN_TIMEOUT_S}..{MAX_TIMEOUT_S}s).")
        self._token = clean_token
        self.api_url = validate_api_url(api_url)
        self.timeout_s = float(timeout_s)
        self._transport = transport or _http_post
        self._sleep = sleep_fn
        self._issue_cache: dict[str, dict[str, Any]] = {}

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": self._token,
            "Content-Type": "application/json",
            "User-Agent": "aecb-factory-linear/0.1",
        }

    def query(self, gql: str, variables: Mapping[str, Any]) -> dict[str, Any]:
        body = json.dumps({"query": gql, "variables": dict(variables)}).encode(bridge.ENCODING)
        last_err = "Sin respuesta de Linear."
        for attempt in range(MAX_RETRIES + 1):
            status, raw = self._transport(self.api_url, self._headers(), body, self.timeout_s)
            if status in RETRY_STATUSES and attempt < MAX_RETRIES:
                self._sleep(_backoff(attempt))
                last_err = f"HTTP {status}"
                continue
            if status != 200:
                msg, _ = bridge.redact_sensitive(raw[:160])
                raise LinearApiError(f"HTTP {status}: {bridge.sanitize_text(msg)}")
            return self._parse_gql(raw)
        raise LinearApiError(last_err)

    @staticmethod
    def _parse_gql(raw: str) -> dict[str, Any]:
        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise LinearApiError("Respuesta JSON inválida de Linear.") from exc
        if not isinstance(data, dict):
            raise LinearApiError("Respuesta GraphQL inesperada.")
        errors = data.get("errors")
        if isinstance(errors, list) and errors:
            first = str(errors[0].get("message") if isinstance(errors[0], Mapping) else errors[0])
            redacted, _ = bridge.redact_sensitive(first)
            raise LinearApiError(bridge.sanitize_text(redacted))
        payload = data.get("data")
        return payload if isinstance(payload, dict) else {}

    def _issue(self, identifier: str) -> dict[str, Any]:
        if identifier not in self._issue_cache:
            data = self.query(_Q_ISSUE, {"id": identifier})
            issue = data.get("issue")
            if not isinstance(issue, dict) or not issue.get("id"):
                raise LinearApiError(f"Issue '{identifier}' no encontrada en Linear.")
            self._issue_cache[identifier] = issue
        return self._issue_cache[identifier]

    def _resolve_state_id(self, issue: Mapping[str, Any], payload: Mapping[str, Any]) -> str:
        nodes = (issue.get("team") or {}).get("states", {}).get("nodes", [])
        want_name = str(payload.get("name") or "").strip().lower()
        want_type = str(payload.get("type") or "").strip().lower()
        for node in nodes:
            if want_name and str(node.get("name") or "").strip().lower() == want_name:
                return str(node["id"])
        for node in nodes:
            if want_type and str(node.get("type") or "").strip().lower() == want_type:
                return str(node["id"])
        raise LinearApiError(f"Estado no encontrado en el equipo ({want_name or want_type}).")

    def _apply_label(self, op: lob.LinearOp, issue: Mapping[str, Any]) -> bool:
        target_name = str(op.payload.get("label") or "").strip().lower()
        team_labels = (issue.get("team") or {}).get("labels", {}).get("nodes", [])
        match = next((n["id"] for n in team_labels if str(n.get("name") or "").strip().lower() == target_name), None)
        if not match:
            raise LinearApiError(f"Etiqueta '{op.payload.get('label', '')}' no existe en el equipo.")
        current = [n["id"] for n in (issue.get("labels") or {}).get("nodes", []) if n.get("id")]
        updated = sorted(set(current) | {match}) if op.kind == lob.K_LABEL_ADD else [x for x in current if x != match]
        res = self.query(_M_UPDATE, {"id": issue["id"], "input": {"labelIds": updated}})
        return bool((res.get("issueUpdate") or {}).get(_SUCCESS))

    def _apply_create(self, op: lob.LinearOp) -> bool:
        team_key = str(op.payload.get("team_key") or "").strip().upper()
        team_nodes = (self.query(_Q_TEAM, {"key": team_key}).get("teams") or {}).get("nodes", [])
        if not team_nodes:
            raise LinearApiError(f"Equipo '{team_key}' no encontrado.")
        inp: dict[str, Any] = {
            "teamId": team_nodes[0]["id"],
            "title": str(op.payload.get("title") or ""),
            "description": str(op.payload.get("description") or ""),
        }
        if op.identifier:
            inp["parentId"] = self._issue(op.identifier)["id"]
        if op.payload.get(_KEY_PRIORITY) is not None:
            inp[_KEY_PRIORITY] = int(op.payload[_KEY_PRIORITY])
        res = self.query(_M_CREATE, {"input": inp})
        return bool((res.get("issueCreate") or {}).get(_SUCCESS))

    def _dispatch(self, op: lob.LinearOp) -> bool:
        if op.kind == lob.K_PROJECT_UPDATE:
            inp = {"projectId": op.payload.get("project_id", ""), "body": op.payload.get("body", ""),
                   "health": op.payload.get("health", "onTrack")}
            return bool((self.query(_M_PROJECT_UPDATE, {"input": inp}).get("projectUpdateCreate") or {}).get(_SUCCESS))
        if op.kind == lob.K_CREATE_ISSUE:
            return self._apply_create(op)
        issue = self._issue(op.identifier)
        if op.kind == lob.K_TRANSITION:
            state_id = self._resolve_state_id(issue, op.payload)
            return bool((self.query(_M_UPDATE, {"id": issue["id"], "input": {"stateId": state_id}}).get("issueUpdate") or {}).get(_SUCCESS))
        if op.kind == lob.K_COMMENT:
            inp = {"issueId": issue["id"], "body": str(op.payload.get("body") or "")}
            return bool((self.query(_M_COMMENT, {"input": inp}).get("commentCreate") or {}).get(_SUCCESS))
        if op.kind in (lob.K_LABEL_ADD, lob.K_LABEL_REMOVE):
            return self._apply_label(op, issue)
        if op.kind == lob.K_LINK:
            res = self.query(_M_LINK, {"issueId": issue["id"], "url": op.payload.get("url", ""), "title": op.payload.get("title", "")})
            return bool((res.get("attachmentLinkURL") or {}).get(_SUCCESS))
        raise LinearApiError(f"Operación no soportada: '{op.kind}'.")

    def apply(self, op: lob.LinearOp) -> ApplyResult:
        try:
            ok = self._dispatch(op)
            return ApplyResult(op.op_id, ok, "OK" if ok else "Linear devolvió success=false.")
        except (LinearApiError, ValueError) as exc:
            return ApplyResult(op.op_id, False, str(exc))


def from_env(
    token_env: str,
    api_url: str = DEFAULT_API_URL,
    environ: Mapping[str, str] | None = None,
    transport: Transport | None = None,
) -> LinearClient:
    """Construye ``LinearClient`` leyendo el token exclusivamente del entorno."""
    env = os.environ if environ is None else environ
    token = (env.get(token_env) or "").strip()
    if not token:
        raise ValueError(f"Variable de entorno '{token_env}' vacía o ausente; no se puede ejecutar --apply.")
    return LinearClient(token, api_url=api_url, transport=transport)
