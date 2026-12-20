#!/usr/bin/env python3
"""
Modo ``only`` de llm: sesiones solo con el modelo del endpoint (aecb_llm_only.py, RF-10).

- ``claude``: Claude Code necesita la API de Anthropic. Usa ``llm.anthropic_url``;
  si falta y el destino es local con ``llm.url`` acabado en ``/v1``, la deriva
  quitando ``/v1`` (Ollama sirve las dos APIs en el mismo puerto). Si no puede,
  explica qué falta y no arranca. Las variables solo valen para ese proceso.
- ``agy``: SDK de Antigravity (``pip install google-antigravity``) con
  ``LocalOpenAIAgentConfig`` contra ``llm.url``. Dependencia blanda.
- Con ``llm.token_env`` se pasa el token en vez de ``"ollama"``.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess  # nosec B404 - lanza claude sin shell
import sys
from typing import Dict, List, Mapping, Optional, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_llm as core  # noqa: E402
import aecb_llm_policy as policy  # noqa: E402

TAG = f"[{core.SERVER_NAME}]"
MIN_ONLY_CTX = 32768
RECOMMENDED_ONLY_CTX = 65536
SDK_PACKAGE = "google-antigravity"
LOCAL_KEY = "ollama"
ONLY_BANNER = f"{TAG} MODO SOLO ENDPOINT: no hay modelo en la nube de Anthropic ni de Google en esta sesión."
REDUCED_RULES = (
    "Reglas mínimas (modo only): ramas <tipo>/<proyecto>/<nombre>; nunca escribas secretos; "
    "tests antes de dar algo por hecho; no hagas merge ni push sin que el usuario lo pida; "
    "si la tarea te supera, dilo y para."
)


def anthropic_url(settings: core.Settings) -> str:
    """URL de la API de Anthropic para Claude Code, o ``""`` si no se puede saber."""
    if settings.anthropic_url:
        return settings.anthropic_url
    if settings.destination == policy.DEST_LOCAL and settings.url.endswith("/v1"):
        return settings.url[: -len("/v1")]
    return ""


def api_key(settings: core.Settings) -> str:
    if settings.token_env:
        return (settings.environ.get(settings.token_env) or "").strip()
    return LOCAL_KEY


def context_warning(environ: Mapping[str, str], settings: core.Settings) -> str:
    """Aviso si ``OLLAMA_CONTEXT_LENGTH`` es pequeño para un agente (solo destino local)."""
    if settings.destination != policy.DEST_LOCAL:
        return ""
    raw = (environ.get("OLLAMA_CONTEXT_LENGTH") or "").strip()
    if not raw:
        return f"Comprueba que el servidor tiene al menos {RECOMMENDED_ONLY_CTX // 1024}k de contexto."
    try:
        value = int(raw)
    except ValueError:
        return f"OLLAMA_CONTEXT_LENGTH={raw} no es un número."
    return f"OLLAMA_CONTEXT_LENGTH={value} es menor de {MIN_ONLY_CTX}." if value < MIN_ONLY_CTX else ""


SEND_API_KEY_ENV = "AECB_LLM_SEND_API_KEY"
ENV_ANTHROPIC_API_KEY = "ANTHROPIC_API_KEY"
_TRUTHY = frozenset({"1", "true", "yes", "si"})


def should_send_api_key(
    settings: core.Settings,
    environ: Mapping[str, str],
    send_api_key: Optional[bool] = None,
) -> bool:
    """True si se debe enviar ``ANTHROPIC_API_KEY`` (compatibilidad ``x-api-key`` de Claude Code v2.1.353)."""
    if send_api_key is not None:
        return bool(send_api_key)
    if getattr(settings, "send_api_key", False):
        return True
    raw_flag = str(environ.get(SEND_API_KEY_ENV) or settings.environ.get(SEND_API_KEY_ENV) or "").strip().lower()
    if raw_flag in _TRUTHY:
        return True
    return bool(settings.token_env)


def claude_env(
    settings: core.Settings,
    environ: Mapping[str, str],
    send_api_key: Optional[bool] = None,
) -> Dict[str, str]:
    env = dict(environ)
    token = api_key(settings)
    updates = {
        "ANTHROPIC_BASE_URL": anthropic_url(settings),
        "ANTHROPIC_AUTH_TOKEN": token,
        "AECB_LLM_MODE": core.MODE_ONLY,
    }
    if should_send_api_key(settings, environ, send_api_key):
        existing_key = (env.get(ENV_ANTHROPIC_API_KEY) or "").strip()
        updates[ENV_ANTHROPIC_API_KEY] = token if (settings.token_env and token) else (existing_key or token)
    else:
        updates[ENV_ANTHROPIC_API_KEY] = ""
    env.update(updates)
    return env


def claude_argv(settings: core.Settings, extra: Sequence[str], claude: str = "claude") -> List[str]:
    return [claude, "--model", settings.only_model, *extra]


def preflight(settings: core.Settings, needs_anthropic: bool) -> Optional[str]:
    """Motivo por el que no se puede arrancar, o ``None``."""
    if not settings.only_model:
        return "Falta llm.only (modelo del modo only)."
    if needs_anthropic and not anthropic_url(settings):
        return ("Claude Code necesita un endpoint con API de Anthropic: define llm.anthropic_url "
                "en la capa de entorno (con destino remoto no se puede derivar de llm.url).")
    status = core.get_status(settings)
    if not status.reachable:
        return status.reason
    if not core.model_present(settings.only_model, status.models):
        return f"El endpoint no anuncia el modelo {settings.only_model}."
    return None


def run_claude(settings: core.Settings, extra: Sequence[str], environ: Optional[Mapping[str, str]] = None) -> int:
    env_in = dict(os.environ if environ is None else environ)
    problem = preflight(settings, needs_anthropic=True)
    if problem:
        print(f"{TAG} {problem}", file=sys.stderr)
        return 1
    claude = shutil.which("claude")
    if not claude:
        print(f"{TAG} No encuentro el ejecutable claude en el PATH.", file=sys.stderr)
        return 1
    print(ONLY_BANNER)
    warning = context_warning(env_in, settings)
    if warning:
        print(f"  {warning}")
    return subprocess.call(claude_argv(settings, extra, claude), env=claude_env(settings, env_in))  # noqa: S603


def agy_config(sdk: object, settings: core.Settings) -> object:
    config_cls = getattr(sdk, "LocalOpenAIAgentConfig")
    base = {"model": settings.only_model, "base_url": settings.url, "api_key": api_key(settings)}
    try:
        return config_cls(**base, system_instructions=REDUCED_RULES)
    except TypeError:  # versiones del SDK sin system_instructions o sin api_key
        base.pop("api_key")
        return config_cls(**base)


async def _agy_loop(sdk: object, settings: core.Settings) -> None:  # pragma: no cover - interactivo
    async with getattr(sdk, "Agent")(agy_config(sdk, settings)) as agent:
        while True:
            try:
                prompt = input("agy-llm> ").strip()
            except EOFError:
                return
            if prompt in ("", "exit", "salir"):
                return
            async for token in await agent.chat(prompt):
                print(token, end="", flush=True)
            print()


def run_agy(settings: core.Settings) -> int:
    try:
        import google.antigravity as sdk  # noqa: PLC0415 - dependencia blanda
    except ImportError:
        print(f"{TAG} El modo only de Antigravity necesita el SDK: pip install {SDK_PACKAGE}", file=sys.stderr)
        return 1
    problem = preflight(settings, needs_anthropic=False)  # pragma: no cover - requiere el SDK
    if problem:  # pragma: no cover
        print(f"{TAG} {problem}", file=sys.stderr)
        return 1
    import asyncio  # noqa: PLC0415  # pragma: no cover

    print(ONLY_BANNER)  # pragma: no cover
    asyncio.run(_agy_loop(sdk, settings))  # pragma: no cover
    return 0  # pragma: no cover
