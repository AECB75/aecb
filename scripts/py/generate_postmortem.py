#!/usr/bin/env python3
"""
Generador automatizado de Post-Mortem 5W para ramas fix/* en AECB (generate_postmortem.py).
Extrae metadatos de Git, instancia TEMPLATE_POSTMORTEM.md y guarda en doc/post-mortem/.
Cumple con SonarQube Quality Gate A (S3776 <= 15, S1192 sin duplicados).
"""

import argparse
import datetime
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import audit_eval  # noqa: E402
import doc_templates  # noqa: E402
from docs_map import resolve_doc_path  # noqa: E402

DEFAULT_TEMPLATE = Path("doc/post-mortem/TEMPLATE_POSTMORTEM.md")
DEFAULT_OUTPUT_DIR = Path("doc/post-mortem")
ENV_AUTHOR_ROLE = "AECB_AUTHOR_ROLE"
DEFAULT_AUTHOR_ROLE = "mantenedor"
_KIND_INCIDENT = "incident"


@dataclass(frozen=True)
class PostMortemMetadata:
    """Metadatos de contexto del incidente extraídos de Git."""
    branch_name: str
    author: str
    timestamp_utc: str
    affected_files: List[str]
    diff_summary: str
    environment: str = "LOCAL / DEV"


def slugify_branch_name(branch_name: str) -> str:
    """Convierte un nombre de rama en un slug seguro para nombres de archivo."""
    cleaned = branch_name.lower().strip()
    slug = re.sub(r"[^a-z0-9]+", "_", cleaned)
    return slug.strip("_")


def format_postmortem_markdown(meta: PostMortemMetadata, template_text: str) -> str:
    """Reemplaza placeholders en la plantilla de post-mortem."""
    content = template_text.replace("{{BRANCH}}", meta.branch_name)
    content = content.replace("{{TIMESTAMP_UTC}}", meta.timestamp_utc)
    content = content.replace("{{AUTHOR}}", meta.author)
    content = content.replace("{{ENVIRONMENT}}", meta.environment)
    content = content.replace("{{DIFF_SUMMARY}}", meta.diff_summary)
    return content.replace(doc_templates.EXTENSION_MARKER + "\n\n", "").replace(doc_templates.EXTENSION_MARKER, "")


def _run_git_command(args: List[str], repo_root: Optional[Path] = None) -> str:
    """Ejecuta un comando git seguro y retorna salida limpia."""
    try:
        res = subprocess.run(
            ["git"] + args,
            cwd=str(repo_root) if repo_root else None,
            capture_output=True,
            text=True,
            check=True,
        )
        return res.stdout.strip()
    except (subprocess.SubprocessError, OSError):
        return ""


def extract_git_metadata(branch_name: Optional[str] = None, repo_root: Optional[Path] = None) -> PostMortemMetadata:
    """Extrae información de Git sobre la rama y autor activos."""
    branch = branch_name or _run_git_command(["branch", "--show-current"], repo_root) or "fix/unknown"
    # DOC-17: el post-mortem se versiona; no se publica el nombre de git del usuario, sino su rol.
    author = os.environ.get(ENV_AUTHOR_ROLE, "").strip() or DEFAULT_AUTHOR_ROLE

    # Obtener resumen de diff y archivos modificados
    diff_stat = _run_git_command(["diff", "main...HEAD", "--stat"], repo_root)
    if not diff_stat:
        diff_stat = _run_git_command(["diff", "HEAD~1...HEAD", "--stat"], repo_root) or "Sin diff disponible"

    files_raw = _run_git_command(["diff", "main...HEAD", "--name-only"], repo_root)
    affected_files = [f.strip() for f in files_raw.splitlines() if f.strip()]

    now_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    return PostMortemMetadata(
        branch_name=branch,
        author=author,
        timestamp_utc=now_utc,
        affected_files=affected_files,
        diff_summary=diff_stat,
    )


def generate_postmortem_file(
    output_dir: Path,
    template_path: Path,
    branch_name: str,
    author: str = "SRE Team",
    diff_stat: str = "Diff summary pending",
) -> Path:
    """Instancia y persiste un nuevo archivo de post-mortem 5W."""
    if not output_dir.exists():
        output_dir.mkdir(parents=True, exist_ok=True)

    template_text = template_path.read_text(encoding="utf-8") if template_path.is_file() else "# Post-Mortem 5W: {{BRANCH}}"
    now_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ts_slug = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")

    meta = PostMortemMetadata(
        branch_name=branch_name,
        author=author,
        timestamp_utc=now_utc,
        affected_files=[],
        diff_summary=diff_stat,
    )

    content = format_postmortem_markdown(meta, template_text)
    branch_slug = slugify_branch_name(branch_name)
    target_filename = f"PM_{branch_slug}_{ts_slug}.md"
    target_path = output_dir / target_filename

    target_path.write_text(content, encoding="utf-8")
    return target_path


