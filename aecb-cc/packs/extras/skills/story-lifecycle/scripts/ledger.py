#!/usr/bin/env python3
"""Collision-safe, all-or-nothing writer for the .stories/ planning ledger.

Pure Python stdlib replacement for ledger.js.
Usage: python3 ledger.py <init|allocate|apply|status|reconcile|recover> --root <repo> [options]
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import ledger_fs as lfs  # noqa: E402
from ledger_fs import (  # noqa: E402, F401
    ENCODING,
    EPIC_FILE_RE,
    JOURNAL_NAME,
    KEY_OWNER,
    SLUG_RE,
    SPRINT_FILE_RE,
    STORY_FILE_RE,
    TXN_DIR,
    LedgerError,
    resolve_ledger_path,
)

SPRINT_VALUE_RE = re.compile(r"^(unassigned|[1-9][0-9]*)$")
BACKUP_RE = re.compile(r"^backup-[0-9]+$")
SEP_ROW_RE = re.compile(r"^\|(?:\s*:?-{3,}:?\s*\|)+\s*$")
STATUSES: Tuple[str, ...] = ("todo", "in-progress", "review", "done")
POINTS: Tuple[str, ...] = ("1", "2", "3", "5", "8")
DERIVED = "<!-- Derived from story files"
_MAX_COUNT = 50
_EPIC_HEADER = "| ID | Title | Status |\n| --- | --- | --- |"
_SPRINT_HEADER = "| ID | Title | Points | Status |\n| --- | --- | --- | --- |"
_KEY_BACKUP = "backup"
_KEY_PATH = "path"
_KEY_STATUS = "status"
_KEY_SPRINT = "sprint"


def _restore_entry(ledger_dir: Path, txn: Path, entry: Mapping[str, Any]) -> None:
    target = resolve_ledger_path(ledger_dir, entry[_KEY_PATH])
    backup = entry.get(_KEY_BACKUP)
    if backup:
        orig = entry.get("original")
        refs = (orig, entry.get(KEY_OWNER), entry.get("backupOwner"))
        if orig and not any(lfs.same_file(target, ref) for ref in refs if ref):
            raise LedgerError(f"interrupted update changed ownership: {entry[_KEY_PATH]}")
        tmp = txn / "restore.tmp"
        tmp.unlink(missing_ok=True)
        lfs.read_snapshot(txn / backup)
        os.link(txn / backup, tmp)
        os.replace(tmp, target)
    elif entry.get(KEY_OWNER):
        lfs.remove_owned(target, entry[KEY_OWNER])
    elif target.exists():
        raise LedgerError(f"cannot prove interrupted create ownership: {entry[_KEY_PATH]}")


def recover(ledger_dir: Path) -> int:
    txn = ledger_dir / TXN_DIR
    journal = txn / JOURNAL_NAME
    rolled_back = 0
    if journal.exists():
        entries = json.loads(lfs.read_snapshot(journal)[0]).get("entries", [])
        for entry in entries:
            resolve_ledger_path(ledger_dir, entry[_KEY_PATH])
            backup = entry.get(_KEY_BACKUP)
            if backup and not (BACKUP_RE.match(backup) and (txn / backup).is_file() and not (txn / backup).is_symlink()):
                raise LedgerError(f"invalid journal backup: {backup}")
        for entry in entries:
            _restore_entry(ledger_dir, txn, entry)
            rolled_back += 1
        journal.unlink()
    if txn.exists():
        shutil.rmtree(txn)
    return rolled_back


def _field(md: str, name: str) -> Optional[str]:
    match = re.search(rf"^\*\*{re.escape(name)}:\*\*[ \t]*(.+)$", md, re.MULTILINE)
    return match.group(1).strip() if match else None


def _parse_story(rel: str, md: str) -> Dict[str, Any]:
    match = STORY_FILE_RE.match(rel)
    if not match:
        raise LedgerError(f"invalid story file: {rel}")
    epic, num_str = match.group(1), match.group(2)
    story_id = f"{epic}-{num_str}"
    title_match = re.search(r"^# Story:[ \t]*(.+)$", md, re.MULTILINE)
    status = _field(md, "Status")
    sprint = _field(md, "Sprint")
    points = _field(md, "Points")
    if _field(md, "ID") != story_id or _field(md, "Epic") != epic:
        raise LedgerError(f"{rel}: ID/Epic fields must match file name")
    if not title_match or status not in STATUSES:
        raise LedgerError(f"{rel}: missing title or invalid status")
    if not SPRINT_VALUE_RE.match(sprint or ""):
        raise LedgerError(f"{rel}: Sprint must be unassigned or a sprint number")
    if points not in POINTS:
        raise LedgerError(f"{rel}: Points must be one of {', '.join(POINTS)}")
    return {
        "id": story_id, "n": int(num_str), "epic": epic,
        "title": title_match.group(1).strip(), _KEY_STATUS: status,
        _KEY_SPRINT: sprint, "points": points,
    }


def _replace_table(md: str, rel: str, header: str, rows: Sequence[str]) -> str:
    idx = md.find(DERIVED)
    if idx < 0:
        raise LedgerError(f"{rel}: missing derived-table marker")
    nl = md.find("\n", idx)
    after = len(md) if nl < 0 else nl + 1
    compact_header = re.sub(r"[ \t]", "", header)

    def _skip_blanks(pos: int) -> int:
        match = re.match(r"(?:[ \t]*\r?\n)+", md[pos:])
        return pos + (len(match.group(0)) if match else 0)

    def _has_header(pos: int) -> bool:
        pair = "\n".join(re.split(r"\r?\n", md[pos:], maxsplit=2)[:2])
        return re.sub(r"[ \t]", "", pair) == compact_header

    first = _skip_blanks(after)
    start = first if _has_header(first) else after
    end = start
    while _has_header(end):
        while end < len(md) and md[end] == "|":
            next_nl = md.find("\n", end)
            nxt = re.split(r"\r?\n", md[end:], maxsplit=2)
            second = nxt[1] if len(nxt) > 1 else ""
            if end != start and SEP_ROW_RE.match(second) and not _has_header(end):
                break
            end = len(md) if next_nl < 0 else next_nl + 1
        nxt_pos = _skip_blanks(end)
        if not _has_header(nxt_pos):
            break
        end = nxt_pos
    sep = "\n" if (start == end and end < len(md) and md[end] == "|") else ""
    body = "\n".join((header, *rows)) + "\n"
    return md[:start] + ("\n" if nl < 0 else "") + body + sep + md[end:]


def _escape_cell(text: str) -> str:
    return text.replace("\\", "\\\\").replace("|", "\\|")


def project(ledger_dir: Path, pending: Optional[Mapping[str, str]] = None) -> Tuple[List[Dict[str, Any]], Dict[str, str]]:
    overlay = pending or {}

    def _read(rel: str) -> str:
        return overlay[rel] if rel in overlay else lfs.read_snapshot(resolve_ledger_path(ledger_dir, rel))[0]

    def _list(sub: str, pattern: re.Pattern[str]) -> List[str]:
        target = ledger_dir / sub if sub else ledger_dir
        on_disk = [f"{sub}/{p.name}" if sub else p.name for p in target.iterdir()] if target.is_dir() else []
        return sorted({r for r in (*on_disk, *overlay.keys()) if pattern.match(r)})

    stories = sorted((_parse_story(r, _read(r)) for r in _list("", STORY_FILE_RE)), key=lambda s: (s["epic"], s["n"]))
    sprints = _list("sprints", SPRINT_FILE_RE)
    for st in stories:
        if st[_KEY_SPRINT] != "unassigned" and f"sprints/sprint-{st[_KEY_SPRINT]}.md" not in sprints:
            raise LedgerError(f"{st['id']}.md: sprint {st[_KEY_SPRINT]} does not exist")
    derived: Dict[str, str] = {}
    for rel in _list("epics", EPIC_FILE_RE):
        slug_match = EPIC_FILE_RE.match(rel)
        slug = slug_match.group(1) if slug_match else ""
        rows = [f"| {s['id']} | {_escape_cell(s['title'])} | {s[_KEY_STATUS]} |" for s in stories if s["epic"] == slug]
        src = _read(rel)
        nxt = _replace_table(src, rel, _EPIC_HEADER, rows)
        if nxt != src:
            derived[rel] = nxt
    for rel in sprints:
        sp_match = SPRINT_FILE_RE.match(rel)
        sp_num = sp_match.group(1) if sp_match else ""
        in_sp = [s for s in stories if s[_KEY_SPRINT] == sp_num]
        rows = [f"| {s['id']} | {_escape_cell(s['title'])} | {s['points']} | {s[_KEY_STATUS]} |" for s in in_sp]
        total = sum(int(s["points"]) for s in in_sp)
        src = _read(rel)
        updated = _replace_table(src, rel, _SPRINT_HEADER, rows)
        nxt = re.sub(r"^## Total Points:.*$", f"## Total Points: {total}", updated, flags=re.MULTILINE)
        if nxt != src:
            derived[rel] = nxt
    return stories, derived


def _init(ledger_dir: Path) -> Dict[str, Any]:
    for sub in ("epics", "sprints"):
        (ledger_dir / sub).mkdir(parents=True, exist_ok=True)
    ignore = ledger_dir / ".gitignore"
    try:
        lfs.write_new(ignore, ".lock\n.lock.break\n.txn/\n.ids/\n")
    except FileExistsError:
        if not ignore.is_file() or ignore.is_symlink():
            raise LedgerError("refusing non-regular ledger ignore file") from None
    return {"ok": True, "dir": str(ledger_dir)}


def _allocate(root: Path, ledger_dir: Path, epic: str, count: int) -> Dict[str, Any]:
    if not SLUG_RE.match(epic or "") or len(epic) > 64:
        raise LedgerError(f"invalid epic slug: {epic}")
    if not (ledger_dir / "epics" / f"{epic}.md").exists():
        raise LedgerError(f"unknown epic: {epic}")
    if count < 1 or count > _MAX_COUNT:
        raise LedgerError("--count must be 1..50")
    reg = lfs.registry_dir(root, ledger_dir)
    reg.mkdir(parents=True, exist_ok=True)
    names = [p.name for p in ledger_dir.iterdir()] + [f"{p.name}.md" for p in reg.iterdir()]
    taken = [int(m.group(2)) for name in names if (m := STORY_FILE_RE.match(name)) and m.group(1) == epic]
    num = max(taken, default=0)
    ids: List[str] = []
    while len(ids) < count:
        num += 1
        sid = f"{epic}-{num}"
        try:
            lfs.write_new(reg / sid, "")
            ids.append(sid)
        except FileExistsError:
            continue
    return {"ids": ids}


def _publish(ledger_dir: Path, txn: Path, all_files: Mapping[str, str], create: Mapping[str, str]) -> Dict[str, Any]:
    entries: List[Dict[str, Any]] = []
    for idx, (rel, content) in enumerate(all_files.items()):
        target = resolve_ledger_path(ledger_dir, rel)
        existed = target.exists()
        if rel in create and existed:
            raise LedgerError(f"refusing to overwrite existing {rel}", 4)
        prev_content, prev_owner = lfs.read_snapshot(target) if existed else (None, None)
        backup_name = f"backup-{idx}" if existed else None
        backup_owner = lfs.write_new(txn / backup_name, prev_content)[0] if (backup_name and prev_content is not None) else None
        staged_owner = lfs.write_new(txn / f"new-{idx}", content)[0]
        entries.append({
            _KEY_PATH: rel, _KEY_BACKUP: backup_name, "staged": f"new-{idx}",
            KEY_OWNER: staged_owner, "original": prev_owner, "backupOwner": backup_owner,
        })
    lfs.write_atomic(txn / JOURNAL_NAME, json.dumps({"entries": entries}))
    crash_after = int(os.environ.get("STORY_LEDGER_CRASH_AFTER", "-1"))
    for idx, entry in enumerate(entries):
        if idx == crash_after:
            os._exit(70)
        staged, target = txn / entry["staged"], resolve_ledger_path(ledger_dir, entry[_KEY_PATH])
        if entry[_KEY_BACKUP]:
            if not lfs.same_file(target, entry["original"]):
                raise LedgerError(f"update changed ownership: {entry[_KEY_PATH]}", 4)
            os.replace(staged, target)
        else:
            os.link(staged, target)
            staged.unlink()
    (txn / JOURNAL_NAME).unlink()
    shutil.rmtree(txn)
    return {"ok": True, "written": [e[_KEY_PATH] for e in entries]}


def _normalize_batch(changes: Mapping[str, Any]) -> Tuple[Dict[str, str], Dict[str, str]]:
    seen: set[str] = set()

    def _norm(raw: Any) -> Dict[str, str]:
        out: Dict[str, str] = {}
        for rel, content in (raw or {}).items():
            key = str(rel).replace("\\", "/")
            if key in seen:
                raise LedgerError(f"duplicate path in batch: {key}")
            seen.add(key)
            out[key] = str(content)
        return out

    return _norm(changes.get("create")), _norm(changes.get("update"))


def _apply(root: Path, ledger_dir: Path, changes: Mapping[str, Any]) -> Dict[str, Any]:
    create, update = _normalize_batch(changes)
    reg = lfs.registry_dir(root, ledger_dir)
    for rel, content in create.items():
        if resolve_ledger_path(ledger_dir, rel).exists():
            raise LedgerError(f"refusing to overwrite existing {rel}", 4)
        match = STORY_FILE_RE.match(rel)
        if match and not (reg / f"{match.group(1)}-{match.group(2)}").exists():
            raise LedgerError(f"{rel}: story ID was not allocated")
        if match and _parse_story(rel, content)[_KEY_STATUS] != "todo":
            raise LedgerError(f"{rel}: new stories start as todo")
    for rel, content in update.items():
        target = resolve_ledger_path(ledger_dir, rel)
        if not target.exists():
            raise LedgerError(f"cannot update missing {rel}")
        if not STORY_FILE_RE.match(rel):
            continue
        src = _parse_story(rel, lfs.read_snapshot(target)[0])[_KEY_STATUS]
        dst = _parse_story(rel, content)[_KEY_STATUS]
        if dst != src and STATUSES.index(dst) != STATUSES.index(src) + 1:
            raise LedgerError(f"{rel}: status {src} -> {dst} is not allowed; status moves forward one step at a time")
    pending = {**create, **update}
    _, derived = project(ledger_dir, pending)
    txn = ledger_dir / TXN_DIR
    txn.mkdir(mode=0o700)
    try:
        return _publish(ledger_dir, txn, {**pending, **derived}, create)
    except Exception:
        recover(ledger_dir)
        raise


def _parse_args(argv: Sequence[str]) -> Tuple[Optional[str], Dict[str, str]]:
    pos: List[str] = []
    opts: Dict[str, str] = {}
    idx = 0
    while idx < len(argv):
        if argv[idx].startswith("--"):
            key = argv[idx][2:]
            idx += 1
            opts[key] = argv[idx] if idx < len(argv) else ""
        else:
            pos.append(argv[idx])
        idx += 1
    return (pos[0] if pos else None), opts


def _dispatch_write(cmd: Optional[str], root: Path, ledger_dir: Path, opts: Mapping[str, str]) -> Dict[str, Any]:
    wait_ms = int(opts.get("wait-ms", "5000"))
    if wait_ms < 0 or wait_ms > 60000:
        raise LedgerError("--wait-ms must be an integer in 0..60000")
    lfs.require_hardlinks(ledger_dir)
    with lfs.owner_lock(ledger_dir, wait_ms):
        rolled_back = recover(ledger_dir)
        if cmd == "recover":
            return {"ok": True, "rolledBack": rolled_back}
        if cmd == "allocate":
            return _allocate(root, ledger_dir, opts.get("epic", ""), int(opts.get("count", "1")))
        if cmd == "reconcile":
            return _apply(root, ledger_dir, {})
        if cmd == "apply":
            return _apply(root, ledger_dir, json.loads(Path(opts["input"]).read_text(encoding=ENCODING)))
        raise LedgerError(f"unknown command: {cmd}")


def _status(ledger_dir: Path) -> Dict[str, Any]:
    holder = lfs.read_lock(ledger_dir)
    pending_txn = (ledger_dir / TXN_DIR).exists()
    rec_pending = pending_txn and (holder is None or lfs.is_stale(holder))
    if pending_txn:
        return {"stories": [], "drift": [], "recoveryPending": rec_pending, "projectionAvailable": False}
    stories, derived = project(ledger_dir)
    return {"stories": stories, "drift": list(derived.keys()), "recoveryPending": rec_pending}


def main(argv: Optional[Sequence[str]] = None) -> int:
    try:
        cmd, opts = _parse_args(list(sys.argv[1:] if argv is None else argv))
        root = Path(opts.get("root") or ".").resolve()
        ledger_dir = root / ".stories"
        lfs.assert_no_symlink_dirs(ledger_dir)
        if cmd == "init":
            lfs.require_hardlinks(ledger_dir)
            result = _init(ledger_dir)
        elif not (ledger_dir / "epics").exists():
            raise LedgerError("no .stories/ ledger; run `init` first")
        elif cmd == "status":
            result = _status(ledger_dir)
        else:
            result = _dispatch_write(cmd, root, ledger_dir, opts)
        sys.stdout.write(f"{json.dumps(result, indent=2)}\n")
        return 0
    except (LedgerError, KeyError, ValueError, OSError) as exc:
        sys.stderr.write(f"[story-ledger] {exc}\n")
        return getattr(exc, "exit_code", 1)


if __name__ == "__main__":
    raise SystemExit(main())
