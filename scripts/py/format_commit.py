#!/usr/bin/env python3
"""
scripts/py/format_commit.py - Validador y Generador de Mensajes de Commit Estandarizados

Soporta formatos Conventional Commits flexibles y ergonómicos:
  1. Formato extendido de monorepo: [type]-[projects]: <title>  (ej. feat-[doc]: update todo.md)
  2. Formato con guión: type-project: <title>                  (ej. feat-doc: update todo.md)
  3. Formato convencional estándar: type(project): <title>     (ej. feat(doc): update todo.md)
  4. Formato convencional simple: type: <title>                (ej. feat: update todo.md)

Garantiza codificación UTF-8 limpia en cualquier terminal (Windows 11 / Linux / Git Bash / VSCode)
y permite commits interactivos de una sola línea sin bloquear al desarrollador.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import logging
from pathlib import Path
import re
import sys
from typing import List, Optional, Sequence, Tuple

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger: logging.Logger = logging.getLogger("format-commit")

# Configurar codificación UTF-8 estricta para evitar caracteres escapados \u2717 o distorsionados
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError) as exc:
        logger.debug("sys.stdout reconfigure skipped: %s", exc)
if hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError) as exc:
        logger.debug("sys.stderr reconfigure skipped: %s", exc)

ALLOWED_TYPES: frozenset[str] = frozenset({
    "feat", "fix", "patch", "infra", "refactor", "chore", "docs", "doc", "test", "tests",
    "perf", "build", "ci", "sec", "security", "style", "revert",
})

# Lista de proyectos de commit: la declara el repo consumidor en ``projects`` de
# ``.governance/aecb.json`` (aecb_config). Sin lista, vale cualquier slug en minúsculas.
PROJECTS_KEY = "projects"
FROM_CONFIG = object()
PROJECT_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def allowed_projects(start: Optional[Path] = None) -> Optional[frozenset[str]]:
    """Proyectos declarados por el repo consumidor, o ``None`` si no declara ninguno."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import aecb_config  # noqa: E402  (mismo directorio; se espeja junto a este script)

    declared = aecb_config.get(PROJECTS_KEY, None, start)
    if not isinstance(declared, list) or not declared:
        return None
    return frozenset(str(p).strip().lower() for p in declared if str(p).strip())


def project_allowed(proj: str, projects: Optional[frozenset[str]]) -> bool:
    return proj in projects if projects is not None else bool(PROJECT_SLUG_RE.match(proj))


@dataclass(frozen=True)
class CommitValidationResult:
    is_valid: bool
    commit_type: str
    projects: Tuple[str, ...]
    title: str
    body_length: int
    errors: Tuple[str, ...]


def parse_commit_header(first_line: str, projects: Optional[frozenset[str]] = None) -> Tuple[Optional[str], List[str], str]:
    """Parsea el encabezado del commit soportando múltiples sintaxis ergonómicas."""
    line = first_line.strip()
    if not line:
        return None, [], ""

    # 1. Formato monorepo extendido: [type]-[projects]: title  (ej. feat-[doc]: ...)
    m1 = re.match(r"^\[?([a-zA-Z0-9_-]+)\]?[-+]\[([a-zA-Z0-9_,-]+)\]:\s*(.+)$", line)
    if m1:
        t = m1.group(1).lower()
        projs = [p.strip().lower() for p in m1.group(2).split(",") if p.strip()]
        return t, projs, m1.group(3).strip()

    # 2. Formato con guión: type-project: title  (ej. feat-doc: update todo.md)
    m2 = re.match(r"^([a-zA-Z0-9_]+)-([a-zA-Z0-9_-]+):\s*(.+)$", line)
    if m2:
        t = m2.group(1).lower()
        proj = m2.group(2).lower()
        if t in ALLOWED_TYPES and project_allowed(proj, projects):
            return t, [proj], m2.group(3).strip()

    # 3. Formato convencional con ámbito: type(projects): title (ej. feat(doc): ...)
    m3 = re.match(r"^([a-zA-Z0-9_-]+)\(([a-zA-Z0-9_,-]+)\):\s*(.+)$", line)
    if m3:
        t = m3.group(1).lower()
        projs = [p.strip().lower() for p in m3.group(2).split(",") if p.strip()]
        return t, projs, m3.group(3).strip()

    # 4. Formato con barra: type/project: title (ej. feat/doc: ...)
    m4 = re.match(r"^([a-zA-Z0-9_-]+)/([a-zA-Z0-9_-]+):\s*(.+)$", line)
    if m4:
        t = m4.group(1).lower()
        proj = m4.group(2).lower()
        if t in ALLOWED_TYPES and project_allowed(proj, projects):
            return t, [proj], m4.group(3).strip()

    # 5. Formato convencional simple: type: title (ej. feat: update todo.md, docs: ...)
    m5 = re.match(r"^([a-zA-Z0-9_-]+):\s*(.+)$", line)
    if m5:
        t = m5.group(1).lower()
        if t in ALLOWED_TYPES:
            return t, [], m5.group(2).strip()

    return None, [], line


