#!/usr/bin/env python3
"""
Módulo de auditoría, mapeo y validación de enlaces relativos en documentación Markdown (map_docs.py).
Detecta enlaces rotos en /doc (v2 o clásico), valida `.governance/docs-map.json` y genera un informe estructurado.
Cumple con SonarQube Quality Gate A (S3776 <= 15, S1192 sin duplicados, S107 <= 7).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import sys
from collections.abc import Sequence

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)
import factory_core_bridge as _fcb  # noqa: E402

_fcb.ensure_core_on_path()

from docs_map import DOCS_MAP_REL, resolve_doc_path, validate_docs_map_targets

# Regex para extraer enlaces Markdown: [texto](destino)
MD_LINK_REGEX = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
INLINE_CODE_REGEX = re.compile(r"`([^`]*)`")
IGNORED_SCHEMES = ("http://", "https://", "mailto:", "ftp://", "file://")
ROOT_README_NAME = "README.md"
PLUGIN_README_GLOBS = ("aecb-*/README.md", "aecb-*/hooks/README.md")


@dataclass(frozen=True)
class DocLink:
    """Representa un enlace extraído de un archivo Markdown."""

    source_file: Path
    line_no: int
    link_text: str
    target_path: str
    is_valid: bool


def _is_relative_doc_link(raw_target: str) -> bool:
    """Verifica si el enlace es una referencia relativa interna a archivo."""
    trimmed = raw_target.strip()
    if not trimmed or trimmed.startswith("#"):
        return False
    if "<" in trimmed or ">" in trimmed:
        return False
    return not any(trimmed.startswith(scheme) for scheme in IGNORED_SCHEMES)


def _sanitize_inline_code(line: str) -> str:
    """Preserva etiquetas con backticks [`texto`](url) e ignora ejemplos sintácticos `[a](b)`."""
    def _replace(match: re.Match[str]) -> str:
        inner = match.group(1)
        return "" if "](" in inner else inner

    return INLINE_CODE_REGEX.sub(_replace, line)


def extract_links_from_markdown(file_path: Path, content: str) -> list[DocLink]:
    """Extrae enlaces relativos de un archivo Markdown, ignorando bloques y fragmentos de código."""
    links: list[DocLink] = []
    in_fence = False
    for line_idx, line in enumerate(content.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue

        sanitized_line = _sanitize_inline_code(line)
        for match in MD_LINK_REGEX.finditer(sanitized_line):
            text = match.group(1).strip()
            target = match.group(2).strip()
            if _is_relative_doc_link(target):
                links.append(
                    DocLink(
                        source_file=file_path,
                        line_no=line_idx,
                        link_text=text,
                        target_path=target,
                        is_valid=False,
                    )
                )
    return links


_RELOCATED_PREFIXES: tuple[tuple[str, str], ...] = (
    ("scripts/py/", "aecb-factory/scripts/py/"),
    ("skills/", "aecb-factory/skills/"),
    ("aecb-agy/skills/", "aecb-factory/skills/"),
    ("aecb-cc/commands/", "aecb-factory/commands/"),
)


def _resolve_link_target(source_file: Path, target_path: str) -> bool:
    """Comprueba la existencia del destino; para LOG.md histórico valida reubicaciones en aecb-factory."""
    clean_target = target_path.split("#", 1)[0].strip()
    if not clean_target:
        return True
    resolved = (source_file.parent / clean_target).resolve()
    if resolved.exists():
        return True
    if source_file.name == "LOG.md" and source_file.parent.name == "doc":
        repo_root = source_file.parent.parent.resolve()
        try:
            rel_norm = resolved.relative_to(repo_root).as_posix()
        except ValueError:
            return False
        for old_prefix, new_prefix in _RELOCATED_PREFIXES:
            if rel_norm.startswith(old_prefix):
                if (repo_root / (new_prefix + rel_norm[len(old_prefix):])).exists():
                    return True
    return False


def validate_links(doc_root: Path) -> list[DocLink]:
    """Escanea y valida todos los enlaces relativos bajo doc_root."""
    results: list[DocLink] = []
    if not doc_root.exists():
        return results

    md_files = [doc_root] if doc_root.is_file() else sorted(doc_root.rglob("*.md"))
    for md_file in md_files:
        try:
            content = md_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for link in extract_links_from_markdown(md_file, content):
            valid = _resolve_link_target(link.source_file, link.target_path)
            results.append(
                DocLink(
                    source_file=link.source_file,
                    line_no=link.line_no,
                    link_text=link.link_text,
                    target_path=link.target_path,
                    is_valid=valid,
                )
            )
    return results


def generate_report(
    links: list[DocLink],
    docs_map_issues: Sequence[str] | None = None,
) -> tuple[int, str]:
    """Genera un reporte textual estructurado de los enlaces auditados."""
    total = len(links)
    broken = [lnk for lnk in links if not lnk.is_valid]
    map_issues = list(docs_map_issues or [])
    valid_count = total - len(broken)
    total_failures = len(broken) + len(map_issues)

    report_lines = [
        "==================================================================",
        "          INFORME DE SALUD Y MAPEO DOCUMENTAL (MAP-DOCS)          ",
        "==================================================================",
        f"Total de enlaces relativos auditados: {total}",
        f"Enlaces válidos: {valid_count}",
        f"Enlaces rotos detectados: {len(broken)}",
    ]

    if docs_map_issues is not None:
        report_lines.append(f"Incidencias en .governance/docs-map.json: {len(map_issues)}")

    if broken:
        report_lines.append("\n=== ENLACES ROTOS DETECTADOS ===")
        for item in broken:
            clean_path = str(item.source_file).replace("\\", "/")
            report_lines.append(f"  [BROKEN] {clean_path}:{item.line_no} -> '{item.target_path}' ({item.link_text})")

    if map_issues:
        report_lines.append("\n=== INCIDENCIAS EN DOCS-MAP ===")
        for issue in map_issues:
            report_lines.append(f"  [DOCS-MAP] {issue}")

    if total_failures == 0:
        report_lines.append("\n[PASS] Todos los enlaces relativos y referencias documentales son válidos.")

    report_lines.append("==================================================================")
    return total_failures, "\n".join(report_lines)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parsea argumentos de línea de comandos."""
    parser = argparse.ArgumentParser(description="Auditoría y validación de enlaces documentales relativos.")
    parser.add_argument("--repo-root", type=Path, default=Path("."), help="Raíz del repositorio.")
    parser.add_argument(
        "--doc-root",
        type=Path,
        default=None,
        help="Directorio raíz de documentación a auditar (opcional, lee docs-map.json).",
    )
    parser.add_argument(
        "--check-docs-map",
        action="store_true",
        help="Valida integridad y destinos de .governance/docs-map.json.",
    )
    return parser.parse_args(argv)


