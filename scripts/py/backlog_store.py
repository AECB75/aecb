#!/usr/bin/env python3
"""
Modelo, parser de TODO.md y almacén de estado compartido (backlog_store.py).
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import aecb_config  # noqa: E402
import backlog_sqlite  # noqa: E402
from docs_map import DOCS_MAP_REL, resolve_doc_path  # noqa: E402, F401
from file_lock import LockTimeout, file_lock, write_atomic  # noqa: E402

logger = logging.getLogger("backlog")

AGENTS: Tuple[str, ...] = ("claude", "agy", "stitch", "human")
ST_TODO = "todo"
ST_IN_PROGRESS = "in_progress"
ST_REVIEW = "review"
ST_HANDOFF = "handoff"
ST_BLOCKED = "blocked"
ST_DONE = "done"
ACTIVE_STATES = (ST_IN_PROGRESS, ST_REVIEW)
DEFAULT_TTL_HOURS = 4.0
LOCK_STALE_SECONDS = 60.0
LOCK_WAIT_SECONDS = 10.0
BRIEF_MAX_LINES = 15
HISTORY_MAX = 20
STATE_DIR_NAME = "aecb-backlog"
STATE_FILE_NAME = "state.json"
DB_FILE_NAME = backlog_sqlite.DB_FILE_NAME
LOCK_FILE_NAME = "state.lock"
WORKTREE_SUFFIX = ".wt"
STORE_JSON = "json"
STORE_SQLITE = "sqlite"
VALID_STORES: Tuple[str, ...] = (STORE_JSON, STORE_SQLITE)
ENV_AGENT = "AECB_AGENT"
ENV_TTL = "AECB_BACKLOG_TTL_HOURS"
ENV_STORE = "AECB_BACKLOG_STORE"
ENV_SQLITE_WAL = "AECB_BACKLOG_SQLITE_WAL"
CFG_STORE_KEY = "backlog.store"
ENCODING = "utf-8"
K_UPDATED = "updated"
K_WORKTREE = "worktree"
K_AGENT_WORKTREE = "agent_worktree"
GIT_REV_PARSE = "rev-parse"
OPT_FORCE = "--force"
OPT_QUIET = "--quiet"
CMD_GH_SYNC = "gh-sync"
CMD_SESSION_CONTEXT = "session-context"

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
GH_REF_RE = re.compile(r"(?:GH\s*#|issues/)(\d+)", re.IGNORECASE)


class BacklogError(Exception):
    """Error de uso o de estado; el CLI lo muestra y sale con código 1."""


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(text: Optional[str]) -> Optional[datetime]:
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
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


def validate_agent(agent: Optional[str]) -> str:
    value = (agent or os.environ.get(ENV_AGENT, "")).strip().lower()
    if value not in AGENTS:
        raise BacklogError(f"Indica el agente con --agent ({'|'.join(AGENTS)}) o la variable {ENV_AGENT}.")
    return value


def run_git(cwd: Path, *args: str) -> Optional[str]:
    try:
        proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, check=False, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def run_gh_result(cwd: Path, *args: str) -> Tuple[int, str, str]:
    try:
        proc = subprocess.run(["gh", *args], cwd=str(cwd), capture_output=True, text=True, check=False, timeout=15)
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, "", str(exc)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def run_gh(cwd: Path, *args: str) -> Optional[str]:
    code, out, _err = run_gh_result(cwd, *args)
    if code != 0:
        return None
    return out


@dataclass(frozen=True)
class Task:
    task_id: str
    title: str
    epic: Optional[str]
    done_mark: bool
    line_no: int
    issue: Optional[int] = None


@dataclass(frozen=True)
class Epic:
    epic_id: str
    title: str
    line_no: int
    issue: Optional[int] = None


@dataclass(frozen=True)
class Backlog:
    tasks: Tuple[Task, ...]
    epics: Tuple[Epic, ...]

    def find(self, task_id: str) -> Task:
        for task in self.tasks:
            if task.task_id == task_id:
                return task
        raise BacklogError(f"No existe la tarea '{task_id}' en TODO.md.")


def clean_title(raw: str) -> str:
    title = META_COMMENT.sub("", raw).strip()
    title = TITLE_PREFIX.sub("", title)
    return title.replace("**", "").strip()


def _meta_from(lines: Sequence[str], start: int) -> Dict[str, str]:
    """Lee el comentario aecb-task de la línea de tarea o de su cuerpo indentado."""
    meta: Dict[str, str] = {}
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


def _extract_issue(meta: Dict[str, str], task_id: str, title: str) -> Optional[int]:
    raw = meta.get("issue", "")
    if raw.isdigit():
        return int(raw)
    m_id = GH_ID_RE.match(task_id)
    if m_id:
        return int(m_id.group(1))
    m_ref = GH_REF_RE.search(title)
    return int(m_ref.group(1)) if m_ref else None


def parse_backlog(text: str) -> Backlog:
    lines = text.splitlines()
    tasks: List[Task] = []
    epics: List[Epic] = []
    current_epic: Optional[str] = None
    seen: Dict[str, int] = {}
    for idx, line in enumerate(lines):
        epic_match = EPIC_HEADER.match(line)
        if epic_match:
            title = epic_match.group("title").strip()
            issue_match = EPIC_ISSUE_RE.search(title)
            epic_issue = int(issue_match.group(1)) if issue_match else None
            clean_epic = EPIC_ISSUE_RE.sub("", title).strip()
            current_epic = slugify(clean_epic)
            epics.append(Epic(epic_id=current_epic, title=title, line_no=idx, issue=epic_issue))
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
            )
        )
    return Backlog(tasks=tuple(tasks), epics=tuple(epics))


@dataclass(frozen=True)
class Repo:
    root: Path
    state_dir: Path
    is_git: bool
    store: Optional[str] = None

    @property
    def todo_path(self) -> Path:
        return resolve_doc_path(self.root, "todo")

    @property
    def quick_dir(self) -> Path:
        return resolve_doc_path(self.root, "quick")

    @property
    def done_dir(self) -> Path:
        return resolve_doc_path(self.root, "todo_done")


def store_backend(repo: Repo) -> str:
    """Resuelve backend de estado (``json`` por defecto; ``sqlite`` solo con opt-in explícito)."""
    raw = repo.store if repo.store is not None else aecb_config.get(CFG_STORE_KEY, STORE_JSON, start=repo.root)
    chosen = str(raw or STORE_JSON).strip().lower()
    if chosen not in VALID_STORES:
        raise BacklogError(f"Almacén de backlog inválido: '{raw}' (usa {'|'.join(VALID_STORES)}).")
    return chosen


def _sqlite_wal_enabled() -> bool:
    return os.environ.get(ENV_SQLITE_WAL, "1").strip().lower() not in ("0", "false", "no")


def locate_repo(start: Path, store: Optional[str] = None) -> Repo:
    start = start.resolve()
    top = run_git(start, GIT_REV_PARSE, "--show-toplevel")
    if top is None:
        return Repo(root=start, state_dir=start / ".aecb-backlog", is_git=False, store=store)
    root = Path(top).resolve()
    common = run_git(root, GIT_REV_PARSE, "--git-common-dir") or ".git"
    common_path = Path(common)
    if not common_path.is_absolute():
        common_path = (root / common_path).resolve()
    return Repo(root=root, state_dir=common_path / STATE_DIR_NAME, is_git=True, store=store)


def load_state(repo: Repo) -> Dict[str, Any]:
    if store_backend(repo) == STORE_SQLITE:
        return backlog_sqlite.load_state(repo.state_dir / DB_FILE_NAME, wal=_sqlite_wal_enabled())
    path = repo.state_dir / STATE_FILE_NAME
    try:
        data = json.loads(path.read_text(encoding=ENCODING))
    except (OSError, ValueError):
        return {"version": 1, "tasks": {}}
    if not isinstance(data, dict) or not isinstance(data.get("tasks"), dict):
        return {"version": 1, "tasks": {}}
    return data


def save_state(repo: Repo, state: Dict[str, Any]) -> None:
    if store_backend(repo) == STORE_SQLITE:
        backlog_sqlite.save_state(repo.state_dir / DB_FILE_NAME, state, wal=_sqlite_wal_enabled())
        return
    write_atomic(
        repo.state_dir / STATE_FILE_NAME,
        json.dumps(state, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
    )


@contextmanager
def state_lock(repo: Repo) -> Iterator[None]:
    """Lock exclusivo del estado del backlog (ver file_lock.py)."""
    lock = repo.state_dir / LOCK_FILE_NAME
    try:
        with file_lock(lock, wait_seconds=LOCK_WAIT_SECONDS, stale_seconds=LOCK_STALE_SECONDS):
            yield
    except LockTimeout as exc:
        raise BacklogError(f"El backlog está bloqueado por otro proceso ({lock}).") from exc


def entry_for(state: Dict[str, Any], task_id: str) -> Dict[str, Any]:
    entry = state["tasks"].get(task_id)
    if not isinstance(entry, dict):
        entry = {"status": ST_TODO}
        state["tasks"][task_id] = entry
    return entry


def is_stale(entry: Dict[str, Any], now: Optional[datetime] = None) -> bool:
    if entry.get("status") not in ACTIVE_STATES:
        return False
    updated = parse_iso(entry.get(K_UPDATED))
    if updated is None:
        return True
    return (now or utc_now()) - updated > timedelta(hours=ttl_hours())


def effective_status(task: Task, state: Dict[str, Any]) -> str:
    if task.done_mark:
        return ST_DONE
    entry = state["tasks"].get(task.task_id) or {}
    return entry.get("status", ST_TODO)


def is_available(task: Task, state: Dict[str, Any], agent: str) -> bool:
    status = effective_status(task, state)
    entry = state["tasks"].get(task.task_id) or {}
    if status in (ST_TODO, ST_HANDOFF):
        return True
    if status in ACTIVE_STATES:
        return entry.get("owner") == agent or is_stale(entry)
    return False


def record(entry: Dict[str, Any], agent: str, action: str, note: Optional[str] = None) -> None:
    now = iso(utc_now())
    entry[K_UPDATED] = now
    history = entry.setdefault("history", [])
    item = {"at": now, "agent": agent, "action": action}
    if note:
        item["note"] = note
    history.append(item)
    del history[:-HISTORY_MAX]


def git_snapshot(cwd: Path) -> Dict[str, Any]:
    branch = run_git(cwd, GIT_REV_PARSE, "--abbrev-ref", "HEAD")
    head = run_git(cwd, "log", "-1", "--format=%h %s")
    porcelain = run_git(cwd, "status", "--porcelain") or ""
    dirty = [line[3:] for line in porcelain.splitlines() if len(line) > 3][:30]
    snap: Dict[str, Any] = {"dirty": dirty}
    if branch:
        snap["current_branch"] = branch
    if head:
        snap["head"] = head
    return snap


def apply_snapshot(entry: Dict[str, Any], cwd: Path) -> None:
    """Guarda el estado git; si el agente trabaja en otra rama de tarea, esa pasa a ser la rama de la tarea."""
    snap = git_snapshot(cwd)
    entry.update(snap)
    current = snap.get("current_branch")
    if current and current not in ("main", "master", "HEAD"):
        entry["branch"] = current


@dataclass
class Context:
    repo: Repo
    cwd: Path

    def backlog(self) -> Backlog:
        path = self.repo.todo_path
        if not path.is_file():
            raise BacklogError(f"No existe {path}. Ejecuta 'backlog.py init' primero.")
        return parse_backlog(path.read_text(encoding=ENCODING))
