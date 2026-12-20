#!/usr/bin/env python3
"""Catálogo declarativo único de perfiles de stack de aecb (stack_profiles.py).

Sustituye el antiguo parseo regex de ``scripts/sh/aecb-sync.sh`` (ADR-0004).
Define los perfiles ``generic``, ``network-infra``, ``java-spring``, ``angular``,
``go`` y ``python`` con paridad 1-a-1 y validación frente a ``skills/`` y ``agents/``.

Uso:
  python3 scripts/py/stack_profiles.py list
  python3 scripts/py/stack_profiles.py show generic
  python3 scripts/py/stack_profiles.py validate --repo-root .
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sys
from typing import Dict, Mapping, Optional, Sequence, Set, Tuple

CORE_PROFILE = "generic"
PHASE_ALL = "all"
PHASE_STATUS = "status"
RETIRED_PHASES: Tuple[str, ...] = ("infra",)
DIR_SKILLS = "skills"
DIR_AGENTS = "agents"
DIR_ADAPTER_AGY = "aecb-agy"
SKILL_SONAR = "sonarqube-quality-gate"
DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class ProfileSpec:
    """Skills y subagentes (ficheros .md) pertenecientes a un perfil."""

    skills: Tuple[str, ...]
    agents: Tuple[str, ...]


PROFILES: Dict[str, ProfileSpec] = {
    CORE_PROFILE: ProfileSpec(
        skills=(
            "tdd-workflow",
            "search-first",
            "verification-loop",
            "security-review",
            "git-workflow",
            "conventional-commit-review",
            "docs-governance",
            SKILL_SONAR,
            "todo-lifecycle",
            "safety-guard",
            "engineering-lifecycle",
            "shared-backlog",
            "agent-worktrees",
            "agent-self-evaluation",
            "devsecops-verification",
        ),
        agents=(
            "planner.md",
            "architect.md",
            "tdd-guide.md",
            "code-reviewer.md",
            "security-reviewer.md",
            "build-error-resolver.md",
            "silent-failure-hunter.md",
            "refactor-cleaner.md",
            "doc-updater.md",
            "todo-archiver.md",
            "sync-aligner.md",
            "lifecycle-coordinator.md",
            "quarantine-reader.md",
        ),
    ),
    "network-infra": ProfileSpec(
        skills=(
            "docker-patterns",
            "deployment-patterns",
            "kubernetes-patterns",
            "network-config-validation",
            "network-interface-health",
            "safety-guard",
            "sre-reliability",
        ),
        agents=(
            "network-architect.md",
            "network-config-reviewer.md",
            "network-troubleshooter.md",
        ),
    ),
    "java-spring": ProfileSpec(
        skills=(
            "springboot-patterns",
            "springboot-security",
            "springboot-tdd",
            "springboot-verification",
            "java-coding-standards",
            "postgres-patterns",
            "database-migrations",
            "api-design",
            SKILL_SONAR,
        ),
        agents=(
            "java-reviewer.md",
            "java-build-resolver.md",
            "database-reviewer.md",
        ),
    ),
    "angular": ProfileSpec(
        skills=(
            "angular-developer",
            "e2e-testing",
            SKILL_SONAR,
        ),
        agents=(
            "typescript-reviewer.md",
            "e2e-runner.md",
        ),
    ),
    "go": ProfileSpec(
        skills=(
            "golang-patterns",
            "golang-testing",
            "docker-patterns",
            "kubernetes-patterns",
            "postgres-patterns",
            "latency-critical-systems",
            "data-throughput-accelerator",
            "benchmark-optimization-loop",
            SKILL_SONAR,
            "sre-reliability",
        ),
        agents=(
            "go-reviewer.md",
            "go-build-resolver.md",
            "performance-optimizer.md",
            "database-reviewer.md",
        ),
    ),
    "python": ProfileSpec(
        skills=(
            "python-patterns",
            "python-testing",
            "benchmark-optimization-loop",
            SKILL_SONAR,
        ),
        agents=(
            "python-reviewer.md",
            "performance-optimizer.md",
        ),
    ),
}

STACK_PROFILES: Tuple[str, ...] = tuple(name for name in PROFILES if name != CORE_PROFILE)
ALL_PROFILE_NAMES: Tuple[str, ...] = tuple(PROFILES)
CatalogSets = Tuple[Set[str], Set[str]]


def get_profile(name: str) -> Optional[ProfileSpec]:
    """Devuelve el ProfileSpec de ``name`` o ``None`` si no existe."""
    return PROFILES.get(name)


def profiles_as_sets(profiles: Optional[Mapping[str, ProfileSpec]] = None) -> Dict[str, CatalogSets]:
    """Mapa ``{perfil: (set(skills), set(agents))}`` para plan_packs / consumidores."""
    source = PROFILES if profiles is None else profiles
    return {name: (set(spec.skills), set(spec.agents)) for name, spec in source.items()}


def adapter_skills(repo_root: Path, adapter_dir: str = DIR_ADAPTER_AGY) -> Tuple[str, ...]:
    """Skills propias del adaptador (p. ej. ``aecb-agy/skills/``), ordenadas."""
    base = repo_root / adapter_dir / DIR_SKILLS
    if not base.is_dir():
        return ()
    return tuple(sorted(entry.name for entry in base.iterdir() if entry.is_dir()))


def available_catalog(repo_root: Path) -> CatalogSets:
    """Skills y agentes disponibles en la raíz de ``repo_root``."""
    skills_dir = repo_root / DIR_SKILLS
    agents_dir = repo_root / DIR_AGENTS
    skills = {entry.name for entry in skills_dir.iterdir() if entry.is_dir()} if skills_dir.is_dir() else set()
    agents = {entry.name for entry in agents_dir.glob("*.md")} if agents_dir.is_dir() else set()
    return skills, agents


def expected_catalog(
    repo_root: Optional[Path],
    phase: str,
    adapter_dir: str = DIR_ADAPTER_AGY,
    profiles: Optional[Mapping[str, ProfileSpec]] = None,
) -> Optional[Tuple[Tuple[str, ...], Tuple[str, ...]]]:
    """(skills, agentes) que instala ``phase`` en ``repo_root``; ``None`` si se desconoce."""
    if repo_root is None:
        return None
    avail_skills, avail_agents = available_catalog(repo_root)
    extra = adapter_skills(repo_root, adapter_dir)
    if phase == PHASE_ALL:
        return tuple(sorted(avail_skills | set(extra))), tuple(sorted(avail_agents))
    spec = (PROFILES if profiles is None else profiles).get(phase)
    if spec is None:
        return None
    skills = tuple(item for item in spec.skills if item in avail_skills) + tuple(
        item for item in extra if item not in spec.skills
    )
    agents = tuple(item for item in spec.agents if item in avail_agents)
    return skills, agents


def validate_profiles(
    repo_root: Path,
    profiles: Optional[Mapping[str, ProfileSpec]] = None,
) -> Tuple[str, ...]:
    """Valida que cada skill y agente declarado exista en ``skills/`` y ``agents/``."""
    avail_skills, avail_agents = available_catalog(repo_root)
    source = PROFILES if profiles is None else profiles
    errors: list[str] = []
    for name, spec in source.items():
        missing_skills = [skill for skill in spec.skills if skill not in avail_skills]
        missing_agents = [agent for agent in spec.agents if agent not in avail_agents]
        for skill in missing_skills:
            errors.append(f"Perfil '{name}': falta skill '{skill}' en {DIR_SKILLS}/")
        for agent in missing_agents:
            errors.append(f"Perfil '{name}': falta agente '{agent}' en {DIR_AGENTS}/")
    return tuple(errors)


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Catálogo declarativo de perfiles de stack de aecb.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="Lista los perfiles disponibles.")
    p_show = sub.add_parser("show", help="Muestra las skills y agentes de un perfil en JSON.")
    p_show.add_argument("profile", help="Nombre del perfil (generic, go, python...).")
    p_val = sub.add_parser("validate", help="Valida que skills y agentes existan en el repo.")
    p_val.add_argument("--repo-root", type=Path, default=DEFAULT_REPO_ROOT)
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    if args.command == "list":
        for name in ALL_PROFILE_NAMES:
            print(name)
        return 0
    if args.command == "show":
        spec = get_profile(args.profile)
        if spec is None:
            print(f"[ERROR] Perfil desconocido: '{args.profile}'", file=sys.stderr)
            return 2
        print(json.dumps({"profile": args.profile, **asdict(spec)}, indent=2, ensure_ascii=False))
        return 0
    errors = validate_profiles(args.repo_root.resolve())
    if errors:
        for err in errors:
            print(f"[FAIL] {err}", file=sys.stderr)
        return 1
    print(f"[PASS] {len(PROFILES)} perfiles validados frente a {args.repo_root.resolve()}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
