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
from typing import Callable, Iterator, Optional, Tuple
import uuid

logger = logging.getLogger("file-lock")

ENCODING = "utf-8"
DEFAULT_WAIT_SECONDS = 10.0
DEFAULT_STALE_SECONDS = 60.0
RECLAIM_STALE_SECONDS = 5.0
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


def _lock_token(lock: Path) -> Optional[str]:
    """Token único de propietario que figura en el lock, o None si no existe o no se puede leer."""
    try:
        parts = lock.read_text(encoding=ENCODING, errors="replace").split()
    except OSError:
        return None
    return parts[2] if len(parts) >= 3 else None


def _same_file_identity(st: os.stat_result, identity: Optional[Tuple[int, int]]) -> bool:
    """Comprueba si ``st`` corresponde a la misma pareja (st_dev, st_ino) cuando el inodo es no nulo."""
    if identity is None:
        return True
    expected_dev, expected_ino = identity
    if expected_ino == 0 or st.st_ino == 0:
        return True
    return (st.st_dev, st.st_ino) == (expected_dev, expected_ino)


def _matches_owner(lock: Path, token: str, identity: Optional[Tuple[int, int]] = None) -> bool:
    """True solo si ``lock`` sigue teniendo el mismo token y (cuando aplica) la misma identidad de fichero."""
    try:
        st = lock.stat()
    except OSError:
        return False
    if not _same_file_identity(st, identity):
        return False
    return _lock_token(lock) == token


def _release_owned(lock: Path, token: str, identity: Optional[Tuple[int, int]] = None) -> bool:
    """Borra ``lock`` únicamente si sigue perteneciendo a ``token`` y ``identity``."""
    if not _matches_owner(lock, token, identity):
        logger.warning("No se borra el lock %s: el propietario o la identidad del fichero ha cambiado.", lock)
        return False
    remove_quietly(lock)
    return True


def _create_exclusive_stamp(path: Path) -> Tuple[str, Tuple[int, int]]:
    """Crea ``path`` en exclusiva (``O_CREAT | O_EXCL``), escribe PID + marca temporal + token y devuelve identidad."""
    token = uuid.uuid4().hex
    stamp = f"{os.getpid()} {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {token}"
    fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    try:
        os.write(fd, stamp.encode(ENCODING))
        st = os.fstat(fd)
        identity = (st.st_dev, st.st_ino)
    except OSError:
        os.close(fd)
        remove_quietly(path)
        raise
    os.close(fd)
    return token, identity


def _reclaim_guard_path(lock: Path) -> Path:
    """Ruta del fichero guarda hermano que serializa la recuperación de locks obsoletos."""
    return lock.with_name(f"{lock.name}.reclaim")


def _stale_snapshot(
    lock: Path, stale_seconds: float, is_alive: Optional[Callable[[int], bool]] = None
) -> Optional[Tuple[Optional[str], Tuple[int, int]]]:
    """Devuelve ``(token, (st_dev, st_ino))`` si ``lock`` está obsoleto y su dueño no vive; None en caso contrario."""
    try:
        st = lock.stat()
    except OSError:
        return None
    if time.time() - st.st_mtime <= stale_seconds:
        return None
    owner = lock_owner(lock)
    if owner is not None and (is_alive or pid_alive)(owner):
        return None
    return _lock_token(lock), (st.st_dev, st.st_ino)


def _matches_snapshot(path: Path, expected_token: Optional[str], expected_identity: Tuple[int, int]) -> bool:
    """Comprueba que ``path`` sigue coincidiendo con la instantánea capturada antes de borrarlo."""
    try:
        st = path.stat()
    except OSError:
        return False
    if not _same_file_identity(st, expected_identity):
        return False
    return _lock_token(path) == expected_token


def _clear_abandoned_reclaim_guard(guard: Path) -> bool:
    """Limpia un guarda ``.reclaim`` abandonado por un proceso caído tras superar ``RECLAIM_STALE_SECONDS``."""
    snapshot = _stale_snapshot(guard, RECLAIM_STALE_SECONDS)
    if snapshot is None:
        return False
    stale_token, stale_identity = snapshot
    if not _matches_snapshot(guard, stale_token, stale_identity):
        return False
    try:
        guard.unlink()
    except OSError as exc:
        logger.debug("No se pudo limpiar el guarda de recuperación %s: %s", guard, exc)
        return False
    return True


def _acquire_reclaim_guard(guard: Path) -> Optional[Tuple[str, Tuple[int, int]]]:
    """Adquiere en exclusiva el guarda de recuperación, limpiando uno abandonado si procede."""
    for attempt in range(2):
        try:
            return _create_exclusive_stamp(guard)
        except FileExistsError:
            if attempt == 0 and _clear_abandoned_reclaim_guard(guard):
                continue
            return None
        except OSError as exc:
            logger.debug("No se pudo crear el guarda de recuperación %s: %s", guard, exc)
            return None
    return None


def break_stale_lock(
    lock: Path,
    stale_seconds: float = DEFAULT_STALE_SECONDS,
    is_alive: Optional[Callable[[int], bool]] = None,
) -> bool:
    """Borra el lock si es más viejo que ``stale_seconds`` y su dueño no vive, serializado con guarda hermano."""
    if _stale_snapshot(lock, stale_seconds, is_alive) is None:
        return False
    guard = _reclaim_guard_path(lock)
    acquired = _acquire_reclaim_guard(guard)
    if acquired is None:
        return False
    guard_token, guard_identity = acquired
    try:
        snapshot = _stale_snapshot(lock, stale_seconds, is_alive)
        if snapshot is None:
            return False
        stale_token, stale_identity = snapshot
        if not _matches_snapshot(lock, stale_token, stale_identity):
            return False
        try:
            lock.unlink()
        except OSError as exc:
            logger.debug("No se pudo borrar %s: %s", lock, exc)
            return False
        return True
    finally:
        _release_owned(guard, guard_token, guard_identity)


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
    while True:
        try:
            token, identity = _create_exclusive_stamp(lock)
        except FileExistsError:
            if break_stale_lock(lock, stale_seconds):
                continue
            if time.monotonic() > deadline:
                raise LockTimeout(lock) from None
            time.sleep(POLL_SECONDS)
            continue
        break
    try:
        yield
    finally:
        _release_owned(lock, token, identity)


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
