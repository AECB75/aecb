#!/usr/bin/env python3
"""
Sincronización bidireccional con GitHub Issues, alta de tareas y gestión de épicas (backlog_gh.py).
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import sys
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from backlog_ops import _status_label, mark_done_in_todo  # noqa: E402
from backlog_store import (  # noqa: E402
    ENCODING, ENV_AGENT, EPIC_HEADER, EPIC_ISSUE_RE, META_COMMENT, SECTION_HEADER, ST_BLOCKED, ST_DONE, ST_HANDOFF,
    Backlog, BacklogError, Context, Epic, Repo, Task,
    effective_status, load_state, logger, parse_backlog, run_gh, run_gh_result, slugify, utc_now, validate_id,
)
import bookmarks  # noqa: E402
from file_lock import write_atomic  # noqa: E402


def _resolve_hook(name: str, default: Callable[..., Any]) -> Callable[..., Any]:
    """Respeta monkeypatches aplicados sobre el módulo fachada ``backlog`` en tests."""
    facade = sys.modules.get("backlog")
    if facade is not None and hasattr(facade, name):
        candidate = getattr(facade, name)
        if candidate is not default:
            return candidate
    return default


def _call_run_gh(cwd: Path, *args: str) -> Optional[str]:
    return _resolve_hook("run_gh", run_gh)(cwd, *args)


def _call_run_gh_result(cwd: Path, *args: str) -> Tuple[int, str, str]:
    hook = _resolve_hook("run_gh_result", run_gh_result)
    if hook is not run_gh_result:
        return hook(cwd, *args)
    gh_hook = _resolve_hook("run_gh", run_gh)
    if gh_hook is not run_gh:
        out = gh_hook(cwd, *args)
        return (0, out, "") if out is not None else (1, "", "gh command failed")
    return run_gh_result(cwd, *args)


def _insert_after_section(text: str, block: str) -> str:
    match = re.search(r"^##\s*1\..*$", text, re.MULTILINE)
    if match:
        idx = match.end()
        return text[:idx] + "\n\n" + block.rstrip() + "\n" + text[idx:]
    return text.rstrip() + "\n\n" + block.rstrip() + "\n"


def task_block(
    title: str, task_id: str, epic: Optional[str], detail: Optional[str], issue: Optional[int] = None
) -> str:
    meta = f"id={task_id}" + (f" epic={epic}" if epic else "") + (f" issue={issue}" if issue else "")
    lines = [f"- [ ] **{title}**", f"  <!-- aecb-task: {meta} -->"]
    if detail:
        lines.extend(f"  {line}" if line.strip() else "" for line in detail.splitlines())
    return "\n".join(lines)


def _insert_in_epic(text: str, backlog: Backlog, epic_id: str, block: str) -> str:
    epic = next((e for e in backlog.epics if e.epic_id == epic_id), None)
    if epic is None:
        raise BacklogError(f"No existe la épica '{epic_id}'. Créala con 'epic add'.")
    lines = text.splitlines()
    end = len(lines)
    for idx in range(epic.line_no + 1, len(lines)):
        if SECTION_HEADER.match(lines[idx]):
            end = idx
            break
    while end > epic.line_no + 1 and not lines[end - 1].strip():
        end -= 1
    new_lines = lines[:end] + [""] + block.splitlines() + [""] + lines[end:]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(new_lines)).rstrip() + "\n"


def op_add(
    ctx: Context, title: str, epic: Optional[str], task_id: Optional[str], detail: Optional[str],
    issue: Optional[int] = None,
) -> str:
    path = ctx.repo.todo_path
    text = path.read_text(encoding=ENCODING) if path.exists() else "# Backlog\n\n## 1. Backlog Activo\n"
    backlog = parse_backlog(text)
    new_id = validate_id(task_id) if task_id else slugify(title)
    if any(t.task_id == new_id for t in backlog.tasks):
        raise BacklogError(f"Ya existe una tarea con id '{new_id}'.")
    block = task_block(title.strip(), new_id, epic, detail, issue=issue)
    if epic:
        text = _insert_in_epic(text, backlog, validate_id(epic), block)
    else:
        text = _insert_after_section(text, block)
    write_atomic(path, text)
    return new_id


def link_task_issue(todo_path: Path, task: Task, issue_number: int) -> None:
    """Enlaza una tarea existente de TODO.md con un número de GitHub Issue (#N)."""
    lines = todo_path.read_text(encoding=ENCODING).splitlines()
    idx = task.line_no + 1
    while idx < len(lines):
        line = lines[idx]
        if not line.startswith((" ", "\t")) and line.strip():
            break
        match = META_COMMENT.search(line)
        if match:
            body = match.group("body").strip()
            updated = re.sub(r"\bissue=\d+", f"issue={issue_number}", body)
            if f"issue={issue_number}" not in updated:
                updated = f"{updated} issue={issue_number}"
            lines[idx] = f"  <!-- aecb-task: {updated} -->"
            write_atomic(todo_path, "\n".join(lines) + "\n")
            return
        idx += 1
    meta = f"id={task.task_id}" + (f" epic={task.epic}" if task.epic else "") + f" issue={issue_number}"
    lines.insert(task.line_no + 1, f"  <!-- aecb-task: {meta} -->")
    write_atomic(todo_path, "\n".join(lines) + "\n")


DEFAULT_ISSUE_LABELS = "type:feat"
LABEL_EPIC = "type:epic"
LABEL_BLOCKED = "status:blocked"
LABEL_HANDOFF = "status:handoff"
STATE_OPEN = "OPEN"
_GH_ISSUE = "issue"
_GH_EDIT = "edit"
_GH_BODY = "--body"
_GH_LABEL = "--label"
_EPIC_CLOSED_RE = re.compile(r"\(cerrada\b", re.IGNORECASE)
_SUB_ISSUE_FALLBACK_RE = re.compile(r"\b(?:403|404)\b|HTTP\s+(?:403|404)|Not Found|Forbidden", re.IGNORECASE)


def agent_label(agent: str) -> Optional[str]:
    """Label `agent:*` del agente (labels estándar, `.github/labels.json`); `human` no lleva."""
    return f"agent:{agent}" if agent in ("claude", "agy", "stitch") else None


def sync_gh_labels(cwd: Path, issue_number: Optional[int], add: Sequence[str] = (), remove: Sequence[str] = ()) -> bool:
    """Pone y quita labels de la issue, uno por llamada: un label que falte en el repo no bloquea el resto."""
    if not issue_number:
        return False
    num_str = str(issue_number)
    for label in add:
        _call_run_gh(cwd, "issue", "edit", num_str, "--add-label", label)
    for label in remove:
        _call_run_gh(cwd, "issue", "edit", num_str, "--remove-label", label)
    return True


def sync_gh_status(cwd: Path, issue_number: Optional[int], agent: str, status: str, note: Optional[str]) -> bool:
    """Refleja block/handoff/release/review en los labels `status:*` y deja el comentario con formato fijo."""
    if not issue_number:
        return False
    own = [lbl for lbl in (agent_label(agent),) if lbl]
    if status == ST_BLOCKED:
        sync_gh_labels(cwd, issue_number, add=[LABEL_BLOCKED])
        body = f"**Bloqueado** · Necesito: {note or '(sin detalle)'} · `{agent}`"
    elif status == ST_HANDOFF:
        sync_gh_labels(cwd, issue_number, add=[LABEL_HANDOFF], remove=own)
        body = f"**Relevo** · {note or '(sin nota)'} · `{agent}`"
    else:
        sync_gh_labels(cwd, issue_number, remove=[LABEL_BLOCKED])
        return True
    _call_run_gh(cwd, "issue", "comment", str(issue_number), "--body", body)
    return True


def sync_gh_claim(cwd: Path, issue_number: Optional[int], agent: str, branch: str) -> bool:
    """Actualiza la GitHub Issue vinculada al hacer claim en el backlog compartido."""
    if not issue_number:
        return False
    num_str = str(issue_number)
    _call_run_gh(cwd, "issue", "edit", num_str, "--add-assignee", "@me")
    own = agent_label(agent)
    sync_gh_labels(cwd, issue_number, add=[own] if own else [], remove=[LABEL_HANDOFF, LABEL_BLOCKED])
    _call_run_gh(
        cwd,
        "issue",
        "comment",
        num_str,
        "--body",
        f"Reclamada en backlog compartido (`TODO.md`) por `{agent}` en rama `{branch}`.",
    )
    return True


def sync_gh_done(cwd: Path, issue_number: Optional[int], agent: str, note: Optional[str]) -> bool:
    """Cierra y comenta la GitHub Issue vinculada al completar una tarea del backlog compartido."""
    if not issue_number:
        return False
    comment = f"Completada en backlog compartido (`TODO.md`) por `{agent}`."
    if note:
        comment += f" Nota: {note}"
    _call_run_gh(cwd, "issue", "close", str(issue_number), "--comment", comment)
    return True


def _fetch_gh_issues(cwd: Path) -> List[Dict[str, Any]]:
    raw = _call_run_gh(cwd, "issue", "list", "--state", "all", "--limit", "500", "--json", "number,title,state,url,body")
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except ValueError:
        return []
    return data if isinstance(data, list) else []


def _todo_rel_path(repo: Repo) -> str:
    try:
        return repo.todo_path.resolve().relative_to(repo.root.resolve()).as_posix()
    except ValueError:
        return repo.todo_path.name


def issue_body_for(
    task: Task,
    todo_name: str,
    *,
    todo_text: Optional[str] = None,
    todo_rel: Optional[str] = None,
    link_ctx: Any = None,
) -> str:
    """Cuerpo de issue con las secciones comunes de issues, PR y TODO (#93)."""
    if todo_text is not None:
        import backlog_issue_body as bib  # noqa: PLC0415

        return bib.build_issue_body(task.task_id, todo_rel or todo_name, todo_text, task.line_no, link_ctx)
    return (
        f"## 1. Motivación\n\nTarea `{task.task_id}` de `{todo_name}`.\n\n"
        "## 2. Criterios de aceptación\n\n- [ ] `python scripts/py/ci_local.py run` en verde.\n\n"
        "## 3. Paridad antigravity ↔ claude\n\n- [ ] Comportamiento igual en los dos plugins o asimetría declarada.\n\n"
        "## 4. Artefactos\n\n- `<rutas>`\n"
    )


def _epic_is_closed(epic: Epic) -> bool:
    return bool(_EPIC_CLOSED_RE.search(epic.title))


def _task_refs_epic(task_issue: Mapping[str, Any], epic_issue: Optional[Mapping[str, Any]], epic_num: int, task_num: int) -> bool:
    child_body = str(task_issue.get("body") or "")
    if re.search(rf"(?<!\d)#{epic_num}\b", child_body):
        return True
    parent_info = task_issue.get("parent") or task_issue.get("parent_issue_url") or ""
    if isinstance(parent_info, dict) and int(parent_info.get("number") or 0) == epic_num:
        return True
    if isinstance(parent_info, str) and parent_info.endswith(f"/{epic_num}"):
        return True
    epic_body = str((epic_issue or {}).get("body") or "")
    return bool(re.search(rf"(?<!\d)#{task_num}\b", epic_body))


def _find_missing_epic_refs(
    backlog: Backlog,
    by_num: Mapping[int, Mapping[str, Any]],
    states: Mapping[int, str],
    epic_issue_by_id: Mapping[str, int],
) -> List[str]:
    missing_refs: List[str] = []
    for task in backlog.tasks:
        epic_num = epic_issue_by_id.get(task.epic or "")
        if task.done_mark or not task.issue or not epic_num:
            continue
        if states.get(task.issue) != STATE_OPEN:
            continue
        child_remote = by_num.get(task.issue)
        if child_remote and not _task_refs_epic(child_remote, by_num.get(epic_num), epic_num, task.issue):
            missing_refs.append(f"{task.task_id} (#{task.issue} -> epic #{epic_num})")
    return missing_refs


def _check_epic_parity(
    backlog: Backlog,
    gh_issues: Sequence[Dict[str, Any]],
    states: Mapping[int, str],
) -> Tuple[List[str], List[str]]:
    by_num = {int(i["number"]): i for i in gh_issues if i.get("number")}
    has_bodies = any("body" in i for i in gh_issues)
    missing_epics: List[str] = []
    epic_issue_by_id: Dict[str, int] = {}
    for epic in backlog.epics:
        if _epic_is_closed(epic):
            continue
        if not epic.issue or states.get(epic.issue) != STATE_OPEN:
            label = f"{epic.epic_id} (#{epic.issue})" if epic.issue else epic.epic_id
            missing_epics.append(label)
        else:
            epic_issue_by_id[epic.epic_id] = epic.issue

    missing_refs = _find_missing_epic_refs(backlog, by_num, states, epic_issue_by_id) if (has_bodies and epic_issue_by_id) else []
    return missing_epics, missing_refs


def parity_diff(backlog: Backlog, gh_issues: Sequence[Dict[str, Any]], epic_text: str = "") -> Dict[str, List[str]]:
    """
    Diferencias issues ↔ TODO.md sin cambiar nada (RF-08/RF-09).

    - ``issue_without_task``: issue abierta sin tarea ``issue=N`` ni épica ``(#N)``.
    - ``task_on_closed_issue``: tarea abierta cuya issue está cerrada o no existe.
    - ``done_task_open_issue``: tarea marcada ``[x]`` con la issue aún abierta.
    - ``epic_without_open_issue``: épica activa sin issue padre abierta en GitHub.
    - ``task_missing_epic_ref``: sub-tarea abierta cuya issue no referencia su épica padre.
    """
    states = {int(i["number"]): str(i.get("state", "")).upper() for i in gh_issues if i.get("number")}
    epic_nums = {int(n) for n in EPIC_ISSUE_RE.findall(epic_text)} | {e.issue for e in backlog.epics if e.issue}
    linked = {t.issue for t in backlog.tasks if t.issue}
    diff: Dict[str, List[str]] = {"issue_without_task": [], "task_on_closed_issue": [], "done_task_open_issue": []}
    for num, state in sorted(states.items()):
        if state == STATE_OPEN and num not in linked and num not in epic_nums:
            diff["issue_without_task"].append(f"#{num}")
    for task in backlog.tasks:
        if not task.issue:
            continue
        state = states.get(task.issue)
        if not task.done_mark and state != STATE_OPEN:
            diff["task_on_closed_issue"].append(f"{task.task_id} (#{task.issue})")
        elif task.done_mark and state == STATE_OPEN:
            diff["done_task_open_issue"].append(f"{task.task_id} (#{task.issue})")
    missing_epics, missing_refs = _check_epic_parity(backlog, gh_issues, states)
    if missing_epics:
        diff["epic_without_open_issue"] = missing_epics
    if missing_refs:
        diff["task_missing_epic_ref"] = missing_refs
    return diff


def op_gh_check(ctx: Context) -> Dict[str, List[str]]:
    gh_issues = _resolve_hook("_fetch_gh_issues", _fetch_gh_issues)(ctx.cwd)
    if not gh_issues:
        raise BacklogError("No pude leer las issues de GitHub (gh no está o no hay sesión).")
    text = ctx.repo.todo_path.read_text(encoding=ENCODING) if ctx.repo.todo_path.exists() else ""
    epic_text = "\n".join(line for line in text.splitlines() if EPIC_HEADER.match(line))
    return parity_diff(parse_backlog(text), gh_issues, epic_text)


def _create_gh_issue_for_task(ctx: Context, task: Task, link_ctx: Any = None) -> Optional[int]:
    todo_text = ctx.repo.todo_path.read_text(encoding=ENCODING) if ctx.repo.todo_path.exists() else None
    body = issue_body_for(
        task,
        ctx.repo.todo_path.name,
        todo_text=todo_text,
        todo_rel=_todo_rel_path(ctx.repo),
        link_ctx=link_ctx,
    )
    out = _call_run_gh(ctx.cwd, "issue", "create", "--title", task.title, "--body", body, "--label", DEFAULT_ISSUE_LABELS)
    if not out:
        return None
    match = re.search(r"/issues/(\d+)", out)
    if not match:
        return None
    issue_num = int(match.group(1))
    link_task_issue(ctx.repo.todo_path, task, issue_num)
    return issue_num


def _sync_close_done(ctx: Context, by_num: Dict[int, Dict[str, Any]]) -> List[int]:
    closed: List[int] = []
    state = load_state(ctx.repo)
    for task in ctx.backlog().tasks:
        if not task.issue:
            continue
        remote = by_num.get(task.issue)
        status = effective_status(task, state)
        if status == ST_DONE and (not remote or str(remote.get("state", "")).upper() == "OPEN"):
            _call_run_gh(ctx.cwd, "issue", "close", str(task.issue), "--comment", "Cerrada automáticamente desde TODO.md.")
            closed.append(task.issue)
        elif remote and str(remote.get("state", "")).upper() == "CLOSED" and not task.done_mark:
            mark_done_in_todo(ctx.repo.todo_path, task)
            closed.append(task.issue)
    return closed


def _sync_create_missing(ctx: Context, link_ctx: Any = None) -> List[int]:
    created: List[int] = []
    while True:
        unlinked = next((t for t in ctx.backlog().tasks if not t.done_mark and not t.issue), None)
        if unlinked is None:
            break
        issue_num = _create_gh_issue_for_task(ctx, unlinked, link_ctx=link_ctx)
        if issue_num is None:
            break
        created.append(issue_num)
    return created


def _sync_update_placeholder_bodies(
    ctx: Context,
    by_num: Dict[int, Dict[str, Any]],
    link_ctx: Any,
) -> List[int]:
    """Actualiza issues abiertas cuyo cuerpo aún conserva el placeholder `<rutas>`."""
    import backlog_issue_body as bib  # noqa: PLC0415

    if not ctx.repo.todo_path.exists():
        return []
    todo_text = ctx.repo.todo_path.read_text(encoding=ENCODING)
    todo_rel = _todo_rel_path(ctx.repo)
    updated: List[int] = []
    for task in parse_backlog(todo_text).tasks:
        if task.done_mark or not task.issue:
            continue
        remote = by_num.get(task.issue)
        if not remote or str(remote.get("state", "")).upper() != "OPEN":
            continue
        if not bib.has_placeholder_artifacts(str(remote.get("body") or "")):
            continue
        body = issue_body_for(task, ctx.repo.todo_path.name, todo_text=todo_text, todo_rel=todo_rel, link_ctx=link_ctx)
        if _call_run_gh(ctx.cwd, "issue", "edit", str(task.issue), "--body", body) is not None:
            updated.append(task.issue)
    return updated


def _sync_import_open(
    ctx: Context,
    gh_issues: Sequence[Dict[str, Any]],
    epic: Optional[str],
) -> List[str]:
    imported: List[str] = []
    existing_issues = {t.issue for t in ctx.backlog().tasks if t.issue}
    existing_ids = {t.task_id for t in ctx.backlog().tasks}
    for item in gh_issues:
        if str(item.get("state", "")).upper() != "OPEN":
            continue
        num = int(item.get("number") or 0)
        if num <= 0 or num in existing_issues:
            continue
        tid = f"gh-{num}"
        if tid in existing_ids:
            continue
        title = str(item.get("title") or f"GitHub Issue #{num}").strip()
        url = str(item.get("url") or "").strip()
        detail = f"GitHub Issue: <{url}>" if url else None
        op_add(ctx, title, epic, tid, detail, issue=num)
        imported.append(tid)
        existing_issues.add(num)
        existing_ids.add(tid)
    return imported


def _gh_issue_token(item: Mapping[str, Any]) -> str:
    num = int(item.get("number") or 0)
    state = str(item.get("state") or "").upper()
    updated = str(item.get("updatedAt") or "").strip()
    return f"{num}:{state}:{updated}" if updated else f"{num}:{state}"


def _gh_cursor(gh_issues: Sequence[Mapping[str, Any]], created: Sequence[int]) -> Tuple[str, List[str]]:
    tokens = [_gh_issue_token(item) for item in gh_issues if item.get("number")]
    tokens.extend(f"{num}:OPEN" for num in created)
    deduped = list(dict.fromkeys(tokens))
    max_num = max(
        [int(item["number"]) for item in gh_issues if item.get("number")] + list(created),
        default=0,
    )
    digest = hashlib.sha256("\n".join(sorted(deduped)).encode(ENCODING)).hexdigest()[:16]
    return f"max:{max_num}:{digest}", deduped


def op_gh_sync(
    ctx: Context,
    create_missing: bool = False,
    close_done: bool = False,
    import_open: bool = False,
    epic: Optional[str] = None,
    sync_bodies: bool = True,
    incremental: bool = False,
) -> Dict[str, Any]:
    """Sincroniza bidireccionalmente tareas de TODO.md con GitHub Issues (#N)."""
    import backlog_issue_body as bib  # noqa: PLC0415

    gh_issues = _resolve_hook("_fetch_gh_issues", _fetch_gh_issues)(ctx.cwd)
    by_num = {int(item["number"]): item for item in gh_issues if item.get("number")}
    active_issues: Sequence[Dict[str, Any]] = gh_issues
    if incremental:
        prev = bookmarks.get_bookmark(ctx.repo.root, bookmarks.SOURCE_BACKLOG_GH_SYNC)
        seen_tokens = set(prev.seen_ids) if prev is not None else set()
        active_issues = [item for item in gh_issues if _gh_issue_token(item) not in seen_tokens]
    active_by_num = {int(item["number"]): item for item in active_issues if item.get("number")}
    link_ctx = bib.resolve_repo_link_context(ctx.repo.root) if (create_missing or sync_bodies) else None
    closed = _sync_close_done(ctx, by_num) if close_done else []
    created = _sync_create_missing(ctx, link_ctx=link_ctx) if create_missing else []
    updated = _sync_update_placeholder_bodies(ctx, active_by_num, link_ctx) if sync_bodies else []
    imported = _sync_import_open(ctx, active_issues, epic) if import_open else []
    backlog_now = ctx.backlog()
    linked = [t.issue for t in backlog_now.tasks if t.issue]
    states = {int(item["number"]): str(item.get("state", "")).upper() for item in gh_issues if item.get("number")}
    epic_missing, epic_missing_refs = _check_epic_parity(backlog_now, gh_issues, states)
    cursor, seen_ids = _gh_cursor(gh_issues, created)
    bookmarks.advance_bookmark(
        ctx.repo.root,
        bookmarks.SOURCE_BACKLOG_GH_SYNC,
        cursor,
        seen_ids=seen_ids,
        metadata={"linked": len(linked), "created": len(created), "updated": len(updated), "closed": len(closed), "imported": len(imported)},
    )
    return {
        "linked": linked,
        "created": created,
        "updated": updated,
        "closed": closed,
        "imported": imported,
        "epic_without_open_issue": epic_missing,
        "task_missing_epic_ref": epic_missing_refs,
    }


def op_epic_add(ctx: Context, title: str, objective: Optional[str]) -> str:
    path = ctx.repo.todo_path
    text = path.read_text(encoding=ENCODING) if path.exists() else "# Backlog\n\n## 1. Backlog Activo\n"
    epic_id = slugify(title)
    if any(e.epic_id == epic_id for e in parse_backlog(text).epics):
        raise BacklogError(f"Ya existe la épica '{epic_id}'.")
    block = f"## Épica: {title.strip()}\n"
    if objective:
        block += f"\n> {objective.strip()}\n"
    write_atomic(path, text.rstrip() + "\n\n" + block)
    return epic_id


def op_epic_sync(ctx: Context, epic: Optional[str]) -> List[Dict[str, Any]]:
    backlog = ctx.backlog()
    state = load_state(ctx.repo)
    summary: List[Dict[str, Any]] = []
    for item in backlog.epics:
        if epic and item.epic_id != epic:
            continue
        tasks = [t for t in backlog.tasks if t.epic == item.epic_id]
        counts: Dict[str, int] = {}
        for task in tasks:
            status = effective_status(task, state)
            counts[status] = counts.get(status, 0) + 1
        summary.append(
            {
                "id": item.epic_id,
                "title": item.title,
                "total": len(tasks),
                "counts": counts,
                "tasks": [(t.task_id, _status_label(t, state)) for t in tasks],
            }
        )
    return summary


def _resolve_repo_slug(repo_root: Path) -> str:
    import backlog_issue_body as bib  # noqa: PLC0415

    base_url = bib.resolve_repo_link_context(repo_root).base_url or ""
    prefix = f"https://{bib.GITHUB_HOST}/"
    if base_url.startswith(prefix):
        slug = base_url[len(prefix):].strip("/")
        if "/" in slug:
            return slug
    return "{owner}/{repo}"


def _link_epic_issue(todo_path: Path, epic: Epic, issue_number: int) -> None:
    """Persiste `(#N)` en la cabecera `## Épica:` de TODO.md de forma idempotente."""
    lines = todo_path.read_text(encoding=ENCODING).splitlines()
    line = lines[epic.line_no]
    if EPIC_ISSUE_RE.search(line):
        return
    lines[epic.line_no] = f"{line.rstrip()} (#{issue_number})"
    write_atomic(todo_path, "\n".join(lines) + "\n")


def _epic_issue_body(epic: Epic, tasks: Sequence[Task], todo_name: str) -> str:
    clean_title = EPIC_ISSUE_RE.sub("", epic.title).strip()
    child_lines = [f"- [ ] #{t.issue} — {t.title}" if t.issue else f"- [ ] {t.title}" for t in tasks]
    children_block = "\n".join(child_lines) if child_lines else "- (sin sub-tareas registradas aún)"
    return (
        f"## 1. Motivación\n\nÉpica `{epic.epic_id}` ({clean_title}) desde `{todo_name}`.\n\n"
        f"## 2. Sub-tareas\n\n{children_block}\n"
    )


def _create_epic_parent_issue(ctx: Context, epic: Epic, tasks: Sequence[Task], agent: Optional[str]) -> int:
    clean_title = EPIC_ISSUE_RE.sub("", epic.title).strip()
    body = _epic_issue_body(epic, tasks, ctx.repo.todo_path.name)
    labels = [LABEL_EPIC]
    resolved_agent = (agent or os.environ.get(ENV_AGENT, "")).strip().lower()
    agent_lbl = agent_label(resolved_agent)
    if agent_lbl:
        labels.append(agent_lbl)
    args: List[str] = [_GH_ISSUE, "create", "--title", clean_title, _GH_BODY, body]
    for lbl in labels:
        args.extend([_GH_LABEL, lbl])
    out = _call_run_gh(ctx.cwd, *args)
    if not out:
        raise BacklogError(f"No se pudo crear la GitHub Issue padre para la épica '{epic.epic_id}'.")
    match = re.search(r"/issues/(\d+)", out)
    if not match:
        raise BacklogError(f"Respuesta inesperada de gh issue create para la épica '{epic.epic_id}': {out}")
    issue_num = int(match.group(1))
    _link_epic_issue(ctx.repo.todo_path, epic, issue_num)
    return issue_num


def _attach_sub_issue(cwd: Path, repo_slug: str, epic_num: int, child_num: int) -> Tuple[bool, bool]:
    """Vincula una sub-issue vía REST API; devuelve (linked, fallback_needed)."""
    id_code, id_out, _ = _call_run_gh_result(cwd, "api", f"repos/{repo_slug}/issues/{child_num}", "--jq", ".id")
    sub_id = id_out.strip() if id_code == 0 and id_out.strip().isdigit() else str(child_num)
    code, out, err = _call_run_gh_result(
        cwd,
        "api",
        "-X",
        "POST",
        f"repos/{repo_slug}/issues/{epic_num}/sub_issues",
        "-H",
        "Accept: application/vnd.github+json",
        "-F",
        f"sub_issue_id={sub_id}",
    )
    if code == 0:
        return True, False
    detail = f"{out}\n{err}".strip()
    if _SUB_ISSUE_FALLBACK_RE.search(detail):
        logger.warning(
            "Sub-issues API devolvió 403/404 al vincular #%s bajo #%s; usando lista de tareas Markdown como respaldo.",
            child_num,
            epic_num,
        )
        return False, True
    logger.warning("No se pudo vincular #%s como sub-issue de #%s (%s); usando respaldo Markdown.", child_num, epic_num, detail)
    return False, True


def _append_task_list_fallback(cwd: Path, epic_num: int, child_nums: Sequence[int]) -> List[int]:
    if not child_nums:
        return []
    current_body = _call_run_gh(cwd, _GH_ISSUE, "view", str(epic_num), "--json", "body", "--jq", ".body") or ""
    missing = [n for n in child_nums if not re.search(rf"-\s*\[[ xX]\]\s*#{n}\b", current_body)]
    if not missing:
        return list(child_nums)
    addition = "\n".join(f"- [ ] #{n}" for n in missing)
    header = "" if "## Sub-issues" in current_body else "\n\n## Sub-issues\n\n"
    sep = "\n" if header == "" and current_body.strip() else ""
    updated = f"{current_body.rstrip()}{header}{sep}{addition}\n"
    _call_run_gh(cwd, _GH_ISSUE, _GH_EDIT, str(epic_num), _GH_BODY, updated)
    return list(missing)


def _create_missing_epic_children(ctx: Context, epic_id: str, link_ctx: Any) -> List[int]:
    created_children: List[int] = []
    while True:
        unlinked = next((t for t in ctx.backlog().tasks if t.epic == epic_id and not t.done_mark and not t.issue), None)
        if unlinked is None:
            return created_children
        child_num = _create_gh_issue_for_task(ctx, unlinked, link_ctx=link_ctx)
        if child_num is None:
            return created_children
        created_children.append(child_num)


def _link_epic_children(ctx: Context, epic_num: int, child_nums: Sequence[int]) -> Tuple[List[int], List[int]]:
    repo_slug = _resolve_repo_slug(ctx.repo.root)
    linked: List[int] = []
    fallback: List[int] = []
    for child_num in child_nums:
        ok, need_fallback = _attach_sub_issue(ctx.cwd, repo_slug, epic_num, child_num)
        if ok:
            linked.append(child_num)
        elif need_fallback:
            fallback.append(child_num)
    if fallback:
        _append_task_list_fallback(ctx.cwd, epic_num, fallback)
    return linked, fallback


def op_epic_gh_create(ctx: Context, epic_id: str, agent: Optional[str] = None) -> Dict[str, Any]:
    """Crea o reutiliza la issue padre de la épica, crea sub-issues faltantes y las vincula."""
    import backlog_issue_body as bib  # noqa: PLC0415

    epic_id = validate_id(epic_id)
    backlog = ctx.backlog()
    epic = next((e for e in backlog.epics if e.epic_id == epic_id), None)
    if epic is None:
        raise BacklogError(f"No existe la épica '{epic_id}'.")

    open_children = [t for t in backlog.tasks if t.epic == epic_id and not t.done_mark]
    created_epic = epic.issue is None
    epic_num = epic.issue if epic.issue else _create_epic_parent_issue(ctx, epic, open_children, agent)

    link_ctx = bib.resolve_repo_link_context(ctx.repo.root)
    created_children = _create_missing_epic_children(ctx, epic_id, link_ctx)
    child_nums = [t.issue for t in ctx.backlog().tasks if t.epic == epic_id and not t.done_mark and t.issue]
    linked_sub_issues, fallback_children = _link_epic_children(ctx, epic_num, child_nums)

    return {
        "epic_id": epic_id,
        "epic_issue": epic_num,
        "created_epic": created_epic,
        "created_children": created_children,
        "linked_sub_issues": linked_sub_issues,
        "fallback_used": bool(fallback_children),
        "fallback_children": fallback_children,
    }


def op_epic_close(ctx: Context, epic_id: str, agent: str) -> List[str]:
    epic_id = validate_id(epic_id)
    summary = op_epic_sync(ctx, epic_id)
    if not summary:
        raise BacklogError(f"No existe la épica '{epic_id}'.")
    pending = [tid for tid, label in summary[0]["tasks"] if not label.startswith(ST_DONE)]
    if pending:
        raise BacklogError(f"La épica '{epic_id}' tiene tareas sin terminar: {', '.join(pending)}.")
    backlog = ctx.backlog()
    path = ctx.repo.todo_path
    lines = path.read_text(encoding=ENCODING).splitlines()
    epic = next(e for e in backlog.epics if e.epic_id == epic_id)
    lines[epic.line_no] = f"{lines[epic.line_no]} (cerrada {utc_now().date().isoformat()} por {agent})"
    write_atomic(path, "\n".join(lines) + "\n")
    return [f"Épica '{epic_id}' cerrada ({summary[0]['total']} tareas)."]
