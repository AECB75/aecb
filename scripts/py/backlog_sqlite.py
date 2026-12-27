#!/usr/bin/env python3
"""
Adaptador opcional SQLite stdlib para el estado compartido de backlog.py (backlog_sqlite.py, Issue #258).

Provee transacciones ``BEGIN IMMEDIATE``, ``timeout``/``busy_timeout`` acotado y
``PRAGMA journal_mode=WAL`` opcional seguro (con fallback si el FS lo rechaza).
Nunca se activa por defecto: ``backlog_store.py`` solo lo usa con opt-in explícito.

Python 3.12+ stdlib pura. Se espeja en aecb-cc/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

from contextlib import closing, contextmanager
import json
import logging
from pathlib import Path
import sqlite3
import sys
from typing import Any
from collections.abc import Iterator, Mapping

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from file_lock import write_atomic  # noqa: E402

logger = logging.getLogger("backlog-sqlite")

DB_FILE_NAME = "state.db"
DEFAULT_TIMEOUT_S = 10.0
SCHEMA_VERSION = 1
ENCODING = "utf-8"
K_VERSION = "version"
K_TASKS = "tasks"
SQL_BEGIN_IMMEDIATE = "BEGIN IMMEDIATE"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'todo',
    owner TEXT,
    branch TEXT,
    updated TEXT,
    payload TEXT NOT NULL
);
"""


def _empty_state() -> dict[str, Any]:
    return {K_VERSION: SCHEMA_VERSION, K_TASKS: {}}


def _ensure_schema(conn: sqlite3.Connection) -> None:
    found = conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name IN ('meta', 'tasks')"
    ).fetchone()
    if found and found[0] == 2:
        return
    conn.executescript(SCHEMA_SQL)


def connect(
    db_path: Path,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    wal: bool = True,
) -> sqlite3.Connection:
    """Abre conexión SQLite con ``busy_timeout`` acotado y WAL opcional seguro."""
    safe_timeout = max(0.1, float(timeout_s))
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=safe_timeout, isolation_level=None)
    conn.execute(f"PRAGMA busy_timeout = {int(safe_timeout * 1000)}")
    if wal:
        try:
            conn.execute("PRAGMA journal_mode=WAL")
        except sqlite3.OperationalError as exc:
            logger.debug("WAL no disponible en %s (%s); se mantiene modo por defecto.", db_path, exc)
    return conn


@contextmanager
def transaction(
    db_path: Path,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    wal: bool = True,
) -> Iterator[sqlite3.Connection]:
    """Ejecuta un bloque dentro de una transacción ``BEGIN IMMEDIATE`` con rollback ante error."""
    with closing(connect(db_path, timeout_s=timeout_s, wal=wal)) as conn:
        _ensure_schema(conn)
        conn.execute(SQL_BEGIN_IMMEDIATE)
        try:
            yield conn
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise


def load_state(
    db_path: Path,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    wal: bool = True,
) -> dict[str, Any]:
    """Lee el estado completo desde ``state.db`` sin crear el fichero si aún no existe."""
    if not db_path.is_file():
        return _empty_state()
    try:
        with closing(connect(db_path, timeout_s=timeout_s, wal=wal)) as conn:
            found = conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name IN ('meta', 'tasks')"
            ).fetchone()
            if not found or found[0] < 2:
                return _empty_state()
            ver_row = conn.execute("SELECT value FROM meta WHERE key = ?", (K_VERSION,)).fetchone()
            version = int(ver_row[0]) if ver_row and str(ver_row[0]).isdigit() else SCHEMA_VERSION
            tasks: dict[str, Any] = {}
            for task_id, payload in conn.execute("SELECT task_id, payload FROM tasks ORDER BY task_id"):
                parsed = json.loads(payload)
                if isinstance(parsed, dict):
                    tasks[str(task_id)] = parsed
            return {K_VERSION: version, K_TASKS: tasks}
    except (OSError, sqlite3.Error, ValueError) as exc:
        logger.warning("No se pudo leer %s (%s); se devuelve estado vacío.", db_path, exc)
        return _empty_state()


def save_state(
    db_path: Path,
    state: Mapping[str, Any],
    timeout_s: float = DEFAULT_TIMEOUT_S,
    wal: bool = True,
) -> Path:
    """Persiste el estado completo de forma transaccional (upsert + borrado de ausentes)."""
    version = int(state.get(K_VERSION, SCHEMA_VERSION))
    raw_tasks = state.get(K_TASKS)
    tasks_map = raw_tasks if isinstance(raw_tasks, Mapping) else {}
    with transaction(db_path, timeout_s=timeout_s, wal=wal) as conn:
        conn.execute(
            "INSERT INTO meta(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (K_VERSION, str(version)),
        )
        existing = {str(row[0]) for row in conn.execute("SELECT task_id FROM tasks")}
        desired = {str(tid) for tid in tasks_map}
        for stale_id in existing - desired:
            conn.execute("DELETE FROM tasks WHERE task_id = ?", (stale_id,))
        rows = [
            (
                str(tid),
                str(entry.get("status") or "todo"),
                str(entry.get("owner") or "") or None,
                str(entry.get("branch") or "") or None,
                str(entry.get("updated") or "") or None,
                json.dumps(entry, ensure_ascii=False, sort_keys=True),
            )
            for tid, entry in tasks_map.items()
            if isinstance(entry, Mapping)
        ]
        conn.executemany(
            "INSERT INTO tasks(task_id, status, owner, branch, updated, payload) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(task_id) DO UPDATE SET "
            "status=excluded.status, owner=excluded.owner, branch=excluded.branch, "
            "updated=excluded.updated, payload=excluded.payload",
            rows,
        )
    return db_path


def migrate_json_to_sqlite(
    json_path: Path,
    db_path: Path,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    wal: bool = True,
) -> int:
    """Migra explícitamente ``state.json`` hacia ``state.db`` y devuelve tareas copiadas."""
    data = json.loads(json_path.read_text(encoding=ENCODING))
    if not isinstance(data, dict) or not isinstance(data.get(K_TASKS), dict):
        raise ValueError(f"'{json_path}' no tiene formato válido de estado de backlog.")
    save_state(db_path, data, timeout_s=timeout_s, wal=wal)
    return len(data[K_TASKS])


def export_sqlite_to_json(
    db_path: Path,
    json_path: Path,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    wal: bool = True,
) -> int:
    """Exporta ``state.db`` hacia ``state.json`` de forma atómica."""
    state = load_state(db_path, timeout_s=timeout_s, wal=wal)
    write_atomic(json_path, json.dumps(state, indent=2, ensure_ascii=False, sort_keys=True) + "\n")
    return len(state[K_TASKS])
