#!/usr/bin/env python3
"""
Plantilla base de documentos (doc_templates.py): esqueleto común y extensiones.

Todos los documentos del harness (REQ, PLAN, DOCS, REVIEW, ADR, POSTMORTEM...)
heredan ``TEMPLATE_BASE.md``: cabecera, ``0. Estado actual``, ``1. Contexto y
objetivos``, el cuerpo propio del tipo, ``Criterios de aceptación``, ``Paridad``,
``Preguntas abiertas`` y ``Referencias``, en ese orden.

Puntos de extensión: el repo consumidor declara en ``.governance/docs-map.json``

    {"template_extensions": {"REQ": ["ruta/seccion.md"], "*": ["ruta/comun.md"]}}

y su contenido se inserta en el marcador ``<!-- aecb-extensions -->`` al instanciar
la plantilla, sin tocar el plugin. ``*`` vale para todos los tipos.

Si el repo no tiene una plantilla, se usa la que trae el plugin.

Issues, PR y notas de tarea comparten ``WORK_ITEM_SECTIONS`` (#93); ``check``
también revisa ``.github/`` del repo.

Uso::

    python doc_templates.py check [carpeta] [--repo <raíz>]

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
from collections.abc import Iterable, Sequence

_HERE = Path(__file__).resolve().parent
ENCODING = "utf-8"
EXTENSION_MARKER = "<!-- aecb-extensions -->"
EXTENSIONS_KEY = "template_extensions"
ALL_KINDS = "*"
DOCS_MAP_REL = Path(".governance") / "docs-map.json"
BASE_TEMPLATE = "TEMPLATE_BASE.md"
HEADER_FIELDS = ("**ID de Tarea**", "**Fecha**", "**Estado**", "**Ubicación en el repo**")
LEADING_SECTIONS = ("Estado actual", "Contexto y objetivos")
TRAILING_SECTIONS = ("Criterios de aceptación", "Paridad", "Preguntas abiertas", "Referencias")
# Issues, PR y tareas de TODO.md comparten estas secciones, en este orden (#93).
WORK_ITEM_SECTIONS = ("Motivación", "Criterios de aceptación", "Paridad", "Artefactos")
GITHUB_TEMPLATES = (".github/pull_request_template.md", ".github/ISSUE_TEMPLATE")
_DIR_AECB_CC = "aecb-cc"
_DIR_GOVERNANCE = "00-governance"
_DIR_TEMPLATES = "templates"
REVIEW_MD_NAME = "REVIEW.md"
REVIEW_MD_SECTIONS = ("Bloqueantes", "Nits ignorables", "Evidencia exigida")
REVIEW_TEMPLATE_REL = Path(_DIR_AECB_CC) / "project-template" / REVIEW_MD_NAME
DESIGN_MD_NAME = "DESIGN.md"
DESIGN_TEMPLATE_REL = Path("doc") / _DIR_GOVERNANCE / _DIR_TEMPLATES / "design" / "DESIGN.md.tmpl"
DESIGN_SECTION_GROUPS: tuple[tuple[str, ...], ...] = (
    ("identidad", "identity", "overview", "visual theme"),
    ("color", "colores", "palette", "paleta"),
    ("tipografía", "tipografia", "typography"),
    ("layout", "espaciado", "spacing", "breakpoints"),
    ("accesibilidad", "accessibility", "wcag"),
    ("componentes", "components"),
)
_DESIGN_SECRET_RE = re.compile(
    r"(-----BEGIN [A-Z ]*PRIVATE KEY-----|ghp_[A-Za-z0-9]{20,}|lin_api_[A-Za-z0-9]{10,}|AIza[0-9A-Za-z_-]{20,})"
)
_REVIEW_IGNORED_DIRS = frozenset({
    ".git", "node_modules", ".pytest_cache", "__pycache__",
    ".venv", "venv", "target", "dist", ".angular",
})
_HEADING = re.compile(r"^## (?:\d+\.\s*)?(?P<title>.+?)\s*$", re.MULTILINE)

# Plantillas que trae el plugin: aecb-factory/templates/lifecycle (ADR-0013), doc/ y fallback espejo.
PLUGIN_TEMPLATE_DIRS = (
    _HERE.parent.parent / "aecb-factory" / _DIR_TEMPLATES / "lifecycle",
    _HERE.parent.parent / "doc" / _DIR_GOVERNANCE / _DIR_TEMPLATES,
    _HERE.parent.parent / _DIR_TEMPLATES / "lifecycle",
)


def section_titles(text: str) -> list[str]:
    """Títulos de las secciones ``##`` sin su número."""
    return [m.group("title") for m in _HEADING.finditer(text)]


