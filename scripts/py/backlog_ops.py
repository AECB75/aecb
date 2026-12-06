#!/usr/bin/env python3
"""
Operaciones de ciclo de vida de tareas en el backlog compartido (backlog_ops.py).
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from backlog_store import (  # noqa: E402
    ACTIVE_STATES,
    BRIEF_MAX_LINES,
    DOCS_MAP_REL,
    ENCODING,
    K_AGENT_WORKTREE,
    K_UPDATED,
    K_WORKTREE,
    ST_BLOCKED,
    ST_DONE,
    ST_HANDOFF,
    ST_IN_PROGRESS,
    ST_REVIEW,
    ST_TODO,
    BacklogError,
    Context,
    Task,
    apply_snapshot,
    effective_status,
    entry_for,
    is_available,
    is_stale,
    iso,
    load_state,
    parse_backlog,
    record,
    resolve_doc_path,
    save_state,
    state_lock,
    ttl_hours,
    utc_now,
    validate_id,
)
from backlog_worktree import (  # noqa: E402
    _cleanup_worktree,
    _detach_agent_worktree,
    _ensure_worktree,
    _recycle_if_merged,
    _switch_agent_worktree,
    agent_worktree_of,
    default_branch,
    entry_cwd,
)
from file_lock import write_atomic  # noqa: E402


def op_init(ctx: Context) -> List[str]:
    root = ctx.repo.root
    created: List[str] = []
    docs_map = root / DOCS_MAP_REL
    legacy_todo = root / "doc" / "TODO.md"
    if not docs_map.exists() and not legacy_todo.exists():
        docs_map.parent.mkdir(parents=True, exist_ok=True)
        docs_map.write_text(json.dumps({"schema_version": 2}, indent=2) + "\n", encoding=ENCODING)
        created.append(DOCS_MAP_REL)
    for key in ("quick", "todo_done", "plans"):
        folder = resolve_doc_path(root, key)
        if not folder.exists():
            folder.mkdir(parents=True, exist_ok=True)
            created.append(str(folder.relative_to(root)))
    todo = ctx.repo.todo_path
    if not todo.exists():
        todo.parent.mkdir(parents=True, exist_ok=True)
        todo.write_text("# Backlog\n\n## 1. Backlog Activo\n", encoding=ENCODING)
        created.append(str(todo.relative_to(root)))
    return created or ["Nada que crear: el backlog ya existe."]


def _status_label(task: Task, state: Dict[str, Any]) -> str:
    status = effective_status(task, state)
    entry = state["tasks"].get(task.task_id) or {}
    owner = entry.get("owner")
    label = status
    if owner and status != ST_TODO:
        label += f" ({owner})"
    if is_stale(entry):
        label += " [caducada]"
    return label


def op_list(ctx: Context, epic: Optional[str], agent: Optional[str], include_done: bool) -> List[Dict[str, Any]]:
    backlog = ctx.backlog()
    state = load_state(ctx.repo)
    rows: List[Dict[str, Any]] = []
    for task in backlog.tasks:
        if epic and task.epic != epic:
            continue
        status = effective_status(task, state)
        if status == ST_DONE and not include_done:
            continue
        entry = state["tasks"].get(task.task_id) or {}
        if agent and entry.get("owner") != agent:
            continue
        rows.append(
            {
                "id": task.task_id,
                "title": task.title,
                "epic": task.epic,
                "issue": task.issue,
                "status": status,
                "label": _status_label(task, state),
                "owner": entry.get("owner"),
                "branch": entry.get("branch"),
                K_WORKTREE: entry.get(K_WORKTREE),
                K_UPDATED: entry.get(K_UPDATED),
                "note": entry.get("note"),
                "stale": is_stale(entry),
            }
        )
    return rows


def op_session_context(ctx: Context, task_id: str) -> Dict[str, Any]:
    """Devuelve el contexto mínimo de una tarea para lanzar una sesión nueva."""
    backlog = ctx.backlog()
    task = next((t for t in backlog.tasks if t.task_id == task_id), None)
    if task is None:
        raise BacklogError(f"No existe la tarea '{task_id}' en {ctx.repo.todo_path}.")
    state = load_state(ctx.repo)
    entry = state["tasks"].get(task.task_id) or {}
    handoff_file = ctx.repo.quick_dir / f"HANDOFF_{task.task_id}.md"
    handoff_note: Optional[str] = entry.get("note")
    if handoff_file.is_file():
        handoff_note = handoff_file.read_text(encoding=ENCODING).strip() or handoff_note
    return {
        "id": task.task_id,
        "title": task.title,
        "epic": task.epic,
        "issue": task.issue,
        "status": effective_status(task, state),
        "owner": entry.get("owner"),
        "branch": entry.get("branch"),
        "repo_root": str(ctx.repo.root),
        "handoff_path": str(handoff_file) if handoff_file.is_file() else None,
        "handoff_note": handoff_note,
    }


def brief_lines(ctx: Context) -> List[str]:
    """Resumen corto (≤ 15 líneas) para hooks de arranque de sesión."""
    try:
        rows = op_list(ctx, epic=None, agent=None, include_done=False)
    except BacklogError:
        return []
    priority = {ST_HANDOFF: 0, ST_IN_PROGRESS: 1, ST_REVIEW: 2, ST_BLOCKED: 3}
    active = sorted((r for r in rows if r["status"] in priority), key=lambda r: priority[r["status"]])
    pending = sum(1 for r in rows if r["status"] == ST_TODO)
    if not active and not pending:
        return []
    lines = [f"Backlog compartido ({ctx.repo.todo_path.name}): {len(active)} activas, {pending} pendientes."]
    for row in active[: BRIEF_MAX_LINES - 2]:
        extra = f" rama {row['branch']}" if row.get("branch") else ""
        lines.append(f"- [{row['label']}] {row['id']}: {row['title'][:70]}{extra}")
    lines.append("Gestiona tareas con scripts/py/backlog.py (list, next, claim, checkpoint, handoff, done).")
    return lines[:BRIEF_MAX_LINES]


def op_next(ctx: Context, agent: str, epic: Optional[str]) -> Optional[Task]:
    backlog = ctx.backlog()
    state = load_state(ctx.repo)
    candidates = [t for t in backlog.tasks if (not epic or t.epic == epic) and is_available(t, state, agent)]
    handoffs = [t for t in candidates if effective_status(t, state) == ST_HANDOFF]
    ordered = handoffs + [t for t in candidates if t not in handoffs]
    return ordered[0] if ordered else None


def op_claim(
    ctx: Context, task_id: str, agent: str, branch: Optional[str], worktree: bool, force: bool
) -> Dict[str, Any]:
    task = ctx.backlog().find(validate_id(task_id))
    own_worktree = None if worktree else agent_worktree_of(ctx, agent)
    if own_worktree is not None:
        _recycle_if_merged(ctx, agent)
    with state_lock(ctx.repo):
        state = load_state(ctx.repo)
        entry = entry_for(state, task.task_id)
        status = effective_status(task, state)
        if status == ST_DONE:
            raise BacklogError(f"La tarea '{task.task_id}' ya está terminada.")
        if not force and not is_available(task, state, agent):
            owner = entry.get("owner", "?")
            raise BacklogError(
                f"La tarea '{task.task_id}' la tiene {owner} ({status}, actualizada {entry.get(K_UPDATED)}). "
                f"Caduca a las {ttl_hours():g} h sin actualizar."
            )
        previous = entry.get("owner")
        target_branch = branch or entry.get("branch") or default_branch(ctx.repo, task.task_id)
        if worktree:
            entry[K_WORKTREE] = str(_ensure_worktree(ctx.repo, task.task_id, target_branch))
        elif own_worktree is not None:
            _switch_agent_worktree(own_worktree, target_branch)
            entry.pop(K_WORKTREE, None)
            entry[K_AGENT_WORKTREE] = str(own_worktree)
        entry.update({"status": ST_IN_PROGRESS, "owner": agent, "branch": target_branch})
        note = f"relevo desde {previous}" if previous and previous != agent else None
        record(entry, agent, "claim", note)
        save_state(ctx.repo, state)
        return dict(entry, id=task.task_id, title=task.title, previous_owner=previous)


def _owned(state: Dict[str, Any], agent: str, task_id: Optional[str]) -> List[str]:
    if task_id:
        entry = state["tasks"].get(task_id) or {}
        if entry.get("owner") != agent or entry.get("status") not in ACTIVE_STATES + (ST_BLOCKED,):
            raise BacklogError(f"La tarea '{task_id}' no está en curso por {agent}.")
        return [task_id]
    return [
        tid for tid, entry in state["tasks"].items()
        if entry.get("owner") == agent and entry.get("status") in ACTIVE_STATES
    ]


def op_checkpoint(ctx: Context, agent: str, task_id: Optional[str], note: Optional[str]) -> List[str]:
    with state_lock(ctx.repo):
        state = load_state(ctx.repo)
        ids = _owned(state, agent, validate_id(task_id) if task_id else None)
        for tid in ids:
            entry = state["tasks"][tid]
            cwd = entry_cwd(entry, ctx.cwd)
            apply_snapshot(entry, cwd)
            if note:
                entry["note"] = note
            entry[K_UPDATED] = iso(utc_now())
        if ids:
            save_state(ctx.repo, state)
        return ids


def _auto_note(entry: Dict[str, Any]) -> str:
    previous = entry.get("note") or "sin nota de progreso"
    return f"Relevo automático (fin de sesión). Última nota: {previous}"


def write_handoff_file(ctx: Context, task: Task, entry: Dict[str, Any], agent: str, note: str) -> Path:
    folder = ctx.repo.quick_dir
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"HANDOFF_{task.task_id}.md"
    dirty = entry.get("dirty") or []
    lines = [
        f"# Relevo: {task.title}",
        "",
        f"- **Tarea**: `{task.task_id}`" + (f" (épica `{task.epic}`)" if task.epic else ""),
        f"- **De**: `{agent}` | **Fecha**: `{entry.get(K_UPDATED)}`",
        f"- **Rama de la tarea**: `{entry.get('branch', '-')}` (rama activa al salir: `{entry.get('current_branch', '-')}`)",
        f"- **Último commit**: `{entry.get('head', '-')}`",
    ]
    if entry.get(K_WORKTREE):
        lines.append(f"- **Worktree**: `{entry[K_WORKTREE]}`")
    if entry.get(K_AGENT_WORKTREE):
        lines.append(f"- **Worktree del agente que entrega**: `{entry[K_AGENT_WORKTREE]}` (quien continúe abre la rama en el suyo)")
    lines += ["", "## Estado y siguiente paso", "", note, ""]
    if dirty:
        lines += ["## Ficheros sin commit", ""] + [f"- `{item}`" for item in dirty] + [""]
    lines += [
        "## Para continuar",
        "",
        "```bash",
        f"python scripts/py/backlog.py claim {task.task_id} --agent <claude|agy>",
        "```",
        "",
    ]
    path.write_text("\n".join(lines), encoding=ENCODING)
    return path


def op_handoff(
    ctx: Context, agent: str, task_id: Optional[str], note: Optional[str], to: Optional[str]
) -> List[Tuple[str, Path]]:
    backlog = ctx.backlog()
    results: List[Tuple[str, Path]] = []
    with state_lock(ctx.repo):
        state = load_state(ctx.repo)
        ids = _owned(state, agent, validate_id(task_id) if task_id else None)
        for tid in ids:
            task = backlog.find(tid)
            entry = state["tasks"][tid]
            cwd = entry_cwd(entry, ctx.cwd)
            apply_snapshot(entry, cwd)
            text = note or _auto_note(entry)
            entry.update({"status": ST_HANDOFF, "note": text})
            if to:
                entry["handoff_to"] = to
            released = _detach_agent_worktree(entry)
            if released:
                text = f"{text}\n\n{released}"
                entry["note"] = text
            record(entry, agent, ST_HANDOFF, text)
            results.append((tid, write_handoff_file(ctx, task, entry, agent, text)))
        if ids:
            save_state(ctx.repo, state)
    return results


def op_transition(ctx: Context, task_id: str, agent: str, status: str, note: Optional[str], force: bool) -> None:
    task = ctx.backlog().find(validate_id(task_id))
    with state_lock(ctx.repo):
        _transition_locked(ctx, task, agent, status, note, force)


def _transition_locked(ctx: Context, task: Task, agent: str, status: str, note: Optional[str], force: bool) -> None:
    """Cambia el estado de ``task``; el llamador ya tiene ``state_lock``."""
    state = load_state(ctx.repo)
    entry = entry_for(state, task.task_id)
    owner = entry.get("owner")
    if owner and owner != agent and not force and not is_stale(entry):
        raise BacklogError(f"La tarea '{task.task_id}' es de {owner}; usa --force si la tomas desde el checkout principal.")
    entry["status"] = status
    if status == ST_TODO:
        entry.pop("owner", None)
    else:
        entry["owner"] = agent
    if note:
        entry["note"] = note
    record(entry, agent, status, note)
    save_state(ctx.repo, state)


def mark_done_in_todo(path: Path, task: Task) -> bool:
    """Marca ``[x]`` la tarea en ``TODO.md`` releyendo el fichero y buscándola por ID.

    No se fía del ``line_no`` de una instantánea anterior: otro agente pudo editar
    ``TODO.md`` entretanto. Escribe de forma atómica. Devuelve si cambió algo.
    El llamador debe tener ``state_lock``.
    """
    text = path.read_text(encoding=ENCODING)
    current = next((t for t in parse_backlog(text).tasks if t.task_id == task.task_id), None)
    if current is None or current.done_mark:
        return False
    lines = text.splitlines()
    lines[current.line_no] = re.sub(r"\[\s\]", "[x]", lines[current.line_no], count=1)
    write_atomic(path, "\n".join(lines) + "\n")
    return True


def op_done(ctx: Context, task_id: str, agent: str, note: Optional[str], archive: bool, force: bool) -> List[str]:
    task_id = validate_id(task_id)
    messages: List[str] = []
    # Estado, [x] en TODO.md y archivado bajo el mismo lock y en una sección corta;
    # el borrado del worktree (git, potencialmente lento) queda fuera. La tarea se
    # resuelve ya con el lock: otro ``done`` pudo reescribir TODO.md justo antes.
    with state_lock(ctx.repo):
        task = ctx.backlog().find(task_id)
        _transition_locked(ctx, task, agent, ST_DONE, note, force)
        if mark_done_in_todo(ctx.repo.todo_path, task):
            messages.append(f"Marcada como [x] en {ctx.repo.todo_path.name}.")
        if archive:
            import archive_todo  # noqa: PLC0415 - import diferido: solo se necesita al archivar

            archive_todo.process_archive(
                ctx.repo.todo_path, done_dir=ctx.repo.done_dir, target_title=task.title, notes=note
            )
            messages.append(f"Archivada en {ctx.repo.done_dir}.")
    handoff = ctx.repo.quick_dir / f"HANDOFF_{task.task_id}.md"
    if handoff.exists():
        handoff.unlink()
    messages.extend(_cleanup_worktree(ctx, task.task_id))
    if agent_worktree_of(ctx, agent) is not None:
        messages.extend(_recycle_if_merged(ctx, agent))
    return messages
