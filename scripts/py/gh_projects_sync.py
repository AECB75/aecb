#!/usr/bin/env python3
"""
Sincronización local de GitHub Projects v2 (gh_projects_sync.py).

Mantiene actualizados los tableros de proyecto y el tablero global de portfolio
sin consumir minutos de GitHub Actions (presupuesto $0):
- Autodescubre proyectos abiertos cuyo título contenga ``portfolio`` /
  ``mission control`` más el proyecto específico del repositorio actual (o los
  números declarados en ``github.projects`` mediante ``aecb_config``).
- Actualiza el campo ``Status`` al abrir/publicar PR (``in_review``), fusionar
  o cerrar (``done``) y asegura que toda issue abierta esté presente y sin
  estado ``Done``.

Siempre fail-open cuando se invoca desde hooks o ``complete_task_pr.py``.
Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_config  # noqa: E402

ENCODING = "utf-8"
KEY_GH_PROJECTS = "github.projects"
GH_PROJECT = "project"
ARG_OWNER = "--owner"
ARG_FORMAT = "--format"
KEY_PROJECTS = "projects"
KEY_OPTIONS = "options"
KEY_CONTENT = "content"
STAT_READY = "marked_ready"
STAT_DONE = "marked_done"
REASON_MISSING_OWNER_OR_URL = "missing_owner_or_url"
PORTFOLIO_MARKERS = ("portfolio", "mission control", "overview", "general")
STATUS_SYNONYMS: Dict[str, Tuple[str, ...]] = {
    "backlog": ("backlog",),
    "ready": ("ready", "todo"),
    "in_progress": ("in progress",),
    "in_review": ("in review",),
    "blocked": ("blocked",),
    "done": ("done",),
}
_REMOTE_RE = re.compile(r"[:/]([^/:]+)/([^/]+?)(?:\.git)?$")
_GRAPHQL_UPDATE_FIELD = (
    "mutation($projectId:ID!,$itemId:ID!,$fieldId:ID!,$optionId:String!){"
    "updateProjectV2ItemFieldValue(input:{projectId:$projectId,itemId:$itemId,"
    "fieldId:$fieldId,value:{singleSelectOptionId:$optionId}}){projectV2Item{id}}}"
)

Runner = Callable[[Sequence[str], Path], Tuple[int, str]]


def default_runner(argv: Sequence[str], cwd: Path) -> Tuple[int, str]:
    """Ejecuta un subproceso devolviendo (returncode, stdout) sin lanzar excepción."""
    try:
        proc = subprocess.run(
            list(argv),
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding=ENCODING,
            errors="replace",
            check=False,
        )
    except OSError as exc:
        return 127, str(exc)
    return proc.returncode, (proc.stdout or "").strip()


def resolve_repo_slug(repo_root: Path, run: Runner = default_runner) -> Tuple[str, str]:
    """Devuelve (owner, repo) desde origin o el nombre del directorio."""
    code, remote = run(["git", "remote", "get-url", "origin"], repo_root)
    if code == 0 and remote:
        match = _REMOTE_RE.search(remote.strip())
        if match:
            return match.group(1), match.group(2)
    return "", repo_root.resolve().name


def _parse_configured_numbers(raw: Any) -> List[int]:
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, str):
        items = [part.strip() for part in raw.replace(",", " ").split() if part.strip()]
    else:
        return []
    numbers: List[int] = []
    for item in items:
        try:
            num = int(item)
        except (TypeError, ValueError):
            continue
        if num > 0 and num not in numbers:
            numbers.append(num)
    return numbers


def discover_projects(
    owner: str,
    repo_name: str,
    repo_root: Path,
    run: Runner = default_runner,
) -> List[Dict[str, Any]]:
    """Lista los proyectos objetivo (configurados en github.projects o autodescubiertos)."""
    if not owner:
        return []
    code, raw = run(["gh", GH_PROJECT, "list", ARG_OWNER, owner, ARG_FORMAT, "json"], repo_root)
    if code != 0 or not raw:
        return []
    try:
        projects = json.loads(raw).get(KEY_PROJECTS) or []
    except (ValueError, AttributeError):
        return []

    configured = _parse_configured_numbers(aecb_config.get(KEY_GH_PROJECTS, start=repo_root))
    repo_token = repo_name.lower()
    return [
        proj for proj in projects
        if not proj.get("closed") and _is_target_project(proj, configured, repo_token)
    ]


def _is_target_project(proj: Dict[str, Any], configured: Sequence[int], repo_token: str) -> bool:
    """Decide si un proyecto abierto es objetivo (configurado, portfolio o del repo)."""
    if configured:
        return int(proj.get("number") or 0) in configured
    title = str(proj.get("title") or "").lower()
    is_portfolio = any(marker in title for marker in PORTFOLIO_MARKERS) or KEY_PROJECTS in title.split()
    return is_portfolio or (bool(repo_token) and repo_token in title)


def _filter_projects(projects: List[Dict[str, Any]], project_numbers: Optional[Sequence[int]]) -> List[Dict[str, Any]]:
    if not project_numbers:
        return projects
    wanted = set(project_numbers)
    return [p for p in projects if int(p.get("number") or 0) in wanted]


def _item_url(item: Dict[str, Any]) -> str:
    return str((item.get(KEY_CONTENT) or {}).get("url") or "")


def match_status_option(options: Sequence[Dict[str, Any]], status_key: str) -> Optional[str]:
    """Encuentra el ID de opción en Status admitiendo prefijos emoji o nombres planos."""
    synonyms = STATUS_SYNONYMS.get(status_key.lower(), (status_key.lower(),))
    for opt in options:
        name = str(opt.get("name") or "").lower()
        for syn in synonyms:
            if syn in name:
                return str(opt.get("id") or "") or None
    return None


def _status_field(owner: str, number: int, repo_root: Path, run: Runner) -> Optional[Dict[str, Any]]:
    code, raw = run(["gh", GH_PROJECT, "field-list", str(number), ARG_OWNER, owner, ARG_FORMAT, "json"], repo_root)
    if code != 0 or not raw:
        return None
    try:
        fields = json.loads(raw).get("fields") or []
    except (ValueError, AttributeError):
        return None
    return next((f for f in fields if f.get("name") == "Status"), None)


def _list_items(owner: str, number: int, repo_root: Path, run: Runner) -> List[Dict[str, Any]]:
    code, raw = run(
        ["gh", GH_PROJECT, "item-list", str(number), ARG_OWNER, owner, "--limit", "100", ARG_FORMAT, "json"],
        repo_root,
    )
    if code != 0 or not raw:
        return []
    try:
        return list(json.loads(raw).get("items") or [])
    except (ValueError, AttributeError):
        return []


def _update_status_value(
    project_id: str,
    item_id: str,
    field_id: str,
    option_id: str,
    repo_root: Path,
    run: Runner,
) -> bool:
    code, _ = run(
        [
            "gh",
            "api",
            "graphql",
            "-f",
            f"query={_GRAPHQL_UPDATE_FIELD}",
            "-f",
            f"projectId={project_id}",
            "-f",
            f"itemId={item_id}",
            "-f",
            f"fieldId={field_id}",
            "-f",
            f"optionId={option_id}",
        ],
        repo_root,
    )
    return code == 0


@dataclass(frozen=True)
class _ProjectStatusTarget:
    number: int
    project_id: str
    field_id: str
    option_id: Optional[str]


def _resolve_status_targets(
    projects: Sequence[Dict[str, Any]],
    status_key: str,
    owner: str,
    repo_root: Path,
    run: Runner,
) -> List[_ProjectStatusTarget]:
    """Resuelve una sola vez por proyecto los metadatos de su campo Status."""
    targets: List[_ProjectStatusTarget] = []
    for proj in projects:
        num = int(proj.get("number") or 0)
        proj_id = str(proj.get("id") or "")
        if not num or not proj_id:
            continue
        field = _status_field(owner, num, repo_root, run)
        field_id = str(field.get("id") or "") if field else ""
        option_id = match_status_option(field.get(KEY_OPTIONS) or [], status_key) if field else None
        targets.append(_ProjectStatusTarget(num, proj_id, field_id, option_id))
    return targets


def _sync_item_with_target(
    target: _ProjectStatusTarget,
    item_url: str,
    owner: str,
    repo_root: Path,
    run: Runner,
) -> bool:
    """Añade el ítem a un proyecto y fija su Status usando metadatos ya resueltos."""
    item_id = _add_item(target.number, owner, item_url, repo_root, run)
    if not item_id or not target.field_id or not target.option_id:
        return False
    return _update_status_value(target.project_id, item_id, target.field_id, target.option_id, repo_root, run)


def sync_items_status(
    item_urls: Sequence[str],
    status_key: str,
    repo_root: Path,
    owner: Optional[str] = None,
    project_numbers: Optional[Sequence[int]] = None,
    run: Runner = default_runner,
) -> Dict[str, Any]:
    """Añade varias issues/PRs a los Projects objetivo reutilizando metadatos (fail-open)."""
    urls = [url for url in item_urls if url]
    if not urls:
        return {"ok": False, "status": status_key, "items": {}, "reason": REASON_MISSING_OWNER_OR_URL}

    resolved_owner, repo_name = resolve_repo_slug(repo_root, run)
    eff_owner = owner or resolved_owner
    if not eff_owner:
        return {"ok": False, "status": status_key, "items": {}, "reason": REASON_MISSING_OWNER_OR_URL}

    projects = _filter_projects(discover_projects(eff_owner, repo_name, repo_root, run), project_numbers)
    targets = _resolve_status_targets(projects, status_key, eff_owner, repo_root, run)
    items_updated: Dict[str, List[int]] = {
        url: [target.number for target in targets if _sync_item_with_target(target, url, eff_owner, repo_root, run)]
        for url in urls
    }
    return {"ok": True, "status": status_key, "items": items_updated}


def sync_item_status(
    item_url: str,
    status_key: str,
    repo_root: Path,
    owner: Optional[str] = None,
    project_numbers: Optional[Sequence[int]] = None,
    run: Runner = default_runner,
) -> Dict[str, Any]:
    """Añade una issue/PR a los Projects objetivo y actualiza su Status (fail-open)."""
    res = sync_items_status([item_url] if item_url else [], status_key, repo_root, owner, project_numbers, run)
    if not res.get("ok"):
        return {"ok": False, "updated": [], "reason": str(res.get("reason") or REASON_MISSING_OWNER_OR_URL)}
    return {"ok": True, "url": item_url, "status": status_key, "updated": res["items"].get(item_url, [])}


def _add_item(num: int, owner: str, item_url: str, repo_root: Path, run: Runner) -> str:
    """Añade el ítem al proyecto y devuelve su ID (o lo busca si ya existía)."""
    code, add_out = run(
        ["gh", GH_PROJECT, "item-add", str(num), ARG_OWNER, owner, "--url", item_url, ARG_FORMAT, "json"],
        repo_root,
    )
    if code == 0 and add_out:
        try:
            item_id = str(json.loads(add_out).get("id") or "")
        except (ValueError, AttributeError):
            item_id = ""
        if item_id:
            return item_id
    items = _list_items(owner, num, repo_root, run)
    match = next((it for it in items if _item_url(it) == item_url), None)
    return str(match.get("id") or "") if match else ""


def _open_urls(owner: str, repo_name: str, repo_root: Path, run: Runner) -> Dict[str, str]:
    urls: Dict[str, str] = {}
    for kind in ("issue", "pr"):
        code, raw = run(
            ["gh", kind, "list", "--repo", f"{owner}/{repo_name}", "--state", "open", "--limit", "100", "--json", "url"],
            repo_root,
        )
        if code != 0 or not raw:
            continue
        try:
            for entry in json.loads(raw):
                if entry.get("url"):
                    urls[str(entry["url"])] = kind
        except (ValueError, AttributeError):
            continue
    return urls


def sync_repo(
    repo_root: Path,
    owner: Optional[str] = None,
    project_numbers: Optional[Sequence[int]] = None,
    dry_run: bool = False,
    run: Runner = default_runner,
) -> Dict[str, Any]:
    """Sincroniza todas las issues abiertas y corrige el estado de ítems cerrados."""
    resolved_owner, repo_name = resolve_repo_slug(repo_root, run)
    eff_owner = owner or resolved_owner
    if not eff_owner:
        return {"ok": False, "reason": "missing_owner", "projects": {}}

    projects = _filter_projects(discover_projects(eff_owner, repo_name, repo_root, run), project_numbers)
    open_map = _open_urls(eff_owner, repo_name, repo_root, run)
    ctx = _RepoSyncContext(eff_owner, repo_name, repo_root, open_map, dry_run, run)
    summary: Dict[int, Dict[str, int]] = {int(proj.get("number") or 0): _sync_project(proj, ctx) for proj in projects}
    return {"ok": True, "repo": f"{eff_owner}/{repo_name}", "dry_run": dry_run, KEY_PROJECTS: summary}


@dataclass(frozen=True)
class _RepoSyncContext:
    owner: str
    repo_name: str
    repo_root: Path
    open_map: Dict[str, str]
    dry_run: bool
    run: Runner


def _sync_project(proj: Dict[str, Any], ctx: _RepoSyncContext) -> Dict[str, int]:
    """Añade las issues abiertas que faltan y corrige estados de un proyecto."""
    num = int(proj.get("number") or 0)
    proj_id = str(proj.get("id") or "")
    stats = {"added": 0, STAT_READY: 0, STAT_DONE: 0}
    field = _status_field(ctx.owner, num, ctx.repo_root, ctx.run)
    if not field:
        return stats
    field_id = str(field.get("id") or "")
    options = field.get(KEY_OPTIONS) or []
    target_ids = {
        STAT_DONE: match_status_option(options, "done"),
        STAT_READY: match_status_option(options, "ready"),
    }
    items = _list_items(ctx.owner, num, ctx.repo_root, ctx.run)
    ready_target = _ProjectStatusTarget(num, proj_id, field_id, target_ids[STAT_READY])
    stats["added"] = _add_missing_issues(ready_target, items, ctx)
    repo_prefix = f"/{ctx.owner}/{ctx.repo_name}/"
    for it in items:
        stat_key = _status_correction(it, ctx.open_map) if repo_prefix in _item_url(it) else None
        option_id = target_ids.get(stat_key) if stat_key else None
        if not option_id:
            continue
        stats[stat_key] += 1
        if not ctx.dry_run:
            _update_status_value(proj_id, str(it["id"]), field_id, option_id, ctx.repo_root, ctx.run)
    return stats


def _add_missing_issues(target: _ProjectStatusTarget, items: List[Dict[str, Any]], ctx: _RepoSyncContext) -> int:
    """Añade al proyecto las issues abiertas que aún no están; devuelve cuántas."""
    existing_urls = {_item_url(it) for it in items}
    missing = [url for url, kind in ctx.open_map.items() if kind == "issue" and url not in existing_urls]
    if not ctx.dry_run and target.number and target.project_id:
        for url in missing:
            _sync_item_with_target(target, url, ctx.owner, ctx.repo_root, ctx.run)
    return len(missing)


def _status_correction(item: Dict[str, Any], open_map: Dict[str, str]) -> Optional[str]:
    """Devuelve STAT_DONE / STAT_READY si el Status del ítem debe corregirse."""
    cur_status = str(item.get("status") or "")
    is_open = _item_url(item) in open_map
    is_done = "done" in cur_status.lower()
    if not is_open and not is_done:
        return STAT_DONE
    if is_open and (not cur_status or is_done):
        return STAT_READY
    return None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Sincronización local de GitHub Projects v2 ($0).")
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="Raíz del repositorio.")
    parser.add_argument("--owner", default=None, help="Propietario GitHub (por defecto desde origin).")
    parser.add_argument("--project", type=int, action="append", default=None, help="Número de Project concreto.")
    parser.add_argument("--url", default="", help="URL de issue o PR concreta a sincronizar.")
    parser.add_argument(
        "--status",
        default="ready",
        choices=tuple(STATUS_SYNONYMS.keys()),
        help="Estado objetivo para --url.",
    )
    parser.add_argument("--all", action="store_true", help="Sincroniza todas las issues abiertas y estados cerrados.")
    parser.add_argument("--dry-run", action="store_true", help="Muestra cambios sin escribir en GitHub.")
    parser.add_argument("--json", action="store_true", help="Salida en formato JSON.")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    root = args.repo.resolve()
    if args.url:
        res = sync_item_status(args.url, args.status, root, args.owner, args.project)
    else:
        res = sync_repo(root, args.owner, args.project, dry_run=args.dry_run)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"[gh-projects-sync] {'OK' if res.get('ok') else 'SKIP'}: {res}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