def _index_of(titles: Sequence[str], wanted: str) -> int:
    return next((i for i, t in enumerate(titles) if t.startswith(wanted)), -1)


def check_template(text: str) -> list[str]:
    """Problemas de esqueleto de una plantilla (lista vacía si cumple la base)."""
    problems = [f"falta {field} en la cabecera" for field in HEADER_FIELDS if field not in text]
    titles = section_titles(text)
    for pos, wanted in enumerate(LEADING_SECTIONS):
        if _index_of(titles, wanted) != pos:
            problems.append(f"'{wanted}' debe ser la sección {pos}")
    positions = [_index_of(titles, wanted) for wanted in TRAILING_SECTIONS]
    for wanted, pos in zip(TRAILING_SECTIONS, positions):
        if pos < 0:
            problems.append(f"falta la sección '{wanted}'")
    found = [p for p in positions if p >= 0]
    if found != sorted(found) or (found and found[-1] != len(titles) - 1):
        problems.append("las secciones finales deben ir en orden: " + ", ".join(TRAILING_SECTIONS))
    criteria = next((m.start() for m in _HEADING.finditer(text) if m.group("title").startswith(TRAILING_SECTIONS[0])), -1)
    if EXTENSION_MARKER not in text:
        problems.append(f"falta el marcador {EXTENSION_MARKER}")
    elif criteria >= 0 and text.index(EXTENSION_MARKER) > criteria:
        problems.append(f"el marcador de extensiones debe ir antes de '{TRAILING_SECTIONS[0]}'")
    return problems


def check_dir(folder: Path) -> dict[str, list[str]]:
    """Problemas por plantilla ``*.md`` de una carpeta (sin README)."""
    report: dict[str, list[str]] = {}
    for path in sorted(folder.glob("*.md")):
        if path.name.upper() == "README.MD":
            continue
        problems = check_template(path.read_text(encoding=ENCODING))
        if problems:
            report[path.name] = problems
    return report


def check_work_item(text: str) -> list[str]:
    """Problemas de una issue, PR o nota de tarea frente a WORK_ITEM_SECTIONS."""
    titles = section_titles(text)
    positions = [_index_of(titles, wanted) for wanted in WORK_ITEM_SECTIONS]
    problems = [f"falta la sección '{w}'" for w, pos in zip(WORK_ITEM_SECTIONS, positions) if pos < 0]
    found = [p for p in positions if p >= 0]
    if found != sorted(found):
        problems.append("las secciones deben ir en orden: " + ", ".join(WORK_ITEM_SECTIONS))
    return problems


def check_github(repo_root: Path) -> dict[str, list[str]]:
    """Problemas de las plantillas de issues y PR del repo (vacío si no tiene)."""
    paths: list[Path] = []
    for rel in GITHUB_TEMPLATES:
        target = repo_root / rel
        paths.extend(sorted(target.glob("*.md")) if target.is_dir() else [target] if target.is_file() else [])
    report: dict[str, list[str]] = {}
    for path in paths:
        problems = check_work_item(path.read_text(encoding=ENCODING))
        if problems:
            report[path.relative_to(repo_root).as_posix()] = problems
    return report


