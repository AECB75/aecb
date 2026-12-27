"""Lock entre procesos y escritura atómica comunes (file_lock.py, RF-08)."""

import logging
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))

import file_lock as fl  # noqa: E402

_WORKER = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import file_lock as fl
counter, lock, n = Path(sys.argv[2]), Path(sys.argv[3]), int(sys.argv[4])
for _ in range(n):
    with fl.file_lock(lock, wait_seconds=30):
        value = int(counter.read_text() or 0)
        fl.write_atomic(counter, str(value + 1))
"""


def test_lock_serializes_processes(tmp_path: Path):
    counter, lock = tmp_path / "n.txt", tmp_path / "n.lock"
    counter.write_text("0")
    procs = [
        subprocess.Popen([sys.executable, "-c", _WORKER, str(SCRIPTS), str(counter), str(lock), "25"])
        for _ in range(4)
    ]
    assert all(p.wait(timeout=120) == 0 for p in procs)
    assert counter.read_text() == "100"
    assert not lock.exists()


def _dead_pid() -> int:
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


def _old_lock(lock: Path, pid: int) -> None:
    lock.write_text(f"{pid} 2000-01-01T00:00:00Z")
    old = time.time() - 3600
    os.utime(lock, (old, old))


def test_stale_lock_of_dead_process_is_broken(tmp_path: Path):
    lock = tmp_path / "x.lock"
    _old_lock(lock, _dead_pid())
    with fl.file_lock(lock, wait_seconds=1, stale_seconds=1):
        assert fl.lock_owner(lock) == os.getpid()
    assert not lock.exists()


def test_stale_lock_of_live_process_is_kept(tmp_path: Path):
    lock = tmp_path / "x.lock"
    _old_lock(lock, os.getpid())
    with pytest.raises(fl.LockTimeout):
        with fl.file_lock(lock, wait_seconds=0.2, stale_seconds=1):
            pass
    assert lock.exists()


def test_unreadable_owner_falls_back_to_age(tmp_path: Path):
    lock = tmp_path / "x.lock"
    lock.write_text("")
    old = time.time() - 3600
    os.utime(lock, (old, old))
    assert fl.break_stale_lock(lock, stale_seconds=1)


def test_break_stale_lock_accepts_injectable_is_alive(tmp_path: Path):
    lock = tmp_path / "x.lock"
    _old_lock(lock, os.getpid())
    assert not fl.break_stale_lock(lock, stale_seconds=1, is_alive=lambda _pid: True)
    assert lock.exists()
    assert fl.break_stale_lock(lock, stale_seconds=1, is_alive=lambda _pid: False)
    assert not lock.exists()


def test_write_atomic_leaves_no_temporaries(tmp_path: Path):
    target = tmp_path / "sub" / "state.json"
    fl.write_atomic(target, "uno")
    fl.write_atomic(target, "dos")
    assert target.read_text(encoding="utf-8") == "dos"
    assert sorted(p.name for p in target.parent.iterdir()) == ["state.json"]


def test_replace_retries_windows_sharing_violation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """En Windows un lector con el destino abierto rechaza os.replace un instante: se reintenta."""
    calls = []
    real_replace = os.replace

    def flaky_replace(src, dst):
        calls.append(dst)
        if len(calls) < 3:
            raise PermissionError("sharing violation")
        real_replace(src, dst)

    monkeypatch.setattr(fl.sys, "platform", "win32")
    monkeypatch.setattr(fl.os, "replace", flaky_replace)
    monkeypatch.setattr(fl, "POLL_SECONDS", 0)
    target = tmp_path / "TODO.md"
    fl.write_atomic(target, "hola")
    assert target.read_text(encoding="utf-8") == "hola" and len(calls) == 3


_STALE_RACE_WORKER = """
import sys
import time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import file_lock as fl
lock, log_path, ready_path, go_path, label = (
    Path(sys.argv[2]),
    Path(sys.argv[3]),
    Path(sys.argv[4]),
    Path(sys.argv[5]),
    sys.argv[6],
)
ready_path.write_text(label, encoding="utf-8")
while not go_path.exists():
    time.sleep(0.005)
with fl.file_lock(lock, wait_seconds=10, stale_seconds=1):
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(f"{label}_enter\\n")
    time.sleep(0.1)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(f"{label}_exit\\n")
