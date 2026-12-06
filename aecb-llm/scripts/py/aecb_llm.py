#!/usr/bin/env python3
"""
Núcleo del conector LLM de llm (aecb_llm.py, RF-01 a RF-07).

Habla solo la API compatible con OpenAI contra un único endpoint (``llm.url``,
con ``/v1``). Sin endpoint que responda, el modo ``auto`` se queda en ``off``.

Configuración (``aecb_config``: variable ``AECB_LLM_<CLAVE>``, proyecto, entorno):

| Clave | Por defecto | Notas |
| :--- | :--- | :--- |
| ``llm.mode`` | ``auto`` | ``auto``, ``off``, ``tool``, ``only`` |
| ``llm.url`` | ``http://localhost:11434/v1`` | Solo capa de entorno o variable |
| ``llm.token_env`` | (ninguno) | Nombre de variable ``AECB_*``; solo entorno |
| ``llm.ca_bundle`` | (sistema) | Solo entorno |
| ``llm.allow_private_remote`` | ``false`` | Solo entorno (RF-04) |
| ``llm.tool`` / ``code`` / ``only`` / ``fim`` | (ninguno) | Nombres de modelo del endpoint |
| ``llm.reasoning_effort`` | ``none`` | ``""`` para no enviarlo |
| ``llm.timeout_s`` | ``120`` | |
| ``llm.max_output_chars`` | ``8000`` | También por tarea (RF-06) |
| ``llm.tasks`` / ``private_globs`` / ``private_policy`` | | Catálogo y ficheros privados |

El plugin no trae nombres de modelo ni URLs de nadie: van en ``env.json``.
CLI en ``aecb_llm_ops.py`` (``python aecb_llm.py status|run|...``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_config  # noqa: E402
import aecb_llm_client as client  # noqa: E402
import aecb_llm_env  # noqa: E402
import aecb_llm_http as http  # noqa: E402
import aecb_llm_policy as policy  # noqa: E402
import aecb_llm_tasks as tasks  # noqa: E402
import aecb_llm_telemetry as telemetry  # noqa: E402
import aecb_private as private  # noqa: E402

SERVER_NAME = "aecb-llm"
KEY_ROOT = "llm"
ENCODING = "utf-8"

MODE_AUTO = "auto"
MODE_OFF = "off"
MODE_TOOL = "tool"
MODE_ONLY = "only"
MODES = (MODE_AUTO, MODE_OFF, MODE_TOOL, MODE_ONLY)

DEFAULT_URL = "http://localhost:11434/v1"
DEFAULT_TIMEOUT_S = 120
DEFAULT_REASONING_EFFORT = "none"
PROBE_TIMEOUT_S = 0.8
POLICY_ASK = private.POLICY_ASK
POLICY_BLOCK = private.POLICY_BLOCK
JSON_RETRY_SUFFIX = " Responde únicamente con un objeto JSON válido, sin texto adicional."
K_ERROR = "error"
K_DURATION = "duration_ms"


class LLMError(RuntimeError):
    """Error controlado: se devuelve como resultado estructurado, nunca como excepción al agente."""


@dataclass(frozen=True)
class Settings:
    mode: str
    url: str
    tool_model: str = ""
    code_model: str = ""
    only_model: str = ""
    fim_model: str = ""
    token_env: str = ""
    ca_bundle: str = ""
    reasoning_effort: str = DEFAULT_REASONING_EFFORT
    timeout_s: float = DEFAULT_TIMEOUT_S
    max_output_chars: int = policy.DEFAULT_MAX_OUTPUT_CHARS
    allow_private_remote: bool = False
    anthropic_url: str = ""
    strict_code_model: bool = False
    tasks: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    private_globs: Tuple[str, ...] = ()
    private_policy: str = POLICY_ASK
    project_file: Optional[Path] = None
    env_error: str = ""
    telemetry: telemetry.TelemetryConfig = telemetry.TelemetryConfig()
    environ: Mapping[str, str] = field(default_factory=dict, repr=False, compare=False)

    @property
    def destination(self) -> str:
        return policy.destination(self.url)

    @property
    def private_allowed(self) -> bool:
        return policy.private_allowed(self.destination, self.allow_private_remote)

    def client(self) -> client.LLMClient:
        return client.LLMClient(client.ClientConfig(self.url, self.token_env, self.ca_bundle,
                                                    self.reasoning_effort, self.environ))


@dataclass
class Status:
    mode: str
    effective: str
    url: str
    destination: str
    private_allowed: bool
    reachable: bool
    tool_model: str
    tool_model_present: bool
    code_model: str = ""
    code_model_present: bool = False
    models: List[str] = field(default_factory=list)
    reason: str = ""


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in ("1", "true", "yes", "si")


def _as_number(value: Any, default: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if number > 0 else default


merged_private_globs = private.merged_globs
strictest_policy = private.strictest_policy


def _env_error(cfg: aecb_config.Config) -> str:
    if cfg.env.error:
        return cfg.env.error
    env_dir = cfg.environ.get(aecb_config.ENV_DIR_VAR, "").strip()
    if env_dir and not Path(env_dir).expanduser().is_dir():
        return f"{aecb_config.ENV_DIR_VAR} apunta a {env_dir}, que no existe."
    return ""


def load_settings(start: Optional[Path] = None, environ: Optional[Mapping[str, str]] = None) -> Settings:
    cfg = aecb_config.load(start, environ)

    def get(key: str, default: Any = "") -> Any:
        value = cfg.get(f"{KEY_ROOT}.{key}")
        return default if value is None else value

    mode = str(get("mode", MODE_AUTO)).lower()
    return Settings(
        mode=mode if mode in MODES else MODE_AUTO,
        url=str(get("url", DEFAULT_URL)).strip().rstrip("/"),
        tool_model=str(get("tool")),
        code_model=str(get("code")),
        only_model=str(get("only")),
        fim_model=str(get("fim")),
        token_env=str(get("token_env")).strip(),
        ca_bundle=str(get("ca_bundle")).strip(),
        reasoning_effort=str(get("reasoning_effort", DEFAULT_REASONING_EFFORT)).strip(),
        timeout_s=float(_as_number(get("timeout_s"), DEFAULT_TIMEOUT_S)),
        max_output_chars=_as_number(get("max_output_chars"), policy.DEFAULT_MAX_OUTPUT_CHARS),
        allow_private_remote=_as_bool(get("allow_private_remote", False)),
        anthropic_url=str(get("anthropic_url")).strip().rstrip("/"),
        strict_code_model=_as_bool(get("strict_code_model", False)),
        tasks=tasks.merge_tasks(get("tasks", None)),
        private_globs=merged_private_globs(cfg),
        private_policy=strictest_policy(cfg),
        project_file=cfg.project.path,
        env_error=_env_error(cfg),
        telemetry=telemetry.load_config(cfg),
        environ=dict(cfg.environ),
    )


def model_present(model: str, models: Sequence[str]) -> bool:
    return bool(model) and (model in models or f"{model}:latest" in models)


def get_status(settings: Settings) -> Status:
    """Modo pedido y efectivo. Sin petición en ``off`` ni con ``token_env`` inválido (CA-04)."""
    status = Status(settings.mode, MODE_OFF, http.safe_url(settings.url), settings.destination,
                    settings.private_allowed, False, settings.tool_model, False, settings.code_model)
    if settings.mode == MODE_OFF:
        status.reason = "Modo off."
        return status
    llm = settings.client()
    status.reason = llm.unavailable_reason()
    if status.reason:
        return status
    try:
        status.models = sorted(llm.list_models(PROBE_TIMEOUT_S))
    except http.HttpError as exc:
        status.reason = str(exc)
        return status
    status.reachable = True
    status.tool_model_present = model_present(settings.tool_model, status.models)
    status.code_model_present = model_present(settings.code_model, status.models)
    if not settings.tool_model:
        status.reason = settings.env_error or "Sin modelo de herramienta (llm.tool)."
    elif not status.tool_model_present:
        status.reason = f"El endpoint no anuncia el modelo {settings.tool_model}."
    else:
        status.effective = MODE_TOOL
    return status


def resolve_model(settings: Settings, spec: Mapping[str, Any], args: Mapping[str, Any]) -> Tuple[str, str]:
    """(modelo, motivo del respaldo o ``""``) según el rol de la tarea y el que pida la llamada."""
    override = str(args.get(tasks.K_MODEL_ROLE) or "").strip().lower()
    role = override if override in (tasks.ROLE_TOOL, tasks.ROLE_CODE) else str(
        spec.get(tasks.K_MODEL_ROLE) or tasks.ROLE_TOOL).lower()
    if role == tasks.ROLE_CODE:
        if settings.code_model:
            return settings.code_model, ""
        if settings.strict_code_model:
            raise LLMError("Sin modelo de código (llm.code) con strict_code_model=true.")
        if settings.only_model:
            return settings.only_model, "fallback:only"
        if settings.tool_model:
            return settings.tool_model, "fallback:tool"
        raise LLMError(settings.env_error or "Sin modelo de código ni respaldo (llm.code/tool).")
    if not settings.tool_model:
        raise LLMError(settings.env_error or "Sin modelo de herramienta (llm.tool).")
    return settings.tool_model, ""


def _chat(settings: Settings, model: str, instruction: str, content: str, json_format: bool) -> client.ChatResult:
    llm = settings.client()
    result = llm.chat(model, instruction, content, json_format, settings.timeout_s)
    if not json_format:
        return result
    try:
        json.loads(result.content)
        return result
    except ValueError:
        retry = llm.chat(model, instruction + JSON_RETRY_SUFFIX, content, True, settings.timeout_s)
    try:
        json.loads(retry.content)
    except ValueError:
        raise LLMError("La respuesta del modelo no es JSON válido.") from None
    return retry


def _check_private(settings: Settings, args: Mapping[str, Any], root: Path, allow_paths: bool) -> bool:
    """True si hay ficheros privados en ``paths``; error si el destino no los admite (CA-06)."""
    if args.get("paths") and not allow_paths:
        raise LLMError("En modo remoto llm_run no acepta paths: pasa el texto en 'text'.")
    private = tasks.any_private(args.get("paths"), settings.private_globs, root)
    if private and not settings.private_allowed:
        raise LLMError("Ficheros privados y destino remoto: no se envían "
                       "(llm.allow_private_remote en la capa de entorno lo permite).")
    return private


def _run(settings: Settings, args: Mapping[str, Any], root: Path, allow_paths: bool,
         result: Dict[str, Any]) -> Tuple[str, Optional[client.ChatResult], bool]:
    if settings.mode == MODE_OFF:
        raise LLMError("Conector LLM desactivado (mode=off).")
    name = str(args.get("task", ""))
    spec = settings.tasks.get(name)
    if spec is None:
        raise LLMError(f"Tarea desconocida '{name}'. Disponibles: {', '.join(sorted(settings.tasks))}")
    private = _check_private(settings, args, root, allow_paths)
    model, fallback = resolve_model(settings, spec, args)
    result.update({"model": model, "fallback_used": bool(fallback)})
    if fallback:
        result["fallback_reason"] = fallback
    instruction = tasks.build_instruction(spec, args.get(tasks.K_PARAMS) or {})
    content, truncated = tasks.source(args, root, int(spec.get(tasks.K_MAX_CHARS, tasks.DEFAULT_MAX_CHARS)),
                                      bool(spec.get(tasks.K_ALLOW_EMPTY, False)))
    result["truncated"] = truncated
    fmt = str(spec.get(tasks.K_FORMAT) or tasks.FORMAT_TEXT)
    chat = _chat(settings, model, instruction, content, fmt == tasks.FORMAT_JSON)
    limit = _as_number(spec.get(tasks.K_MAX_OUTPUT_CHARS), settings.max_output_chars)
    output = policy.apply_output_budget(chat.content, limit, fmt)
    if output.error:
        raise LLMError(output.error)
    result.update(policy.result_fields(output))
    prompt = instruction if content == tasks.EMPTY_SOURCE else content
    return prompt, chat, private


def run_task(settings: Settings, args: Mapping[str, Any], root: Optional[Path] = None,
             allow_paths: bool = True) -> Dict[str, Any]:
    """Ejecuta una tarea del catálogo. Siempre devuelve un dict; ``error`` si algo falla."""
    started = time.monotonic()
    base = (root or Path.cwd()).resolve()
    result: Dict[str, Any] = {"model": settings.tool_model, K_DURATION: 0, "truncated": False,
                              "fallback_used": False}
    prompt, chat, private = "", None, False
    try:
        prompt, chat, private = _run(settings, args, base, allow_paths, result)
    except (LLMError, tasks.TaskError, http.HttpError) as exc:
        result[K_ERROR] = str(exc)
    result[K_DURATION] = int((time.monotonic() - started) * 1000)
    name = str(args.get("task", ""))
    log_usage(result, name, base)
    telemetry.record_run(settings, base, name, prompt, result, chat, private)
    return result


def usage_log_path(root: Optional[Path] = None) -> Optional[Path]:
    common = aecb_llm_env.git_common_dir((root or Path.cwd()).resolve())
    return common / SERVER_NAME / "usage.jsonl" if common else None


def log_usage(result: Mapping[str, Any], task: str, root: Optional[Path] = None) -> None:
    """Una línea por llamada, sin contenido: tarea, modelo, duración, bytes y si hubo error."""
    path = usage_log_path(root)
    if path is None:
        return
    line = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "task": task, "model": result.get("model", ""),
            K_DURATION: result.get(K_DURATION, 0), "bytes_out": len(str(result.get("result", ""))),
            "ok": K_ERROR not in result}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding=ENCODING) as handle:
            handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError:
        return


if __name__ == "__main__":  # pragma: no cover - la CLI vive en aecb_llm_ops
    import aecb_llm_ops  # noqa: PLC0415

    sys.exit(aecb_llm_ops.main())
