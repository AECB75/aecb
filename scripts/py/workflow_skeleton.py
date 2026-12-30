#!/usr/bin/env python3
"""
Esqueleto común de workflows (workflow_skeleton.py): skills, comandos y agentes.

Secciones comunes, en este orden y antes de cualquier otra (RF-05):
``Cuándo usarlo``, ``Uso``, ``Qué hacer``, ``Reglas`` y ``Paridad``. La sección
``Paridad`` nombra el equivalente en el otro plugin o declara la asimetría (RF-06).

- Workflows propios de aecb (``OWN_WORKFLOWS``): esqueleto exacto, en español y en orden.
- Heredados de ECC: las cinco secciones también son obligatorias (FAIL desde #97), pero
  se aceptan sus nombres en inglés y sus equivalentes (P-01) en cualquier orden.

Uso::

    python workflow_skeleton.py [--repo <raíz>] [--json]

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys
from collections.abc import Iterator, Sequence

ENCODING = "utf-8"
SECTION_WHEN = "Cuándo usarlo"
SECTIONS: tuple[str, ...] = (SECTION_WHEN, "Uso", "Qué hacer", "Reglas", "Paridad")
SECTION_PARITY = SECTIONS[-1]
LEVEL_FAIL = "FAIL"
LEVEL_WARN = "WARN"
SECTION_GOTCHAS = "Gotchas"
OPTIONAL_SECTIONS: tuple[str, ...] = (SECTION_GOTCHAS,)
OPTIONAL_ALIASES: dict[str, tuple[str, ...]] = {
    SECTION_GOTCHAS: ("Common Pitfalls", "Known Issues", "Trampas conocidas"),
}
GOTCHAS_RECOMMENDATION = f"sección opcional recomendada ausente: '## {SECTION_GOTCHAS}'"

# Nombres equivalentes: "Cuándo usarla" en las propias y los de ECC en las heredadas.
ALIASES: dict[str, tuple[str, ...]] = {
    SECTION_WHEN: ("Cuándo usarla", "When to Use", "When to Activate", "When Activated", "Trigger"),
    "Uso": ("Usage", "How to Use", "Examples", "Example", "Quick Reference", "Commands", "Arguments"),
    "Qué hacer": ("What to Do", "Process", "Workflow", "How It Works", "Steps", "Core Responsibilities",
                  "Review Workflow", "Resolution Workflow", "Audit Workflow", "Core Workflow", "Step 1"),
    "Reglas": ("Rules", "Guardrails", "Non-Negotiable Rules", "Key Principles", "Anti-Patterns", "Best Practices",
               "Core Principles", "Pitfalls", "Quality Checklist", "Review Checklist", "Approval Criteria",
               "Stop Conditions", "Prompt Defense Baseline", "Scope Boundaries"),
    "Paridad": ("Parity",),
}

OWN_ALIASES: dict[str, tuple[str, ...]] = {SECTION_WHEN: ("Cuándo usarla",)}

SKILL_GLOB = "*/SKILL.md"

# Workflows propios de aecb: deben cumplir el esqueleto exacto (en español y en orden).
OWN_WORKFLOWS = frozenset({
    "aecb-agy/skills/aecb-doctor", "aecb-llm/skills/aecb-llm",
    "aecb-secdev/skills/secdev-requirements-risk", "aecb-secdev/skills/secdev-appsec-controls",
    "aecb-secdev/skills/secdev-code-dast-triage", "aecb-secdev/skills/secdev-supply-chain-ops",
    "aecb-secdev/skills/secdev-privacy-logging", "aecb-secdev/skills/secdev-qa-release-gate",
    "aecb-secdev/agents/secdev-appsec-reviewer", "aecb-secdev/agents/secdev-privacy-architect",
    "aecb-secdev/agents/secdev-qa-evaluator", "aecb-secdev/agents/secdev-quarantine-reader",
    "aecb-secdev/commands/secdev-check", "aecb-secdev/commands/secdev-triage", "aecb-secdev/commands/secdev-gate",
    "aecb-factory/skills/factory-pipeline-ci", "aecb-factory/skills/factory-promote-calver",
    "aecb-factory/skills/factory-deploy-and-llm-gate", "aecb-factory/skills/factory-e2e-orchestrator",
    "aecb-factory/skills/agent-worktrees", "aecb-factory/skills/shared-backlog",
    "aecb-factory/skills/engineering-lifecycle", "aecb-factory/skills/todo-lifecycle",
    "aecb-factory/skills/stitch-loop", "aecb-factory/skills/pr-steward",
    "aecb-factory/agents/factory-pipeline-reviewer", "aecb-factory/agents/factory-release-evaluator",
    "aecb-factory/commands/factory-check", "aecb-factory/commands/factory-promote", "aecb-factory/commands/factory-gate",
    "aecb-factory/commands/aecb-todo", "aecb-factory/commands/aecb-worktree",
    "aecb-factory/commands/epic-claim", "aecb-factory/commands/epic-close",
    "aecb-factory/commands/epic-decompose", "aecb-factory/commands/epic-sync",
    "aecb-factory/commands/pr-steward",
    "skills/gemini-deep-ops", "skills/stitch-loop-optimize", "skills/design-md", "skills/enhance-prompt",
    "commands/aecb-doctor", "aecb-llm/commands/aecb-llm",
    "agents/lifecycle-coordinator", "agents/quarantine-reader", "agents/todo-archiver",
})


@dataclass(frozen=True)
class Finding:
    key: str
    level: str
    problems: tuple[str, ...]


def headings(text: str) -> list[str]:
    """Títulos ``##`` fuera de bloques de código."""
    titles: list[str] = []
    fenced = False
    for line in text.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        elif not fenced and line.startswith("## "):
            titles.append(re.sub(r"^\d+\.\s*", "", line[3:].strip()))
    return titles


