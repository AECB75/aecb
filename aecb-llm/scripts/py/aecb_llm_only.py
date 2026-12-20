#!/usr/bin/env python3
"""
Modo ``only`` de llm: sesiones interactivas y headless solo con el modelo del endpoint (aecb_llm_only.py).

- ``claude``: preserva compatibilidad ``x-api-key`` (Claude Code v2.1.353) y ``llm.anthropic_url``.
- ``agy``: reutiliza ``agy_sdk_adapter.py`` (importación perezosa) con ``LocalOpenAIAgentConfig`` o
  ``LiteRTAgentConfig`` ($0 local, p. ej. ``gemma4:12b``).
- Modo *headless*/*one-shot*: ``--prompt``, ``--json``, ``--backend openai|litert`` y log local
  redactado en ``.agents/llm-calls/`` compatible con verificación triple (``llm.delegate_script``).
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import inspect
import json
import os
from pathlib import Path
import re
import shutil
import subprocess  # nosec B404 - lanza claude sin shell
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
import uuid

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_config  # noqa: E402
import aecb_llm as core  # noqa: E402
import aecb_llm_policy as policy  # noqa: E402

TAG = f"[{core.SERVER_NAME}]"
MIN_ONLY_CTX = 32768
RECOMMENDED_ONLY_CTX = 65536
SDK_PACKAGE = "google-antigravity"
LOCAL_KEY = "ollama"
DEFAULT_ONLY_MODEL = "gemma4:12b"
BACKEND_OPENAI = "openai"
BACKEND_LITERT = "litert"
VALID_BACKENDS: Tuple[str, ...] = (BACKEND_OPENAI, BACKEND_LITERT)
LLM_CALLS_REL = Path(".agents") / "llm-calls"
DELEGATE_SCRIPT_KEY = "llm.delegate_script"
DELEGATE_CMD = "gemma-delegate"
BENCH_DIR_ENV = "AECB_BENCH_DIR"
ENCODING = "utf-8"
ONLY_BANNER = f"{TAG} MODO SOLO ENDPOINT: no hay modelo en la nube de Anthropic ni de Google en esta sesión."
REDUCED_RULES = (
    "Reglas mínimas (modo only): ramas <tipo>/<proyecto>/<nombre>; nunca escribas secretos; "
    "tests antes de dar algo por hecho; no hagas merge ni push sin que el usuario lo pida; "
    "si la tarea te supera, dilo y para."
)

SEND_API_KEY_ENV = "AECB_LLM_SEND_API_KEY"
ENV_ANTHROPIC_API_KEY = "ANTHROPIC_API_KEY"
_TRUTHY = frozenset({"1", "true", "yes", "si"})
_SECRET_RES: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]{8,}", re.IGNORECASE),
    re.compile(r"\b(sk-[A-Za-z0-9_\-]{12,}|gh[pousr]_[A-Za-z0-9]{12,}|AKIA[0-9A-Z]{12,})\b"),
    re.compile(r"((?:api[_-]?key|token|password|secret)\s*[=:]\s*)['\"]?([^\s'\"]{6,})['\"]?", re.IGNORECASE),
)


def _candidate_py_dirs() -> Tuple[Path, ...]:
    root = _HERE.parents[2]
    return (root / "scripts" / "py", root / "aecb-cc" / "scripts" / "py")


def _lazy_import_shared(module_name: str) -> Any:
    try:
        return __import__(module_name)
    except ImportError as exc:
        _ = exc
    for pdir in _candidate_py_dirs():
        if (pdir / f"{module_name}.py").is_file():
            if str(pdir) not in sys.path:
                sys.path.insert(0, str(pdir))
            try:
                return __import__(module_name)
            except ImportError:
                return None
    return None


def load_adapter() -> Any:
    """Importación perezosa y segura de ``agy_sdk_adapter`` desde scripts/py/ o espejo."""
    return _lazy_import_shared("agy_sdk_adapter")


def redact_text(text: str) -> Tuple[str, int]:
    """Redacta secretos reutilizando ``instinct_manager.redact_secrets`` más regex stdlib."""
    cleaned, total = str(text or ""), 0
    im = _lazy_import_shared("instinct_manager")
    if im is not None and hasattr(im, "redact_secrets"):
        cleaned, total = im.redact_secrets(cleaned)
    for pat in _SECRET_RES:
        def _repl(match: re.Match[str]) -> str:
            nonlocal total
            total += 1
            return f"{match.group(1)}[REDACTED]" if match.lastindex and match.lastindex >= 2 else "[REDACTED]"
        cleaned = pat.sub(_repl, cleaned)
    return cleaned, total


def resolve_delegate_script(start: Optional[Path] = None, environ: Optional[Mapping[str, str]] = None) -> str:
    """Resuelve el delegador: ``llm.delegate_script`` > ``gemma-delegate`` en ``PATH`` > ``$AECB_BENCH_DIR/gemma4/gemma_delegate.py`` > ``""``."""
    val = str(aecb_config.get(DELEGATE_SCRIPT_KEY, "", start=start, environ=environ) or "").strip()
    if val:
        return val
    env = environ if environ is not None else os.environ
    search_path = env.get("PATH") if environ is not None else None
    if search_path or environ is None:
        found = shutil.which(DELEGATE_CMD, path=search_path)
        if found:
            return found
    bench_dir = str(env.get(BENCH_DIR_ENV) or "").strip()
    if bench_dir:
        return str(Path(bench_dir) / "gemma4" / "gemma_delegate.py")
    return ""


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


def should_send_api_key(
    settings: core.Settings, environ: Mapping[str, str], send_api_key: Optional[bool] = None,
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
    settings: core.Settings, environ: Mapping[str, str], send_api_key: Optional[bool] = None,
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


def agy_config(
    sdk: object, settings: core.Settings, *, backend: str = BACKEND_OPENAI,
    model_path: str = "", repo_root: Optional[Path] = None,
) -> object:
    """Construye la configuración del agente reutilizando ``agy_sdk_adapter`` cuando está disponible."""
    adapter = load_adapter()
    model_name = settings.only_model or DEFAULT_ONLY_MODEL
    if adapter is not None and repo_root is not None and hasattr(sdk, "policy"):
        opts = adapter.AgentOptions(
            workspaces=(repo_root,), repo_root=repo_root, system_instructions=REDUCED_RULES,
        )
        if backend == BACKEND_LITERT:
            return adapter.build_litert_config(model_path or model_name, sdk=sdk, options=opts)
        return adapter.build_openai_config(
            model_name, settings.url, api_key=api_key(settings), sdk=sdk, options=opts,
        )
    if backend == BACKEND_LITERT:
        return getattr(sdk, "LiteRTAgentConfig")(model_path=model_path or model_name)
    config_cls = getattr(sdk, "LocalOpenAIAgentConfig")
    base = {"model": model_name, "base_url": settings.url, "api_key": api_key(settings)}
    try:
        return config_cls(**base, system_instructions=REDUCED_RULES)
    except TypeError:  # versiones del SDK sin system_instructions o sin api_key
        base.pop("api_key")
        return config_cls(**base)


def _write_call_log(repo_root: Path, record: Mapping[str, Any]) -> Path:
    log_dir = Path(repo_root).resolve() / LLM_CALLS_REL
    log_dir.mkdir(parents=True, exist_ok=True)
    target = log_dir / f"{record['call_id']}.json"
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(record), ensure_ascii=False, indent=2) + "\n", encoding=ENCODING)
    os.replace(tmp, target)
    return target


async def _collect_async_iter(stream: Any) -> str:
    return "".join([str(tok) async for tok in stream])


def _invoke_agent_turn(agent: Any, prompt: str) -> Tuple[Any, str]:
    if hasattr(agent, "run"):
        raw = agent.run(prompt)
    elif hasattr(agent, "chat"):
        raw = agent.chat(prompt)
    else:
        raise RuntimeError("El objeto Agent no expone run() ni chat().")
    resp = asyncio.run(raw) if inspect.iscoroutine(raw) else raw
    if isinstance(resp, str):
        return resp, resp
    if hasattr(resp, "text"):
        return resp, str(getattr(resp, "text") or "")
    if hasattr(resp, "__aiter__"):
        text = asyncio.run(_collect_async_iter(resp))
        return resp, text
    return resp, str(resp or "")


def run_headless(
    prompt: str,
    *,
    backend: str = BACKEND_OPENAI,
    settings: Optional[core.Settings] = None,
    repo_root: Optional[Path] = None,
    model_path: str = "",
    sdk: Any = None,
    environ: Optional[Mapping[str, str]] = None,
) -> Dict[str, Any]:
    """Ejecuta una consulta *one-shot* usando ``agy_sdk_adapter`` y registra log redactado en ``.agents/llm-calls/``."""
    chosen = (backend or BACKEND_OPENAI).strip().lower()
    if chosen not in VALID_BACKENDS:
        raise ValueError(f"Backend inválido '{backend}'; válidos: {', '.join(VALID_BACKENDS)}.")
    root = (repo_root or Path.cwd()).resolve()
    env_in = dict(os.environ if environ is None else environ)
    cfg_settings = settings or core.load_settings(root, env_in)
    model_name = cfg_settings.only_model or DEFAULT_ONLY_MODEL
    call_id = f"call-{uuid.uuid4().hex[:12]}"
    delegate = resolve_delegate_script(start=root, environ=env_in)
    redacted_prompt, red_count = redact_text(prompt)
    adapter = load_adapter()
    status, response_text, error_text = "ok", "", ""
    usage: Dict[str, Any] = {}
    try:
        mod = sdk if sdk is not None else (adapter.load_sdk() if adapter is not None else __import__("google.antigravity", fromlist=["*"]))
        agent = getattr(mod, "Agent")(agy_config(mod, cfg_settings, backend=chosen, model_path=model_path, repo_root=root))
        resp, raw_text = _invoke_agent_turn(agent, prompt)
        response_text, resp_red = redact_text(raw_text)
        red_count += resp_red
        if adapter is not None:
            usage = adapter.extract_usage(response=resp, conversation=getattr(agent, "conversation", None))
    except Exception as exc:  # noqa: BLE001 - error controlado en salida JSON y log
        status = "error"
        error_text, err_red = redact_text(str(exc))
        red_count += err_red
    record: Dict[str, Any] = {
        "call_id": call_id, "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "backend": chosen, "model": model_path if (chosen == BACKEND_LITERT and model_path) else model_name,
        "prompt": redacted_prompt, "response": response_text, "error": error_text, "usage": usage,
        "redactions": red_count, "delegate_script": delegate, "triple_check_required": True, "status": status,
    }
    log_path = _write_call_log(root, record)
    record["log_path"] = str(log_path)
    return record


K_REDACTIONS = "redactions"
K_VALIDATOR_RESPONSE = "validator_response"
K_EXIT_CODE = "exit_code"
K_STATUS = "status"
K_RESPONSE = "response"
K_LOG_PATH = "log_path"
K_TRIPLE_CHECK = "triple_check_required"
K_VALIDATE_PASS = "validate_pass"
K_ENVIRON = "environ"


def run_skill_headless(
    skill_name: str,
    prompt: str,
    *,
    repo_root: Optional[Path] = None,
    backend: str = BACKEND_OPENAI,
    sdk: Any = None,
    options: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Ejecuta una skill elegible en el LLM local con guardas ``aecb_private``, redacción y validador."""
    import aecb_llm_skill as skill_helper  # noqa: PLC0415 - carga perezosa modular

    opts = dict(options or {})
    root = (repo_root or Path.cwd()).resolve()
    env_in = dict(os.environ if opts.get(K_ENVIRON) is None else opts[K_ENVIRON])
    cfg_settings = opts.get("settings") or core.load_settings(root, env_in)
    validate_pass = bool(opts.get(K_VALIDATE_PASS, False))
    files: Sequence[str] = tuple(opts.get("files") or ())
    call_id = f"skill-{uuid.uuid4().hex[:12]}"
    delegate = resolve_delegate_script(start=root, environ=env_in)
    redacted_prompt, red_count = redact_text(prompt)
    _, skill_body = skill_helper.load_skill_content(skill_name, root)
    allowed, reason = skill_helper.check_skill_delegation(skill_name, prompt, root, _lazy_import_shared, files=files)
    if not allowed:
        blocked: Dict[str, Any] = {
            "call_id": call_id, "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "backend": backend, "model": cfg_settings.only_model or DEFAULT_ONLY_MODEL, "skill": skill_name,
            "prompt": redacted_prompt, K_RESPONSE: "", "error": reason, "usage": {}, K_REDACTIONS: red_count,
            "delegate_script": delegate, K_TRIPLE_CHECK: True, K_VALIDATE_PASS: validate_pass,
            K_VALIDATOR_RESPONSE: "", K_STATUS: "blocked", K_EXIT_CODE: 2,
        }
        blocked[K_LOG_PATH] = str(_write_call_log(root, blocked))
        return blocked
    full_prompt = skill_helper.build_skill_prompt(skill_name, skill_body, prompt, files=files)
    record = run_headless(full_prompt, backend=backend, settings=cfg_settings, repo_root=root, sdk=sdk, environ=env_in)
    record.update({"skill": skill_name, "prompt": redacted_prompt, K_VALIDATE_PASS: validate_pass, K_VALIDATOR_RESPONSE: "", K_EXIT_CODE: 0 if record[K_STATUS] == "ok" else 1})
    if validate_pass and record[K_STATUS] == "ok":
        val_prompt = skill_helper.build_validator_prompt(skill_name, prompt, record[K_RESPONSE])
        val_rec = run_headless(val_prompt, backend=backend, settings=cfg_settings, repo_root=root, sdk=sdk, environ=env_in)
        record[K_VALIDATOR_RESPONSE] = val_rec.get(K_RESPONSE, "")
        record[K_REDACTIONS] = int(record.get(K_REDACTIONS, 0)) + int(val_rec.get(K_REDACTIONS, 0))
    record[K_LOG_PATH] = str(_write_call_log(root, record))
    return record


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
    adapter = load_adapter()
    try:
        sdk = adapter.load_sdk() if adapter is not None else __import__("google.antigravity", fromlist=["*"])
    except ImportError:
        print(f"{TAG} El modo only de Antigravity necesita el SDK: pip install {SDK_PACKAGE}", file=sys.stderr)
        return 1
    problem = preflight(settings, needs_anthropic=False)  # pragma: no cover - requiere el SDK
    if problem:  # pragma: no cover
        print(f"{TAG} {problem}", file=sys.stderr)
        return 1
    print(ONLY_BANNER)  # pragma: no cover
    asyncio.run(_agy_loop(sdk, settings))  # pragma: no cover
    return 0  # pragma: no cover


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Modo only e invocación headless de aecb-llm.")
    parser.add_argument("--prompt", default="", help="Consulta puntual en modo headless/one-shot.")
    parser.add_argument("--skill", default="", help="Nombre de la skill a delegar al LLM local.")
    parser.add_argument("--validate-pass", action="store_true", help="Ejecuta segunda pasada validadora.")
    parser.add_argument("--file", action="append", default=[], help="Fichero de contexto (validado con aecb_private).")
    parser.add_argument("--backend", choices=VALID_BACKENDS, default=BACKEND_OPENAI)
    parser.add_argument("--model", default="", help=f"Modelo (por defecto llm.only o {DEFAULT_ONLY_MODEL}).")
    parser.add_argument("--model-path", default="", help="Ruta del modelo para backend litert.")
    parser.add_argument("--repo", default=".", help="Raíz del repositorio para .agents/llm-calls/.")
    parser.add_argument("--json", action="store_true", help="Emite el resultado en JSON.")
    args = parser.parse_args(argv)
    root = Path(args.repo).resolve()
    env = dict(os.environ)
    if args.model:
        env["AECB_LLM_ONLY"] = args.model
    settings = core.load_settings(root, env)
    if args.skill:
        try:
            opts = {"settings": settings, "environ": env, "validate_pass": args.validate_pass, "files": args.file}
            result = run_skill_headless(args.skill, args.prompt, repo_root=root, backend=args.backend, options=opts)
        except ValueError as exc:
            err = {K_STATUS: "error", "error": str(exc), K_EXIT_CODE: 2}
            print(json.dumps(err, ensure_ascii=False) if args.json else f"{TAG} {exc}", file=sys.stderr if not args.json else sys.stdout)
            return 2
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else (result[K_RESPONSE] if result[K_STATUS] == "ok" else f"{TAG} {result['error']}"))
        return int(result.get(K_EXIT_CODE, 0 if result[K_STATUS] == "ok" else 1))
    if not args.prompt:
        return run_agy(settings)
    result = run_headless(
        args.prompt, backend=args.backend, settings=settings,
        repo_root=root, model_path=args.model_path, environ=env,
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(result[K_RESPONSE] if result[K_STATUS] == "ok" else f"{TAG} {result['error']}")
    return 0 if result[K_STATUS] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
