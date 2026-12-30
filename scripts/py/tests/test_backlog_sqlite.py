#!/usr/bin/env python3
"""Pruebas unitarias de backlog_sqlite.py (Issue #258: CA-03)."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import sys
import threading

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import backlog_sqlite as bsql  # noqa: E402
import sync_harness as sh  # noqa: E402


def test_mirrored_and_load_missing_does_not_create_db(tmp_path: Path) -> None:
    assert (Path(__file__).resolve().parents[3] / "aecb-factory" / "scripts" / "py" / "backlog_sqlite.py").is_file()
    db_path = tmp_path / "state.db"
    state = bsql.load_state(db_path)
    assert state == {"version": 1, "tasks": {}}
    assert not db_path.exists()


def test_save_load_delete_and_wal_fallback(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"
    payload = {
        "version": 1,
        "tasks": {
            "t1": {"status": "in_progress", "owner": "agy", "branch": "feat/a/t1", "history": [{"action": "claim"}]},
            "t2": {"status": "handoff", "owner": "claude", "note": "seguir"},
        },
    }
    bsql.save_state(db_path, payload, timeout_s=5.0, wal=True)
    loaded = bsql.load_state(db_path)
    assert loaded == payload

    conn = sqlite3.connect(str(db_path))
    rows = conn.execute("SELECT task_id, status, owner FROM tasks ORDER BY task_id").fetchall()
    conn.close()
    assert rows == [("t1", "in_progress", "agy"), ("t2", "handoff", "claude")]

    # Removing t2 deletes it from SQLite cleanly
    smaller = {"version": 1, "tasks": {"t1": payload["tasks"]["t1"]}}
    bsql.save_state(db_path, smaller, wal=False)
    assert bsql.load_state(db_path) == smaller


def test_migrate_json_to_sqlite_and_export_roundtrip(tmp_path: Path) -> None:
    json_path = tmp_path / "state.json"
    db_path = tmp_path / "state.db"
    export_path = tmp_path / "export.json"
    source = {
        "version": 1,
        "tasks": {
            "alpha": {"status": "todo", "note": "n1"},
            "beta": {"status": "done", "owner": "human", "updated": "2026-12-20T12:00:00Z"},
        },
    }
    json_path.write_text(json.dumps(source), encoding="utf-8")

    count = bsql.migrate_json_to_sqlite(json_path, db_path)
    assert count == 2
    assert bsql.load_state(db_path) == source

    exported = bsql.export_sqlite_to_json(db_path, export_path)
    assert exported == 2
    assert json.loads(export_path.read_text(encoding="utf-8")) == source


def test_migrate_invalid_json_raises(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{nope", encoding="utf-8")
    with pytest.raises(ValueError):
        bsql.migrate_json_to_sqlite(bad, tmp_path / "state.db")


def test_transaction_rolls_back_on_error(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"
    bsql.save_state(db_path, {"version": 1, "tasks": {"keep": {"status": "todo"}}})
    with pytest.raises(RuntimeError, match="boom"):
        with bsql.transaction(db_path, timeout_s=5.0) as conn:
            conn.execute(
                "INSERT INTO tasks(task_id, status, owner, branch, updated, payload) VALUES (?, ?, ?, ?, ?, ?)",
                ("drop-me", "in_progress", "agy", "", "", '{"status": "in_progress"}'),
            )
            raise RuntimeError("boom")
    assert set(bsql.load_state(db_path)["tasks"]) == {"keep"}


def test_concurrent_transactions_are_serialized(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"
    bsql.save_state(db_path, {"version": 1, "tasks": {}})
    errors = []

    def writer(idx: int) -> None:
        try:
            with bsql.transaction(db_path, timeout_s=10.0) as conn:
                tid = f"t-{idx}"
                conn.execute(
                    "INSERT INTO tasks(task_id, status, owner, branch, updated, payload) VALUES (?, ?, ?, ?, ?, ?)",
                    (tid, "in_progress", "agy", "", "", json.dumps({"status": "in_progress", "idx": idx})),
                )
        except Exception as exc:  # pragma: no cover - diagnostic capture
            errors.append(exc)

    threads = [threading.Thread(target=writer, args=(i,)) for i in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    assert len(bsql.load_state(db_path)["tasks"]) == 12


def test_corrupt_db_load_returns_empty_state(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"
    db_path.write_bytes(b"not a sqlite database")
    assert bsql.load_state(db_path) == {"version": 1, "tasks": {}}
