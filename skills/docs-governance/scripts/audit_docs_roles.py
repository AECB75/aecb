#!/usr/bin/env python3
"""Role loading, path resolution, and markdown discovery helpers for audit-docs."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

DEFAULT_ROLES = {
    "constitution": "CLAUDE.md",
    "map": "CLAUDE_MAP.md",
    "status": "PROJECT_STATUS.md",
    "history": "PROJECT_LOG.md",
    "history_archive": "PROJECT_LOG.archive.md",
    "agents": "AGENTS.md",
    "context": "CONTEXT.md",
    "contract": "CONTRACT.md",
    "tests": "TESTS.md",
    "regression": "REGRESSION.md",
    "adr_dir": "docs/adr",
    "adr_index": "docs/adr/README.md",
}
ENTRY_RE = re.compile(
    r"^## \[(?P<date>\d{4}-\d{2}-\d{2})\]\s+(?P<type>[^|\n]+?)\s*\|\s*(?P<summary>[^\n]+)$",
    re.MULTILINE,
)
CODE_PATH_RE = re.compile(r"`([^`\n]+)`")
TEST_ID_RE = re.compile(r"\bTEST-[A-Z0-9][A-Z0-9-]*\b")
ADR_TARGET_RE = re.compile(r"\b(?:ADR-)?\d{3,4}-[a-z0-9-]+\.md\b", re.IGNORECASE)
ADR_INLINE_SUCCESSOR_RE = re.compile(
    r"(?im)^(?:[-*]\s+)?(?:\*\*(?:status|状态)\*\*|(?:status|状态))\s*[:：]\s*`?superseded`?\s+by\s+(ADR-\d{3,4})\s*$"
)
IGNORED_DIRS = {".git", ".governance", ".venv", "node_modules", "vendor", "__pycache__"}
IGNORED_REFERENCE_MARKERS = ("*", "{", "}", "<", ">", "…", "...")
# Worktrees temporales de agentes (Claude Code): copias del repo, no documentación propia.
IGNORED_DIR_PREFIXES = ((".claude", "worktrees"),)
# Nombres de rama `<type>/<project>/<name>` citados en el texto (no son rutas).
BRANCH_NAME_RE = re.compile(
    r"(?:feat|fix|refactor|infra|chore|docs|test|ci|perf|build|style)/[a-z0-9-]+/[a-z0-9._-]+"
)
GIT_TIMEOUT_SECONDS = 5
INVALID_ROLE_PREFIX = ".governance/invalid-role"


class Report:
    def __init__(self) -> None:
        self.failures = 0

    def section(self, title: str) -> None:
        print(f"\n[{title}]")

    def ok(self, message: str) -> None:
        print(f"  ✓ {message}")

    def warn(self, message: str) -> None:
        print(f"  WARN: {message}")

    def fail(self, message: str) -> None:
        self.failures += 1
        print(f"  ✗ {message}")


def diagnostic(value: object) -> str:
    return repr(str(value))


def resolved_within_root(root: Path, path: Path) -> Path | None:
    try:
        norm = Path(os.path.normpath(str(path)))
    except (OSError, ValueError, RuntimeError):
        return None
    repo_root = Path(os.path.normpath(str(root.parent if root.name in ("doc", "docs") else root)))
    if repo_root == norm or repo_root in norm.parents:
        return norm
    try:
        candidate = path.resolve()
        if repo_root == candidate or repo_root in candidate.parents:
            return candidate
    except (OSError, ValueError, RuntimeError):
        return None
    return None


def read_utf8(path: Path, report: Report, label: str) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        report.fail(f"Cannot read {label} as a UTF-8 regular file: {diagnostic(path)}")
        return None


def load_custom_roles(root: Path, report: Report) -> tuple[dict[object, object], bool]:
    mapping_path = root / ".governance" / "docs-map.json"
    mapping_present = mapping_path.exists() or mapping_path.is_symlink()
    mapping_source = (
        resolved_within_root(root, mapping_path) if mapping_present else None
    )
    if mapping_present and (mapping_source is None or not mapping_source.is_file()):
        report.fail(
            ".governance/docs-map.json must be a repository-contained regular file"
        )
        return {}, False
    if mapping_source is None:
        return {}, False
    try:
        loaded = json.loads(mapping_source.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        report.fail(f"Cannot read .governance/docs-map.json: {diagnostic(exc)}")
        return {}, False
    if not isinstance(loaded, dict):
        report.fail(".governance/docs-map.json must be a role-to-relative-path object")
        return {}, False
    return loaded, True


def _validate_custom_paths_map(root: Path, paths_obj: object, report: Report) -> None:
    if not isinstance(paths_obj, dict):
        report.fail(f"Invalid documentation 'paths' section: {diagnostic(paths_obj)}")
        return
    for key, val in paths_obj.items():
        if not isinstance(key, str) or not isinstance(val, str) or not val.strip():
            report.fail(f"Invalid documentation path entry: {diagnostic(key)} -> {diagnostic(val)}")
            continue
        if Path(val).is_absolute():
            report.fail(f"Documentation path mapping must be repository-relative: {diagnostic(key)} -> {diagnostic(val)}")
            continue
        if resolved_within_root(root, root / val) is None:
            report.fail(f"Documentation path mapping escapes project root: {diagnostic(key)} -> {diagnostic(val)}")
            continue
        if not (root / val).exists():
            report.fail(f"Mapped documentation path does not exist: {diagnostic(key)} -> {diagnostic(val)}")


def apply_custom_roles(
    root: Path,
    roles: dict[str, str],
    custom: dict[object, object],
    report: Report,
) -> None:
    for role, value in custom.items():
        if role == "schema_version":
            if not isinstance(value, int) or value not in (1, 2):
                report.fail(f"Invalid documentation schema_version: {diagnostic(value)}")
            continue
        if role == "paths":
            _validate_custom_paths_map(root, value, report)
            continue
        if role not in roles or not isinstance(value, str) or not value.strip():
            report.fail(
                f"Invalid documentation role mapping: {diagnostic(role)} -> {diagnostic(value)}"
            )
            continue
        if Path(value).is_absolute():
            report.fail(
                "Documentation role mapping must be repository-relative: "
                f"{diagnostic(role)} -> {diagnostic(value)}"
            )
            continue
        if resolved_within_root(root, root / value) is None:
            report.fail(
                "Documentation role mapping escapes the project root: "
                f"{diagnostic(role)} -> {diagnostic(value)}"
            )
            continue
        if not (root / value).exists():
            report.fail(
                "Mapped documentation source does not exist: "
                f"{diagnostic(role)} -> {diagnostic(value)}"
            )
            continue
        roles[role] = value


def validate_role_targets(root: Path, roles: dict[str, str], report: Report) -> None:
    for role, value in tuple(roles.items()):
        resolved = resolved_within_root(root, root / value)
        if resolved is None:
            report.fail(
                "Documentation role resolves outside the project root: "
                f"{diagnostic(role)} -> {diagnostic(value)}"
            )
            roles[role] = f"{INVALID_ROLE_PREFIX}/{role}"
            continue
        if resolved.exists() and role == "adr_dir" and not resolved.is_dir():
            report.fail(
                "Documentation directory role maps to a non-directory: "
                f"{diagnostic(role)} -> {diagnostic(value)}"
            )
            roles[role] = f"{INVALID_ROLE_PREFIX}/{role}"
        elif resolved.exists() and role != "adr_dir" and not resolved.is_file():
            report.fail(
                "Documentation file role maps to a non-file: "
                f"{diagnostic(role)} -> {diagnostic(value)}"
            )
            roles[role] = f"{INVALID_ROLE_PREFIX}/{role}"


def load_roles(root: Path, report: Report) -> dict[str, str]:
    roles = dict(DEFAULT_ROLES)
    custom, mapping_loaded = load_custom_roles(root, report)
    apply_custom_roles(root, roles, custom, report)
    validate_role_targets(root, roles, report)
    if mapping_loaded:
        report.ok(
            "Loaded custom documentation role mapping from .governance/docs-map.json"
        )
    return roles


def role_path(root: Path, roles: dict[str, str], role: str) -> Path:
    return root / roles[role]


def is_ignored_markdown(relative: Path) -> bool:
    parts = relative.parts
    if any(part in IGNORED_DIRS for part in parts):
        return True
    return any(parts[: len(prefix)] == prefix for prefix in IGNORED_DIR_PREFIXES)


def markdown_files(root: Path, report: Report) -> list[Path]:
    result: list[Path] = []
    for path in root.rglob("*.md"):
        relative = path.relative_to(root)
        if is_ignored_markdown(relative):
            continue
        resolved = resolved_within_root(root, path)
        if resolved is None:
            report.fail(
                "Markdown source resolves outside the project root: "
                f"{diagnostic(relative)}"
            )
            continue
        if not resolved.is_file():
            report.fail(
                f"Markdown source is not a regular file: {diagnostic(relative)}"
            )
            continue
        if read_utf8(resolved, report, "Markdown source") is None:
            continue
        result.append(resolved)
    return sorted(set(result))


def event_contents(text: str) -> list[str]:
    matches = list(ENTRY_RE.finditer(text))
    result: list[str] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        result.append(text[match.start() : end].strip())
    return result


def run_git(
    root: Path, arguments: list[str]
) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", *arguments],
            cwd=root,
            text=True,
            capture_output=True,
            check=False,
            timeout=GIT_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def resolve_within_root(root: Path, base: Path, target: str) -> Path | None:
    first_try = base / target
    if first_try.exists() or first_try.is_symlink():
        return resolved_within_root(root, first_try)
    repo_root = root.parent if root.name in ("doc", "docs") else root
    second_try = repo_root / target
    if second_try.exists() or second_try.is_symlink():
        return resolved_within_root(root, second_try)
    return resolved_within_root(root, first_try)


def resolve_target(root: Path, source: Path, target: str) -> Path | None:
    if target.startswith("/"):
        return resolve_within_root(root, root, target.lstrip("/"))
    return resolve_within_root(root, source.parent, target)