def _is_within(path: Path, parent: Path | None) -> bool:
    """Devuelve True si path reside dentro de parent."""
    if parent is None:
        return False
    return path.resolve().is_relative_to(parent.resolve())


def discover_extra_readme_files(repo_root: Path, doc_root: Path | None = None) -> list[Path]:
    """Descubre README raíz y READMEs de plugins fuera de doc_root."""
    candidates: list[Path] = [repo_root / ROOT_README_NAME]
    for pattern in PLUGIN_README_GLOBS:
        candidates.extend(sorted(repo_root.glob(pattern)))

    discovered: list[Path] = []
    seen = set()
    for candidate in candidates:
        if not candidate.is_file():
            continue
        resolved = candidate.resolve()
        if resolved in seen or _is_within(resolved, doc_root):
            continue
        seen.add(resolved)
        discovered.append(candidate)
    return discovered


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada principal."""
    args = parse_args(argv)
    repo_root = args.repo_root.resolve()
    doc_root = args.doc_root if args.doc_root is not None else resolve_doc_path(repo_root, "doc_root")

    links = validate_links(doc_root)
    if args.doc_root is None:
        for readme_path in discover_extra_readme_files(repo_root, doc_root=doc_root):
            links.extend(validate_links(readme_path))
    docs_map_issues: list[str] | None = None
    should_check_map = args.check_docs_map or (args.doc_root is None and (repo_root / DOCS_MAP_REL).is_file())
    if should_check_map:
        docs_map_issues = validate_docs_map_targets(repo_root)

    failure_count, report_text = generate_report(links, docs_map_issues=docs_map_issues)
    print(report_text)
    return 1 if failure_count > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
