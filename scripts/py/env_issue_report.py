#!/usr/bin/env python3
"""Registro estructurado de incidencias del entorno en .agents/env-issues.jsonl."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import file_lock  # noqa: E402
import instinct_manager  # noqa: E402

VALID_CATEGORIES = (
    "missing_file",
    "credential_error",
    "silent_tool_failure",
    "hook_degraded",
    "permission_blocked",
)
AGENTS_DIR_NAME = ".agents"
ISSUES_FILE_NAME = "env-issues.jsonl"
LOCK_FILE_NAME = "env-issues.lock"
DEFAULT_REL_PATH = Path(AGENTS_DIR_NAME) / ISSUES_FILE_NAME
MAX_ENTRY_BYTES = 1024
_MAX_LINE_BYTES = MAX_ENTRY_BYTES - 1
_UTF8 = "utf-8"
_KEY_CATEGORY = "category"
_KEY_SUMMARY = "summary"
_KEY_COMMAND = "command"
_MSG_REPO_HELP = "Raíz del repositorio."

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_GH_TOKEN_RE = re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}\b")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]+")


def issues_path(root: Path) -> Path:
    return Path(root).resolve() / DEFAULT_REL_PATH


def _lock_path(root: Path) -> Path:
    return Path(root).resolve() / AGENTS_DIR_NAME / LOCK_FILE_NAME


def _sanitize_text(value: str) -> str:
    collapsed = _CONTROL_RE.sub(" ", value or "").strip()
    redacted, _ = instinct_manager.redact_secrets(collapsed)
    return _EMAIL_RE.sub("[REDACTED_EMAIL]", _GH_TOKEN_RE.sub("[REDACTED_TOKEN]", redacted))


def _trim_utf8(text: str, budget: int) -> str:
    if budget <= 0 or not text:
        return ""
    raw = text.encode(_UTF8)
    if len(raw) <= budget:
        return text
    if budget <= 3:
        return raw[:budget].decode(_UTF8, errors="ignore")
    clipped = raw[: budget - 3].decode(_UTF8, errors="ignore").rstrip()
    return f"{clipped}..." if clipped else raw[:budget].decode(_UTF8, errors="ignore")


def _encode_entry(entry: Dict[str, Any]) -> bytes:
    return json.dumps(entry, ensure_ascii=False, separators=(",", ":")).encode(_UTF8)


def _fit_entry_bytes(entry: Dict[str, Any]) -> Dict[str, Any]:
    fitted = dict(entry)
    fitted["source"] = _trim_utf8(str(fitted.get("source", "manual")), 64) or "manual"
    if len(_encode_entry(fitted)) <= _MAX_LINE_BYTES:
        return fitted
    if _KEY_COMMAND in fitted:
        fitted[_KEY_COMMAND] = _trim_utf8(str(fitted[_KEY_COMMAND]), 160)
        if not fitted[_KEY_COMMAND] or len(_encode_entry(fitted)) > _MAX_LINE_BYTES:
            fitted.pop(_KEY_COMMAND, None)
    if len(_encode_entry(fitted)) <= _MAX_LINE_BYTES:
        return fitted
    base = dict(fitted, **{_KEY_SUMMARY: ""})
    budget = max(16, _MAX_LINE_BYTES - len(_encode_entry(base)) - 8)
    fitted[_KEY_SUMMARY] = _trim_utf8(str(fitted[_KEY_SUMMARY]), budget)
    while len(_encode_entry(fitted)) > _MAX_LINE_BYTES and budget > 4:
        budget = int(budget * 0.8)
        fitted[_KEY_SUMMARY] = _trim_utf8(str(fitted[_KEY_SUMMARY]), budget)
    return fitted


def record_issue(
    root: Path, category: str, summary: str, *, source: str = "manual", command: str = "", exit_code: Optional[int] = None,
) -> Dict[str, Any]:
    if category not in VALID_CATEGORIES:
        raise ValueError(f"Categoría inválida '{category}'. Válidas: {', '.join(VALID_CATEGORIES)}")
    clean_summary = _sanitize_text(summary)
    if not clean_summary:
        raise ValueError("El resumen no puede estar vacío.")

    entry: Dict[str, Any] = {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        _KEY_CATEGORY: category,
        "source": _sanitize_text(source) or "manual",
        _KEY_SUMMARY: clean_summary,
    }
    clean_cmd = _sanitize_text(command)
    if clean_cmd:
        entry[_KEY_COMMAND] = clean_cmd
    if exit_code is not None:
        entry["exit_code"] = int(exit_code)
    fitted = _fit_entry_bytes(entry)
    line = json.dumps(fitted, ensure_ascii=False, separators=(",", ":"))
    target = issues_path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    with file_lock.file_lock(_lock_path(root)):
        existing = target.read_text(encoding=_UTF8) if target.exists() else ""
        prefix = f"{existing.rstrip()}\n" if existing.strip() else ""
        file_lock.write_atomic(target, f"{prefix}{line}\n", encoding=_UTF8)
    return fitted


def load_issues(root: Path, category: Optional[str] = None) -> List[Dict[str, Any]]:
    target = issues_path(root)
    if not target.is_file():
        return []
    entries: List[Dict[str, Any]] = []
    for raw_line in target.read_text(encoding=_UTF8).splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict) and (category is None or item.get(_KEY_CATEGORY) == category):
            entries.append(item)
    return entries


def clear_issues(root: Path) -> int:
    target = issues_path(root)
    if not target.exists():
        return 0
    with file_lock.file_lock(_lock_path(root)):
        count = len(load_issues(root))
        if target.exists():
            target.unlink()
    return count


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--repo", default=argparse.SUPPRESS, help=_MSG_REPO_HELP)
    parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="Salida JSON.")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Gestiona .agents/env-issues.jsonl.")
    parser.add_argument("--repo", default=".", help=_MSG_REPO_HELP)
    parser.add_argument("--json", action="store_true", help="Salida JSON.")
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_rep = sub.add_parser("report", help="Registra una incidencia de entorno.")
    _add_common(p_rep)
    p_rep.add_argument("--category", required=True, help="Categoría.")
    p_rep.add_argument("--summary", required=True, help="Resumen.")
    p_rep.add_argument("--source", default="manual", help="Origen.")
    p_rep.add_argument("--command", default="", help="Comando asociado.")
    p_rep.add_argument("--exit-code", type=int, default=None, help="Código de salida.")

    p_list = sub.add_parser("list", help="Lista incidencias.")
    _add_common(p_list)
    p_list.add_argument("--category", default=None, help="Filtrar por categoría.")

    _add_common(sub.add_parser("clear", help="Limpia el registro."))
    return parser


def _handle_report(args: argparse.Namespace, root: Path, as_json: bool) -> int:
    try:
        entry = record_issue(
            root,
            category=args.category,
            summary=args.summary,
            source=args.source,
            command=args.command,
            exit_code=args.exit_code,
        )
    except ValueError as exc:
        out = json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)
        print(out if as_json else f"[env-issue] ERROR: {exc}", file=sys.stdout if as_json else sys.stderr)
        return 1
    if as_json:
        print(json.dumps({"ok": True, "entry": entry}, ensure_ascii=False))
    else:
        print(f"[env-issue] Registrada ({entry[_KEY_CATEGORY]}): {entry[_KEY_SUMMARY]}")
    return 0


def _handle_list(args: argparse.Namespace, root: Path, as_json: bool) -> int:
    if args.category is not None and args.category not in VALID_CATEGORIES:
        print(f"[env-issue] ERROR: categoría inválida '{args.category}'.", file=sys.stderr)
        return 1
    issues = load_issues(root, category=args.category)
    if as_json:
        print(json.dumps({"count": len(issues), "issues": issues}, ensure_ascii=False))
    elif not issues:
        print("[env-issue] Sin incidencias registradas.")
    else:
        for item in issues:
            print(f"- [{item.get('ts', '')}] ({item.get(_KEY_CATEGORY, '')}) {item.get(_KEY_SUMMARY, '')}")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    root = Path(getattr(args, "repo", ".")).resolve()
    as_json = bool(getattr(args, "json", False))
    if args.subcommand == "report":
        return _handle_report(args, root, as_json)
    if args.subcommand == "list":
        return _handle_list(args, root, as_json)
    cleared = clear_issues(root)
    print(json.dumps({"ok": True, "cleared": cleared}, ensure_ascii=False) if as_json else f"[env-issue] Limpiadas {cleared} incidencias.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
