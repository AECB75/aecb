#!/usr/bin/env python3
"""
Backlog compartido entre agentes (Claude Code / claude y Antigravity / aecb).

- Las tareas y épicas se definen en TODO.md (ruta resuelta con docs-map.json).
- El estado vivo (dueño, estado, rama, notas de relevo) vive en
  `$(git rev-parse --git-common-dir)/aecb-backlog/state.json`, común a todos los
  worktrees del repositorio y fuera del control de versiones.
- Un claim caduca tras AECB_BACKLOG_TTL_HOURS (4 h por defecto) sin actualizar.

Ver doc/04-operations/runbooks/MANUAL_shared_backlog.md.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any
from collections.abc import Sequence

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)
import harness_registry as _hr  # noqa: E402

_hr.ensure_factory_on_path(Path(_SCRIPT_DIR))

from backlog_gh import (  # noqa: E402, F401
    _create_gh_issue_for_task,
    _fetch_gh_issues,
    _insert_after_section,
    _insert_in_epic,
    _sync_close_done,
    _sync_create_missing,
    _sync_import_open,
    _sync_update_placeholder_bodies,
    _todo_rel_path,
    agent_label,
    issue_body_for,
    link_task_issue,
    op_add,
    op_epic_add,
    op_epic_close,
    op_epic_gh_create,
    op_epic_sync,
    op_gh_check,
    op_gh_sync,
    parity_diff,
    sync_gh_claim,
    sync_gh_done,
    sync_gh_labels,
    sync_gh_status,
    task_block,
)
from backlog_ops import (  # noqa: E402, F401
    _auto_note,
    _owned,
    _status_label,
    _transition_locked,
    brief_lines,
    mark_done_in_todo,
    op_checkpoint,
    op_claim,
    op_done,
    op_handoff,
    op_init,
    op_list,
    op_next,
    op_session_context,
    op_transition,
    write_handoff_file,
)
from backlog_store import (  # noqa: E402, F401
    ACTIVE_STATES,
    AGENTS,
    BRIEF_MAX_LINES,
    CMD_GH_SYNC,
    CMD_SESSION_CONTEXT,
    DB_FILE_NAME,
    DEFAULT_TTL_HOURS,
    DOCS_MAP_REL,
    ENCODING,
    ENV_AGENT,
    ENV_STORE,
    ENV_TTL,
    EPIC_BLOCKQUOTE_RE,
    EPIC_HEADER,
    EPIC_ISSUE_RE,
    EPIC_REF_RE,
    EXIT_DEGRADED,
    GH_ID_RE,
    GH_REF_RE,
    GIT_REV_PARSE,
    HISTORY_MAX,
    ID_MAX,
    ID_REGEX,
    K_AGENT_WORKTREE,
    K_UPDATED,
    K_WORKTREE,
    LOCK_FILE_NAME,
    LOCK_STALE_SECONDS,
    LOCK_WAIT_SECONDS,
    META_COMMENT,
    META_PAIR,
    OPT_FORCE,
    OPT_QUIET,
    SECTION_HEADER,
    ST_BLOCKED,
    ST_DONE,
    ST_HANDOFF,
    ST_IN_PROGRESS,
    ST_REVIEW,
    ST_TODO,
    STATE_DIR_NAME,
    STATE_FILE_NAME,
    STORE_JSON,
    STORE_SQLITE,
    TASK_LINE,
    TITLE_PREFIX,
    VALID_STORES,
    WORKTREE_SUFFIX,
    Backlog,
    BacklogDegradedError,
    BacklogError,
    BacklogStateStore,
    Context,
    DiskHandoffStore,
    Epic,
    GitHubGateway,
    GitRunner,
    HandoffStore,
    JsonStateStore,
    Repo,
    SqliteStateStore,
    SubprocessGitHubGateway,
    SubprocessGitRunner,
    Task,
    _extract_issue,
    _meta_from,
    apply_snapshot,
    clean_title,
    create_store,
    effective_status,
    entry_for,
    git_snapshot,
    is_available,
    is_stale,
    iso,
    load_state,
    locate_repo,
    logger,
    parse_backlog,
    parse_iso,
    record,
    resolve_doc_path,
    run_gh,
    run_gh_result,
    run_git,
    save_state,
    slugify,
    state_lock,
    store_backend,
    ttl_hours,
    utc_now,
    validate_agent,
    validate_id,
)
from backlog_worktree import (  # noqa: E402, F401
    _cleanup_worktree,
    _detach_agent_worktree,
    _ensure_worktree,
    _recycle_if_merged,
    _ref_exists,
    _switch_agent_worktree,
    agent_worktree_of,
    default_branch,
    entry_cwd,
    main_root,
    worktree_path,
)

HELP_GH_STATUS = "Refleja el estado en los labels status:* de la GitHub Issue vinculada y lo comenta."


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Backlog compartido entre Claude Code y Antigravity.")
    parser.add_argument("--repo", type=Path, default=Path("."), help="Carpeta del repositorio (por defecto, la actual).")
    parser.add_argument("--store", choices=VALID_STORES, default=None, help="Almacén de estado (json por defecto; sqlite opt-in).")
    parser.add_argument("--json", action="store_true", help="Salida JSON.")
    parser.add_argument(OPT_QUIET, action="store_true", help="Sin salida (para hooks).")
    sub = parser.add_subparsers(dest="cmd", required=True)

    def with_agent(p: argparse.ArgumentParser) -> argparse.ArgumentParser:
        p.add_argument("--agent", choices=AGENTS, default=None, help=f"Agente ({ENV_AGENT} si falta).")
        return p

    sub.add_parser("init", help="Crea doc/06-backlog/ y docs-map.json si faltan.")
    p = with_agent(sub.add_parser("list", help="Lista tareas con estado y dueño."))
    p.add_argument("--epic")
    p.add_argument("--mine", action="store_true")
    p.add_argument("--all", action="store_true", help="Incluye terminadas.")
    p.add_argument("--brief", action="store_true", help="Resumen corto para arranque de sesión.")
    p = with_agent(sub.add_parser("next", help="Siguiente tarea libre (los relevos primero)."))
    p.add_argument("--epic")
    p.add_argument("--claim", action="store_true", help="Reclamarla directamente.")
    p.add_argument("--worktree", action="store_true")
    p = with_agent(sub.add_parser("claim", help="Reclama una tarea."))
    p.add_argument("id")
    p.add_argument("--branch")
    p.add_argument("--worktree", action="store_true", help="Crea un git worktree propio (modo simultáneo).")
    p.add_argument("--gh", action="store_true", help="Sincroniza asignación/comentario con la GitHub Issue vinculada.")
    p.add_argument(OPT_FORCE, action="store_true")
    p = with_agent(sub.add_parser("checkpoint", help="Guarda rama, commit, ficheros y nota de la tarea en curso."))
    p.add_argument("--id")
    p.add_argument("--note")
    p.add_argument("--auto", action="store_true", help="No falla si no hay backlog o tarea (hooks).")
    p = with_agent(sub.add_parser(ST_HANDOFF, help="Deja la tarea lista para que la continúe otro agente."))
    p.add_argument("id", nargs="?")
    p.add_argument("--note")
    p.add_argument("--to", choices=AGENTS)
    p.add_argument("--auto", action="store_true", help="No falla si no hay backlog o tarea (hooks).")
    p.add_argument("--gh", action="store_true", help=HELP_GH_STATUS)
    for name, help_text in (("release", "Devuelve la tarea a pendiente."), ("review", "Pasa a revisión."), ("block", "Marca bloqueada.")):
        p = with_agent(sub.add_parser(name, help=help_text))
        p.add_argument("id")
        p.add_argument("--note", "--reason", dest="note")
        p.add_argument(OPT_FORCE, action="store_true")
        p.add_argument("--gh", action="store_true", help=HELP_GH_STATUS)
    p = with_agent(sub.add_parser("done", help="Termina, marca [x] y archiva."))
    p.add_argument("id")
    p.add_argument("--note")
    p.add_argument("--no-archive", action="store_true")
    p.add_argument("--gh", action="store_true", help="Cierra y comenta la GitHub Issue vinculada.")
    p.add_argument(OPT_FORCE, action="store_true")
    p = sub.add_parser("add", help="Añade una tarea a TODO.md.")
    p.add_argument("title")
    p.add_argument("--epic")
    p.add_argument("--id")
    p.add_argument("--issue", type=int, default=None, help="Número de GitHub Issue vinculada.")
    p.add_argument("--linear", default=None, help="Identificador de issue en Linear (ej. ENG-42).")
    p.add_argument("--detail", help="Texto (p. ej. 7 fases) bajo la tarea.")
    p = sub.add_parser(CMD_GH_SYNC, help="Sincroniza TODO.md con GitHub Issues (#N).")
    p.add_argument("--create-missing", action="store_true", help="Crea GitHub Issues para tareas pendientes sin issue.")
    p.add_argument("--close-done", action="store_true", help="Cierra issues completadas y marca [x] issues cerradas.")
    p.add_argument("--import-open", action="store_true", help="Importa GitHub Issues abiertas hacia TODO.md.")
    p.add_argument("--no-sync-bodies", action="store_true", help="No actualizar issues abiertas con placeholder <rutas>.")
    p.add_argument("--epic", default=None, help="Épica destino al importar issues abiertas.")
    p.add_argument("--incremental", action="store_true", help="Omitir issues ya registradas sin cambios en .agents/bookmarks.json.")
    p.add_argument("--check", action="store_true", help="Solo informa de las diferencias issues ↔ TODO.md (exit 1 si hay).")

    p = sub.add_parser(CMD_SESSION_CONTEXT, help="Devuelve el contexto mínimo de una tarea para abrir nueva sesión.")
    p.add_argument("id")

    epic = sub.add_parser("epic", help="Épicas: add, sync, close, gh-create.")
    esub = epic.add_subparsers(dest="epic_cmd", required=True)
    p = esub.add_parser("add")
    p.add_argument("title")
    p.add_argument("--objective")
    p = esub.add_parser("sync")
    p.add_argument("id", nargs="?")
    p = with_agent(esub.add_parser("close"))
    p.add_argument("id")
    p = with_agent(esub.add_parser("gh-create", help="Crea o reutiliza la issue padre de la épica y vincula sub-issues."))
    p.add_argument("id")
    return parser


def _print(args: argparse.Namespace, payload: Any, lines: Sequence[str]) -> None:
    if args.quiet:
        return
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    else:
        for line in lines:
            print(line)


def _render_rows(rows: Sequence[dict[str, Any]]) -> list[str]:
    if not rows:
        return ["No hay tareas que mostrar."]
    out = []
    for row in rows:
        epic = f" <{row['epic']}>" if row.get("epic") else ""
        branch = f" · {row['branch']}" if row.get("branch") else ""
        out.append(f"[{row['label']}] {row['id']}{epic}: {row['title']}{branch}")
        if row.get("note") and row["status"] in (ST_HANDOFF, ST_BLOCKED):
            out.append(f"    nota: {row['note']}")
    return out


def _validate_linear_arg(args: argparse.Namespace) -> str | None:
    raw_linear = getattr(args, "linear", None)
    if raw_linear is None:
        return None
    import tracker_adapter  # noqa: PLC0415

    try:
        return tracker_adapter.validate_linear_id(str(raw_linear))
    except ValueError as exc:
        raise BacklogError(str(exc)) from exc


def _dispatch_simple(args: argparse.Namespace, ctx: Context) -> tuple[Any, list[str]]:
    cmd = args.cmd
    if cmd == "init":
        created = op_init(ctx)
        return created, created
    if cmd == "add":
        new_id = op_add(
            ctx, args.title, args.epic, args.id, args.detail,
            issue=getattr(args, "issue", None),
            linear=_validate_linear_arg(args),
        )
        return {"id": new_id}, [f"Tarea añadida: {new_id}"]
    if cmd == "list":
        if args.brief:
            lines = brief_lines(ctx)
            return lines, lines
        agent = validate_agent(args.agent) if args.mine else None
        rows = op_list(ctx, args.epic, agent, args.all)
        return rows, _render_rows(rows)
    if cmd == CMD_GH_SYNC and args.check:
        diff = op_gh_check(ctx)
        lines = [f"{key}: {', '.join(items)}" for key, items in diff.items() if items]
        if lines:
            raise BacklogError("Issues y TODO.md no están alineados:\n  " + "\n  ".join(lines))
        return diff, ["GH Sync check: issues y TODO.md alineados."]
    if cmd == CMD_GH_SYNC:
        res = op_gh_sync(
            ctx,
            args.create_missing,
            args.close_done,
            args.import_open,
            args.epic,
            sync_bodies=not getattr(args, "no_sync_bodies", False),
            incremental=getattr(args, "incremental", False),
        )
        msg = (
            f"GH Sync: vinculadas={len(res['linked'])}, creadas={len(res['created'])}, "
            f"actualizadas={len(res['updated'])}, cerradas={len(res['closed'])}, importadas={len(res['imported'])}"
        )
        return res, [msg]
    if cmd == CMD_SESSION_CONTEXT:
        data = op_session_context(ctx, args.id)
        return data, [f"{data['id']}: {data['title']} ({data['repo_root']})"]
    if cmd == "epic":
        return _dispatch_epic(args, ctx)
    raise KeyError(cmd)


def _dispatch_epic(args: argparse.Namespace, ctx: Context) -> tuple[Any, list[str]]:
    if args.epic_cmd == "add":
        epic_id = op_epic_add(ctx, args.title, args.objective)
        return {"id": epic_id}, [f"Épica creada: {epic_id}"]
    if args.epic_cmd == "sync":
        summary = op_epic_sync(ctx, args.id)
        lines: list[str] = []
        for item in summary:
            counts = ", ".join(f"{k}={v}" for k, v in sorted(item["counts"].items())) or "sin tareas"
            lines.append(f"Épica {item['id']}: {item['title']} ({item['total']} tareas: {counts})")
            lines.extend(f"  [{label}] {tid}" for tid, label in item["tasks"])
        return summary, lines or ["No hay épicas."]
    if args.epic_cmd == "gh-create":
        res = op_epic_gh_create(ctx, args.id, getattr(args, "agent", None))
        action = "creada" if res["created_epic"] else "reutilizada"
        msg = (
            f"Épica {res['epic_id']} (#{res['epic_issue']}, {action}): "
            f"sub-issues creadas={len(res['created_children'])}, "
            f"vinculadas={len(res['linked_sub_issues'])}, "
            f"respaldo={len(res['fallback_children'])}"
        )
        return res, [msg]
    messages = op_epic_close(ctx, args.id, validate_agent(args.agent))
    return messages, messages


def _dispatch_agent(args: argparse.Namespace, ctx: Context) -> tuple[Any, list[str]]:
    agent = validate_agent(args.agent)
    cmd = args.cmd
    if cmd == "next":
        task = op_next(ctx, agent, args.epic)
        if task is None:
            return None, ["No hay tareas libres."]
        if args.claim:
            entry = op_claim(ctx, task.task_id, agent, None, args.worktree, False)
            return entry, _claim_lines(entry)
        return {"id": task.task_id, "title": task.title}, [f"Siguiente: {task.task_id}: {task.title}"]
    if cmd == "claim":
        task = ctx.backlog().find(validate_id(args.id))
        entry = op_claim(ctx, args.id, agent, args.branch, args.worktree, args.force)
        if getattr(args, "gh", False) and task.issue:
            sync_gh_claim(ctx.cwd, task.issue, agent, str(entry.get("branch", "")), gh=ctx.gh)
        return entry, _claim_lines(entry)
    if cmd == "checkpoint":
        ids = op_checkpoint(ctx, agent, args.id, args.note)
        return ids, [f"Checkpoint: {', '.join(ids)}" if ids else "Sin tareas en curso."]
    if cmd == ST_HANDOFF:
        results = op_handoff(ctx, agent, args.id, args.note, args.to)
        _sync_handoff_issues(ctx, args, agent, results)
        lines = [f"Relevo listo: {tid} -> {path}" for tid, path in results] or ["Sin tareas en curso."]
        return [{"id": tid, "file": str(path)} for tid, path in results], lines
    if cmd == "done":
        task = ctx.backlog().find(validate_id(args.id))
        messages = op_done(ctx, args.id, agent, args.note, not args.no_archive, args.force)
        if getattr(args, "gh", False) and task.issue:
            sync_gh_done(ctx.cwd, task.issue, agent, args.note, gh=ctx.gh)
        return messages, [f"Tarea {args.id} terminada."] + messages
    status = {"release": ST_TODO, "review": ST_REVIEW, "block": ST_BLOCKED}[cmd]
    op_transition(ctx, args.id, agent, status, args.note, args.force)
    _sync_status_issue(ctx, args, agent, args.id, status, args.note)
    return {"id": args.id, "status": status}, [f"{args.id}: {status}"]


def _sync_status_issue(ctx: Context, args: argparse.Namespace, agent: str, task_id: str, status: str, note: str | None) -> None:
    """Con --gh, refleja el estado en los labels status:* de la issue vinculada."""
    if getattr(args, "gh", False):
        sync_gh_status(ctx.cwd, ctx.backlog().find(validate_id(task_id)).issue, agent, status, note, gh=ctx.gh)


def _sync_handoff_issues(ctx: Context, args: argparse.Namespace, agent: str, results: list[tuple[str, Path]]) -> None:
    for tid, path in results:
        _sync_status_issue(ctx, args, agent, tid, ST_HANDOFF, f"{args.note or ''} Relevo en `{path}`.".strip())


def _claim_lines(entry: dict[str, Any]) -> list[str]:
    lines = [f"Reclamada: {entry['id']} ({entry['title']}) en la rama {entry['branch']}."]
    if entry.get("previous_owner") and entry["previous_owner"] != entry.get("owner"):
        lines.append(f"Viene de {entry['previous_owner']}. Nota: {entry.get('note') or '-'}")
    if entry.get(K_WORKTREE):
        lines.append(f"Trabaja en el worktree: {entry[K_WORKTREE]}")
    elif entry.get(K_AGENT_WORKTREE):
        lines.append(f"Tu worktree {entry[K_AGENT_WORKTREE]} ya está en la rama {entry['branch']}.")
    elif entry.get("branch"):
        lines.append(f"Cambia a la rama con: git switch {entry['branch']} (o git switch -c si no existe).")
    return lines


def main(
    argv: Sequence[str] | None = None,
    *,
    store: BacklogStateStore | None = None,
    gh: GitHubGateway | None = None,
    git: GitRunner | None = None,
    handoffs: HandoffStore | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    cwd = args.repo.resolve()
    ctx = Context(
        repo=locate_repo(cwd, store=getattr(args, "store", None), git=git),
        cwd=cwd,
        store=store,
        gh=gh,
        git=git,
        handoffs=handoffs,
    )
    auto = getattr(args, "auto", False)
    try:
        if auto and not ctx.repo.todo_path.is_file():
            return 0
        if args.cmd in ("init", "add", "list", CMD_GH_SYNC, "epic", CMD_SESSION_CONTEXT):
            payload, lines = _dispatch_simple(args, ctx)
        else:
            payload, lines = _dispatch_agent(args, ctx)
    except BacklogDegradedError as exc:
        if auto:
            return 0
        print(f"[WARN] {exc}", file=sys.stderr)
        return EXIT_DEGRADED
    except (BacklogError, ValueError, KeyError) as exc:
        if auto:
            return 0
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    _print(args, payload, lines)
    return 0


if __name__ == "__main__":
    sys.exit(main())
