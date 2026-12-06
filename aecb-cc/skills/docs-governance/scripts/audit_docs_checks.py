#!/usr/bin/env python3
"""Spine, history, links, TEST-ID, orphan, context, and artifact checks for audit-docs."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from audit_docs_roles import (
    BRANCH_NAME_RE,
    CODE_PATH_RE,
    IGNORED_REFERENCE_MARKERS,
    TEST_ID_RE,
    Report,
    diagnostic,
    event_contents,
    markdown_files,
    read_utf8,
    resolve_target,
    resolve_within_root,
    role_path,
    run_git,
)
from markdown_links import (
    markdown_link_targets,
    normalize_link_target,
    without_fenced_code,
)


def check_markdown_links(root: Path, files: list[Path], report: Report) -> None:
    broken: list[str] = []
    for source in files:
        if "templates" in source.relative_to(root).parts:
            continue
        text = source.read_text(encoding="utf-8")
        for raw in markdown_link_targets(text):
            target = normalize_link_target(raw)
            if target is None:
                continue
            resolved = resolve_target(root, source, target)
            if resolved is None or not resolved.exists():
                broken.append(
                    f"{diagnostic(source.relative_to(root))} -> {diagnostic(target)}"
                )
    if broken:
        for item in sorted(set(broken)):
            report.fail(f"Broken Markdown link: {item}")
    else:
        report.ok("All local Markdown links resolve")


def plausible_code_path(value: str) -> bool:
    if any(marker in value for marker in IGNORED_REFERENCE_MARKERS):
        return False
    if any(character.isspace() for character in value):
        return False
    if value.startswith(("http://", "https://", "$", ".governance/")):
        return False
    if re.fullmatch(r"/[a-z0-9-]+", value):
        return False
    if BRANCH_NAME_RE.fullmatch(value) and not Path(value).suffix:
        return False
    return "/" in value


def plausible_deletion_path(value: str) -> bool:
    if any(marker in value for marker in IGNORED_REFERENCE_MARKERS):
        return False
    if any(character.isspace() for character in value):
        return False
    if value.startswith(("//", "$", ".governance/")):
        return False
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", value):
        return False
    path = Path(value.replace("\\", "/"))
    return (
        value not in {"", ".", ".."}
        and not path.is_absolute()
        and ".." not in path.parts
    )


def check_spine_paths(root: Path, roles: dict[str, str], report: Report) -> None:
    broken: list[str] = []
    for role in (
        "constitution",
        "map",
        "agents",
        "context",
        "contract",
        "tests",
        "regression",
    ):
        source = role_path(root, roles, role)
        if not source.exists():
            continue
        source_text = read_utf8(source, report, f"{role} role")
        if source_text is None:
            continue
        text = without_fenced_code(source_text)
        for value in CODE_PATH_RE.findall(text):
            if not plausible_code_path(value):
                continue
            resolved = resolve_within_root(root, root, value)
            if resolved is None or not resolved.exists():
                broken.append(
                    f"{diagnostic(source.relative_to(root))} -> {diagnostic(value)}"
                )
    if broken:
        for item in sorted(set(broken)):
            report.fail(f"Referenced spine/artifact path does not exist: {item}")
    else:
        report.ok("Referenced paths in spine and optional artifacts exist")


def check_status_resurrection(
    root: Path, roles: dict[str, str], report: Report
) -> None:
    status = role_path(root, roles, "status")
    if not status.exists():
        report.warn("No status artifact; skipping deletion-zone checks")
        return
    text = read_utf8(status, report, "status role")
    if text is None:
        return
    match = re.search(
        r"(?:Deletion Zone|\u5220\u9664\u533a)(?P<body>.*?)(?:\n## |\Z)",
        text,
        re.DOTALL | re.IGNORECASE,
    )
    resurrected: list[str] = []
    if match:
        for value in CODE_PATH_RE.findall(match.group("body")):
            normalized = value.replace("\\", "/")
            if plausible_deletion_path(normalized):
                resolved = resolve_within_root(root, root, normalized)
                if resolved is not None and resolved.exists():
                    resurrected.append(value)
    if resurrected:
        for value in sorted(set(resurrected)):
            report.fail(f"Deletion-zone target has been recreated: {diagnostic(value)}")
    else:
        report.ok("No deletion-zone targets were recreated")


def combined_history_events(
    active_path: Path, archive_path: Path, report: Report
) -> tuple[list[str], Counter[str]] | None:
    active_text = read_utf8(active_path, report, "history role")
    if active_text is None:
        return None
    archive_text = ""
    if archive_path.exists():
        loaded_archive = read_utf8(archive_path, report, "history_archive role")
        if loaded_archive is None:
            return None
        archive_text = loaded_archive
    active_events = event_contents(active_text)
    return active_events, Counter(active_events + event_contents(archive_text))


def previous_history_events(root: Path, roles: dict[str, str]) -> Counter[str] | None:
    head = run_git(root, ["rev-parse", "--verify", "HEAD"])
    if head is None or head.returncode != 0:
        return None
    previous_events: Counter[str] = Counter()
    for relative in (roles["history"], roles["history_archive"]):
        command = run_git(root, ["show", f"HEAD:{relative}"])
        if command is None:
            return None
        if command.returncode == 0:
            previous_events.update(event_contents(command.stdout))
    return previous_events


def check_derived_history_index(root: Path, report: Report) -> None:
    tracked = run_git(
        root,
        ["ls-files", "--error-unmatch", ".governance/project-log.sqlite"],
    )
    if tracked is not None and tracked.returncode == 0:
        report.fail(
            ".governance/project-log.sqlite is a derived index and must not be committed"
        )


def check_log(
    root: Path, roles: dict[str, str], report: Report, threshold: int
) -> None:
    active_path = role_path(root, roles, "history")
    archive_path = role_path(root, roles, "history_archive")
    if not active_path.exists():
        report.warn("No history artifact; skipping append-only integrity checks")
        return
    events = combined_history_events(active_path, archive_path, report)
    if events is None:
        return
    active_events, current_events = events
    previous_events = previous_history_events(root, roles)
    if previous_events is None:
        report.warn(
            "Git history is unavailable; skipping the HEAD append-only comparison and tracked derived-index check"
        )
    else:
        missing = previous_events - current_events
        if missing:
            report.warn(
                f"{sum(missing.values())} working-tree history events differ from HEAD; confirm intentional correction or redaction"
            )
        else:
            report.ok("Active and archived history remain append-only when combined")
    if len(active_events) > threshold:
        report.warn(
            f"Active history has {len(active_events)} events, above {threshold}; review before archiving and rebuilding the SQLite index"
        )
    else:
        report.ok(
            f"Active history has {len(active_events)} events, within the {threshold} threshold"
        )
    if previous_events is not None:
        check_derived_history_index(root, report)


def check_test_ids(
    root: Path, roles: dict[str, str], files: list[Path], report: Report
) -> None:
    tests_file = role_path(root, roles, "tests")
    refs: set[str] = set()
    for path in files:
        parts = path.relative_to(root).parts
        if path == tests_file or any(
            section in parts
            for section in ("templates", "skills", "commands", "agents", "references")
        ):
            continue
        refs.update(
            value.upper()
            for value in TEST_ID_RE.findall(path.read_text(encoding="utf-8"))
        )
    refs.discard("TEST-ID")
    if not refs:
        report.ok("No cross-document TEST-ID references found")
        return
    if not tests_file.exists():
        report.warn(
            f"Found {len(refs)} TEST-ID references but no mapped test registry; review whether they are examples"
        )
        return
    tests_text = read_utf8(tests_file, report, "test registry")
    if tests_text is None:
        return
    defined = {value.upper() for value in TEST_ID_RE.findall(tests_text)}
    missing = refs - defined
    if missing:
        report.fail(
            "TEST-IDs are missing from the test registry: " + ", ".join(sorted(missing))
        )
    else:
        report.ok("All cross-document TEST-IDs resolve to the test registry")


def check_orphans(root: Path, files: list[Path], report: Report) -> None:
    candidates = [
        path
        for path in files
        if "docs" in path.relative_to(root).parts
        and "templates" not in path.relative_to(root).parts
        and path.name != "README.md"
    ]
    all_text = {path: path.read_text(encoding="utf-8") for path in files}
    orphans: list[str] = []
    for candidate in candidates:
        relative = candidate.relative_to(root).as_posix()
        if not any(
            path != candidate and (relative in text or candidate.name in text)
            for path, text in all_text.items()
        ):
            orphans.append(diagnostic(relative))
    if orphans:
        report.warn(
            "Possible orphan documents; review whether to link or archive: "
            + ", ".join(orphans)
        )
    else:
        report.ok("No possible orphan documents found under docs/")


def check_spine(
    root: Path, roles: dict[str, str], report: Report, threshold: int
) -> None:
    report.section("spine")
    for role in ("constitution", "map", "status", "history", "agents"):
        name = roles[role]
        if role_path(root, roles, role).exists():
            report.ok(f"{diagnostic(name)} exists ({role})")
        else:
            report.warn(
                f"{diagnostic(name)} is missing ({role}); this may be valid under progressive adoption"
            )
    check_spine_paths(root, roles, report)
    check_status_resurrection(root, roles, report)
    check_log(root, roles, report, threshold)


def check_context(root: Path, roles: dict[str, str], report: Report) -> None:
    report.section("context")
    context = role_path(root, roles, "context")
    if not context.exists():
        report.warn(
            "No context artifact; do not create an empty shell without stable domain language"
        )
        return
    report.ok(
        "Context artifact exists; terminology boundaries and code consistency require semantic review"
    )


def check_artifacts(root: Path, roles: dict[str, str], report: Report) -> None:
    report.section("artifacts")
    for role in ("contract", "tests", "regression"):
        if not role_path(root, roles, role).exists():
            report.warn(
                f"{diagnostic(roles[role])} is missing ({role}); this may be valid under progressive adoption"
            )
    files = markdown_files(root, report)
    check_markdown_links(root, files, report)
    check_test_ids(root, roles, files, report)
    check_orphans(root, files, report)
