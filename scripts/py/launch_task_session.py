#!/usr/bin/env python3
"""
Lanzador de nueva sesión de Antigravity para una tarea de TODO.md / shared-backlog.

Resuelve el modelo definido por el usuario mediante aecb_config.py (con fallback
al modelo activo de la sesión actual), calcula el modelo recommended según la
complejidad de la tarea y lanza la conversación vía ConversationService/CreateConversation
usando el modelo del usuario salvo que se acepte explícitamente el recommended.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any
from collections.abc import Callable, Mapping, Sequence
import urllib.error
import urllib.request

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import aecb_config as cfg  # noqa: E402

ENCODING = "utf-8"
CONFIG_KEY_MODEL = "session.default_model"
DEFAULT_MODEL = "flash"
SOURCE_CURRENT = "sesion_actual"
SOURCE_EXPLICIT = "tarea"

ENV_LS_ADDRESS = "ANTIGRAVITY_LS_ADDRESS"
ENV_CSRF_TOKEN = "ANTIGRAVITY_CSRF_TOKEN"
ENV_PROJECT_ID = "ANTIGRAVITY_PROJECT_ID"
CREATE_CONVERSATION_PATH = "/product.v1.ConversationService/CreateConversation"
DEFAULT_TIMEOUT_SECONDS = 5.0
MAX_TITLE_LEN = 80

_SIMPLE_HINTS = ("typo", "readme", "docs", "lint", "format", "chore", "comment", "doc")
_COMPLEX_HINTS = ("arch", "security", "migration", "refactor", "incident", "postmortem", "epic", "auth")


class SessionLaunchError(RuntimeError):
    """Error al preparar o lanzar una nueva sesión de Antigravity."""


def resolve_user_model(
    start: Path | None = None,
    environ: Mapping[str, str] | None = None,
    current_model: str | None = None,
) -> tuple[str, str]:
    """Resuelve (modelo, origen) siguiendo las 3 capas de aecb_config y fallback."""
    loaded = cfg.load(start, environ)
    value, layer = loaded.lookup(CONFIG_KEY_MODEL)
    if isinstance(value, str) and value.strip():
        return value.strip(), layer
    if current_model and current_model.strip():
        return current_model.strip(), SOURCE_CURRENT
    return DEFAULT_MODEL, cfg.LAYER_DEFAULT


def recommend_model(task: Mapping[str, Any]) -> tuple[str, str]:
    """Sugiere (modelo_recommended, motivo) según los metadatos de la tarea."""
    explicit = task.get("recommended_model")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip(), "Recomendado explícitamente en la tarea."
    haystack = " ".join(
        str(task.get(k, "") or "") for k in ("id", "title", "epic", "branch", "detail", "note")
    ).lower()
    if any(hint in haystack for hint in _COMPLEX_HINTS):
        return "pro", "Tarea de arquitectura, seguridad, migración o refactor complejo."
    if any(hint in haystack for hint in _SIMPLE_HINTS):
        return "flash_lite", "Tarea acotada de documentación, formato o ajuste menor."
    return DEFAULT_MODEL, "Tarea estándar de implementación."


def select_model(user_model: str, recommended_model: str, accept_recommended: bool = False) -> str:
    """Devuelve el modelo final: user_model salvo que se acepte recommended."""
    return recommended_model if accept_recommended else user_model


def build_initial_prompt(
    task: Mapping[str, Any],
    repo_path: str,
    handoff_note: str | None = None,
) -> str:
    """Construye el prompt inicial mínimo con tarea, repositorio destino y contexto."""
    task_id = str(task.get("id") or "sin-id")
    title = str(task.get("title") or "Tarea sin título")
    lines: list[str] = [
        f"Trabaja en la tarea `{task_id}`: {title}",
        f"Repositorio destino: `{repo_path}`",
    ]
    if task.get("branch"):
        lines.append(f"Rama: `{task['branch']}`")
    if task.get("issue"):
        lines.append(f"Issue vinculada: #{task['issue']}")
    if task.get("epic"):
        lines.append(f"Épica: `{task['epic']}`")
    note = handoff_note or task.get("handoff_note") or task.get("note") or task.get("detail")
    if note:
        lines.append(f"Contexto / relevo:\n{note}")
    lines.append("Reclama la tarea en shared-backlog si aún no está en curso y sigue el ciclo de verificación del repo.")
    return "\n".join(lines)


def build_conversation_payload(
    task: Mapping[str, Any],
    repo_path: str,
    model: str,
    project_id: str | None = None,
    handoff_note: str | None = None,
) -> dict[str, Any]:
    """Construye el cuerpo JSON para ConversationService/CreateConversation."""
    task_id = str(task.get("id") or "task")
    title = str(task.get("title") or "Nueva tarea")
    conv_title = f"[{task_id}] {title}"[:MAX_TITLE_LEN]
    tags = ["aecb-task"]
    if task.get("epic"):
        tags.append(str(task["epic"]))
    payload: dict[str, Any] = {
        "title": conv_title,
        "model": model,
        "tags": tags,
        "prompt": [{"text": build_initial_prompt(task, repo_path, handoff_note)}],
    }
    if project_id:
        payload["projectId"] = project_id
    return payload


def create_conversation(
    payload: Mapping[str, Any],
    environ: Mapping[str, str] | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Envía CreateConversation al language server de Antigravity."""
    env = os.environ if environ is None else environ
    address = (env.get(ENV_LS_ADDRESS) or "").strip()
    if not address:
        raise SessionLaunchError(f"Falta la variable de entorno {ENV_LS_ADDRESS}.")
    csrf_token = (env.get(ENV_CSRF_TOKEN) or "").strip()
    if not csrf_token:
        raise SessionLaunchError(f"Falta la variable de entorno {ENV_CSRF_TOKEN}.")

    url = f"http://{address}{CREATE_CONVERSATION_PATH}"
    body = json.dumps(dict(payload), ensure_ascii=False).encode(ENCODING)
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": csrf_token,
        },
    )
    do_open = opener or urllib.request.urlopen
    try:
        with do_open(req, timeout=timeout) as resp:
            raw = resp.read().decode(ENCODING)
    except urllib.error.URLError as exc:
        raise SessionLaunchError(f"No se pudo conectar con {url}: {exc}") from exc
    return json.loads(raw) if raw else {}