"""


def test_lock_stamp_contains_pid_timestamp_and_owner_token(tmp_path: Path):
    lock = tmp_path / "stamp.lock"
    with fl.file_lock(lock, wait_seconds=1):
        parts = lock.read_text(encoding="utf-8").split()
        assert len(parts) == 3
        assert int(parts[0]) == os.getpid()
        assert fl.lock_owner(lock) == os.getpid()
        assert len(parts[2]) == 32
    assert not lock.exists()


def test_release_skips_unlink_when_lock_replaced(tmp_path: Path, caplog: pytest.LogCaptureFixture):
    lock = tmp_path / "replaced.lock"
    replacement_stamp = f"{os.getpid()} 2026-01-01T00:00:00Z othertoken1234567890abcdef123456"
    with caplog.at_level(logging.WARNING, logger="file-lock"):
        with fl.file_lock(lock, wait_seconds=1):
            lock.unlink()
            lock.write_text(replacement_stamp, encoding="utf-8")
    assert lock.exists()
    assert lock.read_text(encoding="utf-8") == replacement_stamp
    assert any("No se borra el lock" in rec.message for rec in caplog.records)


def test_release_skips_unlink_when_token_overwritten_in_place(tmp_path: Path, caplog: pytest.LogCaptureFixture):
    lock = tmp_path / "overwritten.lock"
    replacement_stamp = f"{os.getpid()} 2026-01-01T00:00:00Z overwritten00000000000000000000"
    with caplog.at_level(logging.WARNING, logger="file-lock"):
        with fl.file_lock(lock, wait_seconds=1):
            lock.write_text(replacement_stamp, encoding="utf-8")
    assert lock.exists()
    assert lock.read_text(encoding="utf-8") == replacement_stamp
    assert any("No se borra el lock" in rec.message for rec in caplog.records)


def test_release_zero_inode_relies_on_owner_token(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """En sistemas Windows donde st_ino puede ser 0, la verificación depende del token único."""
    lock = tmp_path / "win.lock"
    real_fstat = os.fstat
    real_stat = Path.stat

    def _with_zero_ino(st: os.stat_result) -> os.stat_result:
        return os.stat_result(
            (st.st_mode, 0, st.st_dev, st.st_nlink, st.st_uid, st.st_gid, st.st_size, st.st_atime, st.st_mtime, st.st_ctime)
        )

    def zero_ino_fstat(fd: int):
        return _with_zero_ino(real_fstat(fd))

    def zero_ino_stat(self: Path, *args, **kwargs):
        st = real_stat(self, *args, **kwargs)
        return _with_zero_ino(st) if self == lock else st

    monkeypatch.setattr(fl.os, "fstat", zero_ino_fstat)
    monkeypatch.setattr(Path, "stat", zero_ino_stat)

    with fl.file_lock(lock, wait_seconds=1):
        assert lock.exists()
    assert not lock.exists()

    other_stamp = f"{os.getpid()} 2026-01-01T00:00:00Z foreigntoken00000000000000000000"
    with fl.file_lock(lock, wait_seconds=1):
        lock.write_text(other_stamp, encoding="utf-8")
    assert lock.exists()
    assert lock.read_text(encoding="utf-8") == other_stamp


def test_concurrent_stale_lock_recovery_preserves_mutual_exclusion(tmp_path: Path):
    lock = tmp_path / "race.lock"
    log_path = tmp_path / "events.log"
    go_path = tmp_path / "go"
    _old_lock(lock, _dead_pid())

    labels = ("A", "B", "C")
    readies = [tmp_path / f"ready_{label}" for label in labels]
    procs = [
        subprocess.Popen(
            [
                sys.executable,
                "-c",
                _STALE_RACE_WORKER,
                str(SCRIPTS),
                str(lock),
                str(log_path),
                str(ready),
                str(go_path),
                label,
            ]
        )
        for label, ready in zip(labels, readies)
    ]
    deadline = time.monotonic() + 10
    while not all(r.exists() for r in readies) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert all(r.exists() for r in readies)
    go_path.write_text("go", encoding="utf-8")
    assert all(p.wait(timeout=30) == 0 for p in procs)

    events = log_path.read_text(encoding="utf-8").splitlines()
    assert len(events) == 2 * len(labels)
    for i in range(0, len(events), 2):
        enter_label, enter_op = events[i].split("_")
        exit_label, exit_op = events[i + 1].split("_")
        assert enter_op == "enter"
        assert exit_op == "exit"
        assert enter_label == exit_label
    assert not lock.exists()
    assert not fl._reclaim_guard_path(lock).exists()


def test_break_stale_lock_serializes_contenders_via_reclaim_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    lock = tmp_path / "guard_race.lock"
    _old_lock(lock, _dead_pid())

    entered_guard = threading.Event()
    release_guard = threading.Event()
    real_stale_snapshot = fl._stale_snapshot
    calls = 0

    def slow_stale_snapshot(path: Path, stale_seconds: float, is_alive=None):
        nonlocal calls
        result = real_stale_snapshot(path, stale_seconds, is_alive)
        if path == lock:
            calls += 1
            if calls == 2:
                # Segunda comprobación: ya estamos dentro del guarda de recuperación.
                entered_guard.set()
                release_guard.wait(timeout=5)
        return result

    monkeypatch.setattr(fl, "_stale_snapshot", slow_stale_snapshot)

    results = {}

    def run_a():
        results["A"] = fl.break_stale_lock(lock, stale_seconds=1)

    t = threading.Thread(target=run_a)
    t.start()
    assert entered_guard.wait(timeout=5)
    # Mientras A sostiene el guarda, B debe desistir de inmediato sin tocar el lock.
    results["B"] = fl.break_stale_lock(lock, stale_seconds=1)
    assert results["B"] is False
    assert lock.exists()
    release_guard.set()
    t.join(timeout=5)

    assert results["A"] is True
    assert not lock.exists()
    assert not fl._reclaim_guard_path(lock).exists()


def test_abandoned_reclaim_guard_is_recovered(tmp_path: Path):
    lock = tmp_path / "abandoned.lock"
    guard = fl._reclaim_guard_path(lock)
    dead = _dead_pid()
    _old_lock(lock, dead)
    _old_lock(guard, dead)

    assert fl.break_stale_lock(lock, stale_seconds=1) is True
    assert not lock.exists()
    assert not guard.exists()


def test_live_or_fresh_reclaim_guard_blocks_stale_recovery(tmp_path: Path):
    lock = tmp_path / "active_guard.lock"
    guard = fl._reclaim_guard_path(lock)
    dead = _dead_pid()
    _old_lock(lock, dead)

    # Guarda viejo pero de proceso vivo: no se roba.
    _old_lock(guard, os.getpid())
    assert fl.break_stale_lock(lock, stale_seconds=1) is False
    assert lock.exists()
    assert guard.exists()

    # Guarda reciente aunque su PID haya muerto: no se roba hasta superar RECLAIM_STALE_SECONDS.
    guard.write_text(f"{dead} 2026-01-01T00:00:00Z freshguard0000000000000000000000", encoding="utf-8")
    assert fl.break_stale_lock(lock, stale_seconds=1) is False
    assert lock.exists()
    assert guard.exists()