def check_review_md(text: str) -> list[str]:
    """Valida secciones clave (Bloqueantes, Nits ignorables, Evidencia exigida) en un REVIEW.md."""
    if not text.strip():
        return ["el archivo REVIEW.md está vacío"]
    matches = list(_HEADING.finditer(text))
    problems: list[str] = []
    for wanted in REVIEW_MD_SECTIONS:
        lowered = wanted.lower()
        idx = next((i for i, m in enumerate(matches) if m.group("title").strip().lower().startswith(lowered)), -1)
        if idx < 0:
            problems.append(f"falta la sección '{wanted}'")
            continue
        start = matches[idx].end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        if not text[start:end].strip():
            problems.append(f"la sección '{wanted}' está vacía")
    return problems


def find_review_files(repo_root: Path) -> list[Path]:
    """Localiza todos los REVIEW.md del repositorio ignorando cachés y dependencias."""
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = sorted(d for d in dirnames if d not in _REVIEW_IGNORED_DIRS)
        if REVIEW_MD_NAME in filenames:
            found.append(Path(dirpath) / REVIEW_MD_NAME)
    return sorted(found)


def check_reviews(repo_root: Path) -> dict[str, list[str]]:
    """Valida los contratos REVIEW.md por módulo y la plantilla de aecb-cc/project-template/."""
    report: dict[str, list[str]] = {}
    tpl_dir = repo_root / _DIR_AECB_CC / "project-template"
    tpl_file = repo_root / REVIEW_TEMPLATE_REL
    if tpl_dir.is_dir() and not tpl_file.is_file():
        report[REVIEW_TEMPLATE_REL.as_posix()] = [f"falta la plantilla {REVIEW_TEMPLATE_REL.as_posix()}"]
    for path in find_review_files(repo_root):
        try:
            content = path.read_text(encoding=ENCODING)
        except OSError as exc:
            report[path.relative_to(repo_root).as_posix()] = [f"no se pudo leer: {exc}"]
            continue
        problems = check_review_md(content)
        if problems:
            report[path.relative_to(repo_root).as_posix()] = problems
    return report


def find_template(name: str, preferred: Path, extra: Iterable[Path] = PLUGIN_TEMPLATE_DIRS) -> Path | None:
    """La plantilla del repo si existe; si no, la que trae el plugin."""
    for folder in (preferred, *extra):
        candidate = folder / name
        if candidate.is_file():
            return candidate
    return None


def declared_extensions(repo_root: Path) -> dict[str, list[str]]:
    """``template_extensions`` de docs-map.json (vacío si no hay o es inválido)."""
    path = repo_root / DOCS_MAP_REL
    try:
        data = json.loads(path.read_text(encoding=ENCODING))
    except (OSError, ValueError):
        return {}
    raw = data.get(EXTENSIONS_KEY) if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        return {}
    return {str(k).upper(): [str(p) for p in v] for k, v in raw.items() if isinstance(v, list)}


def _inside(root: Path, rel: str) -> Path | None:
    candidate = (root / rel).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def extension_blocks(kind: str, repo_root: Path) -> list[str]:
    """Contenido de las extensiones de ``kind`` (y de ``*``); ignora rutas fuera del repo."""
    declared = declared_extensions(repo_root)
    rels = [*declared.get(ALL_KINDS, []), *declared.get(kind.upper(), [])]
    blocks = []
    for rel in rels:
        path = _inside(repo_root, rel)
        if path is None:
            print(f"[WARN] Extensión de plantilla no encontrada o fuera del repo: {rel}", file=sys.stderr)
            continue
        blocks.append(path.read_text(encoding=ENCODING).strip())
    return blocks


def apply_extensions(text: str, kind: str, repo_root: Path) -> str:
    """Inserta las extensiones en el marcador (o quita el marcador si no hay)."""
    blocks = extension_blocks(kind, repo_root)
    replacement = "\n\n".join(blocks)
    if EXTENSION_MARKER not in text:
        return text + ("\n\n" + replacement + "\n" if replacement else "")
    rendered = text.replace(EXTENSION_MARKER, replacement)
    return re.sub(r"\n{3,}", "\n\n", rendered)