def _validate_header(first_line: str, allowed: Optional[frozenset[str]]) -> Tuple[Optional[str], Sequence[str], str, List[str]]:
    errors: List[str] = []
    commit_type, projects, title = parse_commit_header(first_line, allowed)

    if commit_type is None:
        errors.append(
            f"El formato del titulo no es reconocido: '{first_line}'.\n"
            f"  Formatos validos admitidos:\n"
            f"    - feat-doc: <titulo>              (formato rapido por proyecto)\n"
            f"    - feat(doc): <titulo>             (Conventional Commits estandar)\n"
            f"    - feat-[doc]: <titulo>            (monorepo extendido, ej. feat-[aecb]: ...)\n"
            f"    - feat: <titulo>                  (Conventional Commits simple)\n"
            f"  Tipos permitidos: {', '.join(sorted(ALLOWED_TYPES))}"
        )
        return None, (), "", errors

    if commit_type not in ALLOWED_TYPES:
        errors.append(f"Tipo '{commit_type}' no reconocido. Tipos permitidos: {', '.join(sorted(ALLOWED_TYPES))}")

    for proj in projects:
        if not project_allowed(proj, allowed):
            hint = ", ".join(sorted(allowed)) if allowed is not None else "slug en minúsculas"
            errors.append(f"Proyecto '[{proj}]' no reconocido. Proyectos permitidos: {hint}")

    if not title:
        errors.append("El titulo del commit no puede estar vacio.")

    return commit_type, tuple(projects), title, errors


def _validate_body(lines: Sequence[str], strict: bool) -> Tuple[int, List[str]]:
    errors: List[str] = []
    body_lines = lines[1:]
    if body_lines and not body_lines[0].strip():
        body_lines = body_lines[1:]

    body_text = "\n".join(body_lines).strip()
    body_length = len(body_text)

    if strict and body_length < 20:
        errors.append(
            "Cuerpo explicativo (msg comment) insuficiente o ausente bajo modo estricto. "
            "Debe detallar motivacion, modulos afectados y verificaciones realizadas."
        )
    return body_length, errors


def validate_commit_message(message: str, strict: bool = False, projects: object = FROM_CONFIG) -> CommitValidationResult:
    """Valida un mensaje de commit. ``projects``: lista permitida, ``None`` (cualquier slug) o la del repo."""
    allowed = allowed_projects() if projects is FROM_CONFIG else projects
    raw = message.strip()
    if not raw:
        return CommitValidationResult(False, "", (), "", 0, ("El mensaje de commit esta vacio.",))

    lines = [line for line in raw.splitlines() if not line.strip().startswith("#")]
    if not lines:
        return CommitValidationResult(False, "", (), "", 0, ("El mensaje de commit solo contiene comentarios.",))

    commit_type, projects, title, header_errors = _validate_header(lines[0].strip(), allowed)  # type: ignore[arg-type]
    body_length, body_errors = _validate_body(lines, strict)

    all_errors = header_errors + body_errors
    return CommitValidationResult(
        is_valid=len(all_errors) == 0,
        commit_type=commit_type or "",
        projects=tuple(projects),
        title=title,
        body_length=body_length,
        errors=tuple(all_errors),
    )


def format_commit_message(
    commit_type: str,
    projects: Sequence[str],
    title: str,
    body: str,
) -> str:
    """Genera un mensaje de commit estructurado en formato monorepo canónico."""
    clean_type = commit_type.strip().lower()
    proj_tag = ",".join(p.strip().lower() for p in projects if p.strip())
    clean_title = title.strip()
    clean_body = body.strip()

    header = f"{clean_type}-[{proj_tag}]: {clean_title}" if proj_tag else f"{clean_type}: {clean_title}"
    if clean_body:
        return f"{header}\n\n{clean_body}"
    return header


def _handle_validation_output(result: CommitValidationResult, is_json: bool) -> int:
    if is_json:
        print(json.dumps(asdict(result), indent=2))
        return 0 if result.is_valid else 1

    if result.is_valid:
        projs_str = f"-[{','.join(result.projects)}]" if result.projects else ""
        logger.info("[OK] Mensaje de commit VALIDO: %s%s: %s", result.commit_type, projs_str, result.title)
        if result.body_length > 0:
            logger.info("     Cuerpo explicativo: %d caracteres.", result.body_length)
        else:
            logger.info("     (Modo interactivo: commit de una sola linea aceptado).")
    else:
        logger.error("[FAIL] El mensaje de commit NO cumple las reglas:")
        for err in result.errors:
            logger.error("  [X] %s", err)
    return 0 if result.is_valid else 1


def _extract_msg_to_validate(args: argparse.Namespace) -> Optional[str]:
    if args.validate:
        return args.validate
    if args.validate_file:
        if not args.validate_file.is_file():
            logger.error("[ERROR] Archivo %s no encontrado.", args.validate_file)
            return None
        return args.validate_file.read_text(encoding="utf-8", errors="replace")
    return None


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validador y Generador de Commits Conventional flexibles (soporta type-project: <title>, [type]-[projects]: <title>)."
    )
    parser.add_argument("--validate", "-v", type=str, help="Cadena de texto del mensaje de commit a validar.")
    parser.add_argument("--validate-file", "-f", type=Path, help="Archivo con el mensaje de commit a validar.")
    parser.add_argument("--strict", action="store_true", help="Exige cuerpo explicativo obligatorio de >=20 caracteres.")
    parser.add_argument("--type", "-t", choices=list(ALLOWED_TYPES), help="Tipo de commit.")
    parser.add_argument("--projects", "-p", type=str, help="Proyectos afectados separados por coma (ej. cluster,net,doc).")
    parser.add_argument("--title", type=str, help="Título del commit.")
    parser.add_argument("--body", "-b", type=str, help="Cuerpo explicativo del commit.")
    parser.add_argument("--json", action="store_true", help="Salida en formato JSON.")

    args = parser.parse_args(argv)

    msg_to_validate = _extract_msg_to_validate(args)
    if msg_to_validate is not None:
        result = validate_commit_message(msg_to_validate, strict=args.strict)
        return _handle_validation_output(result, args.json)

    if args.validate_file and msg_to_validate is None:
        return 1

    if args.type and args.title:
        projs = [p.strip() for p in args.projects.split(",") if p.strip()] if args.projects else []
        body = args.body or ""
        formatted = format_commit_message(args.type, projs, args.title, body)
        print(formatted)
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
