#!/usr/bin/env python3
"""Tests TDD para scripts/py/bookmarks.py e integración con drift_gc / backlog gh-sync (#249)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

_PY_DIR = Path(__file__).resolve().parent.parent
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import backlog  # noqa: E402
import bookmarks as bm  # noqa: E402
import drift_gc  # noqa: E402
import file_lock  # noqa: E402


def test_missing_store_returns_empty_and_none(tmp_path: Path) -> None:
    loaded = bm.load_store(tmp_path)
    assert loaded.version == bm.SCHEMA_VERSION
    assert loaded.sources == {}
    assert loaded.corrupted is False
    assert bm.get_bookmark(tmp_path, bm.SOURCE_TRIAGE) is None
    assert bm.list_bookmarks(tmp_path) == {}
    assert bm.filter_unseen(tmp_path, bm.SOURCE_TRIAGE, ["a", "b"]) == ["a", "b"]


def test_advance_bookmark_is_atomic_and_idempotent(tmp_path: Path) -> None:
    first = bm.advance_bookmark(
        tmp_path,
        bm.SOURCE_TRIAGE,
        "cursor-1",
        seen_ids=["iss-1", "iss-2"],
        metadata={"kind": "issues"},
    )
    assert first.changed is True
    assert first.recovered_from_corrupt is False
    assert first.entry.cursor == "cursor-1"
    assert first.entry.seen_ids == ("iss-1", "iss-2")

    target = bm.bookmarks_path(tmp_path)
    assert target.is_file()
    assert sorted(p.name for p in target.parent.iterdir()) == ["bookmarks.json"]

    # Repetir con mismo cursor, mismos IDs y mismos metadatos -> no-op idempotente
    second = bm.advance_bookmark(
        tmp_path,
        bm.SOURCE_TRIAGE,
        "cursor-1",
        seen_ids=["iss-2", "iss-1"],
        metadata={"kind": "issues"},
    )
    assert second.changed is False
    assert second.entry.updated_at == first.entry.updated_at

    # Nuevo ID sin cambiar cursor -> sí actualiza y deduplica conservando orden
    third = bm.advance_bookmark(
        tmp_path,
        bm.SOURCE_TRIAGE,
        "cursor-1",
        seen_ids=["iss-2", "iss-3"],
        metadata={"kind": "issues"},
    )
    assert third.changed is True
    assert third.entry.seen_ids == ("iss-1", "iss-2", "iss-3")
    assert bm.has_seen(tmp_path, bm.SOURCE_TRIAGE, "iss-3") is True
    assert bm.filter_unseen(tmp_path, bm.SOURCE_TRIAGE, ["iss-1", "iss-3", "iss-4"]) == ["iss-4"]


def test_max_seen_bounds_and_mark_seen_reset(tmp_path: Path) -> None:
    bm.mark_seen(tmp_path, "triage", ["1", "2", "3", "4"], max_seen=3)
    entry = bm.get_bookmark(tmp_path, "triage")
    assert entry is not None
    assert entry.seen_ids == ("2", "3", "4")

    bm.advance_bookmark(tmp_path, "other", "c2", seen_ids=["x"])
    assert bm.reset_bookmark(tmp_path, "triage") is True
    assert bm.get_bookmark(tmp_path, "triage") is None
    assert bm.get_bookmark(tmp_path, "other") is not None
    assert bm.reset_bookmark(tmp_path, "missing") is False
    assert bm.reset_bookmark(tmp_path, None) is True
    assert bm.list_bookmarks(tmp_path) == {}


@pytest.mark.parametrize(
    "bad_source",
    ["", "   ", "../etc", "/abs", "a b", "a\\b", ".hidden", "x" * 65, "a\nb", "a..b"],
)
def test_validate_source_rejects_unsafe_names(tmp_path: Path, bad_source: str) -> None:
    with pytest.raises(bm.BookmarkError):
        bm.validate_source(bad_source)
    with pytest.raises(bm.BookmarkError):
        bm.advance_bookmark(tmp_path, bad_source, "c1")
    assert not bm.bookmarks_path(tmp_path).exists()


def test_sanitizes_control_chars_and_secrets_before_persisting(tmp_path: Path) -> None:
    secret_token = "ghp_" + ("A1b2C3d4" * 3)
    res = bm.advance_bookmark(
        tmp_path,
        "triage",
        f"cur\r\n1\x00 {secret_token}",
        metadata={"note": f"bearer {secret_token}\nline2"},
    )
    raw = bm.bookmarks_path(tmp_path).read_text(encoding="utf-8")
    assert secret_token not in raw
    assert "\x00" not in res.entry.cursor
    assert "\n" not in res.entry.cursor


@pytest.mark.parametrize(
    "corrupt_bytes",
    [
        b"{truncated",
        b"[]",
        b'"just-a-string"',
        b"\xff\xfe\x00\x00{bad-utf8",
        b'{"schema_version": 1, "sources": ["not-a-dict"]}',
    ],
)
def test_corrupt_store_is_detected_and_recovered_atomically(tmp_path: Path, corrupt_bytes: bytes) -> None:
    target = bm.bookmarks_path(tmp_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(corrupt_bytes)

    loaded = bm.load_store(tmp_path)
    assert loaded.corrupted is True
    assert loaded.sources == {}

    res = bm.advance_bookmark(tmp_path, bm.SOURCE_DRIFT_GC, "sha256:abc")
    assert res.changed is True
    assert res.recovered_from_corrupt is True
    assert bm.load_store(tmp_path).corrupted is False
    assert bm.get_bookmark(tmp_path, bm.SOURCE_DRIFT_GC).cursor == "sha256:abc"


def test_partial_corrupt_entries_preserve_valid_sources(tmp_path: Path) -> None:
    target = bm.bookmarks_path(tmp_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "sources": {
                    "drift_gc": {"cursor": "c-ok", "updated_at": "2026-12-14T08:00:00Z", "seen_ids": ["1"], "metadata": {}},
                    "broken": "not-a-dict",
                    "../bad": {"cursor": "evil"},
                    "bad_types": {"cursor": "c2", "seen_ids": 123, "metadata": ["x"]},
                },
            }
        ),
        encoding="utf-8",
    )

    loaded = bm.load_store(tmp_path)
    assert loaded.corrupted is True
    assert "drift_gc" in loaded.sources
    assert "broken" not in loaded.sources
    assert "../bad" not in loaded.sources
    assert loaded.sources["bad_types"].seen_ids == ()
    assert loaded.sources["bad_types"].metadata == {}


def test_concurrent_threads_preserve_all_updates(tmp_path: Path) -> None:
    errors = []

    def worker(idx: int) -> None:
        try:
            for step in range(8):
                bm.advance_bookmark(
                    tmp_path,
                    "triage",
                    f"cur-{idx}-{step}",
                    seen_ids=[f"item-{idx}-{step}"],
                    wait_seconds=20.0,
                )
        except Exception as exc:  # pragma: no cover - fallo inesperado en test
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert errors == []
    entry = bm.get_bookmark(tmp_path, "triage")
    assert entry is not None
    expected = {f"item-{i}-{s}" for i in range(6) for s in range(8)}
    assert set(entry.seen_ids) == expected


_PROCESS_WORKER = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import bookmarks as bm
root, wid, count = Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
for step in range(count):
    bm.advance_bookmark(root, "proc_shared", f"p-{wid}-{step}", seen_ids=[f"p-{wid}-{step}"], wait_seconds=30.0)
"""