def _canonical(title: str, own: bool) -> str | None:
    for section in SECTIONS:
        names = (section, *OWN_ALIASES.get(section, ())) if own else (section, *ALIASES[section])
        if any(title.lower().startswith(n.lower()) for n in names):
            return section
    return None


def _parity_body(text: str) -> str:
    match = re.search(r"^## (?:Paridad|Parity)\b[^\n]*\n(?P<body>.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    return match.group("body").strip() if match else ""


def check_text(text: str, own: bool) -> list[str]:
    """Problemas de esqueleto de un workflow."""
    mapped = [_canonical(t, own) for t in headings(text)]
    present = [m for m in mapped if m]
    problems = [f"falta '{s}'" for s in SECTIONS if s not in present]
    if not own:
        return problems
    leading = mapped[: len(SECTIONS)]
    if not problems and leading != list(SECTIONS):
        problems.append("las secciones comunes deben ir primero y en orden: " + ", ".join(SECTIONS))
    if SECTION_PARITY in present and not re.search(r"`[^`]+`|asimetr", _parity_body(text), re.IGNORECASE):
        problems.append("'Paridad' debe nombrar el equivalente (`...`) o declarar la asimetría")
    return problems


def _addon_dirs(repo_root: Path) -> tuple[str, ...]:
    if not (repo_root / "harnesses.json").is_file():
        return ("aecb-llm", "aecb-secdev", "aecb-factory")
    try:
        here = str(Path(__file__).resolve().parent)
        if here not in sys.path:
            sys.path.insert(0, here)
        import harness_registry  # noqa: PLC0415
        return tuple(a.dir for a in harness_registry.load(repo_root).addons.values())
    except (ImportError, ValueError):
        return ("aecb-llm", "aecb-secdev", "aecb-factory")


def workflow_files(repo_root: Path) -> Iterator[tuple[str, Path]]:
    """(clave, ruta) de las skills, agentes y comandos fuente (incluidos addons, sin espejos)."""
    for path in sorted((repo_root / "skills").glob(SKILL_GLOB)):
        yield f"skills/{path.parent.name}", path
    for path in sorted((repo_root / "aecb-agy" / "skills").glob(SKILL_GLOB)):
        yield f"aecb-agy/skills/{path.parent.name}", path
    for path in sorted((repo_root / "agents").glob("*.md")):
        yield f"agents/{path.stem}", path
    for path in sorted((repo_root / "aecb-cc" / "commands").glob("*.md")):
        yield f"commands/{path.stem}", path
    for addon_dir in _addon_dirs(repo_root):
        base = repo_root / addon_dir
        for path in sorted((base / "skills").glob(SKILL_GLOB)):
            yield f"{addon_dir}/skills/{path.parent.name}", path
        for path in sorted((base / "agents").glob("*.md")):
            yield f"{addon_dir}/agents/{path.stem}", path
        for path in sorted((base / "commands").glob("*.md")):
            yield f"{addon_dir}/commands/{path.stem}", path


def has_gotchas_section(text: str) -> bool:
    """True si el workflow declara ``## Gotchas`` o uno de sus alias opcionales."""
    names = (SECTION_GOTCHAS, *OPTIONAL_ALIASES[SECTION_GOTCHAS])
    return any(
        title.lower().startswith(name.lower())
        for title in headings(text)
        for name in names
    )


def _is_skill_key(key: str) -> bool:
    return key.startswith("skills/") or "/skills/" in key


def recommended_findings(repo_root: Path) -> list[Finding]:
    """Avisos opcionales no bloqueantes (WARN) para skills sin sección ``## Gotchas``."""
    findings: list[Finding] = []
    for key, path in workflow_files(repo_root):
        if not _is_skill_key(key):
            continue
        text = path.read_text(encoding=ENCODING, errors="replace")
        if not has_gotchas_section(text):
            findings.append(Finding(key, LEVEL_WARN, (GOTCHAS_RECOMMENDATION,)))
    return findings


def audit(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for key, path in workflow_files(repo_root):
        own = key in OWN_WORKFLOWS
        problems = check_text(path.read_text(encoding=ENCODING, errors="replace"), own)
        if problems:
            findings.append(Finding(key, LEVEL_FAIL, tuple(problems)))
    return findings


def summary_line(findings: Sequence[Finding]) -> str:
    own = sum(1 for f in findings if f.key in OWN_WORKFLOWS)
    return f"[workflow-skeleton] sin esqueleto común: {len(findings)} (propios: {own}; heredados: {len(findings) - own})"


def _print_findings(items: Sequence[Finding]) -> None:
    for item in items:
        print(f"[{item.level}] {item.key}: {'; '.join(item.problems)}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Esqueleto común de skills, comandos y agentes.")
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--include-recommended",
        action="store_true",
        help="Muestra también avisos opcionales no bloqueantes (p. ej. '## Gotchas' en skills).",
    )
    args = parser.parse_args(argv)
    repo_root = args.repo.resolve()
    findings = audit(repo_root)
    recommended = recommended_findings(repo_root)
    if args.json:
        payload: object = (
            {"findings": [f.__dict__ for f in findings], "recommendations": [f.__dict__ for f in recommended]}
            if args.include_recommended
            else [f.__dict__ for f in findings]
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _print_findings(findings)
        if args.include_recommended:
            _print_findings(recommended)
        print(summary_line(findings))
        print(
            f"[workflow-skeleton] recomendaciones opcionales ('## {SECTION_GOTCHAS}' ausente en skills): "
            f"{len(recommended)}"
        )
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
