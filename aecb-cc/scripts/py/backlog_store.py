#!/usr/bin/env python3
"""
Adaptadores stdlib de almacenamiento, git, GitHub y relevos, más Context con DI (backlog_store.py).

Re-exporta los tipos y reglas de dominio de ``backlog_domain.py`` y los puertos Protocol de
``backlog_ports.py`` para mantener compatibilidad total con los consumidores existentes.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
from typing import Any
from collections.abc import Callable, Iterator

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)
import harness_registry as _hr  # noqa: E402

_hr.ensure_factory_on_path(Path(_SCRIPT_DIR))

import aecb_config  # noqa: E402
from backlog_domain import (  # noqa: E402, F401
    ACTIVE_STATES,
    AGENTS,
    BRIEF_MAX_LINES,
    DEFAULT_TTL_HOURS,
    ENCODING,
    ENV_AGENT,
    ENV_TTL,
    EPIC_BLOCKQUOTE_RE,
    EPIC_HEADER,
    EPIC_ISSUE_RE,
    EPIC_REF_RE,
    EXIT_DEGRADED,
    GH_ID_RE,
    GH_REF_RE,
    HISTORY_MAX,
    ID_MAX,
    ID_REGEX,
    K_AGENT_WORKTREE,
    K_UPDATED,
    K_WORKTREE,
    META_COMMENT,
    META_PAIR,
    SECTION_HEADER,
    ST_BLOCKED,
    ST_DONE,
    ST_HANDOFF,
    ST_IN_PROGRESS,
    ST_REVIEW,
    ST_TODO,
    TASK_LINE,
    TITLE_PREFIX,
    Backlog,
    BacklogDegradedError,
    BacklogError,
    Epic,
    Task,
    _extract_issue,
    _meta_from,
    clean_title,
    effective_status,
    entry_for,
    is_available,
    is_stale,
    iso,
    parse_backlog,
    parse_iso,
    record,
    slugify,
    ttl_hours,
    utc_now,
    validate_agent,
    validate_id,
)
from backlog_ports import (  # noqa: E402, F401
    BacklogStateStore,
    GitHubGateway,
    GitRunner,
    HandoffStore,
)
import backlog_sqlite  # noqa: E402
from docs_map import DOCS_MAP_REL, resolve_doc_path  # noqa: E402, F401
from file_lock import LockTimeout, file_lock, write_atomic  # noqa: E402

logger = logging.getLogger("backlog")

LOCK_STALE_SECONDS = 60.0
LOCK_WAIT_SECONDS = 10.0
STATE_DIR_NAME = "aecb-backlog"
STATE_FILE_NAME = "state.json"
DB_FILE_NAME = backlog_sqlite.DB_FILE_NAME
LOCK_FILE_NAME = "state.lock"
WORKTREE_SUFFIX = ".wt"
STORE_JSON = "json"
STORE_SQLITE = "sqlite"
VALID_STORES: tuple[str, ...] = (STORE_JSON, STORE_SQLITE)
ENV_STORE = "AECB_BACKLOG_STORE"
ENV_SQLITE_WAL = "AECB_BACKLOG_SQLITE_WAL"
CFG_STORE_KEY = "backlog.store"
GIT_REV_PARSE = "rev-parse"
OPT_FORCE = "--force"
OPT_QUIET = "--quiet"
CMD_GH_SYNC = "gh-sync"
CMD_SESSION_CONTEXT = "session-context"


@contextmanager
def _state_file_lock(state_dir: Path) -> Iterator[None]:
    """Lock exclusivo por fichero del estado compartido del backlog."""
    lock = state_dir / LOCK_FILE_NAME
    try:
        with file_lock(lock, wait_seconds=LOCK_WAIT_SECONDS, stale_seconds=LOCK_STALE_SECONDS):
            yield
    except LockTimeout as exc:
        raise BacklogError(f"El backlog está bloqueado por otro proceso ({lock}).") from exc


class JsonStateStore:
    """Adaptador stdlib de almacenamiento sobre ``state.json`` con escritura atómica."""

    def __init__(self, state_dir: Path) -> None:
        self.state_dir = state_dir

    def load(self) -> dict[str, Any]:
        path = self.state_dir / STATE_FILE_NAME
        try:
            data = json.loads(path.read_text(encoding=ENCODING))
        except (OSError, ValueError):
            return {"version": 1, "tasks": {}}
        if not isinstance(data, dict) or not isinstance(data.get("tasks"), dict):
            return {"version": 1, "tasks": {}}
        return data

    def save(self, state: dict[str, Any]) -> None:
        write_atomic(
            self.state_dir / STATE_FILE_NAME,
            json.dumps(state, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        )

    @contextmanager
    def lock(self) -> Iterator[None]:
        with _state_file_lock(self.state_dir):
            yield


class SqliteStateStore:
    """Adaptador stdlib de almacenamiento sobre ``state.db`` (``backlog_sqlite.py``)."""

    def __init__(self, state_dir: Path, wal: bool = True) -> None:
        self.state_dir = state_dir
        self.wal = wal

    def load(self) -> dict[str, Any]:
        return backlog_sqlite.load_state(self.state_dir / DB_FILE_NAME, wal=self.wal)

    def save(self, state: dict[str, Any]) -> None:
        backlog_sqlite.save_state(self.state_dir / DB_FILE_NAME, state, wal=self.wal)

    @contextmanager
    def lock(self) -> Iterator[None]:
        with _state_file_lock(self.state_dir):
            yield


class SubprocessGitRunner:
    """Adaptador stdlib que ejecuta comandos ``git`` vía ``subprocess.run``."""

    def __init__(self, timeout: float = 10.0) -> None:
        self.timeout = timeout

    def run(self, cwd: Path, *args: str) -> str | None:
        try:
            proc = subprocess.run(
                ["git", *args],
                cwd=str(cwd),
                capture_output=True,
                text=True,
                check=False,
                timeout=self.timeout,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if proc.returncode != 0:
            return None
        return proc.stdout.strip()


class SubprocessGitHubGateway:
    """Adaptador stdlib que ejecuta comandos ``gh`` vía ``subprocess.run``."""

    def __init__(self, timeout: float = 15.0) -> None:
        self.timeout = timeout

    def run_result(self, cwd: Path, *args: str) -> tuple[int, str, str]:
        """Código de salida, stdout y stderr; 127 si ``gh`` no se pudo ejecutar."""
        try:
            proc = subprocess.run(["gh", *args], cwd=str(cwd), capture_output=True, text=True, check=False, timeout=self.timeout)
        except (OSError, subprocess.SubprocessError) as exc:
            return 127, "", str(exc)
        return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()

    def run(self, cwd: Path, *args: str) -> str | None:
        code, out, _err = self.run_result(cwd, *args)
        return out if code == 0 else None

    def fetch_issues(self, cwd: Path) -> list[dict[str, Any]] | None:
        """Todas las issues, o ``None`` si ``gh`` falta, no tiene sesión o no hay red."""
        raw = self.run(cwd, "issue", "list", "--state", "all", "--limit", "500", "--json", "number,title,state,url,body")
        if raw is None:
            return None
        if not raw:
            return []
        try:
            data = json.loads(raw)
        except ValueError:
            return None
        return data if isinstance(data, list) else None


class DiskHandoffStore:
    """Adaptador stdlib de ficheros ``HANDOFF_<task_id>.md`` en ``quick_dir``."""

    def __init__(self, quick_dir: Path) -> None:
        self.quick_dir = quick_dir

    def _path(self, task_id: str) -> Path:
        return self.quick_dir / f"HANDOFF_{task_id}.md"

    def read(self, task_id: str) -> str | None:
        path = self._path(task_id)
        if not path.is_file():
            return None
        return path.read_text(encoding=ENCODING)

    def write(self, task_id: str, content: str) -> Path:
        self.quick_dir.mkdir(parents=True, exist_ok=True)
        path = self._path(task_id)
        path.write_text(content, encoding=ENCODING)
        return path

    def delete(self, task_id: str) -> None:
        self._path(task_id).unlink(missing_ok=True)


_DEFAULT_GIT = SubprocessGitRunner()
_DEFAULT_GH = SubprocessGitHubGateway()


def run_git(cwd: Path, *args: str) -> str | None:
    return _DEFAULT_GIT.run(cwd, *args)


def run_gh_result(cwd: Path, *args: str) -> tuple[int, str, str]:
    return _DEFAULT_GH.run_result(cwd, *args)


def run_gh(cwd: Path, *args: str) -> str | None:
    return _DEFAULT_GH.run(cwd, *args)


@dataclass(frozen=True)
class Repo:
    root: Path
    state_dir: Path
    is_git: bool
    store: str | None = None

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


_STORE_FACTORIES: dict[str, Callable[[Repo], BacklogStateStore]] = {
    STORE_JSON: lambda repo: JsonStateStore(repo.state_dir),
    STORE_SQLITE: lambda repo: SqliteStateStore(repo.state_dir, wal=_sqlite_wal_enabled()),
}


def create_store(repo: Repo) -> BacklogStateStore:
    """Factoría del almacén de estado configurado para ``repo``."""
    backend = store_backend(repo)
    factory = _STORE_FACTORIES.get(backend)
    if factory is None:
        raise BacklogError(f"Almacén de backlog inválido: '{backend}' (usa {'|'.join(VALID_STORES)}).")
    return factory(repo)


def locate_repo(start: Path, store: str | None = None, git: GitRunner | None = None) -> Repo:
    runner = git or _DEFAULT_GIT
    start = start.resolve()
    top = runner.run(start, GIT_REV_PARSE, "--show-toplevel")
    if top is None:
        return Repo(root=start, state_dir=start / ".aecb-backlog", is_git=False, store=store)
    root = Path(top).resolve()
    common = runner.run(root, GIT_REV_PARSE, "--git-common-dir") or ".git"
    common_path = Path(common)
    if not common_path.is_absolute():
        common_path = (root / common_path).resolve()
    return Repo(root=root, state_dir=common_path / STATE_DIR_NAME, is_git=True, store=store)


def load_state(repo: Repo) -> dict[str, Any]:
    return create_store(repo).load()


def save_state(repo: Repo, state: dict[str, Any]) -> None:
    create_store(repo).save(state)


@contextmanager
def state_lock(repo: Repo) -> Iterator[None]:
    """Lock exclusivo del estado del backlog (ver file_lock.py)."""
    with create_store(repo).lock():
        yield


def git_snapshot(cwd: Path, git: GitRunner | None = None) -> dict[str, Any]:
    runner = git or _DEFAULT_GIT
    branch = runner.run(cwd, GIT_REV_PARSE, "--abbrev-ref", "HEAD")
    head = runner.run(cwd, "log", "-1", "--format=%h %s")
    porcelain = runner.run(cwd, "status", "--porcelain") or ""
    dirty = [line[3:] for line in porcelain.splitlines() if len(line) > 3][:30]
    snap: dict[str, Any] = {"dirty": dirty}
    if branch:
        snap["current_branch"] = branch
    if head:
        snap["head"] = head
    return snap


def apply_snapshot(entry: dict[str, Any], cwd: Path, git: GitRunner | None = None) -> None:
    """Guarda el estado git; si el agente trabaja en otra rama de tarea, esa pasa a ser la rama de la tarea."""
    snap = git_snapshot(cwd, git=git)
    entry.update(snap)
    current = snap.get("current_branch")
    if current and current not in ("main", "master", "HEAD"):
        entry["branch"] = current


class Context:
    """Contexto de ejecución con inyección perezosa de puertos stdlib."""

    def __init__(
        self,
        repo: Repo,
        cwd: Path,
        store: BacklogStateStore | None = None,
        gh: GitHubGateway | None = None,
        git: GitRunner | None = None,
        handoffs: HandoffStore | None = None,
    ) -> None:
        self.repo = repo
        self.cwd = cwd
        self._store = store
        self._gh = gh
        self._git = git
        self._handoffs = handoffs

    @property
    def store(self) -> BacklogStateStore:
        if self._store is None:
            self._store = create_store(self.repo)
        return self._store

    @property
    def gh(self) -> GitHubGateway:
        if self._gh is None:
            self._gh = SubprocessGitHubGateway()
        return self._gh

    @property
    def git(self) -> GitRunner:
        if self._git is None:
            self._git = SubprocessGitRunner()
        return self._git

    @property
    def handoffs(self) -> HandoffStore:
        if self._handoffs is None:
            self._handoffs = DiskHandoffStore(self.repo.quick_dir)
        return self._handoffs

    def backlog(self) -> Backlog:
        path = self.repo.todo_path
        if not path.is_file():
            raise BacklogError(f"No existe {path}. Ejecuta 'backlog.py init' primero.")
        return parse_backlog(path.read_text(encoding=ENCODING))