def check_design_md(text: str) -> list[str]:
    """Valida secciones clave ES/EN (no vacías) y ausencia de secretos en un DESIGN.md."""
    if not text.strip():
        return ["el archivo DESIGN.md está vacío"]
    matches = list(_HEADING.finditer(text))
    titles = [m.group("title").strip().lower() for m in matches]
    problems: list[str] = []
    for group in DESIGN_SECTION_GROUPS:
        idx = next((i for i, t in enumerate(titles) if any(alias in t for alias in group)), -1)
        if idx < 0:
            problems.append(f"falta sección de DESIGN.md ({group[0]})")
            continue
        start = matches[idx].end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        if not text[start:end].strip():
            problems.append(f"la sección '{matches[idx].group('title').strip()}' está vacía")
    if _DESIGN_SECRET_RE.search(text):
        problems.append("posible secreto detectado en DESIGN.md")
    return problems


def _locate_design_md(repo_root: Path) -> Path | None:
    cfg_path = repo_root / DOCS_MAP_REL
    if cfg_path.is_file():
        try:
            data = json.loads(cfg_path.read_text(encoding=ENCODING))
        except (OSError, ValueError):
            data = {}
        paths = data.get("paths") if isinstance(data, dict) else None
        rel = paths.get("design_system") if isinstance(paths, dict) else None
        if isinstance(rel, str) and rel.strip():
            candidate = _inside(repo_root, rel.strip())
            if candidate is not None:
                return candidate
    root_design = repo_root / DESIGN_MD_NAME
    return root_design if root_design.is_file() else None


def check_design_system(repo_root: Path) -> dict[str, list[str]]:
    """Valida DESIGN.md si el repo lo declara o posee en raíz (y la plantilla si aplica)."""
    report: dict[str, list[str]] = {}
    tmpl_dir = repo_root / "doc" / _DIR_GOVERNANCE / _DIR_TEMPLATES
    tmpl_file = repo_root / DESIGN_TEMPLATE_REL
    if tmpl_dir.is_dir() and not tmpl_file.is_file() and (repo_root / _DIR_AECB_CC).is_dir():
        report[DESIGN_TEMPLATE_REL.as_posix()] = [f"falta la plantilla {DESIGN_TEMPLATE_REL.as_posix()}"]
    design_file = _locate_design_md(repo_root)
    if design_file is None:
        return report
    try:
        content = design_file.read_text(encoding=ENCODING)
    except OSError as exc:
        report[design_file.relative_to(repo_root).as_posix()] = [f"no se pudo leer: {exc}"]
        return report
    problems = check_design_md(content)
    if problems:
        report[design_file.relative_to(repo_root).as_posix()] = problems
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Esqueleto común de plantillas de documentos.")
    sub = parser.add_subparsers(dest="command", required=True)
    p_check = sub.add_parser("check", help="Comprueba el esqueleto de las plantillas de una carpeta.")
    p_check.add_argument("folder", nargs="?", type=Path, default=None)
    p_check.add_argument("--repo", type=Path, default=Path.cwd(), help="Repo cuyas plantillas de issues y PR se comprueban.")
    args = parser.parse_args(argv)
    folder = args.folder or next((d for d in PLUGIN_TEMPLATE_DIRS if d.is_dir()), PLUGIN_TEMPLATE_DIRS[0])
    report = {
        **check_dir(folder),
        **check_github(args.repo),
        **check_reviews(args.repo),
        **check_design_system(args.repo),
    }
    for name, problems in report.items():
        for problem in problems:
            print(f"[FAIL] {name}: {problem}")
    print(f"[doc-templates] {'FALLA' if report else 'OK'}: {folder}")
    return 1 if report else 0


if __name__ == "__main__":
    sys.exit(main())