def _load_task(args: argparse.Namespace) -> dict[str, Any]:
    if args.task_json:
        data = json.loads(Path(args.task_json).read_text(encoding=ENCODING))
        if not isinstance(data, dict):
            raise SessionLaunchError("El fichero --task-json debe contener un objeto JSON.")
        return data
    if not args.title:
        raise SessionLaunchError("Indica --task-json o --title.")
    return {"id": args.id or "task", "title": args.title}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Lanza una nueva sesión de Antigravity para una tarea.")
    parser.add_argument("--task-json", help="Fichero JSON con los metadatos de la tarea.")
    parser.add_argument("--id", help="Identificador de la tarea (si no se usa --task-json).")
    parser.add_argument("--title", help="Título de la tarea (si no se usa --task-json).")
    parser.add_argument("--repo", default=".", help="Ruta del repositorio dueño de la tarea.")
    parser.add_argument("--current-model", default=None, help="Modelo activo de la sesión actual (fallback).")
    parser.add_argument("--accept-recommended", action="store_true", help="Acepta el modelo recommended en vez del del usuario.")
    parser.add_argument("--project-id", default=None, help=f"ProjectId destino (por defecto {ENV_PROJECT_ID}).")
    parser.add_argument("--handoff-note", default=None, help="Nota adicional de contexto o relevo.")
    parser.add_argument("--dry-run", action="store_true", help="No llama al servidor; solo muestra la decisión y payload.")
    parser.add_argument("--json", action="store_true", help="Salida en JSON.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada CLI."""
    args = _build_parser().parse_args(list(argv) if argv is not None else None)
    repo_path = str(Path(args.repo).resolve())
    try:
        task = _load_task(args)
        user_model, user_source = resolve_user_model(Path(repo_path), os.environ, args.current_model)
        rec_model, rec_reason = recommend_model(task)
        selected = select_model(user_model, rec_model, args.accept_recommended)
        project_id = args.project_id or os.environ.get(ENV_PROJECT_ID) or None
        payload = build_conversation_payload(task, repo_path, selected, project_id, args.handoff_note)
        response = None if args.dry_run else create_conversation(payload)
    except (SessionLaunchError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    result = {
        "user_model": user_model,
        "user_model_source": user_source,
        "recommended_model": rec_model,
        "recommended_reason": rec_reason,
        "selected_model": selected,
        "dry_run": bool(args.dry_run),
        "payload": payload,
        "response": response,
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"Modelo seleccionado: {selected} (usuario={user_model} [{user_source}], recommended={rec_model})")
        if response and isinstance(response, dict):
            conv = response.get("conversation", {})
            print(f"Sesión creada: {conv.get('conversationId', 'ok')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
