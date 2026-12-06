#!/usr/bin/env python3
"""
Transporte HTTP único de llm (aecb_llm_http.py, RF-02 y RF-18).

Lo usan el cliente LLM, el proxy MCP opcional y el *session sink*. Solo stdlib.

Reglas:

- URL solo ``http``/``https``, con host y sin credenciales embebidas.
- El token se lee del entorno por el *nombre* de la variable (``token_env``), que
  debe empezar por ``AECB_``. Nunca aparece en ``repr``, errores ni telemetría.
- Ninguna redirección se sigue: un 3xx es error. Así una cabecera
  ``Authorization`` nunca viaja a otro host.
- Los errores dicen el código HTTP o la causa, nunca el cuerpo ni las cabeceras.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
import ssl
from typing import Any, Dict, Mapping, Optional
import urllib.error
import urllib.parse
import urllib.request

ENCODING = "utf-8"
TOKEN_ENV_PREFIX = "AECB_"
HEADER_AUTH = "Authorization"

_TOKEN_ENV_RE = re.compile(r"^AECB_[A-Z0-9_]+$")


class HttpError(RuntimeError):
    """Error controlado del transporte: quien llama lo convierte en resultado estructurado.

    ``status`` es el código HTTP si el servidor respondió (0 si no llegó a responder).
    """

    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Convierte cualquier redirección en error en vez de seguirla."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, ANN201 - firma de urllib
        return None


def url_problem(url: str) -> str:
    """Motivo por el que ``url`` no vale como destino (vacío si vale)."""
    parsed = urllib.parse.urlsplit((url or "").strip())
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        return f"URL no válida (solo http/https con host): {safe_url(url)}"
    if parsed.username or parsed.password:
        return "La URL no puede llevar credenciales (usuario:clave@); usa token_env."
    return ""


def safe_url(url: str) -> str:
    """Esquema, host y puerto, sin ruta, consulta ni credenciales (para estado y telemetría)."""
    parsed = urllib.parse.urlsplit((url or "").strip())
    if not parsed.hostname:
        return ""
    host = f"[{parsed.hostname}]" if ":" in parsed.hostname else parsed.hostname
    port = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme}://{host}{port}"


def token_env_problem(token_env: str, environ: Mapping[str, str]) -> str:
    """Motivo por el que ``token_env`` no sirve (vacío si no se declara o si vale)."""
    name = (token_env or "").strip()
    if not name:
        return ""
    if not _TOKEN_ENV_RE.match(name):
        return f"token_env debe ser el nombre de una variable que empiece por {TOKEN_ENV_PREFIX} (mayúsculas)."
    if not (environ.get(name) or "").strip():
        return f"Falta la variable de entorno {name} (token_env)."
    return ""


def auth_headers(token_env: str, environ: Mapping[str, str]) -> Dict[str, str]:
    """Cabecera Bearer leída de la variable ``token_env``. Sin nombre, sin cabecera."""
    problem = token_env_problem(token_env, environ)
    if problem:
        raise HttpError(problem)
    name = (token_env or "").strip()
    if not name:
        return {}
    return {HEADER_AUTH: f"Bearer {environ[name].strip()}"}


def ssl_context(ca_bundle: str) -> Optional[ssl.SSLContext]:
    """Contexto TLS con la CA indicada; ``None`` usa las CA del sistema."""
    path = (ca_bundle or "").strip()
    if not path:
        return None
    try:
        return ssl.create_default_context(cafile=path)
    except (OSError, ssl.SSLError, ValueError) as exc:
        raise HttpError(f"No se puede cargar ca_bundle {path}: {type(exc).__name__}") from None


def _opener(context: Optional[ssl.SSLContext]) -> urllib.request.OpenerDirector:
    handlers: list = [_NoRedirect()]
    if context is not None:
        handlers.append(urllib.request.HTTPSHandler(context=context))
    return urllib.request.build_opener(*handlers)


@dataclass(frozen=True)
class Response:
    """Respuesta cruda: tipo de contenido, cabeceras (en minúsculas) y cuerpo."""

    content_type: str
    headers: Dict[str, str]
    body: bytes


def request(
    url: str,
    payload: Optional[Mapping[str, Any]],
    timeout: float,
    headers: Optional[Mapping[str, str]] = None,
    token_env: str = "",
    environ: Optional[Mapping[str, str]] = None,
    ca_bundle: str = "",
) -> Response:
    """GET (sin ``payload``) o POST JSON con cabeceras extra. Ninguna redirección se sigue."""
    problem = url_problem(url)
    if problem:
        raise HttpError(problem)
    all_headers = {"Content-Type": "application/json", **dict(headers or {}), **auth_headers(token_env, environ or {})}
    data = json.dumps(payload).encode(ENCODING) if payload is not None else None
    where = safe_url(url)
    try:
        req = urllib.request.Request(url, data=data, headers=all_headers)
        with _opener(ssl_context(ca_bundle)).open(req, timeout=timeout) as response:
            body = response.read()
            got = {k.lower(): v for k, v in response.headers.items()}
    except urllib.error.HTTPError as exc:
        if 300 <= exc.code < 400:
            raise HttpError(f"{where} respondió con una redirección (HTTP {exc.code}); no se sigue.", exc.code) from None
        raise HttpError(f"{where} respondió HTTP {exc.code}.", exc.code) from None
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise HttpError(f"{where} no responde: {type(reason).__name__}") from None
    except ValueError:
        raise HttpError(f"{where}: cabecera o petición no válida.") from None
    content_type = got.get("content-type", "").split(";")[0].strip().lower()
    return Response(content_type=content_type, headers=got, body=body)


def request_json(
    url: str,
    payload: Optional[Mapping[str, Any]],
    timeout: float,
    token_env: str = "",
    environ: Optional[Mapping[str, str]] = None,
    ca_bundle: str = "",
) -> Dict[str, Any]:
    """GET (sin ``payload``) o POST JSON. Devuelve el JSON de la respuesta."""
    response = request(url, payload, timeout, token_env=token_env, environ=environ, ca_bundle=ca_bundle)
    try:
        return json.loads(response.body.decode(ENCODING))
    except ValueError:
        raise HttpError(f"{safe_url(url)} devolvió una respuesta que no es JSON.") from None
