#!/usr/bin/env python3
"""Filesystem locking, hardlink probe, and symlink-confinement helpers for story ledger.

Companion module for skills/story-lifecycle/scripts/ledger.py.
Reuses scripts/py/file_lock.py when inside the repo, with standalone fallbacks.
"""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import random
import re
import socket
import stat
import subprocess
import sys
import tempfile
import time
from typing import Any
from collections.abc import Iterator, Mapping

_REPO_PY = Path(__file__).resolve().parents[3] / "scripts" / "py"
if _REPO_PY.is_dir() and str(_REPO_PY) not in sys.path:
    sys.path.insert(0, str(_REPO_PY))

try:  # Reuse shared repo helpers when available; remain standalone otherwise.
    from file_lock import pid_alive as _shared_pid_alive, write_atomic as _shared_write_atomic
except ImportError:  # pragma: no cover - standalone execution outside repo
    _shared_pid_alive = None
    _shared_write_atomic = None

ENCODING = "utf-8"
SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
STORY_FILE_RE = re.compile(r"^([a-z0-9]+(?:-[a-z0-9]+)*)-([1-9][0-9]*)\.md$")
EPIC_FILE_RE = re.compile(r"^epics/([a-z0-9]+(?:-[a-z0-9]+)*)\.md$")
SPRINT_FILE_RE = re.compile(r"^sprints/sprint-([1-9][0-9]*)\.md$")
TXN_DIR = ".txn"
IDS_DIR = ".ids"
LOCK_NAME = ".lock"
LOCK_BREAK = ".lock.break"
JOURNAL_NAME = "journal.json"
NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
KEY_OWNER = "owner"
KEY_DEV = "dev"
KEY_INO = "ino"


class LedgerError(RuntimeError):
    """Domain error with explicit exit code for ledger CLI operations."""

    def __init__(self, message: str, code: int = 2) -> None:
        super().__init__(message)
        self.exit_code = code


def identity(st: os.stat_result) -> dict[str, int]:
    return {KEY_DEV: st.st_dev, KEY_INO: st.st_ino}


def same_file(path: Path, expected: Mapping[str, int]) -> bool:
    try:
        st = path.lstat()
        return (
            path.is_file()
            and not path.is_symlink()
            and st.st_dev == expected[KEY_DEV]
            and st.st_ino == expected[KEY_INO]
        )
    except FileNotFoundError:
        return False


def write_new(path: Path, content: str, keep_open: bool = False) -> tuple[dict[str, int], int | None]:
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | NOFOLLOW, 0o600)
    retained = False
    try:
        os.write(fd, content.encode(ENCODING))
        os.fsync(fd)
        owner = identity(os.fstat(fd))
        if keep_open:
            retained = True
            return owner, fd
        return owner, None
    finally:
        if not retained:
            os.close(fd)


def write_atomic(path: Path, content: str) -> None:
    if _shared_write_atomic is not None:
        _shared_write_atomic(path, content, ENCODING)
        return
    with tempfile.NamedTemporaryFile("w", encoding=ENCODING, dir=str(path.parent), delete=False) as tmp:
        tmp.write(content)
        tmp_path = Path(tmp.name)
    try:
        os.replace(tmp_path, path)
    except OSError:
        tmp_path.unlink(missing_ok=True)
        raise


def read_snapshot(path: Path) -> tuple[str, dict[str, int]]:
    fd = os.open(str(path), os.O_RDONLY | NOFOLLOW)
    try:
        st = os.fstat(fd)
        if os.path.islink(str(path)) or not stat.S_ISREG(st.st_mode):
            raise LedgerError(f"not a regular file: {path}")
        chunks: list[bytes] = []
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks).decode(ENCODING), identity(st)
    finally:
        os.close(fd)


def remove_owned(path: Path, owner: Mapping[str, int]) -> None:
    if same_file(path, owner):
        path.unlink()


def release_owned(path: Path, owner: Mapping[str, int] | None, fd: int | None) -> None:
    """Borra `path` si sigue siendo nuestro y cierra `fd`.

    En POSIX se borra con el fd abierto para que la identidad no se pueda reutilizar entre la comprobación y el
    borrado. Windows no deja borrar un fichero abierto, así que allí se cierra antes.
    """
    if fd is not None and os.name == "nt":
        os.close(fd)
        fd = None
    try:
        if owner:
            remove_owned(path, owner)
    finally:
        if fd is not None:
            os.close(fd)


def pid_alive(pid: int) -> bool:
    if _shared_pid_alive is not None:
        return _shared_pid_alive(pid)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _find_existing_ancestor(ledger_dir: Path) -> Path:
    ancestor = ledger_dir
    while not ancestor.exists():
        parent = ancestor.parent
        if parent == ancestor:
            raise LedgerError(f"no existing ancestor for {ledger_dir}")
        ancestor = parent
    if not ancestor.is_dir():
        raise LedgerError(f"not a directory: {ancestor}")
    return ancestor


