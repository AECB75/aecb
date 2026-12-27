#!/usr/bin/env python3
"""Registro curado de comandos, descubrimiento y ayuda agrupada para aecb.py.

Solo stdlib. Se espeja en aecb-cc/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
import difflib
import os
from pathlib import Path
from collections.abc import Sequence

import harness_registry

ENCODING = "utf-8"
LAUNCHER_NAME = "aecb.py"
MAX_SUGGESTIONS = 3
SUGGESTION_CUTOFF = 0.6
HOOK_PREFIX = "hook-"
DirArg = Path | Sequence[Path] | None
SCRIPTS_SUBPATH = Path("scripts") / "py"
PACKAGED_CC_SUBDIR = "aecb_cc"

CAT_DIAGNOSTICS = "Diagnostics"
CAT_LIFECYCLE = "Lifecycle"
CAT_QUALITY = "Quality"
CAT_SECURITY = "Security"
CAT_SYNC = "Sync"
CAT_HARNESS = "Harness"
CAT_ADDONS = "Addons"
CAT_OTHER = "Other"
CAT_INTERNAL = "Internal"

CATEGORY_ORDER: tuple[str, ...] = (
    CAT_DIAGNOSTICS,
    CAT_LIFECYCLE,
    CAT_QUALITY,
    CAT_SECURITY,
    CAT_SYNC,
    CAT_HARNESS,
    CAT_ADDONS,
    CAT_OTHER,
    CAT_INTERNAL,
)

# Curated registry mapping user-facing commands to (category, concise description).
COMMAND_REGISTRY: dict[str, tuple[str, str]] = {
    # Diagnostics
    "aecb-doctor": (CAT_DIAGNOSTICS, "Run unified installation and workspace health checks across harnesses"),
    "doctor-agy": (CAT_DIAGNOSTICS, "Diagnose Antigravity / Gemini harness installation"),
    "doctor-claude": (CAT_DIAGNOSTICS, "Diagnose Claude Code (aecb-cc) harness installation"),
    "live-status": (CAT_DIAGNOSTICS, "Show live session status, catalog, and telemetry summary"),
    "next-steps": (CAT_DIAGNOSTICS, "Summarize current diff and recommended next actions"),
    "runtime-probe": (CAT_DIAGNOSTICS, "Run runtime observability and environment probe"),
    "stack-detect": (CAT_DIAGNOSTICS, "Detect repository technology stacks deterministically"),
    "env-issue-report": (CAT_DIAGNOSTICS, "Record structured environment issues in .agents/env-issues.jsonl"),
    # Lifecycle
    "new-lifecycle-task": (CAT_LIFECYCLE, "Scaffold task artifacts (IDEAS, REQ, PLAN, TODO, DOCS, REVIEW)"),
    "complete-task-pr": (CAT_LIFECYCLE, "Run pre-PR review, quality gate, commit, push, and PR creation"),
    "pr-steward": (CAT_LIFECYCLE, "Run local post-PR monitoring, checks, and remediation"),
    "backlog": (CAT_LIFECYCLE, "Manage shared agent backlog across harnesses"),
    "sync-ideas-todo": (CAT_LIFECYCLE, "Ingest approved ideas from IDEAS.md into TODO.md"),
    "archive-todo": (CAT_LIFECYCLE, "Archive completed [x] tasks from TODO.md to done/"),
    "validate-branch": (CAT_LIFECYCLE, "Validate Git branch name against <type>/<project>/<name>"),
    "format-commit": (CAT_LIFECYCLE, "Validate and generate standardized commit messages"),
    "git-flow-helper": (CAT_LIFECYCLE, "Assist with Git lifecycle and multi-tier promotion"),
    "generate-postmortem": (CAT_LIFECYCLE, "Generate 5W post-mortem report for fix/* branches"),
    "agent-worktree": (CAT_LIFECYCLE, "Manage per-agent isolated Git worktrees"),
    "feature-list": (CAT_LIFECYCLE, "Manage verifiable feature manifest"),
    "task-graph": (CAT_LIFECYCLE, "Execute declarative multi-agent task DAG"),
    # Quality
    "ci-local": (CAT_QUALITY, "Run the local quality gate (tests, lint, Sonar, security, parity)"),
    "markdown-lint": (CAT_QUALITY, "Lint and auto-format Markdown documentation"),
    "sonar-audit": (CAT_QUALITY, "Run static SonarQube quality gate checks"),
    "workspace-audit": (CAT_QUALITY, "Audit workspace hygiene and context token budget"),
    "map-docs": (CAT_QUALITY, "Audit documentation links and .governance/docs-map.json"),
    "doc-templates": (CAT_QUALITY, "Validate document template skeletons"),
    "language-purity": (CAT_QUALITY, "Verify 100% pure Python repository constraint"),
    "arch-fitness": (CAT_QUALITY, "Run architecture fitness gate by stack profile"),
    "codemod-gate": (CAT_QUALITY, "Run deterministic LSP diagnostics and codemod checks"),
    "mutation-gate": (CAT_QUALITY, "Run optional mutation testing gate by profile"),
    "prompt-audit": (CAT_QUALITY, "Audit prompt and skill quality"),
    "audit-eval": (CAT_QUALITY, "Run reproducible audit evaluation suite"),
    "drift-gc": (CAT_QUALITY, "Sweep for repository drift without mutating code"),
    "mods-check": (CAT_QUALITY, "Validate TypeScript mods governance"),
    # Security
    "security-audit": (CAT_SECURITY, "Run static security and secrets audit (OWASP / NIST)"),
    "supply-chain-audit": (CAT_SECURITY, "Audit dependency and supply-chain risks"),
    "sast-adapters": (CAT_SECURITY, "Run delegated OSS SAST tools with unified output"),
    "security-governance": (CAT_SECURITY, "Check repository security governance controls"),
    "security-md": (CAT_SECURITY, "Validate SECURITY.md as code"),
    "security-policy": (CAT_SECURITY, "Inspect and validate security policy configuration"),
    "security-events": (CAT_SECURITY, "Query and record structured security events"),
    # Sync
    "aecb-sync": (CAT_SYNC, "Synchronize aecb plugins and stack profiles to target harness"),
    "sync-harness": (CAT_SYNC, "Synchronize root sources to sibling harness mirrors"),
    "audit-plugin-parity": (CAT_SYNC, "Audit 1-to-1 parity between Antigravity and Claude harnesses"),
    "gh-projects-sync": (CAT_SYNC, "Synchronize local backlog with GitHub Projects v2"),
    "sync-labels": (CAT_SYNC, "Synchronize repository GitHub labels"),
    "install-git-hooks": (CAT_SYNC, "Install cross-platform aecb Git hooks"),
    # Harness
    "aecb-config": (CAT_HARNESS, "Inspect and manage 3-layer aecb configuration"),
    "aecb-ui": (CAT_HARNESS, "Toggle statusline, notifications, and ccusage UI settings"),
    "aecb-statusline": (CAT_HARNESS, "Render statusline for Claude Code and Antigravity"),
    "aecb-notify": (CAT_HARNESS, "Send desktop notifications from aecb workflows"),
    "workflow-mode": (CAT_HARNESS, "Inspect effective workflow mode (manual / auto)"),
    "self-improve": (CAT_HARNESS, "Run self-discovery, evaluation, and pattern promotion"),
    "instinct-manager": (CAT_HARNESS, "Manage two-tier project and global instincts"),
    "skill-router": (CAT_HARNESS, "Route tasks to skills, agents, hooks, and local LLM"),
    "harness-audit": (CAT_HARNESS, "Audit harness design, guardrails, and environment signals"),
    "autonomous-loop": (CAT_HARNESS, "Run bounded autonomous task execution loop"),
    "session-init": (CAT_HARNESS, "Initialize agent session contract"),
    "session-gate": (CAT_HARNESS, "Run anti-premature-victory gate and handoff check"),
    "gemini-deep-ops": (CAT_HARNESS, "Analyze large logs and draft postmortems with the local model"),
    "launch-task-session": (CAT_HARNESS, "Launch a new Antigravity session for a backlog task"),
    # Addons (aecb-factory)
    "factory-core-bridge": (CAT_ADDONS, "Detect installed aecb core modules for aecb-factory"),
    "factory-promote": (CAT_ADDONS, "Promote tested commit atomically by fast-forward"),
    "factory-calver": (CAT_ADDONS, "Compute and validate forward-only CalVer tags (vYYYY.MM.DD.N)"),
    "factory-deploy-gate": (CAT_ADDONS, "Run post-deploy UI/endpoint card gate without averaging"),
    "factory-llm-audit": (CAT_ADDONS, "Audit untrusted LLM pipeline drafts for leaks and citations"),
    "factory-pipeline-scaffold": (CAT_ADDONS, "Scaffold and validate Woodpecker CI/CD templates ($0)"),
}

# Internal hooks and low-level plumbing hidden from default help (shown via --all).
INTERNAL_COMMANDS = frozenset({
    "aecb-ccusage",
    "aecb-llm-private-guard",
    "bookmarks",
    "consumer-refs",
    "docs-map",
    "execute-sweep",
    "harness-registry",
    "hook-config-change",
    "hook-manifest-guard",
    "hook-post-write",
    "hook-pretool",
    "hook-safety",
    "install-manifest",
    "optimize-catalog-tokens",
    "repo-profiles",
    "self-improve-promote",
    "session-token-monitor",
    "skill-promotion",
    "stack-profiles",
    "workflow-skeleton",
})


@dataclass(frozen=True)
class CommandEntry:
    """Metadata for a discovered CLI command."""

    name: str
    path: Path
    category: str
    description: str
    internal: bool


def _load_registry(root: Path) -> harness_registry.Registry | None:
    if not (root / harness_registry.REGISTRY_FILE).is_file():
        return None
    try:
        return harness_registry.load(root)
    except ValueError:
        return None


def default_harness_dirs(py_dir: Path, repo_root: Path | None = None) -> tuple[Path, ...]:
    """``<harness.dir>/scripts/py`` de cada harness de harnesses.json, o el paquete ``aecb_cc`` instalado."""
    root = py_dir.parent.parent if repo_root is None else repo_root
    registry = _load_registry(root)
    if registry is None:
        return (py_dir / PACKAGED_CC_SUBDIR,)
    dirs = (harness.root(root) / SCRIPTS_SUBPATH for harness in registry.harnesses.values())
    return tuple(path for path in dirs if path.resolve() != py_dir.resolve())


def default_addon_dirs(py_dir: Path, repo_root: Path | None = None) -> tuple[Path, ...]:
    root = py_dir.parent.parent if repo_root is None else repo_root
    registry = _load_registry(root)
    return tuple(addon.root(root) / SCRIPTS_SUBPATH for addon in registry.addons.values()) if registry else ()


def search_dirs(
    py_dir: Path,
    harness_dirs: DirArg = None,
    addon_dirs: Sequence[Path] | None = None,
    *,
    repo_root: Path | None = None,
) -> list[tuple[Path, bool]]:
    """Carpetas donde buscar comandos, en orden de prioridad, con la marca ``es_addon``."""
    if harness_dirs is None:
        harness_dirs = default_harness_dirs(py_dir, repo_root)
    elif isinstance(harness_dirs, Path):
        harness_dirs = (harness_dirs,)
    if addon_dirs is None:
        addon_dirs = default_addon_dirs(py_dir, repo_root)
    return [(py_dir, False), *((path, False) for path in harness_dirs), *((path, True) for path in addon_dirs)]


def subprocess_env(script: Path, py_dir: Path) -> dict[str, str] | None:
    """Entorno con ``py_dir`` en ``PYTHONPATH`` para los scripts que viven fuera del núcleo."""
    if script.parent == py_dir:
        return None
    paths = [str(py_dir), os.environ.get("PYTHONPATH", "")]
    return {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, paths))}


def is_internal(name: str) -> bool:
    return name.startswith(HOOK_PREFIX) or name in INTERNAL_COMMANDS


def extract_docstring_summary(path: Path) -> str:
    """Devuelve la primera línea no vacía del docstring del módulo, o cadena vacía."""
    try:
        source = path.read_text(encoding=ENCODING)
        tree = ast.parse(source)
    except (OSError, SyntaxError):
        return ""
    doc = ast.get_docstring(tree)
    if not doc:
        return ""
    for line in doc.splitlines():
        cleaned = line.strip()
        if cleaned:
            return cleaned
    return ""


def _scan_dir(directory: Path) -> list[tuple[str, Path]]:
    if not directory.is_dir():
        return []
    found: list[tuple[str, Path]] = []
    for path in sorted(directory.glob("*.py")):
        if path.name == LAUNCHER_NAME:
            continue
        try:
            text = path.read_text(encoding=ENCODING)
        except OSError:
            continue
        if "__main__" in text:
            found.append((path.stem.replace("_", "-"), path))
    return found


def _build_entry(name: str, path: Path, is_addon: bool) -> CommandEntry:
    if is_addon:
        reg = COMMAND_REGISTRY.get(name)
        desc = reg[1] if reg else extract_docstring_summary(path)
        return CommandEntry(name=name, path=path, category=CAT_ADDONS, description=desc, internal=False)
    if is_internal(name):
        desc = extract_docstring_summary(path)
        return CommandEntry(name=name, path=path, category=CAT_INTERNAL, description=desc, internal=True)
    reg = COMMAND_REGISTRY.get(name)
    if reg is not None:
        return CommandEntry(name=name, path=path, category=reg[0], description=reg[1], internal=False)
    return CommandEntry(
        name=name,
        path=path,
        category=CAT_OTHER,
        description=extract_docstring_summary(path),
        internal=False,
    )


def discover_commands(
    py_dir: Path,
    harness_dirs: DirArg = None,
    addon_dirs: Sequence[Path] | None = None,
    *,
    repo_root: Path | None = None,
) -> list[CommandEntry]:
    """Descubre los comandos ejecutables del núcleo, los harnesses y los addons."""
    seen: set[str] = set()
    entries: list[CommandEntry] = []
    for directory, is_addon in search_dirs(py_dir, harness_dirs, addon_dirs, repo_root=repo_root):
        for name, path in _scan_dir(directory):
            if name in seen:
                continue
            seen.add(name)
            entries.append(_build_entry(name, path, is_addon))
    return sorted(entries, key=lambda item: item.name)


def suggest_commands(
    command: str,
    candidates: Sequence[str],
    *,
    limit: int = MAX_SUGGESTIONS,
) -> list[str]:
    """Devuelve hasta ``limit`` comandos parecidos usando ``difflib.get_close_matches``."""
    return difflib.get_close_matches(command, list(candidates), n=limit, cutoff=SUGGESTION_CUTOFF)


def format_help(entries: Sequence[CommandEntry], *, show_all: bool = False) -> str:
    """Formatea la ayuda agrupada por categoría con descripciones breves."""
    visible = list(entries) if show_all else [entry for entry in entries if not entry.internal]
    grouped: dict[str, list[CommandEntry]] = {}
    for entry in visible:
        grouped.setdefault(entry.category, []).append(entry)

    width = max((len(entry.name) for entry in visible), default=16) + 2
    lines: list[str] = ["Uso: aecb <comando> [args]   (ej. aecb complete-task-pr --review-only)"]
    for category in CATEGORY_ORDER:
        items = grouped.get(category)
        if not items:
            continue
        lines.append(f"\n{category}:")
        for entry in items:
            if entry.description:
                lines.append(f"  {entry.name:<{width}}{entry.description}")
            else:
                lines.append(f"  {entry.name}")
    if not show_all:
        lines.append("\nUsa 'aecb help --all' para ver todos los comandos, incluidos hooks y scripts internos.")
    return "\n".join(lines)
