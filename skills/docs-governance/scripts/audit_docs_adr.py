#!/usr/bin/env python3
"""ADR index and lifecycle integrity checks for audit-docs."""

from __future__ import annotations

import re
from pathlib import Path

from audit_docs_roles import (
    ADR_INLINE_SUCCESSOR_RE,
    ADR_TARGET_RE,
    DEFAULT_ROLES,
    Report,
    diagnostic,
    read_utf8,
    resolve_target,
    resolved_within_root,
    role_path,
)
from markdown_links import markdown_link_targets, normalize_link_target


def parse_adr_status(text: str) -> str | None:
    patterns = (
        r"(?im)^(?:[-*]\s+)?(?:\*\*(?:status|\u72b6\u6001)\*\*|(?:status|\u72b6\u6001))\s*[:\uFF1A]\s*`?([a-z]+)`?(?:\s+by\s+ADR-\d{3,4})?\s*$",
        r"(?im)^##\s+(?:status|\u72b6\u6001)\s*\n+\s*`?([a-z]+)`?\s*$",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1).lower()
    return None


def inline_adr_successor(text: str) -> str | None:
    match = ADR_INLINE_SUCCESSOR_RE.search(text)
    return match.group(1).upper() if match else None


def adr_identifier(text: str) -> str | None:
    match = re.search(r"(?im)^#\s+(ADR-\d{3,4})\b", text)
    return match.group(1).upper() if match else None


def indexed_adr_paths(
    root: Path, index: Path, index_text: str, report: Report
) -> set[Path]:
    indexed: set[Path] = set()
    for raw in markdown_link_targets(index_text):
        target = normalize_link_target(raw)
        resolved = resolve_target(root, index, target) if target is not None else None
        if (
            target is not None
            and target.endswith(".md")
            and (resolved is None or not resolved.exists())
        ):
            report.fail(
                "ADR index link does not exist: "
                f"{diagnostic(index.relative_to(root))} -> {diagnostic(target)}"
            )
        if resolved is not None and resolved.suffix.lower() == ".md":
            indexed.add(resolved)
    return indexed


def collect_adr_sources(
    root: Path, adr_dir: Path, index: Path, report: Report
) -> dict[Path, str]:
    sources: dict[Path, str] = {}
    index_resolved = resolved_within_root(root, index)
    for path in sorted(adr_dir.glob("*.md")):
        resolved = resolved_within_root(root, path)
        if resolved is None:
            report.fail(
                "ADR source resolves outside the project root: "
                f"{diagnostic(path.relative_to(root))}"
            )
            continue
        if not resolved.is_file():
            report.fail(
                f"ADR source is not a regular file: {diagnostic(path.relative_to(root))}"
            )
            continue
        text = read_utf8(resolved, report, "ADR source")
        if text is None:
            continue
        if resolved == index_resolved or path.name.lower() == "template.md":
            continue
        sources[resolved] = text
    return sources


def report_unindexed_adrs(
    root: Path, sources: dict[Path, str], indexed_paths: set[Path], report: Report
) -> list[Path]:
    missing = [path for path in sources if path not in indexed_paths]
    for path in missing:
        report.fail(
            "ADR is missing from the canonical index: "
            f"{diagnostic(path.relative_to(root))}"
        )
    return missing


def check_adr_lifecycle(
    root: Path, adr_dir: Path, sources: dict[Path, str], report: Report
) -> bool:
    allowed = {"proposed", "accepted", "deprecated", "superseded"}
    statuses_supported = True
    known_ids = {
        identifier
        for source_text in sources.values()
        if (identifier := adr_identifier(source_text)) is not None
    }
    for path, text in sources.items():
        status = parse_adr_status(text)
        if status is None:
            statuses_supported = False
            report.fail(
                f"ADR has no parseable status: {diagnostic(path.relative_to(root))}"
            )
        elif status not in allowed:
            statuses_supported = False
            report.fail(
                "ADR status is unsupported: "
                f"{diagnostic(path.relative_to(root))} -> {status}"
            )
        successor = inline_adr_successor(text)
        if status == "superseded" and successor is None:
            report.fail(
                "Superseded ADR is missing an inline successor: "
                f"{diagnostic(path.relative_to(root))}"
            )
        elif successor and successor not in known_ids:
            report.fail(
                "ADR inline successor does not exist: "
                f"{diagnostic(path.relative_to(root))} -> {successor}"
            )
        supersedes = re.search(
            r"(?ims)^##\s+Supersedes\s*\n(?P<body>.*?)(?:\n## |\Z)", text
        )
        if supersedes and supersedes.group("body").strip().lower() not in {
            "none",
            "\u65e0",
        }:
            targets = ADR_TARGET_RE.findall(supersedes.group("body"))
            if not targets:
                report.warn(
                    "ADR Supersedes target cannot be parsed deterministically: "
                    f"{diagnostic(path.relative_to(root))}"
                )
            for target in targets:
                resolved = resolved_within_root(root, adr_dir / target)
                if resolved is None or not resolved.is_file():
                    report.fail(
                        "ADR Supersedes target does not exist: "
                        f"{diagnostic(path.relative_to(root))} -> {target}"
                    )
    return statuses_supported


def check_adr(root: Path, roles: dict[str, str], report: Report) -> None:
    adr_dir = role_path(root, roles, "adr_dir")
    if not adr_dir.exists():
        report.warn("No ADR directory exists; create ADRs lazily for real decisions")
        return
    index = role_path(root, roles, "adr_index")
    if not index.exists():
        report.fail("ADR directory exists without a canonical README.md index")
        return
    index_text = read_utf8(index, report, "ADR index")
    if index_text is None:
        return
    indexed_paths = indexed_adr_paths(root, index, index_text, report)
    sources = collect_adr_sources(root, adr_dir, index, report)
    missing = report_unindexed_adrs(root, sources, indexed_paths, report)
    custom_layout = (
        roles["adr_dir"] != DEFAULT_ROLES["adr_dir"]
        or roles["adr_index"] != DEFAULT_ROLES["adr_index"]
    )
    if custom_layout:
        if not missing:
            report.ok(
                f"Custom ADR index covers all {len(sources)} Markdown decision files"
            )
        report.warn(
            "Custom ADR naming and lifecycle require semantic review; deterministic checks cover only index and link integrity"
        )
        return
    if check_adr_lifecycle(root, adr_dir, sources, report) and not missing:
        report.ok(f"ADR index covers all {len(sources)} decision files")