def test_concurrent_processes_serialize_cleanly(tmp_path: Path) -> None:
    procs = [
        subprocess.Popen(
            [sys.executable, "-c", _PROCESS_WORKER, str(_PY_DIR), str(tmp_path), str(wid), "10"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for wid in range(4)
    ]
    for proc in procs:
        out, err = proc.communicate(timeout=120)
        assert proc.returncode == 0, f"stdout={out} stderr={err}"

    entry = bm.get_bookmark(tmp_path, "proc_shared")
    assert entry is not None
    assert set(entry.seen_ids) == {f"p-{w}-{s}" for w in range(4) for s in range(10)}
    assert sorted(p.name for p in (tmp_path / ".agents").iterdir()) == ["bookmarks.json"]


def test_lock_timeout_raises_bookmark_lock_error(tmp_path: Path) -> None:
    lock_path = tmp_path / bm.LOCK_REL
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with file_lock.file_lock(lock_path, wait_seconds=2.0):
        # Mantener lock desde otro hilo/simular bloqueo vivo con PID propio
        pass
    # Lock vivo persistente en disco con PID del proceso actual
    import os
    lock_path.write_text(f"{os.getpid()} 2026-12-14T08:00:00Z", encoding="utf-8")
    old = time.time() - 3600
    os.utime(lock_path, (old, old))
    with pytest.raises(bm.BookmarkLockError):
        bm.advance_bookmark(tmp_path, "triage", "c1", wait_seconds=0.15)


def test_cli_roundtrip_and_check(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert bm.main(["--repo", str(tmp_path), "advance", "--source", "triage", "--cursor", "c10", "--seen", "a,b", "--json"]) == 0
    adv = json.loads(capsys.readouterr().out)
    assert adv["changed"] is True
    assert adv["entry"]["cursor"] == "c10"

    assert bm.main(["--repo", str(tmp_path), "get", "--source", "triage", "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["seen_ids"] == ["a", "b"]

    assert bm.main(["--repo", str(tmp_path), "filter", "--source", "triage", "--ids", "a,c,b,d", "--json"]) == 0
    flt = json.loads(capsys.readouterr().out)
    assert flt["unseen"] == ["c", "d"]

    assert bm.main(["--repo", str(tmp_path), "list", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert "triage" in listed["sources"]

    assert bm.main(["--repo", str(tmp_path), "check", "--json"]) == 0
    chk = json.loads(capsys.readouterr().out)
    assert chk["corrupted"] is False

    assert bm.main(["--repo", str(tmp_path), "reset", "--source", "triage", "--json"]) == 0
    rst = json.loads(capsys.readouterr().out)
    assert rst["reset"] is True


def test_drift_gc_records_idempotent_bookmark_and_flags_corrupt_bookmarks(tmp_path: Path) -> None:
    corrupt_bm = tmp_path / ".agents" / "bookmarks.json"
    corrupt_bm.parent.mkdir(parents=True, exist_ok=True)
    corrupt_bm.write_text("{corrupt", encoding="utf-8")

    _target, report1 = drift_gc.run_gc(tmp_path)
    assert any("bookmarks.json" in item for item in report1["corrupt_agent_files"])

    entry1 = bm.get_bookmark(tmp_path, bm.SOURCE_DRIFT_GC)
    assert entry1 is not None and entry1.cursor.startswith("sha256:")

    # Segunda ejecución: ya recuperado (cero corruptos) actualiza el cursor limpio
    _target2, report2 = drift_gc.run_gc(tmp_path)
    assert not any("bookmarks.json" in item for item in report2["corrupt_agent_files"])
    entry2 = bm.get_bookmark(tmp_path, bm.SOURCE_DRIFT_GC)
    assert entry2 is not None and entry2.cursor.startswith("sha256:")

    # Tercera ejecución sobre estado idéntico: cursor y updated_at idempotentes
    _target3, report3 = drift_gc.run_gc(tmp_path)
    assert report3["total_findings"] == report2["total_findings"]
    entry3 = bm.get_bookmark(tmp_path, bm.SOURCE_DRIFT_GC)
    assert entry3 is not None and entry3.cursor == entry2.cursor
    assert entry3.updated_at == entry2.updated_at


def test_backlog_gh_sync_persists_bookmark_and_supports_incremental(tmp_path: Path) -> None:
    root = tmp_path / "proyecto"
    root.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=root, check=True)
    (root / ".governance").mkdir()
    (root / ".governance" / "docs-map.json").write_text(json.dumps({"schema_version": 2}), encoding="utf-8")
    todo = root / "doc" / "06-backlog" / "TODO.md"
    todo.parent.mkdir(parents=True)
    todo.write_text("# Backlog\n\n## 1. Backlog Activo\n\n- [ ] **Local**\n  <!-- aecb-task: id=local -->\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=root, check=True)

    issues_state = [
        {"number": 70, "title": "Issue 70", "state": "OPEN", "url": "https://github.com/example/repo/issues/70", "body": "## 4. Artefactos\n\n- `README.md`\n"},
    ]
    edit_calls = []

    class FakeGitHubGateway:
        def run(self, _cwd: Path, *args: str):
            if args[:2] == ("issue", "edit"):
                edit_calls.append(args)
                return ""
            return ""

        def fetch_issues(self, _cwd: Path):
            return list(issues_state)

    fake_gh = FakeGitHubGateway()
    ctx = backlog.Context(repo=backlog.locate_repo(root), cwd=root, gh=fake_gh)

    res1 = backlog.op_gh_sync(ctx, import_open=True)
    assert res1["imported"] == ["gh-70"]
    mark1 = bm.get_bookmark(root, bm.SOURCE_BACKLOG_GH_SYNC)
    assert mark1 is not None
    assert "70:OPEN" in mark1.seen_ids

    # Simular que alguien borró gh-70 de TODO.md: con incremental=True no la reimporta si su estado sigue 70:OPEN
    todo.write_text("# Backlog\n\n## 1. Backlog Activo\n\n- [ ] **Local**\n  <!-- aecb-task: id=local -->\n", encoding="utf-8")
    res2 = backlog.op_gh_sync(ctx, import_open=True, incremental=True)
    assert res2["imported"] == []

    # Nueva issue #71 aparece en GitHub -> sí se importa en modo incremental
    issues_state.append(
        {"number": 71, "title": "Issue 71", "state": "OPEN", "url": "https://github.com/example/repo/issues/71", "body": "## 4. Artefactos\n\n- `README.md`\n"}
    )
    res3 = backlog.op_gh_sync(ctx, import_open=True, incremental=True)
    assert res3["imported"] == ["gh-71"]
    assert backlog.main(["--repo", str(root), "gh-sync", "--incremental", "--no-sync-bodies"], gh=fake_gh) == 0
