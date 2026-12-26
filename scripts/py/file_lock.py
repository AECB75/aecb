#!/usr/bin/env python3
"""
Lock entre procesos y escritura atómica comunes (file_lock.py).

Una sola implementación para todo el estado persistente del plugin (backlog,
telemetría y self_improve), en lugar de una por script:

- ``file_lock(path)``: lock exclusivo por fichero creado con ``O_EXCL``, portable a
  Windows y Linux. Guarda el PID del dueño; un lock viejo solo se rompe si su
  dueño ya no vive (o si no se puede saber quién es), para que una sección
  crítica larga no pierda el lock a manos de otro proceso.
- ``write_atomic(path, text)``: escribe en un temporal único del mismo directorio
  (``NamedTemporaryFile``) y lo publica con ``os.replace``. Nunca deja el destino
  a medio escribir y dos escritores no comparten temporal.

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

from contextlib import contextmanager
import logging
import os
from pathlib import Path
import sys
import tempfile
import time
from typing import Callable, Iterator, Optional

logger = logging.getLogger("file-lock")

ENCODING = "utf-8"
DEFAULT_WAIT_SECONDS = 10.0
DEFAULT_STALE_SECONDS = 60.0
POLL_SECONDS = 0.05


class LockTimeout(TimeoutError):
    """No se obtuvo el lock en el tiempo de espera."""

    def __init__(self, lock: Path) -> None:
        super().__init__(f"Bloqueado por otro proceso ({lock}).")
        self.lock = lock


def pid_alive(pid: int) -> bool:
    """True si el proceso ``pid`` existe. Ante la duda, True (no se roba el lock)."""
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if sys.platform == "win32":
        return _pid_alive_windows(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return True
    return True


def _pid_alive_windows(pid: int) -> bool:
    # os.kill(pid, 0) termina el proceso en Windows: se consulta con la API nativa.
    import ctypes  # noqa: PLC0415 - solo en Windows

    still_active = 259
    access = 0x1000  # PROCESS_QUERY_LIMITED_INFORMATION
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    handle = kernel32.OpenProcess(access, False, pid)
    if not handle:
        return kernel32.GetLastError() == 5  # ERROR_ACCESS_DENIED: existe, pero es de otro usuario
    try:
        code = ctypes.c_ulong()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return True
        return code.value == still_active
    finally:
        kernel32.CloseHandle(handle)


def lock_owner(lock: Path) -> Optional[int]:
    """PID que figura en el lock, o None si no se puede leer."""
    try:
        head = lock.read_text(encoding=ENCODING, errors="replace").split()
    except OSError:
        return None
    try:
        return int(head[0]) if head else None
    except ValueError:
        return None


def break_stale_lock(
    lock: Path,
    stale_seconds: float = DEFAULT_STALE_SECONDS,
    is_alive: Optional[Callable[[int], bool]] = None,
) -> bool:
    """Borra el lock si es más viejo que ``stale_seconds`` y su dueño no vive. Devuelve si lo borró."""
    try:
        age = time.time() - lock.stat().st_mtime
    except OSError:
        return False
    if age <= stale_seconds:
        return False
    owner = lock_owner(lock)
    alive_check = is_alive or pid_alive
    if owner is not None and alive_check(owner):
        return False
    remove_quietly(lock)
    return True


def remove_quietly(path: Path) -> None:
    """Borra un fichero; si ya no existe o no se puede, lo registra y sigue."""
    try:
        path.unlink()
    except OSError as exc:
        logger.debug("No se pudo borrar %s: %s", path, exc)


@contextmanager
def file_lock(
    lock: Path,
    wait_seconds: float = DEFAULT_WAIT_SECONDS,
    stale_seconds: float = DEFAULT_STALE_SECONDS,
) -> Iterator[None]:
    """Lock exclusivo entre procesos sobre ``lock``. Lanza ``LockTimeout`` si no llega a tiempo."""
    lock.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + wait_seconds
    stamp = f"{os.getpid()} {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}"
    while True:
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            if break_stale_lock(lock, stale_seconds):
                continue
            if time.monotonic() > deadline:
                raise LockTimeout(lock) from None
            time.sleep(POLL_SECONDS)
            continue
        try:
            os.write(fd, stamp.encode(ENCODING))
        finally:
            os.close(fd)
        break
    try:
        yield
    finally:
        remove_quietly(lock)


def write_atomic(path: Path, text: str, encoding: str = ENCODING) -> None:
    """Escribe ``text`` en ``path`` de forma atómica (temporal único + ``os.replace``)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding=encoding, dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp", delete=False
    ) as handle:
        handle.write(text)
        tmp = Path(handle.name)
    try:
        _replace_with_retry(tmp, path)
    except OSError:
        remove_quietly(tmp)
        raise


def _replace_with_retry(src: Path, dst: Path, attempts: int = 20) -> None:
    """``os.replace`` que reintenta si Windows lo rechaza porque un lector tiene ``dst`` abierto."""
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if sys.platform != "win32" or attempt == attempts - 1:
                raise
            time.sleep(POLL_SECONDS)
