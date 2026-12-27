#!/usr/bin/env python3
"""
Helper de ejecución delegada de skills en el LLM local (aecb_llm_skill.py, Issue #275).

- Valida el nombre de skill y confina la lectura dentro de ``skills/`` (anti path traversal).
- Comprueba ``skill_router.is_local_delegation_allowed`` (fail-closed) y ``aecb_private``.
- Construye el prompt acotado de la skill y ejecuta opcionalmente la segunda pasada validadora.

Python 3.12+ stdlib pura.
"""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any
from collections.abc import Callable, Sequence

DIR_SKILLS = "skills"
SKILL_FILE = "SKILL.md"
ENCODING = "utf-8"
MAX_SKILL_CHARS = 8000
MAX_VALIDATE_DRAFT_CHARS = 6000
_SKILL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_PATH_TOKEN_RE = re.compile(r"[A-Za-z0-9_.\-/\\]+(?:\.[A-Za-z0-9]{1,8}|/[A-Za-z0-9_.\-/]+)")


def validate_skill_name(skill_name: str) -> str:
    """Rechaza nombres vacíos, separadores de ruta o secuencias '..'."""
    name = (skill_name or "").strip()
    if not name or ".." in name or "/" in name or "\\" in name or not _SKILL_NAME_RE.match(name):
        raise ValueError(f"Nombre de skill inválido o con path traversal: '{skill_name}'.")
    return name


def load_skill_content(skill_name: str, repo_root: Path) -> tuple[Path, str]:
    """Localiza y lee ``skills/<skill_name>/SKILL.md`` verificando confinamiento en ``skills/``."""
    clean = validate_skill_name(skill_name)
    skills_dir = (repo_root.resolve() / DIR_SKILLS).resolve()
    target = (skills_dir / clean / SKILL_FILE).resolve()
    try:
        target.relative_to(skills_dir)
    except ValueError as exc:
        raise ValueError(f"Ruta de skill fuera de '{DIR_SKILLS}/': '{skill_name}'.") from exc
    if not target.is_file():
        raise ValueError(f"No existe la skill '{clean}' ({target}).")
    return target, target.read_text(encoding=ENCODING, errors="replace")


def check_private_inputs(
    prompt: str, files: Sequence[str], repo_root: Path, lazy_import: Callable[[str], Any],
) -> str | None:
    """Devuelve el motivo si algún fichero/token casa con ``llm.private_globs``."""
    aecb_cfg = lazy_import("aecb_config")
    aecb_priv = lazy_import("aecb_private")
    if aecb_cfg is None or aecb_priv is None:
        return None
    try:
        cfg = aecb_cfg.load(repo_root)
        globs = aecb_priv.merged_globs(cfg)
    except Exception as exc:  # noqa: BLE001 - sin config válida se sigue con reglas de skill_router
        _ = exc
        return None
    if not globs:
        return None
    candidates: list[str] = list(files) + _PATH_TOKEN_RE.findall(prompt or "")
    for raw in candidates:
        if aecb_priv.is_private(raw, globs, repo_root.resolve()):
            return f"bloqueado por ruta privada aecb_private ({raw})"
    return None


def check_skill_delegation(
    skill_name: str,
    prompt: str,
    repo_root: Path,
    lazy_import: Callable[[str], Any],
    files: Sequence[str] = (),
) -> tuple[bool, str]:
    """Comprueba de forma fail-closed si la skill y el prompt pueden delegarse localmente."""
    priv_reason = check_private_inputs(prompt, files, repo_root, lazy_import)
    if priv_reason:
        return False, priv_reason
    router = lazy_import("skill_router")
    if router is None or not hasattr(router, "is_local_delegation_allowed"):
        return False, "skill_router no disponible (fail-closed)"
    return router.is_local_delegation_allowed(prompt, files=files, skill_name=skill_name, repo_root=repo_root)


def build_skill_prompt(skill_name: str, skill_body: str, user_prompt: str, files: Sequence[str] = ()) -> str:
    """Construye el prompt acotado para ejecutar una skill en el LLM local."""
    trimmed_body = (skill_body or "")[:MAX_SKILL_CHARS]
    files_line = f"\nFicheros de contexto: {', '.join(files)}\n" if files else "\n"
    return (
        f"[Skill delegada: {skill_name}]\n"
        f"Sigue las instrucciones de esta skill sobre la tarea acotada del usuario.{files_line}\n"
        f"--- SKILL.md ---\n{trimmed_body}\n--- FIN SKILL.md ---\n\n"
        f"Tarea:\n{user_prompt}"
    )


def build_validator_prompt(skill_name: str, user_prompt: str, draft_response: str) -> str:
    """Construye el prompt de segunda pasada validadora (triple verificación)."""
    draft = (draft_response or "")[:MAX_VALIDATE_DRAFT_CHARS]
    return (
        f"Valida la siguiente respuesta generada para la skill '{skill_name}'. "
        f"Revisa exactitud, omisiones, riesgos de seguridad y alucinaciones. "
        f"Responde brevemente con VEREDICTO (OK|PARCIAL|INCORRECTO) y hallazgos.\n\n"
        f"Tarea original:\n{user_prompt}\n\n"
        f"Respuesta a validar:\n{draft}"
    )
