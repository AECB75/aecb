#!/usr/bin/env python3
"""
Catálogo de tareas y lectura de entradas de ``llm_run`` (aecb_llm_tasks.py, RF-03).

- Catálogo por defecto: tareas sencillas de una llamada. Son datos: cada proyecto
  las amplía o quita en ``llm.tasks`` (``null`` quita una).
- Los roles ``tool`` y ``code`` eligen el modelo; ``code`` cae a ``only`` y luego
  a ``tool`` salvo ``strict_code_model``.
- ``paths`` se leen dentro de la raíz del proyecto; su contenido solo va al modelo.
- ``private_globs`` se compara con rutas relativas al proyecto.
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any
from collections.abc import Mapping, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_private as private  # noqa: E402

ENCODING = "utf-8"
DEFAULT_MAX_CHARS = 24000

K_INSTRUCTION = "instruction"
K_PARAMS = "params"
K_DEFAULTS = "defaults"
K_FORMAT = "format"
K_MAX_CHARS = "max_chars"
K_MAX_OUTPUT_CHARS = "max_output_chars"
K_MODEL_ROLE = "model_role"
K_ALLOW_EMPTY = "allow_empty_source"
P_CONSTRAINTS = "constraints"

ROLE_TOOL = "tool"
ROLE_CODE = "code"
ROLE_AUTO = "auto"
FORMAT_TEXT = "text"
FORMAT_JSON = "json"
EMPTY_SOURCE = "(sin contexto adicional)"
SOURCE_ERROR = "Pasa 'text' o 'paths', uno de los dos."


class TaskError(RuntimeError):
    """Error controlado: se devuelve como resultado estructurado."""


def _task(instruction: str, params: Sequence[str], max_chars: int = DEFAULT_MAX_CHARS,
          fmt: str = FORMAT_TEXT, **extra: Any) -> dict[str, Any]:
    spec: dict[str, Any] = {K_INSTRUCTION: instruction, K_PARAMS: list(params), K_FORMAT: fmt, K_MAX_CHARS: max_chars}
    spec.update(extra)
    return spec


def _code_task(instruction: str, defaults: Mapping[str, str], allow_empty: bool) -> dict[str, Any]:
    return _task(instruction, ["prompt"], defaults=dict(defaults), model_role=ROLE_CODE, allow_empty_source=allow_empty)


DEFAULT_TASKS: dict[str, dict[str, Any]] = {
    "classify": _task("Clasifica el texto en una sola de estas etiquetas: {labels}. Responde solo con la etiqueta.",
                      ["labels"], 8000),
    "summarize": _task("Resume el texto en español en {max_words} palabras como máximo. Sin preámbulos.",
                       ["max_words"], defaults={"max_words": "120"}),
    "extract": _task("Extrae del texto estos campos: {fields}. Responde solo con un objeto JSON con esas claves; "
                     "usa null si falta un dato.", ["fields"], fmt=FORMAT_JSON),
    "translate": _task("Traduce el texto a {target_lang}. Mantén el formato Markdown y el código sin traducir. "
                       "Responde solo con la traducción.", ["target_lang"], 16000,
                       defaults={"target_lang": "español"}),
    "complete": _task("Continúa el texto o el código de forma natural. Responde solo con la continuación.", [], 8000),
    "code_gen": _code_task(
        "Genera código limpio en {language} que cumpla exactamente esta instrucción: {prompt}. "
        "Restricciones: {constraints}. Devuelve solo el código (y una nota breve solo si falta algún dato).",
        {"language": "auto", P_CONSTRAINTS: "código limpio, tipado y conciso"}, True),
    "code_refactor": _code_task(
        "Refactoriza el código proporcionado siguiendo esta instrucción: {prompt}. Restricciones: {constraints}. "
        "Devuelve el código refactorizado completo o un diff unificado.",
        {P_CONSTRAINTS: "mantener comportamiento externo"}, False),
    "code_test": _code_task(
        "Escribe tests unitarios en {framework} para el código proporcionado cubriendo: {prompt}. "
        "Incluye casos límite y errores.", {"framework": "pytest"}, False),
    "code_prompt": _code_task(
        "Eres un asistente de codificación básica. Responde de forma concisa y precisa a: {prompt}. "
        "Restricciones: {constraints}. Si hay código adjunto, úsalo como única fuente de verdad.",
        {P_CONSTRAINTS: "solo codificación básica; sin cambios fuera de alcance"}, True),
}


def merge_tasks(overrides: Any) -> dict[str, dict[str, Any]]:
    """Catálogo del plugin más el del proyecto. ``null`` quita una tarea; un objeto la añade o la amplía."""
    tasks = {name: dict(spec) for name, spec in DEFAULT_TASKS.items()}
    if not isinstance(overrides, Mapping):
        return tasks
    for name, spec in overrides.items():
        if spec is None:
            tasks.pop(name, None)
        elif isinstance(spec, Mapping) and (name in tasks or spec.get(K_INSTRUCTION)):
            tasks[name] = {**tasks.get(name, {}), **spec}
    return tasks


def build_instruction(spec: Mapping[str, Any], params: Mapping[str, Any]) -> str:
    values = {**spec.get(K_DEFAULTS, {}), **{k: v for k, v in params.items() if v not in (None, "")}}
    missing = [p for p in spec.get(K_PARAMS, []) if p not in values]
    if missing:
        raise TaskError(f"Faltan parámetros: {', '.join(missing)}")
    rendered = {k: ", ".join(map(str, v)) if isinstance(v, list) else str(v) for k, v in values.items()}
    try:
        return str(spec[K_INSTRUCTION]).format(**rendered)
    except (KeyError, IndexError) as exc:
        raise TaskError(f"Instrucción de tarea mal formada: {exc}") from None


within = private.within


def read_paths(paths: Sequence[str], root: Path, max_chars: int) -> tuple[str, bool]:
    """Lee los ficheros dentro de ``root``. El contenido nunca vuelve al agente, solo al modelo."""
    parts: list[str] = []
    total = 0
    truncated = False
    for raw in paths:
        path = Path(raw).resolve() if Path(raw).is_absolute() else (root / raw).resolve()
        if not within(path, root) or not path.is_file():
            raise TaskError(f"Ruta no válida o fuera del proyecto: {raw}")
        text = path.read_text(encoding=ENCODING, errors="replace")
        block = f"--- {path.relative_to(root).as_posix()} ---\n{text}"
        if total + len(block) > max_chars:
            block = block[: max(0, max_chars - total)]
            truncated = True
        parts.append(block)
        total += len(block)
        if truncated:
            break
    return "\n\n".join(parts), truncated


def source(args: Mapping[str, Any], root: Path, max_chars: int, allow_empty: bool = False) -> tuple[str, bool]:
    """Texto de entrada (``text`` o ``paths``) recortado a ``max_chars``."""
    text = args.get("text")
    paths = args.get("paths")
    if text and paths:
        raise TaskError(SOURCE_ERROR)
    if not text and not paths:
        if allow_empty:
            return EMPTY_SOURCE, False
        raise TaskError(SOURCE_ERROR)
    if paths:
        return read_paths([str(p) for p in paths], root, max_chars)
    raw = str(text)
    return raw[:max_chars], len(raw) > max_chars


def is_private(path: str, globs: Sequence[str], root: Path) -> bool:
    """True si ``path`` casa con algún patrón de ``private_globs`` (relativo al proyecto)."""
    return private.is_private(path, globs, root)


def any_private(paths: Any, globs: Sequence[str], root: Path) -> bool:
    if not isinstance(paths, Sequence) or isinstance(paths, (str, bytes)):
        return False
    return any(is_private(str(p), globs, root) for p in paths)