def require_hardlinks(ledger_dir: Path) -> None:
    ancestor = _find_existing_ancestor(ledger_dir)
    probe: Path | None = None
    probe_owner: dict[str, int] | None = None
    source: Path | None = None
    target: Path | None = None
    owner: dict[str, int] | None = None
    fd: int | None = None
    try:
        probe = Path(tempfile.mkdtemp(prefix=".hardlink-probe-", dir=str(ancestor)))
        probe_owner = identity(probe.lstat())
        source, target = probe / "source", probe / "linked"
        owner, fd = write_new(source, "story-ledger hardlink capability probe", keep_open=True)
        os.link(source, target)
        if not same_file(target, owner):
            raise LedgerError("hardlink probe did not preserve file identity")
    except LedgerError:
        raise
    except OSError as exc:
        raise LedgerError(
            f"hardlink-capable writable storage required at {ancestor} ({exc}); "
            "no ledger write or recovery attempted."
        ) from exc
    finally:
        # Cerrar antes de borrar: Windows no deja borrar un fichero abierto.
        if fd is not None:
            os.close(fd)
        try:
            if owner and target and source:
                remove_owned(target, owner)
                remove_owned(source, owner)
        finally:
            if probe and probe_owner and probe.exists():
                st = probe.lstat()
                if probe.is_dir() and st.st_dev == probe_owner[KEY_DEV] and st.st_ino == probe_owner[KEY_INO]:
                    probe.rmdir()


def resolve_ledger_path(ledger_dir: Path, rel: str) -> Path:
    """Confine a ledger-relative path to allowed shapes under .stories/; refuse symlinks."""
    norm = str(rel).replace("\\", "/")
    valid = bool(EPIC_FILE_RE.match(norm) or SPRINT_FILE_RE.match(norm) or STORY_FILE_RE.match(norm))
    abs_path = (ledger_dir / norm).resolve(strict=False)
    base = ledger_dir.resolve(strict=False)
    try:
        abs_path.relative_to(base)
    except ValueError as exc:
        raise LedgerError(f"invalid ledger path: {rel}") from exc
    if not valid:
        raise LedgerError(f"invalid ledger path: {rel}")
    raw_path = ledger_dir / norm
    if raw_path.is_symlink():
        raise LedgerError(f"refusing symlinked ledger file: {rel}")
    return raw_path


def assert_no_symlink_dirs(ledger_dir: Path) -> None:
    for candidate in (ledger_dir, *(ledger_dir / sub for sub in ("epics", "sprints", TXN_DIR, IDS_DIR))):
        if candidate.is_symlink():
            raise LedgerError(f"refusing symlinked ledger directory: {candidate}")


def registry_dir(root: Path, ledger_dir: Path) -> Path:
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--git-common-dir"],
            capture_output=True, text=True, encoding=ENCODING, check=True, timeout=5,
        )
        base = (root / proc.stdout.strip()).resolve()
        for sub in ("story-lifecycle", "story-lifecycle/ids"):
            cand = base / sub
            if cand.is_symlink():
                raise LedgerError(f"refusing symlinked allocation registry: {cand}")
        return base / "story-lifecycle" / "ids"
    except LedgerError:
        raise
    except (OSError, subprocess.SubprocessError):
        return ledger_dir / IDS_DIR


def read_lock(ledger_dir: Path, keep_open: bool = False) -> dict[str, Any] | None:
    fd: int | None = None
    retained = False
    try:
        fd = os.open(str(ledger_dir / LOCK_NAME), os.O_RDONLY | NOFOLLOW)
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return None
        data = json.loads(os.read(fd, 65536).decode(ENCODING))
        owner = identity(st)
        if keep_open:
            owner["fd"] = fd
            retained = True
        data[KEY_OWNER] = owner
        return data
    except (OSError, ValueError):
        return None
    finally:
        if fd is not None and not retained:
            os.close(fd)


def is_stale(holder: Mapping[str, Any]) -> bool:
    return holder.get("host") == socket.gethostname() and not pid_alive(int(holder.get("pid", 0)))


def _break_stale_lock(ledger_dir: Path) -> bool:
    brk = ledger_dir / LOCK_BREAK
    try:
        owner, brk_fd = write_new(brk, str(os.getpid()), keep_open=True)
    except FileExistsError:
        return False
    holder: dict[str, Any] | None = None
    try:
        holder = read_lock(ledger_dir, keep_open=True)
        if holder and is_stale(holder):
            release_owned(ledger_dir / LOCK_NAME, holder[KEY_OWNER], holder[KEY_OWNER].pop("fd", None))
        return True
    finally:
        try:
            release_owned(brk, owner, brk_fd)
        finally:
            if holder and "fd" in holder[KEY_OWNER]:
                os.close(holder[KEY_OWNER]["fd"])


@contextmanager
def owner_lock(ledger_dir: Path, wait_ms: int) -> Iterator[None]:
    lock = ledger_dir / LOCK_NAME
    deadline = time.monotonic() + (wait_ms / 1000.0)
    owner: dict[str, int] | None = None
    lock_fd: int | None = None
    payload = json.dumps({
        "pid": os.getpid(),
        "host": socket.gethostname(),
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    })
    while True:
        try:
            owner, lock_fd = write_new(lock, payload, keep_open=True)
            break
        except FileExistsError:
            holder = read_lock(ledger_dir)
            if holder and is_stale(holder) and _break_stale_lock(ledger_dir):
                continue
            if time.monotonic() > deadline:
                raise LedgerError(f"ledger locked by pid {holder.get('pid') if holder else None}", 3) from None
            time.sleep(0.025 + random.random() * 0.05)  # noqa: S311
    try:
        yield
    finally:
        release_owned(lock, owner, lock_fd)
