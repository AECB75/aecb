#!/usr/bin/env python3
"""
Barrido continuo de deriva y Garbage Collection sin mutar código (drift_gc.py, Bloque C: RF-11, CA-06).

Reutiliza ``workspace_audit``, ``docs_map`` e ``install_manifest`` para detectar deriva
(backups, cachés, directorios vacíos, post-mortems sin rellenar, rutas rotas en
``docs-map.json``, deriva de manifiesto y JSONs corruptos en ``.agents/``) y genera
atómica y seguramente ``.agents/gc-report.json``. Nunca modifica archivos fuente.

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import bookmarks  # noqa: E402
from docs_map import DOCS_MAP_REL, validate_docs_map_targets  # noqa: E402
from file_lock import file_lock, write_atomic  # noqa: E402
import install_manifest as im  # noqa: E402
from instinct_manager import redact_secrets  # noqa: E402
import workspace_audit as wa  # noqa: E402

ENCODING = "utf-8"
REPORT_REL = Path(".agents") / "gc-report.json"
_K_TOTAL = "total_findings"
_K_HYGIENE = "hygiene"
_K_UNFILLED = "unfilled_postmortems"
_K_DOCS_ISSUES = "docs_map_issues"
_K_MANIFEST = "manifest_drift"
_K_CORRUPT = "corrupt_agent_files"
AGENT_JSON_NAMES: Tuple[str, ...] = ("feature_list.json", "task_graph.json", "bookmarks.json")


def _rel_list(paths: Sequence[Path], root: Path) -> List[str]:
    out: List[str] = []
    for p in paths:
        try:
            out.append(p.resolve().relative_to(root).as_posix())
        except ValueError:
            out.append(str(p))
    return out


def _scan_corrupt_agent_jsons(root: Path) -> List[str]:
    issues: List[str] = []
    agents_dir = root / ".agents"
    if not agents_dir.is_dir():
        return issues
    for name in AGENT_JSON_NAMES:
        target = agents_dir / name
        if not target.is_file():
            continue
        try:
            raw = target.read_text(encoding=ENCODING)
            parsed = json.loads(raw) if raw.strip() else None
            if not isinstance(parsed, dict):
                issues.append(f".agents/{name}: vacío o no es objeto JSON")
        except (OSError, ValueError) as exc:
            cleaned, _ = redact_secrets(str(exc))
            issues.append(f".agents/{name}: {cleaned}")
    return issues


def scan_drift(root: Path) -> Dict[str, Any]:
    repo_root = root.resolve()
    hygiene = wa.scan_hygiene(repo_root)
    backups = _rel_list(hygiene.backups, repo_root)
    caches = _rel_list(hygiene.caches, repo_root)
    empty_dirs = _rel_list(hygiene.empty_dirs, repo_root)

    unfilled = _rel_list(wa.find_unfilled_postmortems(repo_root), repo_root)
    docs_issues = validate_docs_map_targets(repo_root) if (repo_root / DOCS_MAP_REL).is_file() else []

    manifest = im.read_manifest(repo_root)
    modified, missing, orphans = im.drift(repo_root, manifest) if manifest is not None else ([], [], [])
    corrupt_agents = _scan_corrupt_agent_jsons(repo_root)

    total = (
        len(backups) + len(caches) + len(empty_dirs)
        + len(unfilled) + len(docs_issues)
        + len(modified) + len(missing) + len(orphans)
        + len(corrupt_agents)
    )
    stamp = datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "schema_version": 1,
        "generated_at": stamp,
        _K_TOTAL: total,
        _K_HYGIENE: {"backups": backups, "caches": caches, "empty_dirs": empty_dirs},
        _K_UNFILLED: unfilled,
        _K_DOCS_ISSUES: docs_issues,
        _K_MANIFEST: {"modified": modified, "missing": missing, "orphans": orphans},
        _K_CORRUPT: corrupt_agents,
    }


def _report_cursor(report: Mapping[str, Any]) -> str:
    """Calcula un cursor determinista e idempotente sobre los hallazgos de deriva."""
    stable = {
        _K_TOTAL: report.get(_K_TOTAL, 0),
        _K_HYGIENE: report.get(_K_HYGIENE, {}),
        _K_UNFILLED: report.get(_K_UNFILLED, []),
        _K_DOCS_ISSUES: report.get(_K_DOCS_ISSUES, []),
        _K_MANIFEST: report.get(_K_MANIFEST, {}),
        _K_CORRUPT: report.get(_K_CORRUPT, []),
    }
    raw = json.dumps(stable, sort_keys=True, ensure_ascii=False)
    return "sha256:" + hashlib.sha256(raw.encode(ENCODING)).hexdigest()[:24]


def run_gc(root: Path) -> Tuple[Path, Dict[str, Any]]:
    repo_root = root.resolve()
    report = scan_drift(repo_root)
    target = repo_root / REPORT_REL
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    with file_lock(target.with_suffix(".lock")):
        write_atomic(target, payload)
    bookmarks.advance_bookmark(
        repo_root,
        bookmarks.SOURCE_DRIFT_GC,
        _report_cursor(report),
        metadata={_K_TOTAL: report[_K_TOTAL], "report": REPORT_REL.as_posix()},
    )
    return target, report


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Barrido de deriva y Garbage Collection sin mutar código.")
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    target, report = run_gc(args.repo)
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print(f"[drift-gc] {report[_K_TOTAL]} hallazgos -> {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
