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
import re
import sys
from collections.abc import Mapping, Sequence

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

import aecb_config  # noqa: E402

CORE_PROFILE = "generic"
PHASE_ALL = "all"
PHASE_STATUS = "status"
RETIRED_PHASES: tuple[str, ...] = ("infra",)
DIR_SKILLS = "skills"
DIR_AGENTS = "agents"
DIR_ADAPTER_AGY = "aecb-agy"
SKILL_SONAR = "sonarqube-quality-gate"
STITCH_SKILLS: tuple[str, ...] = ("stitch-loop", "stitch-loop-optimize")
DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[2]
RELEVANCE_MAX_TOPIC = 64
RELEVANCE_MAX_FILES_READ = 10
RELEVANCE_MAX_MANIFEST_DEPS = 10
RELEVANCE_MAX_VALUE = 256
_SPRING_BOOT_PATTERN = r"org\.springframework\.boot"
_K_TOPIC = "topic"
_K_SIGNALS = "signals"
_K_FILES_READ = "filesRead"
_K_MANIFEST_DEPS = "manifestDeps"
_K_FILE = "file"
_K_PATTERN = "pattern"


@dataclass(frozen=True)
class ProfileSpec:
    """Skills y subagentes (ficheros .md) pertenecientes a un perfil."""

    skills: tuple[str, ...]
    agents: tuple[str, ...]


