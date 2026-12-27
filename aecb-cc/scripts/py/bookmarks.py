#!/usr/bin/env python3
"""
Persistencia atómica de cursores idempotentes por fuente (bookmarks.py, #249).

Almacena cursores y elementos vistos en ``.agents/bookmarks.json`` usando
``file_lock`` (bloqueo exclusivo multi-proceso + mutex intra-proceso) y
``write_atomic`` (temporal único + ``os.replace``). Resiliente ante datos
corruptos, concurrencia y secretos/caracteres de control.

Solo Python 3 stdlib. Se espeja en ``aecb-cc/scripts/py/`` vía ``sync_harness.py``.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import threading
import time
from typing import Any, Dict, Iterator, List, Mapping, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import file_lock as fl  # noqa: E402
import instinct_manager as im  # noqa: E402

ENCODING = "utf-8"
BOOKMARKS_REL = Path(".agents") / "bookmarks.json"
LOCK_REL = Path(".agents") / "bookmarks.lock"
SCHEMA_VERSION = 1
DEFAULT_MAX_SEEN = 500
DEFAULT_WAIT_SECONDS = 10.0

SOURCE_DRIFT_GC = "drift_gc"
SOURCE_BACKLOG_GH_SYNC = "backlog_gh_sync"
SOURCE_TRACKER_LINEAR = "tracker_linear_sync"
SOURCE_TRIAGE = "triage"

_K_SCHEMA = "schema_version"
_OPT_SOURCE = "--source"
_K_UPDATED = "updated_at"
_K_SOURCES = "sources"
_K_SEEN = "seen_ids"
_K_META = "metadata"
_K_CURSOR = "cursor"

_SOURCE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/-]{0,63}$")
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")
_THREAD_LOCKS_GUARD = threading.Lock()
_THREAD_LOCKS: Dict[str, threading.Lock] = {}


class BookmarkError(ValueError):
    """Error controlado al validar o actualizar un bookmark."""


class BookmarkLockError(BookmarkError):
    """No se pudo obtener el lock exclusivo de bookmarks dentro del tiempo límite."""


@dataclass(frozen=True)
class BookmarkEntry:
    """Cursor persistido para una fuente concreta."""

    source: str
    cursor: str
    updated_at: str
    seen_ids: Tuple[str, ...] = ()
    metadata: Dict[str, Any] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.metadata is None:
            object.__setattr__(self, _K_META, {})

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            _K_CURSOR: self.cursor,
            _K_UPDATED: self.updated_at,
            _K_SEEN: list(self.seen_ids),
            _K_META: dict(self.metadata),
        }


@dataclass(frozen=True)
class StoreLoadResult:
    """Resultado de lectura segura del almacén de bookmarks."""

    version: int
    updated_at: str
    sources: Dict[str, BookmarkEntry]
    corrupted: bool = False
    error: str = ""


@dataclass(frozen=True)
class AdvanceResult:
    """Resultado de avanzar o actualizar un cursor de bookmark."""

    entry: BookmarkEntry
    changed: bool
    recovered_from_corrupt: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "entry": self.entry.to_dict(),
            "changed": self.changed,
            "recovered_from_corrupt": self.recovered_from_corrupt,
        }


def bookmarks_path(root: Path) -> Path:
    return Path(root).resolve() / BOOKMARKS_REL


def _lock_path(root: Path) -> Path:
    return Path(root).resolve() / LOCK_REL


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def validate_source(source: str) -> str:
    """Valida el identificador de fuente rechazando traversal, espacios o caracteres de control."""
    cleaned = source.strip() if isinstance(source, str) else ""
    if not cleaned or ".." in cleaned or "\\" in cleaned or not _SOURCE_RE.fullmatch(cleaned):
        raise BookmarkError(f"Fuente de bookmark inválida: {source!r}")
    return cleaned


def _sanitize_str(value: str, limit: int = 240) -> str:
    collapsed = _CTRL_RE.sub(" ", value or "").strip()
    redacted, _ = im.redact_secrets(collapsed)
    return redacted[:limit]


def _sanitize_meta(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {_sanitize_str(str(k), 64): _sanitize_meta(v) for k, v in value.items() if str(k).strip()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_meta(item) for item in value[:100]]
    if isinstance(value, str):
        return _sanitize_str(value, 240)
    if isinstance(value, (bool, int, float)) or value is None:
        return value
    return _sanitize_str(str(value), 240)


def _thread_mutex(lock_path: Path) -> threading.Lock:
    key = str(lock_path.resolve())
    with _THREAD_LOCKS_GUARD:
        mutex = _THREAD_LOCKS.get(key)
        if mutex is None:
            mutex = threading.Lock()
            _THREAD_LOCKS[key] = mutex
        return mutex


@contextmanager
def _acquire_lock(root: Path, wait_seconds: float = DEFAULT_WAIT_SECONDS) -> Iterator[None]:
    """Serializa primero entre hilos del proceso y luego entre procesos en disco."""
    lock_file = _lock_path(root)
    mutex = _thread_mutex(lock_file)
    deadline = time.monotonic() + max(0.05, wait_seconds)
    if not mutex.acquire(timeout=max(0.05, wait_seconds)):
        raise BookmarkLockError(f"Timeout esperando mutex interno para {lock_file}.")
    try:
        while True:
            remaining = max(0.01, deadline - time.monotonic())
            try:
                with fl.file_lock(lock_file, wait_seconds=remaining):
                    yield
                return
            except fl.LockTimeout as exc:
                raise BookmarkLockError(str(exc)) from exc
            except PermissionError as exc:
                # En Windows NTFS, unlink() reciente puede devolver ERROR_ACCESS_DENIED temporalmente.
                if sys.platform != "win32" or time.monotonic() >= deadline:
                    raise BookmarkLockError(f"Bloqueado por contención sobre {lock_file}: {exc}") from exc
                time.sleep(fl.POLL_SECONDS)
    finally:
        mutex.release()


def _parse_seen(raw: Any) -> Tuple[Tuple[str, ...], bool]:
    if raw is None:
        return (), False
    if not isinstance(raw, list):
        return (), True
    items: List[str] = []
    seen_set = set()
    for elem in raw:
        clean = _sanitize_str(str(elem), 120) if elem is not None else ""
        if clean and clean not in seen_set:
            seen_set.add(clean)
            items.append(clean)
    return tuple(items), False


def _parse_entry(source_key: str, raw_entry: Any) -> Tuple[Optional[BookmarkEntry], bool]:
    try:
        src = validate_source(source_key)
    except BookmarkError:
        return None, True
    if not isinstance(raw_entry, Mapping):
        return None, True
    cursor = _sanitize_str(str(raw_entry.get(_K_CURSOR) or ""), 240)
    updated_at = _sanitize_str(str(raw_entry.get(_K_UPDATED) or ""), 64)
    seen_ids, bad_seen = _parse_seen(raw_entry.get(_K_SEEN))
    raw_meta = raw_entry.get(_K_META)
    bad_meta = raw_meta is not None and not isinstance(raw_meta, Mapping)
    meta = _sanitize_meta(raw_meta) if isinstance(raw_meta, Mapping) else {}
    return BookmarkEntry(src, cursor, updated_at, seen_ids, meta), (bad_seen or bad_meta)


def load_store(root: Path) -> StoreLoadResult:
    """Carga ``.agents/bookmarks.json`` tolerando ficheros ausentes o corruptos."""
    target = bookmarks_path(root)
    if not target.is_file():
        return StoreLoadResult(SCHEMA_VERSION, "", {}, False, "")
    try:
        data = json.loads(target.read_text(encoding=ENCODING))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return StoreLoadResult(SCHEMA_VERSION, "", {}, True, _sanitize_str(str(exc), 160))
    if not isinstance(data, dict) or not isinstance(data.get(_K_SOURCES), Mapping):
        return StoreLoadResult(SCHEMA_VERSION, "", {}, True, "estructura JSON inválida en bookmarks.json")

    corrupted = False
    entries: Dict[str, BookmarkEntry] = {}
    for key, val in data[_K_SOURCES].items():
        entry, bad_entry = _parse_entry(str(key), val)
        corrupted = corrupted or bad_entry
        if entry is not None:
            entries[entry.source] = entry
    updated_at = _sanitize_str(str(data.get(_K_UPDATED) or ""), 64)
    return StoreLoadResult(SCHEMA_VERSION, updated_at, entries, corrupted, "entradas inválidas saneadas" if corrupted else "")


def get_bookmark(root: Path, source: str) -> Optional[BookmarkEntry]:
    src = validate_source(source)
    return load_store(root).sources.get(src)


def list_bookmarks(root: Path) -> Dict[str, BookmarkEntry]:
    return load_store(root).sources


def has_seen(root: Path, source: str, item_id: str) -> bool:
    entry = get_bookmark(root, source)
    if entry is None:
        return False
    clean = _sanitize_str(str(item_id), 120)
    return bool(clean and clean in entry.seen_ids)


def filter_unseen(root: Path, source: str, item_ids: Sequence[str]) -> List[str]:
    entry = get_bookmark(root, source)
    known = set(entry.seen_ids) if entry is not None else set()
    out: List[str] = []
    for raw_id in item_ids:
        clean = _sanitize_str(str(raw_id), 120)
        if clean and clean not in known:
            out.append(clean)
    return out


def _merge_seen(existing: Sequence[str], incoming: Sequence[str], max_seen: int) -> Tuple[str, ...]:
    merged = list(existing)
    present = set(merged)
    for raw_id in incoming:
        clean = _sanitize_str(str(raw_id), 120)
        if clean and clean not in present:
            present.add(clean)
            merged.append(clean)
    cap = max(1, int(max_seen))
    return tuple(merged[-cap:])


def _write_store(root: Path, entries: Mapping[str, BookmarkEntry], updated_at: str) -> None:
    payload = {
        _K_SCHEMA: SCHEMA_VERSION,
        _K_UPDATED: updated_at,
        _K_SOURCES: {k: entries[k].to_dict() for k in sorted(entries)},
    }
    fl.write_atomic(bookmarks_path(root), json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding=ENCODING)


@dataclass(frozen=True)
class _UpdateSpec:
    cursor: Optional[str]
    seen_ids: Sequence[str] = ()
    metadata: Optional[Mapping[str, Any]] = None
    max_seen: int = DEFAULT_MAX_SEEN
    force: bool = False
    wait_seconds: float = DEFAULT_WAIT_SECONDS


def _commit_update(root: Path, source: str, spec: _UpdateSpec) -> AdvanceResult:
    src = validate_source(source)
    with _acquire_lock(root, wait_seconds=spec.wait_seconds):
        loaded = load_store(root)
        entries = dict(loaded.sources)
        existing = entries.get(src)
        clean_cursor = (
            _sanitize_str(spec.cursor, 240)
            if spec.cursor is not None
            else (existing.cursor if existing is not None else "")
        )
        merged_seen = _merge_seen(existing.seen_ids if existing is not None else (), spec.seen_ids, spec.max_seen)
        clean_meta = (
            _sanitize_meta(spec.metadata)
            if spec.metadata is not None
            else (dict(existing.metadata) if existing is not None else {})
        )

        unchanged = (
            not loaded.corrupted
            and not spec.force
            and existing is not None
            and existing.cursor == clean_cursor
            and existing.seen_ids == merged_seen
            and existing.metadata == clean_meta
        )
        if unchanged and existing is not None:
            return AdvanceResult(entry=existing, changed=False, recovered_from_corrupt=False)

        now = _utc_now_iso()
        updated_entry = BookmarkEntry(src, clean_cursor, now, merged_seen, clean_meta)
        entries[src] = updated_entry
        _write_store(root, entries, now)
        return AdvanceResult(entry=updated_entry, changed=True, recovered_from_corrupt=loaded.corrupted)


def advance_bookmark(
    root: Path,
    source: str,
    cursor: str,
    *,
    seen_ids: Sequence[str] = (),
    metadata: Optional[Mapping[str, Any]] = None,
    force: bool = False,
    wait_seconds: float = DEFAULT_WAIT_SECONDS,
) -> AdvanceResult:
    """Persiste de forma atómica e idempotente el cursor y los IDs vistos de ``source``."""
    return _commit_update(
        root,
        source,
        _UpdateSpec(cursor, seen_ids, metadata, DEFAULT_MAX_SEEN, force, wait_seconds),
    )


def mark_seen(
    root: Path,
    source: str,
    item_ids: Sequence[str],
    *,
    cursor: Optional[str] = None,
    metadata: Optional[Mapping[str, Any]] = None,
    max_seen: int = DEFAULT_MAX_SEEN,
    wait_seconds: float = DEFAULT_WAIT_SECONDS,
) -> AdvanceResult:
    """Registra IDs vistos preservando el cursor existente si ``cursor`` es ``None``."""
    return _commit_update(
        root,
        source,
        _UpdateSpec(cursor, item_ids, metadata, max_seen, False, wait_seconds),
    )


def reset_bookmark(root: Path, source: Optional[str] = None, *, wait_seconds: float = DEFAULT_WAIT_SECONDS) -> bool:
    """Elimina el cursor de ``source`` o reinicia todo el almacén si ``source`` es ``None``."""
    target_src = validate_source(source) if source is not None else None
    with _acquire_lock(root, wait_seconds=wait_seconds):
        loaded = load_store(root)
        entries = dict(loaded.sources)
        if target_src is None:
            had_data = bool(entries) or loaded.corrupted or bookmarks_path(root).is_file()
            if had_data:
                _write_store(root, {}, _utc_now_iso())
            return had_data
        if target_src not in entries and not loaded.corrupted:
            return False
        removed = target_src in entries
        entries.pop(target_src, None)
        _write_store(root, entries, _utc_now_iso())
        return removed or loaded.corrupted


def _split_csv(raw: str) -> List[str]:
    return [part.strip() for part in (raw or "").split(",") if part.strip()]


def _parse_meta_pairs(pairs: Sequence[str]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for pair in pairs:
        if "=" not in pair:
            raise BookmarkError(f"Metadato inválido (esperado clave=valor): {pair!r}")
        key, val = pair.split("=", 1)
        out[key.strip()] = val.strip()
    return out


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Gestión atómica de bookmarks por fuente (.agents/bookmarks.json).")
    parser.add_argument("--repo", type=Path, default=Path("."), help="Raíz del repositorio.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    for cmd_name, need_src in (("get", True), ("list", False), ("check", False)):
        p = sub.add_parser(cmd_name)
        if need_src:
            p.add_argument(_OPT_SOURCE, required=True)
        p.add_argument("--json", action="store_true")

    p_adv = sub.add_parser("advance")
    p_adv.add_argument(_OPT_SOURCE, required=True)
    p_adv.add_argument("--cursor", required=True)
    p_adv.add_argument("--seen", default="", help="IDs separados por comas.")
    p_adv.add_argument("--meta", action="append", default=[], help="Pares clave=valor.")
    p_adv.add_argument("--force", action="store_true")
    p_adv.add_argument("--json", action="store_true")

    p_flt = sub.add_parser("filter")
    p_flt.add_argument(_OPT_SOURCE, required=True)
    p_flt.add_argument("--ids", required=True, help="IDs candidatos separados por comas.")
    p_flt.add_argument("--json", action="store_true")

    p_rst = sub.add_parser("reset")
    p_rst.add_argument(_OPT_SOURCE, default=None)
    p_rst.add_argument("--json", action="store_true")
    return parser


def _emit(as_json: bool, payload: Any, text: str) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(text)


def main(argv: Optional[Sequence[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding=ENCODING, errors="replace")
    args = _build_parser().parse_args(argv)
    root = args.repo.resolve()
    try:
        if args.cmd == "get":
            entry = get_bookmark(root, args.source)
            payload = entry.to_dict() if entry is not None else None
            _emit(args.json, payload, f"[bookmarks] {args.source}: {entry.cursor if entry else 'sin cursor'}")
            return 0
        if args.cmd == "list":
            loaded = load_store(root)
            payload = {_K_SCHEMA: loaded.version, "corrupted": loaded.corrupted, _K_SOURCES: {k: v.to_dict() for k, v in loaded.sources.items()}}
            _emit(args.json, payload, f"[bookmarks] {len(loaded.sources)} fuente(s)")
            return 0
        if args.cmd == "check":
            loaded = load_store(root)
            payload = asdict(loaded)
            payload[_K_SOURCES] = {k: v.to_dict() for k, v in loaded.sources.items()}
            _emit(args.json, payload, f"[bookmarks] {'CORRUPT: ' + loaded.error if loaded.corrupted else 'OK'}")
            return 1 if loaded.corrupted else 0
        if args.cmd == "filter":
            unseen = filter_unseen(root, args.source, _split_csv(args.ids))
            _emit(args.json, {"source": args.source, "unseen": unseen}, ", ".join(unseen) or "(ninguno)")
            return 0
        if args.cmd == "advance":
            res = advance_bookmark(root, args.source, args.cursor, seen_ids=_split_csv(args.seen), metadata=_parse_meta_pairs(args.meta), force=args.force)
            _emit(args.json, res.to_dict(), f"[bookmarks] {args.source}: {'actualizado' if res.changed else 'sin cambios'} ({res.entry.cursor})")
            return 0
        removed = reset_bookmark(root, args.source)
        _emit(args.json, {"reset": removed, "source": args.source}, f"[bookmarks] reset={removed}")
        return 0
    except BookmarkError as exc:
        print(f"[bookmarks] Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
