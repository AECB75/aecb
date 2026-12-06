#!/usr/bin/env python3
"""
Construcción de cuerpos de GitHub Issues y enlaces clicables al repositorio.

Extrae las 4 secciones comunes (`Motivación`, `Criterios de aceptación`,
`Paridad`, `Artefactos`) desde `TODO.md`, hereda los documentos declarados en
la cabecera `## Épica:` y convierte cada ruta versionada (`git ls-files`) en un
enlace HTTPS a GitHub, manteniendo como código las rutas futuras o no seguras
para evitar enlaces 404.

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import subprocess
from typing import FrozenSet, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import quote, urlparse

ENCODING = "utf-8"
DEFAULT_BRANCH = "main"
PLACEHOLDER_TOKEN = "<rutas>"
DEFAULT_CI_LINE = "- [ ] `python scripts/py/ci_local.py run` en verde."
DEFAULT_PARITY_LINE = "- [ ] Comportamiento igual en los dos plugins o asimetría declarada."
GITHUB_HOST = "github.com"
GIT_TIMEOUT_SECONDS = 10

_SSH_REMOTE_RE = re.compile(r"^(?:ssh://)?[^@\s]+@github\.com[:/](?P<repo>[^\s]+)$", re.IGNORECASE)
_SLUG_PART_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_EPIC_HEADER_RE = re.compile(r"^##\s+[ÉE]pica\s*:", re.IGNORECASE)
_SECTION_HEADER_RE = re.compile(r"^##\s+")
_SUB_FIELD_RE = re.compile(
    r"^\s*-\s+\*\*(?P<key>Motivaci[oó]n|Criterios de aceptaci[oó]n|Paridad|Artefactos)\*\*\s*:\s*(?P<val>.*)$",
    re.IGNORECASE,
)
_BACKTICK_RE = re.compile(r"`([^`]+)`")
_DOC_PATH_RE = re.compile(
    r"(?:^|[\s(`\"'])((?:doc|docs|scripts|skills|agents|rules|antigravity|claude|llm|\.governance|\.github)/[A-Za-z0-9._/\-{}*]+)"
)
_PLACEHOLDER_LINE_RE = re.compile(r"^\s*-\s+`?<rutas>`?\s*$", re.MULTILINE)
_GLOB_CHARS = frozenset({"*", "?", "{", "}", "[", "]"})


@dataclass(frozen=True)
class RepoLinkContext:
    """Contexto inmutable del repositorio para construir enlaces HTTPS sin 404."""

    root: Path
    base_url: Optional[str]
    branch: str
    tracked_files: FrozenSet[str]


@dataclass(frozen=True)
class TaskDetails:
    """Secciones extraídas del bloque de una tarea en TODO.md y su épica."""

    motivation: Optional[str]
    acceptance: Optional[str]
    parity: Optional[str]
    artifacts: Tuple[str, ...]
    epic_docs: Tuple[str, ...]


def _run_git(cwd: Path, *args: str) -> Optional[str]:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding=ENCODING,
            errors="replace",
            check=False,
            timeout=GIT_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout


def _clean_repo_slug(raw_path: str) -> Optional[str]:
    slug = raw_path.strip().strip("/")
    if slug.endswith(".git"):
        slug = slug[:-4]
    parts = [p for p in slug.split("/") if p]
    if len(parts) != 2 or not all(_SLUG_PART_RE.match(p) for p in parts):
        return None
    return f"{parts[0]}/{parts[1]}"


def sanitize_github_remote(raw_url: str) -> Optional[str]:
    """Convierte un remoto HTTPS/SSH de GitHub en `https://github.com/owner/repo` sin credenciales."""
    text = (raw_url or "").strip()
    if not text:
        return None
    ssh_match = _SSH_REMOTE_RE.match(text)
    if ssh_match:
        slug = _clean_repo_slug(ssh_match.group("repo"))
        return f"https://{GITHUB_HOST}/{slug}" if slug else None
    parsed = urlparse(text)
    if parsed.scheme != "https" or (parsed.hostname or "").lower() != GITHUB_HOST:
        return None
    slug = _clean_repo_slug(parsed.path)
    return f"https://{GITHUB_HOST}/{slug}" if slug else None


def resolve_repo_link_context(repo_root: Path) -> RepoLinkContext:
    """Resuelve remoto GitHub, rama base y ficheros versionados (fail-open sin git)."""
    root = repo_root.resolve()
    remote_raw = (_run_git(root, "remote", "get-url", "origin") or "").strip()
    base_url = sanitize_github_remote(remote_raw)
    head_ref = (_run_git(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD") or "").strip()
    branch = head_ref.split("/", 1)[1] if "/" in head_ref else DEFAULT_BRANCH
    ls_out = _run_git(root, "ls-files", "-z") or ""
    tracked = frozenset(item.strip().replace("\\", "/") for item in ls_out.split("\0") if item.strip())
    return RepoLinkContext(root=root, base_url=base_url, branch=branch or DEFAULT_BRANCH, tracked_files=tracked)


def _normalize_rel_path(raw_path: str, root: Optional[Path]) -> Optional[str]:
    cleaned = raw_path.strip().strip("`").strip().replace("\\", "/")
    if not cleaned or any(ch in cleaned for ch in _GLOB_CHARS):
        return None
    if cleaned.startswith("/") or ".." in Path(cleaned).parts:
        return None
    rel = cleaned.rstrip("/")
    if not rel:
        return None
    if root is not None:
        try:
            (root / rel).resolve().relative_to(root.resolve())
        except ValueError:
            return None
    return rel


def format_repo_path(
    raw_path: str,
    ctx: Optional[RepoLinkContext],
    line_no: Optional[int] = None,
) -> str:
    """Formatea una ruta como enlace GitHub si está versionada, o como código si es futura/insegura."""
    display = raw_path.strip().strip("`").strip()
    if not display:
        return ""
    if ctx is None or not ctx.base_url:
        return f"`{display}`"
    rel = _normalize_rel_path(display, ctx.root)
    if not rel:
        return f"`{display}`"
    encoded_branch = quote(ctx.branch, safe="/")
    encoded_rel = quote(rel, safe="/")
    if rel in ctx.tracked_files:
        suffix = f"#L{line_no}" if line_no and line_no > 0 else ""
        label = f"{rel}{suffix}"
        return f"[{label}]({ctx.base_url}/blob/{encoded_branch}/{encoded_rel}{suffix})"
    prefix = f"{rel}/"
    if any(item.startswith(prefix) for item in ctx.tracked_files):
        label = display if display.endswith("/") else prefix
        return f"[{label}]({ctx.base_url}/tree/{encoded_branch}/{encoded_rel})"
    return f"`{display}`"


def _find_epic_header(lines: Sequence[str], task_line_no: int) -> Optional[int]:
    for idx in range(task_line_no - 1, -1, -1):
        if _EPIC_HEADER_RE.match(lines[idx]):
            return idx
        if _SECTION_HEADER_RE.match(lines[idx]):
            return None
    return None


def _extract_epic_docs(lines: Sequence[str], task_line_no: int) -> Tuple[str, ...]:
    epic_idx = _find_epic_header(lines, task_line_no)
    if epic_idx is None:
        return ()
    found: List[str] = []
    for idx in range(epic_idx + 1, task_line_no):
        line = lines[idx].strip()
        if not line:
            continue
        if not line.startswith(">"):
            break
        for match in _DOC_PATH_RE.finditer(line):
            candidate = match.group(1).rstrip(".,;:)`")
            if candidate not in found:
                found.append(candidate)
    return tuple(found)


def _split_artifact_items(raw_value: str) -> Tuple[str, ...]:
    backticked = [m.group(1).strip() for m in _BACKTICK_RE.finditer(raw_value) if m.group(1).strip()]
    if backticked:
        return tuple(dict.fromkeys(backticked))
    parts = [part.strip().rstrip(".") for part in raw_value.split(",")]
    return tuple(dict.fromkeys(p for p in parts if p))


def _field_slot(key: str) -> str:
    lowered = key.lower()
    if lowered.startswith("motivaci"):
        return "motivation"
    if lowered.startswith("criterios"):
        return "acceptance"
    if lowered.startswith("paridad"):
        return "parity"
    return "artifacts"


def extract_task_details(todo_text: str, task_line_no: int) -> TaskDetails:
    """Extrae las 4 secciones de una tarea en TODO.md y las rutas documentales de su épica."""
    lines = todo_text.splitlines()
    if task_line_no < 0 or task_line_no >= len(lines):
        return TaskDetails(None, None, None, (), ())
    fields: dict[str, str] = {}
    for idx in range(task_line_no + 1, len(lines)):
        line = lines[idx]
        if line.strip() and not line.startswith((" ", "\t")):
            break
        match = _SUB_FIELD_RE.match(line)
        if match:
            slot = _field_slot(match.group("key"))
            fields[slot] = match.group("val").strip()
    artifacts = _split_artifact_items(fields.get("artifacts", ""))
    epic_docs = _extract_epic_docs(lines, task_line_no)
    return TaskDetails(
        motivation=fields.get("motivation") or None,
        acceptance=fields.get("acceptance") or None,
        parity=fields.get("parity") or None,
        artifacts=artifacts,
        epic_docs=epic_docs,
    )


def _dedupe(items: Iterable[str]) -> List[str]:
    return list(dict.fromkeys(item for item in items if item))


def _format_checkbox(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("- ["):
        return stripped
    return f"- [ ] {stripped}"


def build_issue_body(
    task_id: str,
    todo_rel: str,
    todo_text: str,
    task_line_no: int,
    link_ctx: Optional[RepoLinkContext] = None,
) -> str:
    """Construye el cuerpo de GitHub Issue con las 4 secciones comunes y enlaces al repo."""
    details = extract_task_details(todo_text, task_line_no)
    todo_name = Path(todo_rel).name
    motivation = details.motivation or f"Tarea `{task_id}` de `{todo_name}`."

    criteria_lines: List[str] = []
    if details.acceptance:
        criteria_lines.append(_format_checkbox(details.acceptance))
    if "ci_local.py" not in (details.acceptance or ""):
        criteria_lines.append(DEFAULT_CI_LINE)

    parity_line = _format_checkbox(details.parity) if details.parity else DEFAULT_PARITY_LINE

    todo_ref = format_repo_path(todo_rel, link_ctx, line_no=task_line_no + 1)
    epic_refs = [format_repo_path(doc, link_ctx) for doc in details.epic_docs]
    artifact_refs = [format_repo_path(item, link_ctx) for item in details.artifacts]
    all_artifacts = _dedupe([todo_ref, *epic_refs, *artifact_refs])
    artifact_block = "\n".join(f"- {item}" for item in all_artifacts)

    return (
        f"## 1. Motivación\n\n{motivation}\n\n"
        f"## 2. Criterios de aceptación\n\n" + "\n".join(criteria_lines) + "\n\n"
        f"## 3. Paridad antigravity ↔ claude\n\n{parity_line}\n\n"
        f"## 4. Artefactos\n\n{artifact_block}\n"
    )


def has_placeholder_artifacts(body: str) -> bool:
    """True si el cuerpo remoto de una GitHub Issue conserva una línea placeholder `- <rutas>`."""
    return bool(_PLACEHOLDER_LINE_RE.search(body or ""))


def format_artifact_list_item(
    path: Path,
    repo_root: Path,
    link_ctx: Optional[RepoLinkContext] = None,
) -> str:
    """Formatea un fichero local de lifecycle como enlace GitHub si está versionado o como código."""
    try:
        rel = path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        rel = path.name
    return format_repo_path(rel, link_ctx)