PROFILES: dict[str, ProfileSpec] = {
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
            *STITCH_SKILLS,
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
            *STITCH_SKILLS,
            "design-md",
            "enhance-prompt",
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

# Señales de relevancia del marketplace de Claude Code alineadas con stack_detect.MARKERS.
PACK_RELEVANCE: dict[str, dict[str, object]] = {
    "network-infra": {
        _K_TOPIC: "Docker, Kubernetes, and infrastructure",
        _K_SIGNALS: {
            _K_FILES_READ: [
                "**/Dockerfile",
                "**/Containerfile",
                "**/docker-compose.y*ml",
                "**/compose.y*ml",
                "**/Chart.yaml",
                "**/kustomization.y*ml",
                "**/*.tf",
            ],
            _K_MANIFEST_DEPS: [
                {_K_FILE: r"(?:^|[/\\])(?:docker-compose|compose)\.ya?ml$", _K_PATTERN: r"(?:^|\n)\s*services\s*:"},
                {_K_FILE: r"(?:^|[/\\])Chart\.yaml$", _K_PATTERN: r"(?:^|\n)apiVersion\s*:"},
                {_K_FILE: r"(?:^|[/\\])kustomization\.ya?ml$", _K_PATTERN: r"(?:^|\n)kind\s*:\s*Kustomization\b"},
            ],
        },
    },
    "java-spring": {
        _K_TOPIC: "Java and Spring Boot",
        _K_SIGNALS: {
            _K_FILES_READ: [
                "**/pom.xml",
                "**/build.gradle",
                "**/build.gradle.kts",
                "**/settings.gradle",
                "**/settings.gradle.kts",
                "**/*.java",
            ],
            _K_MANIFEST_DEPS: [
                {_K_FILE: r"(?:^|[/\\])pom\.xml$", _K_PATTERN: _SPRING_BOOT_PATTERN},
                {_K_FILE: r"(?:^|[/\\])build\.gradle(?:\.kts)?$", _K_PATTERN: _SPRING_BOOT_PATTERN},
            ],
        },
    },
    "angular": {
        _K_TOPIC: "Angular",
        _K_SIGNALS: {
            _K_FILES_READ: ["**/angular.json", "**/*.component.ts", "**/*.component.html"],
            _K_MANIFEST_DEPS: [
                {_K_FILE: r"(?:^|[/\\])package\.json$", _K_PATTERN: r'"@angular/core"'},
            ],
        },
    },
    "go": {
        _K_TOPIC: "Go",
        _K_SIGNALS: {
            _K_FILES_READ: ["**/go.mod", "**/go.sum", "**/*.go"],
            _K_MANIFEST_DEPS: [
                {_K_FILE: r"(?:^|[/\\])go\.mod$", _K_PATTERN: r"(?:^|\n)go\s+\d+\.\d+"},
            ],
        },
    },
    "python": {
        _K_TOPIC: "Python",
        _K_SIGNALS: {
            _K_FILES_READ: [
                "**/pyproject.toml",
                "**/setup.py",
                "**/setup.cfg",
                "**/requirements.txt",
                "**/Pipfile",
                "**/*.py",
            ],
            _K_MANIFEST_DEPS: [
                {_K_FILE: r"(?:^|[/\\])pyproject\.toml$", _K_PATTERN: r"\[(?:project|tool\.poetry)\]"},
                {_K_FILE: r"(?:^|[/\\])requirements(?:-[\w-]+)?\.txt$", _K_PATTERN: r"(?:^|\n)[A-Za-z0-9][A-Za-z0-9_.-]*"},
            ],
        },
    },
}

STACK_PROFILES: tuple[str, ...] = tuple(name for name in PROFILES if name != CORE_PROFILE)
ALL_PROFILE_NAMES: tuple[str, ...] = tuple(PROFILES)
CatalogSets = tuple[set[str], set[str]]


def get_profile(name: str) -> ProfileSpec | None:
    """Devuelve el ProfileSpec de ``name`` o ``None`` si no existe."""
    return PROFILES.get(name)


def pack_relevance(name: str) -> dict[str, object] | None:
    """Copia JSON-serializable del bloque ``relevance`` de ``name``, o ``None`` si no aplica."""
    spec = PACK_RELEVANCE.get(name)
    if spec is None:
        return None
    return json.loads(json.dumps(spec))


def _check_manifest_deps(name: str, deps: object) -> list[str]:
    if not isinstance(deps, list) or len(deps) > RELEVANCE_MAX_MANIFEST_DEPS:
        return [f"Perfil '{name}': {_K_MANIFEST_DEPS} inválido o > {RELEVANCE_MAX_MANIFEST_DEPS} entradas"]
    errors: list[str] = []
    for idx, entry in enumerate(deps):
        if not isinstance(entry, dict) or set(entry) != {_K_FILE, _K_PATTERN}:
            errors.append(f"Perfil '{name}': {_K_MANIFEST_DEPS}[{idx}] debe tener solo '{_K_FILE}' y '{_K_PATTERN}'")
            continue
        for key in (_K_FILE, _K_PATTERN):
            value = entry[key]
            if not isinstance(value, str) or not value or len(value) > RELEVANCE_MAX_VALUE:
                errors.append(f"Perfil '{name}': {_K_MANIFEST_DEPS}[{idx}].{key} inválido o > {RELEVANCE_MAX_VALUE}")
                continue
            try:
                re.compile(value)
            except re.error as exc:
                errors.append(f"Perfil '{name}': regex inválida en {_K_MANIFEST_DEPS}[{idx}].{key}: {exc}")
    return errors


def validate_relevance(relevance_map: Mapping[str, dict[str, object]] | None = None) -> tuple[str, ...]:
    """Valida límites y expresiones regulares de ``PACK_RELEVANCE``."""
    source = PACK_RELEVANCE if relevance_map is None else relevance_map
    errors: list[str] = []
    for name, block in source.items():
        topic = block.get(_K_TOPIC)
        if not isinstance(topic, str) or not topic or len(topic) > RELEVANCE_MAX_TOPIC:
            errors.append(f"Perfil '{name}': {_K_TOPIC} inválido o > {RELEVANCE_MAX_TOPIC} caracteres")
        signals = block.get(_K_SIGNALS)
        if not isinstance(signals, dict):
            errors.append(f"Perfil '{name}': {_K_SIGNALS} debe ser un objeto")
            continue
        files_read = signals.get(_K_FILES_READ)
        if not isinstance(files_read, list) or not files_read or len(files_read) > RELEVANCE_MAX_FILES_READ:
            errors.append(f"Perfil '{name}': {_K_FILES_READ} inválido o > {RELEVANCE_MAX_FILES_READ} patrones")
        elif any(not isinstance(p, str) or not p or len(p) > RELEVANCE_MAX_VALUE for p in files_read):
            errors.append(f"Perfil '{name}': patrón inválido en {_K_FILES_READ}")
        errors.extend(_check_manifest_deps(name, signals.get(_K_MANIFEST_DEPS)))
    return tuple(errors)


def profiles_as_sets(profiles: Mapping[str, ProfileSpec] | None = None) -> dict[str, CatalogSets]:
    """Mapa ``{perfil: (set(skills), set(agents))}`` para plan_packs / consumidores."""
    source = PROFILES if profiles is None else profiles
    return {name: (set(spec.skills), set(spec.agents)) for name, spec in source.items()}


def adapter_skills(repo_root: Path, adapter_dir: str = DIR_ADAPTER_AGY) -> tuple[str, ...]:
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


def blocked_paid_skills(repo_root: Path) -> set[str]:
    """Skills ``cost: paid`` de ``repo_root`` que el presupuesto actual no permite activar."""
    if aecb_config.paid_allowed(start=repo_root):
        return set()
    return set(aecb_config.paid_skills(repo_root / DIR_SKILLS))


def expected_catalog(
    repo_root: Path | None,
    phase: str,
    adapter_dir: str = DIR_ADAPTER_AGY,
    profiles: Mapping[str, ProfileSpec] | None = None,
) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
    """(skills, agentes) que instala ``phase`` en ``repo_root``, sin las de pago con presupuesto 0 $; ``None`` si se desconoce."""
    if repo_root is None:
        return None
    avail_skills, avail_agents = available_catalog(repo_root)
    avail_skills -= blocked_paid_skills(repo_root)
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
    profiles: Mapping[str, ProfileSpec] | None = None,
) -> tuple[str, ...]:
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
    if profiles is None:
        errors.extend(validate_relevance())
    return tuple(errors)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Catálogo declarativo de perfiles de stack de aecb.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="Lista los perfiles disponibles.")
    p_show = sub.add_parser("show", help="Muestra las skills y agentes de un perfil en JSON.")
    p_show.add_argument("profile", help="Nombre del perfil (generic, go, python...).")
    p_val = sub.add_parser("validate", help="Valida que skills y agentes existan en el repo.")
    p_val.add_argument("--repo-root", type=Path, default=DEFAULT_REPO_ROOT)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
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