def _parse_pattern_specs(specs: Sequence[str], kind: str) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    for spec in specs:
        if "::" not in spec:
            raise ValueError(f"Formato inválido '{spec}': usa 'ruta::patrón'.")
        rel, pat = spec.split("::", 1)
        out.append({"type": kind, "path": rel.strip(), "pattern": pat})
    return out


def register_incident_eval(
    repo_root: Path,
    meta: PostMortemMetadata,
    pm_path: Path,
    kind: str = _KIND_INCIDENT,
    summary: str = "",
    extra_assertions: Sequence[Dict[str, str]] = (),
    bank_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Registra el incidente o revert de la rama en el banco de evals ($0) de audit_eval.py."""
    root = repo_root.resolve()
    try:
        rel_pm = pm_path.resolve().relative_to(root).as_posix()
    except ValueError:
        rel_pm = pm_path.name
    assertions: List[Dict[str, str]] = [{"type": "file_exists", "path": rel_pm}]
    assertions.extend(
        {"type": "file_exists", "path": rel}
        for rel in meta.affected_files
        if (root / rel).is_file()
    )
    assertions.extend(extra_assertions)
    return audit_eval.register_regression_case(
        root,
        {
            "id": slugify_branch_name(meta.branch_name),
            "kind": kind,
            "source": meta.branch_name,
            "summary": summary or f"Regresión {kind} en {meta.branch_name}",
            "postmortem": rel_pm,
            "affected_files": meta.affected_files,
            "assertions": assertions,
        },
        bank_path=bank_path,
    )


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    """Parsea argumentos de línea de comandos."""
    parser = argparse.ArgumentParser(description="Generador automatizado de Post-Mortem 5W.")
    parser.add_argument("--repo-root", type=Path, default=Path("."), help="Raíz del repositorio.")
    parser.add_argument("--branch", type=str, default="", help="Nombre de la rama del incidente.")
    parser.add_argument("--output-dir", type=Path, default=None, help="Directorio de destino (opcional, lee docs-map.json).")
    parser.add_argument("--template", type=Path, default=None, help="Ruta a plantilla 5W (opcional, lee docs-map.json).")
    parser.add_argument("--dry-run", action="store_true", help="Muestra el contenido sin escribir en disco.")
    parser.add_argument("--register-eval", action="store_true", help="Registra el incidente en el banco de evals ($0).")
    parser.add_argument("--eval-kind", default=_KIND_INCIDENT, choices=(_KIND_INCIDENT, "revert"), help="Tipo de caso de eval.")
    parser.add_argument("--eval-summary", default="", help="Descripción corta del caso de regresión.")
    parser.add_argument("--eval-bank", type=Path, default=None, help="Ruta opcional del banco eval-bank.json.")
    parser.add_argument("--pattern-present", action="append", default=[], help="Aserción 'ruta::patrón' esperado.")
    parser.add_argument("--pattern-absent", action="append", default=[], help="Aserción 'ruta::patrón' prohibido.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Punto de entrada principal."""
    args = parse_args(argv)
    repo_root = args.repo_root.resolve()
    meta = extract_git_metadata(args.branch if args.branch else None, repo_root=repo_root)

    if not meta.branch_name.startswith("fix/"):
        print(f"[INFO] La rama '{meta.branch_name}' no es de tipo 'fix/*'. Omitiendo generación de post-mortem.")
        return 0

    output_dir = args.output_dir if args.output_dir is not None else resolve_doc_path(repo_root, "postmortems")
    template_path = args.template if args.template is not None else resolve_doc_path(repo_root, "postmortem_template")
    if not template_path.is_file():  # repo sin plantilla propia: la del plugin
        template_path = doc_templates.find_template(template_path.name, template_path.parent) or template_path

    if args.dry_run:
        template_text = template_path.read_text(encoding="utf-8") if template_path.is_file() else ""
        print(format_postmortem_markdown(meta, template_text))
        return 0

    created = generate_postmortem_file(
        output_dir=output_dir,
        template_path=template_path,
        branch_name=meta.branch_name,
        author=meta.author,
        diff_stat=meta.diff_summary,
    )
    print(f"[OK] Post-mortem 5W generado exitosamente en: {created}")
    if args.register_eval:
        extra = (
            _parse_pattern_specs(args.pattern_present, "pattern_present")
            + _parse_pattern_specs(args.pattern_absent, "pattern_absent")
        )
        entry = register_incident_eval(
            repo_root,
            meta,
            created,
            kind=args.eval_kind,
            summary=args.eval_summary,
            extra_assertions=extra,
            bank_path=args.eval_bank,
        )
        print(f"[OK] Caso de regresión registrado en banco de evals: {entry['id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
