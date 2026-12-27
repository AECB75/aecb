#!/usr/bin/env python3
"""
Dominio puro, parser de TODO.md y reglas de ciclo de vida del backlog compartido (backlog_domain.py).

Sin E/S de disco, sin SQLite ni subprocesos: solo tipos inmutables, parser Markdown y reglas puras.
Python 3.12+ stdlib pura. Se espeja en aecb-cc/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, UTC
import os
import re
from typing import Any
from collections.abc import Sequence
import unicodedata

AGENTS: tuple[str, ...] = ("claude", "agy", "stitch", "human")
ST_TODO = "todo"
ST_IN_PROGRESS = "in_progress"
ST_REVIEW = "review"
ST_HANDOFF = "handoff"
ST_BLOCKED = "blocked"
ST_DONE = "done"
ACTIVE_STATES = (ST_IN_PROGRESS, ST_REVIEW)
DEFAULT_TTL_HOURS = 4.0
BRIEF_MAX_LINES = 15
HISTORY_MAX = 20
ENV_AGENT = "AECB_AGENT"
ENV_TTL = "AECB_BACKLOG_TTL_HOURS"
ENCODING = "utf-8"
K_UPDATED = "updated"
K_WORKTREE = "worktree"
K_AGENT_WORKTREE = "agent_worktree"

ID_REGEX = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
ID_MAX = 64
TASK_LINE = re.compile(r"^[-*]\s*\[(?P<mark>[ xX])\]\s*(?P<title>.+?)\s*$")
EPIC_HEADER = re.compile(r"^##\s+(?:Épica|Epica|Epic)\s*:\s*(?P<title>.+?)\s*$", re.IGNORECASE)
SECTION_HEADER = re.compile(r"^#{1,2}\s+")
META_COMMENT = re.compile(r"<!--\s*aecb-task:(?P<body>[^>]*)-->")
META_PAIR = re.compile(r"([a-z_]+)=([^\s]+)")
TITLE_PREFIX = re.compile(r"^(?:\*\*)?(?:Tarea\s*:\s*)?", re.IGNORECASE)
GH_ID_RE = re.compile(r"^gh-(\d+)(?:-|$)")
EPIC_ISSUE_RE = re.compile(r"\(#(\d+)\)")
EPIC_REF_RE = re.compile(r"\b(?:[ÉE]pica|Epic)\s+#(\d+)", re.IGNORECASE)
EPIC_BLOCKQUOTE_RE = re.compile(r"^\s*>\s*.*\b(?:[ÉE]pica|Epic)\s+#\d+", re.IGNORECASE)
EXIT_DEGRADED = 75
GH_REF_RE = re.compile(r"(?:GH\s*#|issues/)(\d+)", re.IGNORECASE)
LINEAR_ID_RE = re.compile(r"^[A-Z][A-Z0-9]{1,9}-[1-9]\d*$")


class BacklogError(Exception):
    """Error de uso o de estado; el CLI lo muestra y sale con código 1."""


class BacklogDegradedError(BacklogError):
    """Error temporal o de entorno (p. ej. gh ausente, sin sesión o sin red); sale con código 75."""


def utc_now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        return None


def ttl_hours() -> float:
    raw = os.environ.get(ENV_TTL, "")
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_TTL_HOURS
    return value if value > 0 else DEFAULT_TTL_HOURS


def slugify(text: str) -> str:
    clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    clean = re.sub(r"[*_`#]+", "", clean)
    clean = unicodedata.normalize("NFKD", clean).encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", clean).strip("-")
    slug = slug[:ID_MAX].rstrip("-")
    return slug or "tarea"


def validate_id(task_id: str) -> str:
    cleaned = (task_id or "").strip()
    if len(cleaned) > ID_MAX or not ID_REGEX.match(cleaned):
        raise BacklogError(f"Identificador no válido: {task_id!r} (usa minúsculas, dígitos y guiones, máx. {ID_MAX}).")
    return cleaned


def validate_agent(agent: str | None) -> str:
    value = (agent or os.environ.get(ENV_AGENT, "")).strip().lower()
    if value not in AGENTS:
        raise BacklogError(f"Indica el agente con --agent ({'|'.join(AGENTS)}) o la variable {ENV_AGENT}.")
    return value


@dataclass(frozen=True)
class Task:
    task_id: str
    title: str
    epic: str | None
    done_mark: bool
    line_no: int
    issue: int | None = None
    linear: str | None = None


@dataclass(frozen=True)
class Epic:
    epic_id: str
    title: str
    line_no: int
    issue: int | None = None


@dataclass(frozen=True)
class Backlog:
    tasks: tuple[Task, ...]
    epics: tuple[Epic, ...]

    def find(self, task_id: str) -> Task:
        for task in self.tasks:
            if task.task_id == task_id:
                return task
        raise BacklogError(f"No existe la tarea '{task_id}' en TODO.md.")


def clean_title(raw: str) -> str:
    title = META_COMMENT.sub("", raw).strip()
    title = TITLE_PREFIX.sub("", title)
    return title.replace("**", "").strip()


def _meta_from(lines: Sequence[str], start: int) -> dict[str, str]:
    """Lee el comentario aecb-task de la línea de tarea o de su cuerpo indentado."""
    meta: dict[str, str] = {}
    idx = start
    while idx < len(lines):
        line = lines[idx]
        if idx > start and (not line.startswith((" ", "\t")) and line.strip()):
            break
        match = META_COMMENT.search(line)
        if match:
            meta.update(dict(META_PAIR.findall(match.group("body"))))
            break
        idx += 1
    return meta


def _extract_issue(meta: dict[str, str], task_id: str, title: str) -> int | None:
    raw = meta.get("issue", "")
    if raw.isdigit():
        return int(raw)
    m_id = GH_ID_RE.match(task_id)
    if m_id:
        return int(m_id.group(1))
    m_ref = GH_REF_RE.search(title)
    return int(m_ref.group(1)) if m_ref else None


def _extract_linear(meta: dict[str, str]) -> str | None:
    raw = meta.get("linear", "").strip()
    return raw if raw and LINEAR_ID_RE.match(raw) else None


def parse_backlog(text: str) -> Backlog:
    lines = text.splitlines()
    tasks: list[Task] = []
    epics: list[Epic] = []
    current_epic: str | None = None
    seen: dict[str, int] = {}
    for idx, line in enumerate(lines):
        epic_match = EPIC_HEADER.match(line)
        if epic_match:
            title = epic_match.group("title").strip()
            issue_match = EPIC_ISSUE_RE.search(title)
            current_epic = slugify(EPIC_ISSUE_RE.sub("", title).strip())
            epics.append(Epic(epic_id=current_epic, title=title, line_no=idx, issue=int(issue_match.group(1)) if issue_match else None))
            continue
        if SECTION_HEADER.match(line):
            current_epic = None
            continue
        task_match = TASK_LINE.match(line)
        if not task_match:
            continue
        meta = _meta_from(lines, idx)
        title = clean_title(task_match.group("title"))
        base_id = meta.get("id") or slugify(title)
        count = seen.get(base_id, 0) + 1
        seen[base_id] = count
        task_id = base_id if count == 1 else f"{base_id}-{count}"
        tasks.append(
            Task(
                task_id=task_id,
                title=title,
                epic=meta.get("epic") or current_epic,
                done_mark=task_match.group("mark").lower() == "x",
                line_no=idx,
                issue=_extract_issue(meta, task_id, title),
                linear=_extract_linear(meta),
            )
        )
    return Backlog(tasks=tuple(tasks), epics=tuple(epics))


def entry_for(state: dict[str, Any], task_id: str) -> dict[str, Any]:
    entry = state["tasks"].get(task_id)
    if not isinstance(entry, dict):
        entry = {"status": ST_TODO}
        state["tasks"][task_id] = entry
    return entry


def is_stale(entry: dict[str, Any], now: datetime | None = None) -> bool:
    if entry.get("status") not in ACTIVE_STATES:
        return False
    updated = parse_iso(entry.get(K_UPDATED))
    if updated is None:
        return True
    return (now or utc_now()) - updated > timedelta(hours=ttl_hours())


def effective_status(task: Task, state: dict[str, Any]) -> str:
    if task.done_mark:
        return ST_DONE
    entry = state["tasks"].get(task.task_id) or {}
    return entry.get("status", ST_TODO)


def is_available(task: Task, state: dict[str, Any], agent: str) -> bool:
    status = effective_status(task, state)
    entry = state["tasks"].get(task.task_id) or {}
    if status in (ST_TODO, ST_HANDOFF):
        return True
    if status in ACTIVE_STATES:
        return entry.get("owner") == agent or is_stale(entry)
    return False


def record(entry: dict[str, Any], agent: str, action: str, note: str | None = None) -> None:
    now = iso(utc_now())
    entry[K_UPDATED] = now
    history = entry.setdefault("history", [])
    item = {"at": now, "agent": agent, "action": action}
    if note:
        item["note"] = note
    history.append(item)
    del history[:-HISTORY_MAX]
