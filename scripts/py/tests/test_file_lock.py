"""Lock entre procesos y escritura atómica comunes (file_lock.py, RF-08)."""

import os
from pathlib import Path
import subprocess
import sys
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
