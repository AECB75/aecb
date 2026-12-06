#!/usr/bin/env python3
"""Deterministic documentation-governance audit for mechanically provable integrity failures."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from audit_docs_adr import (  # noqa: E402, F401
    adr_identifier,
    check_adr,
    check_adr_lifecycle,
    collect_adr_sources,
    indexed_adr_paths,
    inline_adr_successor,
    parse_adr_status,
    report_unindexed_adrs,
)
from audit_docs_checks import (  # noqa: E402, F401
    check_artifacts,
    check_context,
    check_derived_history_index,
    check_log,
    check_markdown_links,
    check_orphans,
    check_spine,
    check_spine_paths,
    check_status_resurrection,
    check_test_ids,
    combined_history_events,
    plausible_code_path,
    plausible_deletion_path,
    previous_history_events,
)
from audit_docs_roles import (  # noqa: E402, F401
    ADR_INLINE_SUCCESSOR_RE,
    ADR_TARGET_RE,
    BRANCH_NAME_RE,
    CODE_PATH_RE,
    DEFAULT_ROLES,
    ENTRY_RE,
    GIT_TIMEOUT_SECONDS,
    IGNORED_DIR_PREFIXES,
    IGNORED_DIRS,
    IGNORED_REFERENCE_MARKERS,
    TEST_ID_RE,
    Report,
    _validate_custom_paths_map,
    apply_custom_roles,
    diagnostic,
    event_contents,
    is_ignored_markdown,
    load_custom_roles,
    load_roles,
    markdown_files,
    read_utf8,
    resolve_target,
    resolve_within_root,
    resolved_within_root,
    role_path,
    run_git,
    validate_role_targets,
)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument(
        "--scope",
        choices=("spine", "context", "adr", "artifacts", "full"),
        default="full",
    )
    parser.add_argument("--log-threshold", type=int, default=200)
    args = parser.parse_args()

    root = Path(os.path.abspath(args.root))
    if not root.is_dir():
        print(f"Not a directory: {diagnostic(root)}", file=sys.stderr)
        return 2
    report = Report()
    roles = load_roles(root, report)
    if args.scope in ("spine", "full"):
        check_spine(root, roles, report, args.log_threshold)
    if args.scope in ("context", "full"):
        check_context(root, roles, report)
    if args.scope in ("adr", "full"):
        report.section("adr")
        check_adr(root, roles, report)
    if args.scope in ("artifacts", "full"):
        check_artifacts(root, roles, report)

    print()
    if report.failures:
        print(
            f"✗ Deterministic audit failed with {report.failures} issue(s). Fix integrity errors before semantic review."
        )
        return 1
    print(
        "✓ Deterministic audit passed. Review warnings manually, then continue to semantic audit."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
