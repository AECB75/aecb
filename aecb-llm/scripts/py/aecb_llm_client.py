#!/usr/bin/env python3
"""
Cliente compatible con OpenAI de llm (aecb_llm_client.py, RF-01).

Dos operaciones contra un único endpoint ``llm.url`` que ya incluye ``/v1``
(Ollama en ``/v1``, llama.cpp, vLLM, LM Studio o un gateway):

- ``list_models()``: ``GET {url}/models``.
- ``chat()``: ``POST {url}/chat/completions`` sin streaming, con
  ``response_format`` JSON si se pide y ``reasoning_effort`` si se configura.

El tamaño de contexto lo fija el servidor; la API de OpenAI no tiene ese
parámetro. Ningún campo propio de Ollama (``think``, ``options``, ``format``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Any, Dict, List, Mapping, Optional

import aecb_llm_http as http

K_CONTENT = "content"
K_MESSAGE = "message"


@dataclass(frozen=True)
class ClientConfig:
    """Lo que necesita el cliente. ``environ`` no sale en ``repr`` para no filtrar el token."""

    url: str
    token_env: str = ""
    ca_bundle: str = ""
    reasoning_effort: str = ""
    environ: Optional[Mapping[str, str]] = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class ChatResult:
    """Respuesta normalizada. Los tokens son ``None`` si el servidor no envía ``usage``."""

    content: str
    prompt_tokens: Optional[int]
    completion_tokens: Optional[int]
    duration_ms: int
    raw: Dict[str, Any] = field(repr=False, compare=False)

    def tokens_per_second(self) -> float:
        if not self.completion_tokens or self.duration_ms <= 0:
            return 0.0
        return round(self.completion_tokens / (self.duration_ms / 1000.0), 1)


def _optional_int(value: Any) -> Optional[int]:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


class LLMClient:
    """Cliente de un solo endpoint. Sin estado entre llamadas."""

    def __init__(self, config: ClientConfig) -> None:
        self.config = config
        self.base = config.url.strip().rstrip("/")

    def __repr__(self) -> str:
        return f"LLMClient(url={http.safe_url(self.config.url)!r})"

    def unavailable_reason(self) -> str:
        """Motivo por el que no se puede llamar (vacío si se puede), sin hacer ninguna petición."""
        return http.url_problem(self.config.url) or http.token_env_problem(
            self.config.token_env, self.config.environ or {})

    def _request(self, path: str, payload: Optional[Mapping[str, Any]], timeout: float) -> Dict[str, Any]:
        return http.request_json(
            f"{self.base}{path}",
            payload,
            timeout,
            token_env=self.config.token_env,
            environ=self.config.environ or {},
            ca_bundle=self.config.ca_bundle,
        )

    def list_models(self, timeout: float) -> List[str]:
        data = self._request("/models", None, timeout).get("data")
        if not isinstance(data, list):
            return []
        return [str(item["id"]) for item in data if isinstance(item, Mapping) and item.get("id")]

    def chat(self, model: str, system: str, user: str, json_format: bool, timeout: float) -> ChatResult:
        payload: Dict[str, Any] = {
            "model": model,
            "messages": [{"role": "system", K_CONTENT: system}, {"role": "user", K_CONTENT: user}],
            "stream": False,
        }
        if json_format:
            payload["response_format"] = {"type": "json_object"}
        if self.config.reasoning_effort.strip():
            payload["reasoning_effort"] = self.config.reasoning_effort.strip()
        started = time.monotonic()
        data = self._request("/chat/completions", payload, timeout)
        duration_ms = int((time.monotonic() - started) * 1000)
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], Mapping):
            raise http.HttpError("La respuesta del modelo no trae choices.")
        message = choices[0].get(K_MESSAGE)
        content = message.get(K_CONTENT) if isinstance(message, Mapping) else None
        usage = data.get("usage") if isinstance(data.get("usage"), Mapping) else {}
        return ChatResult(
            content=str(content or "").strip(),
            prompt_tokens=_optional_int(usage.get("prompt_tokens")),
            completion_tokens=_optional_int(usage.get("completion_tokens")),
            duration_ms=duration_ms,
            raw=data,
        )
