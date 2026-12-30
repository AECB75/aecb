#!/usr/bin/env python3
"""
AECB Workspace Auditor & Context Token Budget Engine (stdlib pura).

Audita y optimiza de forma recurrente:
  1. Higiene del workspace:
     - Archivos backup/temporales (.bak, .old, .orig, .tmp, .swp)
     - Cachés de ejecución (__pycache__, .pytest_cache, .mypy_cache, .ruff_cache)
     - Directorios vacíos
  2. Presupuesto de tokens y cumplimiento de frontmatter:
     - skills description <= 140 chars
     - agents description <= 120 chars
     - agents model in {flash, inherit}
     - cero tools de mutación en agentes read-only
  3. Detección de duplicados, redundancias y artefactos muertos:
     - Carpetas de skills huérfanas sin SKILL.md
     - Agentes sin frontmatter o descripción
     - Reglas vacías (0 bytes)
  4. Delegación a SonarQube (sonar_audit.py) y Seguridad (security_audit.py)

Uso:
  python workspace_audit.py [--root <path>] [--clean] [--optimize] [--skip-sonar] [--skip-security]
"""

from __future__ import annotations

import argparse
import collections
import json
import logging
import math
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from collections.abc import Sequence

_SCRIPT_DIR: str = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from docs_map import DOCS_MAP_REL, resolve_doc_path, validate_docs_map_targets

logger: logging.Logger = logging.getLogger("workspace-audit")

MAX_SKILL_DESC: int = 140
MAX_AGENT_DESC: int = 120
MAX_RULE_FILE_BYTES: int = 24_000
MAX_RULES_TOTAL_TOKENS: int = 16_000
MAX_EAGER_CUSTOMIZATION_TOKENS: int = 3_000
ACTIVE_MCP_BASE_TOKENS: int = 1_500
HEAVY_MCP_SERVERS: frozenset[str] = frozenset({"gemini-mcp"})
HEAVY_MCP_TOKENS: int = 4_500

ALLOWED_MODELS: frozenset[str] = frozenset({"flash", "inherit"})
CHARS_PER_TOKEN: float = 3.8

SKILL_FILE_NAME: str = "SKILL.md"
README_FILE: str = "README.md"
PLUGIN_NAME_AECB: str = "aecb-agy"
DESC_KEY: str = "description"
MODEL_KEY: str = "model"
DISABLE_MODEL_INVOCATION_KEY: str = "disable-model-invocation"

IGNORED_DIRS: frozenset[str] = frozenset({
    ".git", "node_modules", ".angular", "target", "dist",
    "brain", "conversations", "implicit", "code_tracker",
    "browser_recordings", "antigravity-browser-profile", "extensions",
})
CACHE_DIRS: frozenset[str] = frozenset({"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"})
BAK_REGEX: re.Pattern[str] = re.compile(r"\.(bak|old|orig|tmp|swp)$", re.IGNORECASE)
READ_ONLY_AGENT_REGEX: re.Pattern[str] = re.compile(
    r"(architect|planner|reviewer|troubleshooter|hunter|analyzer|evaluator|scout|quarantine|reader)",
    re.IGNORECASE,
)
QUARANTINED_AGENT_REGEX: re.Pattern[str] = re.compile(r"quarantine", re.IGNORECASE)
QUARANTINE_ALLOWED_TOOLS: frozenset[str] = frozenset({
    "read", "grep", "glob", "read_file", "view_file", "grep_search", "find_by_name", "list_dir",
})
WRITE_TOOLS_REGEX: re.Pattern[str] = re.compile(r"(write_to_file|replace_file_content|write_file|edit_file)")
FRONTMATTER_REGEX: re.Pattern[str] = re.compile(r"^---\s*\r?\n(.*?)\r?\n---", re.DOTALL)


@dataclass(frozen=True)
class AgentTarget:
    """Directorio con skills/agents a auditar."""
    label: str
    directory: Path
    include_rules: bool = False
    is_plugin: bool = False


@dataclass(frozen=True)
class HygieneReport:
    backups: tuple[Path, ...]
    caches: tuple[Path, ...]
    empty_dirs: tuple[Path, ...]

    def all_targets(self) -> tuple[Path, ...]:
        return self.backups + self.caches + self.empty_dirs


@dataclass(frozen=True)
class BudgetReport:
    skill_count: int = 0
    agent_count: int = 0
    skills_desc_chars: int = 0
    agents_desc_chars: int = 0
    rules_chars: int = 0
    rules_tokens: int = 0
    mcp_count: int = 0
    mcp_active_count: int = 0
    mcp_tokens: int = 0
    violations: tuple[str, ...] = field(default_factory=tuple)
    eager_skills_desc_chars: int | None = None
    manual_only_skill_count: int = 0

    @property
    def estimated_tokens(self) -> int:
        skills_agents = math.ceil((self.skills_desc_chars + self.agents_desc_chars) / CHARS_PER_TOKEN)
        return self.rules_tokens + skills_agents + self.mcp_tokens

    @property
    def eager_customization_tokens(self) -> int:
        eager_skills = self.skills_desc_chars if self.eager_skills_desc_chars is None else self.eager_skills_desc_chars
        skills_agents = math.ceil((eager_skills + self.agents_desc_chars) / CHARS_PER_TOKEN)
        return skills_agents + self.mcp_tokens


@dataclass(frozen=True)
class DuplicateReport:
    global_shadowed_skills: tuple[tuple[str, str, Path], ...]
    cross_project_duplicate_skills: tuple[tuple[str, tuple[str, ...]], ...]
    cross_project_duplicate_agents: tuple[tuple[str, tuple[str, ...]], ...]

    @property
    def has_redundancies(self) -> bool:
        return bool(self.global_shadowed_skills)


@dataclass(frozen=True)
class DeadArtifactReport:
    orphan_skill_dirs: tuple[Path, ...]
    invalid_agents: tuple[tuple[Path, str], ...]
    empty_rules: tuple[Path, ...]

    @property
    def total_issues(self) -> int:
        return len(self.orphan_skill_dirs) + len(self.invalid_agents) + len(self.empty_rules)


# --------------------------------------------------------------------------- #
# [1] Higiene
# --------------------------------------------------------------------------- #
def scan_hygiene(root: Path, max_depth: int = 5) -> HygieneReport:
    """Recorre el árbol detectando backups, cachés y directorios vacíos."""
    backups: list[Path] = []
    caches: list[Path] = []
    empty_dirs: list[Path] = []

    def walk(directory: Path, depth: int) -> None:
        if depth > max_depth or directory.name in IGNORED_DIRS:
            return
        try:
            entries = list(os.scandir(directory))
        except OSError:
            return
        if not entries:
            empty_dirs.append(directory)
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            path = Path(entry.path)
            if entry.is_dir():
                if entry.name in CACHE_DIRS:
                    caches.append(path)
                else:
                    walk(path, depth + 1)
            elif entry.is_file() and BAK_REGEX.search(entry.name):
                backups.append(path)

    walk(root, 0)
    return HygieneReport(tuple(backups), tuple(caches), tuple(empty_dirs))


def clean_targets(targets: Sequence[Path]) -> None:
    """Elimina los objetivos detectados con manejo seguro de excepciones."""
    for target in targets:
        try:
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()
            logger.info("  [CLEANED] %s", target)
        except OSError as exc:
            logger.warning("  [SKIPPED] %s (%s)", target, exc.strerror or exc)


# --------------------------------------------------------------------------- #
# [2] Presupuesto de tokens / frontmatter
# --------------------------------------------------------------------------- #
def read_frontmatter(content: str) -> str:
    match = FRONTMATTER_REGEX.match(content)
    return match.group(1) if match else ""


def frontmatter_field(frontmatter: str, key: str) -> str | None:
    match = re.search(rf"^{re.escape(key)}:\s*(.+)$", frontmatter, re.MULTILINE)
    if not match:
        return None
    val = match.group(1).strip()
    return val.strip("'\"")


def has_disable_model_invocation(frontmatter: str) -> bool:
    """True si ``disable-model-invocation: true`` aparece en el frontmatter."""
    val = frontmatter_field(frontmatter, DISABLE_MODEL_INVOCATION_KEY)
    if val is None:
        return False
    return val.split("#", 1)[0].strip().strip("'\"").lower() == "true"


def audit_skills_detailed(skills_dir: Path) -> tuple[int, int, int, int, list[str]]:
    """Audita skills devolviendo ``(count, total_chars, eager_chars, manual_only_count, violations)``."""
    count, total_chars, eager_chars, manual_only = 0, 0, 0, 0
    violations: list[str] = []
    if not skills_dir.is_dir():
        return count, total_chars, eager_chars, manual_only, violations
    for skill_md in sorted(skills_dir.glob(f"*/{SKILL_FILE_NAME}")):
        count += 1
        content = skill_md.read_text(encoding="utf-8", errors="replace")
        fm = read_frontmatter(content)
        desc = frontmatter_field(fm, DESC_KEY)
        if desc is None:
            violations.append(f"Skill '{skill_md.parent.name}' is missing description in frontmatter")
            continue
        total_chars += len(desc)
        if has_disable_model_invocation(fm):
            manual_only += 1
        else:
            eager_chars += len(desc)
        if len(desc) > MAX_SKILL_DESC:
            violations.append(
                f"Skill '{skill_md.parent.name}' description is {len(desc)} chars (>{MAX_SKILL_DESC} max)"
            )
    return count, total_chars, eager_chars, manual_only, violations


def audit_skills(skills_dir: Path) -> tuple[int, int, list[str]]:
    count, total_chars, _eager, _manual, violations = audit_skills_detailed(skills_dir)
    return count, total_chars, violations


def _tools_block(frontmatter: str) -> str:
    """Extrae únicamente el valor del campo ``tools:`` (inline o lista YAML), ignorando ``disallowedTools:``."""
    collected: list[str] = []
    in_tools = False
    for line in frontmatter.splitlines():
        if not in_tools:
            if re.match(r"^tools:\s*", line):
                collected.append(line.split(":", 1)[1].strip())
                in_tools = True
        elif re.match(r"^\s*-\s+", line) or not line.strip():
            collected.append(line.strip())
        else:
            break
    return "\n".join(part for part in collected if part)


def _check_quarantined_tools(name: str, tools_text: str) -> list[str]:
    tokens = [
        tok.strip().lstrip("-").strip().strip("'\"")
        for tok in re.split(r"[,\s]+", tools_text)
        if tok.strip() and tok.strip() != "-"
    ]
    if not tokens:
        return [f"Quarantined agent '{name}' must declare an explicit read-only tools allowlist"]
    bad = [tok for tok in tokens if tok.lower() not in QUARANTINE_ALLOWED_TOOLS]
    return [f"Quarantined agent '{name}' exposes non-read-only tool '{tok}'" for tok in bad]


def check_agent(name: str, frontmatter: str) -> tuple[int, list[str]]:
    violations: list[str] = []
    desc = frontmatter_field(frontmatter, DESC_KEY) or ""
    if not desc:
        violations.append(f"Agent '{name}' is missing description in frontmatter")
    elif len(desc) > MAX_AGENT_DESC:
        violations.append(f"Agent '{name}' description is {len(desc)} chars (>{MAX_AGENT_DESC} max)")

    model = frontmatter_field(frontmatter, MODEL_KEY)
    if model is not None and model not in ALLOWED_MODELS:
        violations.append(f"Agent '{name}' uses non-optimal model '{model}' (expected 'flash' or 'inherit')")

    tools_text = _tools_block(frontmatter)
    if READ_ONLY_AGENT_REGEX.search(name) and WRITE_TOOLS_REGEX.search(tools_text):
        violations.append(f"Read-only agent '{name}' has write tools in frontmatter")
    if QUARANTINED_AGENT_REGEX.search(name):
        violations.extend(_check_quarantined_tools(name, tools_text))
    return len(desc), violations


def audit_agents(agents_dir: Path) -> tuple[int, int, list[str]]:
    count, chars, violations = 0, 0, []
    if not agents_dir.is_dir():
        return count, chars, violations
    for agent_md in sorted(agents_dir.glob("*.md")):
        if agent_md.name == README_FILE:
            continue
        count += 1
        frontmatter = read_frontmatter(agent_md.read_text(encoding="utf-8", errors="replace"))
        desc_chars, agent_violations = check_agent(agent_md.name, frontmatter)
        chars += desc_chars
        violations.extend(agent_violations)
    return count, chars, violations


def _collect_rule_files(target_dir: Path) -> list[Path]:
    rules_dir = target_dir / "rules"
    if rules_dir.is_dir():
        files = [p for p in sorted(rules_dir.glob("*.md")) if p.name != README_FILE]
        if files:
            return files

    agents_root = target_dir / "AGENTS.md"
    return [agents_root] if agents_root.is_file() else []


def audit_rules(target_dir: Path, include_rules: bool = True) -> tuple[int, int, list[str]]:
    """
    Audita archivos de reglas Markdown (.md):
    - Cada archivo individual <= MAX_RULE_FILE_BYTES (24.000 bytes / 24 KB).
    - Total de tokens de reglas <= MAX_RULES_TOTAL_TOKENS (16.000 tokens).
    Retorna: (total_chars, total_tokens, violations)
    """
    if not include_rules:
        return 0, 0, []

    total_chars = 0
    violations: list[str] = []
    rule_files = _collect_rule_files(target_dir)

    for r_file in rule_files:
        try:
            size = r_file.stat().st_size
        except OSError:
            continue
        if size > MAX_RULE_FILE_BYTES:
            violations.append(
                f"Rule file '{r_file.name}' is {size} bytes (>{MAX_RULE_FILE_BYTES} max limit of 24 KB)"
            )
        content = r_file.read_text(encoding="utf-8", errors="replace")
        total_chars += len(content)

    total_tokens = math.ceil(total_chars / CHARS_PER_TOKEN)
    if total_tokens > MAX_RULES_TOTAL_TOKENS:
        violations.append(
            f"Aggregated rules exceed safe budget: {total_tokens} tokens (>{MAX_RULES_TOTAL_TOKENS} ceiling, 20k absolute limit)"
        )

    return total_chars, total_tokens, violations


def _find_mcp_config_file(target_dir: Path) -> Path | None:
    for candidate in (
        target_dir / "mcp_config.json",
        target_dir / ".gemini" / "mcp_config.json",
        target_dir / "gemini.json",
    ):
        if candidate.is_file():
            return candidate
    return None


def audit_mcps(target_dir: Path) -> tuple[int, int, int, list[str]]:
    """
    Audita servidores MCP declarados en mcp_config.json:
    - Exige 'disabled: true' en servidores pesados (HEAVY_MCP_SERVERS).
    - Calcula la huella estimada de servidores activos en reposo.
    Retorna: (total_mcps, active_mcps, estimated_tokens, violations)
    """
    mcp_file = _find_mcp_config_file(target_dir)
    if not mcp_file:
        return 0, 0, 0, []

    try:
        data = json.loads(mcp_file.read_text(encoding="utf-8", errors="replace"))
    except (json.JSONDecodeError, OSError) as exc:
        return 0, 0, 0, [f"Invalid JSON in MCP configuration file '{mcp_file.name}': {exc}"]

    servers = data.get("mcpServers", {})
    if not isinstance(servers, dict):
        return 0, 0, 0, []

    total_mcps = len(servers)
    active_mcps = 0
    mcp_tokens = 0
    violations: list[str] = []

    for name, config in servers.items():
        is_disabled = bool(config.get("disabled", False)) if isinstance(config, dict) else False

        if name in HEAVY_MCP_SERVERS and not is_disabled:
            violations.append(
                f"Heavy MCP server '{name}' is enabled by default. Must set '\"disabled\": true' to prevent context overflow."
            )

        if not is_disabled:
            active_mcps += 1
            server_tokens = HEAVY_MCP_TOKENS if name in HEAVY_MCP_SERVERS else ACTIVE_MCP_BASE_TOKENS
            mcp_tokens += server_tokens

    return total_mcps, active_mcps, mcp_tokens, violations


def audit_target_budget(target: AgentTarget) -> BudgetReport:
    rules_chars, rules_tokens, rules_violations = audit_rules(target.directory, target.include_rules)
    skill_count, skill_chars, eager_skill_chars, manual_only_count, skill_violations = audit_skills_detailed(
        target.directory / "skills"
    )
    agent_count, agent_chars, agent_violations = audit_agents(target.directory / "agents")
    mcp_count, mcp_active, mcp_tokens, mcp_violations = audit_mcps(target.directory)

    violations = list(rules_violations + skill_violations + agent_violations + mcp_violations)

    if target.is_plugin:
        eager_tokens = math.ceil((eager_skill_chars + agent_chars) / CHARS_PER_TOKEN) + mcp_tokens
        if eager_tokens > MAX_EAGER_CUSTOMIZATION_TOKENS:
            violations.append(
                f"Eager customizations in plugin '{target.label}' exceed budget: ~{eager_tokens} tokens (>{MAX_EAGER_CUSTOMIZATION_TOKENS} max)"
            )

    return BudgetReport(
        skill_count=skill_count,
        agent_count=agent_count,
        skills_desc_chars=skill_chars,
        agents_desc_chars=agent_chars,
        rules_chars=rules_chars,
        rules_tokens=rules_tokens,
        mcp_count=mcp_count,
        mcp_active_count=mcp_active,
        mcp_tokens=mcp_tokens,
        violations=tuple(violations),
        eager_skills_desc_chars=eager_skill_chars,
        manual_only_skill_count=manual_only_count,
    )


# --------------------------------------------------------------------------- #
# [3] Duplicados y artefactos muertos
# --------------------------------------------------------------------------- #
def _scan_target_orphan_skills(target: AgentTarget) -> list[Path]:
    orphans: list[Path] = []
    skills_dir = target.directory / "skills"
    if skills_dir.is_dir():
        for s_dir in skills_dir.iterdir():
            if s_dir.is_dir() and not (s_dir / SKILL_FILE_NAME).is_file():
                orphans.append(s_dir)
    return orphans


def _scan_target_invalid_agents(target: AgentTarget) -> list[tuple[Path, str]]:
    invalid: list[tuple[Path, str]] = []
    agents_dir = target.directory / "agents"
    if agents_dir.is_dir():
        for a_file in agents_dir.glob("*.md"):
            if a_file.name == README_FILE:
                continue
            txt = a_file.read_text(encoding="utf-8", errors="replace")
            fm = read_frontmatter(txt)
            if not fm:
                invalid.append((a_file, "missing frontmatter"))
            elif not frontmatter_field(fm, DESC_KEY):
                invalid.append((a_file, "missing description"))
    return invalid


def _scan_target_empty_rules(target: AgentTarget) -> list[Path]:
    empty: list[Path] = []
    rules_dir = target.directory / "rules"
    if rules_dir.is_dir():
        for r_file in rules_dir.glob("*.md"):
            if r_file.stat().st_size == 0 or not r_file.read_text(encoding="utf-8", errors="replace").strip():
                empty.append(r_file)
    return empty


def scan_dead_artifacts(targets: Sequence[AgentTarget]) -> DeadArtifactReport:
    orphan_skills: list[Path] = []
    invalid_agents: list[tuple[Path, str]] = []
    empty_rules: list[Path] = []

    for target in targets:
        if target.directory.is_dir():
            orphan_skills.extend(_scan_target_orphan_skills(target))
            invalid_agents.extend(_scan_target_invalid_agents(target))
            empty_rules.extend(_scan_target_empty_rules(target))

    return DeadArtifactReport(
        orphan_skill_dirs=tuple(orphan_skills),
        invalid_agents=tuple(invalid_agents),
        empty_rules=tuple(empty_rules),
    )


# --------------------------------------------------------------------------- #
# CLI y Ejecución Principal
# --------------------------------------------------------------------------- #
def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AECB Workspace hygiene and token budget audit.")
    parser.add_argument("--root", type=Path, default=None, help="Raíz del repositorio.")
    parser.add_argument("--clean", action="store_true", help="Elimina backups y cachés detectados.")
    parser.add_argument("--optimize", action="store_true", help="Poda redundancias y optimiza descripciones.")
    parser.add_argument("--skip-sonar", action="store_true", help="Omite auditoría estática SonarQube.")
    parser.add_argument("--skip-security", action="store_true", help="Omite auditoría de seguridad.")
    parser.add_argument("--html", nargs="?", const="-", default=None, metavar="RUTA", help="Emite reporte HTML estático.")
    return parser.parse_args(argv)


def _audit_targets_budget(targets: Sequence[AgentTarget]) -> tuple[int, list[tuple[str, BudgetReport]]]:
    logger.info("\n=== [2/4] PRESUPUESTO DE TOKENS Y FRONTMATTER ===")
    total_violations, reports = 0, []
    for target in targets:
        report = audit_target_budget(target)
        reports.append((target.label, report))
        rules_info = f", Rules={report.rules_chars}c (~{report.rules_tokens}t)" if target.include_rules else ""
        mcp_info = f", MCPs={report.mcp_active_count}/{report.mcp_count} (~{report.mcp_tokens}t)" if report.mcp_count > 0 else ""
        logger.info(
            "• %s: Skills=%d (%dc), Agents=%d (%dc)%s%s => ~%d tokens",
            target.label,
            report.skill_count,
            report.skills_desc_chars,
            report.agent_count,
            report.agents_desc_chars,
            rules_info,
            mcp_info,
            report.estimated_tokens,
        )
        for v in report.violations:
            total_violations += 1
            logger.warning("  [VIOLATION] %s", v)
    return total_violations, reports


def _run_delegated_checks(root: Path, skip_sonar: bool, skip_security: bool, to_stderr: bool = False) -> int:
    script_dir, out = Path(__file__).resolve().parent, (sys.stderr if to_stderr else None)
    delegated_code = 0
    if not skip_sonar:
        sonar_script = script_dir / "sonar_audit.py"
        if not sonar_script.is_file():
            import harness_registry  # noqa: PLC0415

            fac_dir = harness_registry.factory_scripts_dir(script_dir, repo_root)
            sonar_script = (fac_dir / "sonar_audit.py") if fac_dir else sonar_script
        if sonar_script.is_file():
            logger.info("\n=== [4/4] AUDITORÍA SONARQUBE QUALITY GATE A ===")
            res = subprocess.run([sys.executable, str(sonar_script), "--root", str(root)], stdout=out, check=False)
            if res.returncode != 0:
                delegated_code = res.returncode

    if not skip_security:
        sec_script = script_dir / "security_audit.py"
        if sec_script.is_file():
            logger.info("\n=== VERIFICACIÓN DE SEGURIDAD ESTÁTICA ===")
            res = subprocess.run([sys.executable, str(sec_script), "--root", str(root)], stdout=out, check=False)
            if res.returncode != 0:
                delegated_code = res.returncode
    return delegated_code


def _audit_docs_map_integrity(root: Path) -> list[str]:
    """Valida rutas declaradas en .governance/docs-map.json cuando el archivo existe."""
    if not (root / DOCS_MAP_REL).is_file():
        return []
    return validate_docs_map_targets(root)


def _audit_workflow_skeleton(root: Path) -> int:
    try:
        import workflow_skeleton  # noqa: PLC0415 - opcional en instalaciones antiguas
    except ImportError:
        return 0
    findings = workflow_skeleton.audit(root)
    fails = [f for f in findings if f.level == workflow_skeleton.LEVEL_FAIL]
    for item in fails:
        logger.warning("  [SKELETON] %s: %s", item.key, "; ".join(item.problems))
    logger.info(workflow_skeleton.summary_line(findings))
    return len(fails)


def _audit_consumer_refs(root: Path) -> int:
    """RF-14: el repo no nombra a ningún proyecto consumidor (términos en ``consumer_refs``)."""
    try:
        import consumer_refs  # noqa: PLC0415 - opcional en instalaciones antiguas
    except ImportError:
        return 0
    terms, hits = consumer_refs.audit(root)
    for hit in hits[:20]:
        logger.warning("  [CONSUMER-REF] %s:%d: '%s'", hit.path, hit.line, hit.term)
    logger.info("[consumer-refs] %d términos declarados, %d apariciones", len(terms), len(hits))
    return len(hits)


def _audit_catalog_descriptions(root: Path) -> int:
    """#107: ninguna description de skill, agente o comando pasa de 200 caracteres."""
    try:
        import optimize_catalog_tokens as catalog  # noqa: PLC0415 - solo en el repo fuente
    except ImportError:
        return 0
    too_long = catalog.long_descriptions(root)
    for rel, length in too_long[:20]:
        logger.warning("  [DESCRIPTION] %s: %d caracteres (máximo %d)", rel, length, catalog.MAX_DESCRIPTION)
    return len(too_long)


# Marcadores que deja la plantilla TEMPLATE_POSTMORTEM.md hasta que alguien la rellena.
POSTMORTEM_PLACEHOLDERS: tuple[str, ...] = (
    "`HH:MM:SS UTC`",
    "Breve resumen descriptivo del fallo",
    "`BORRADOR | REVISADO`",
    "`SEV-1 | SEV-2 | SEV-3`",
    "`<responsable>`",
    "`<pregunta>`",
)
POSTMORTEM_ARCHIVE_DIR: str = "archive"
KEY_POSTMORTEMS: str = "postmortems"


def find_unfilled_postmortems(root: Path) -> list[Path]:
    """#143: post-mortems generados que siguen siendo la plantilla (se ignora ``archive/``)."""
    try:
        pm_dir = resolve_doc_path(root, KEY_POSTMORTEMS)
    except (KeyError, ValueError, OSError):
        return []
    if not pm_dir.is_dir():
        return []
    unfilled: list[Path] = []
    for path in sorted(pm_dir.glob("PM_*.md")):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if any(marker in text for marker in POSTMORTEM_PLACEHOLDERS):
            unfilled.append(path)
    return unfilled


def _audit_postmortems(root: Path) -> int:
    """Aviso (no fallo): ``complete_task_pr`` genera la plantilla al cerrar un ``fix/*`` y se rellena después."""
    unfilled = find_unfilled_postmortems(root)
    for path in unfilled:
        logger.warning("  [POST-MORTEM] %s: plantilla sin rellenar (rellénala o muévela a %s/)",
                       path.relative_to(root).as_posix(), POSTMORTEM_ARCHIVE_DIR)
    return len(unfilled)


def _append_addon_targets(root: Path, targets: list[AgentTarget]) -> None:
    if not (root / "harnesses.json").is_file():
        return
    try:
        import harness_registry  # noqa: PLC0415
        for addon in harness_registry.load(root).addons.values():
            if addon.root(root).is_dir():
                targets.append(AgentTarget(f"Addon ({addon.id})", addon.root(root), include_rules=False, is_plugin=False))
    except (ImportError, ValueError) as exc:
        logger.debug("Addon targets skipped: %s", exc)


def audit_scoped_rules(root: Path) -> list[str]:
    """Valida reglas ``.claude/rules/*.md`` (``paths:``) en plantilla y proyecto."""
    try:
        import doctor_core  # noqa: PLC0415
    except ImportError:
        return []
    problems: list[str] = []
    for candidate in (root / "aecb-cc" / "project-template" / ".claude" / "rules", root / ".claude" / "rules"):
        if candidate.is_dir():
            rel_base = candidate.relative_to(root).as_posix()
            for issue in doctor_core.validate_scoped_rules(candidate):
                problems.append(f"{rel_base}: {issue}")
    return problems


def _audit_scoped_rules(root: Path) -> int:
    issues = audit_scoped_rules(root)
    for issue in issues[:20]:
        logger.warning("  [SCOPED-RULES] %s", issue)
    return len(issues)


def audit_review_docs(root: Path) -> list[str]:
    """Valida plantillas y contratos REVIEW.md por módulo."""
    try:
        import doc_templates  # noqa: PLC0415
    except ImportError:
        return []
    return [f"{rel}: {issue}" for rel, issues in doc_templates.check_reviews(root).items() for issue in issues]


def _audit_review_docs(root: Path) -> int:
    issues = audit_review_docs(root)
    for issue in issues[:20]:
        logger.warning("  [REVIEW-MD] %s", issue)
    return len(issues)


def _audit_prompts(root: Path) -> int:
    try:
        import prompt_audit  # noqa: PLC0415
    except ImportError:
        return 0
    high = [item for item in prompt_audit.audit_repo(root) if item.severity == prompt_audit.SEV_HIGH]
    for item in high[:20]:
        logger.warning("  [PROMPT-AUDIT] %s:%d (%s) - %s", item.path, item.line, item.family, item.message)
    return len(high)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    root = args.root.resolve() if args.root else Path(__file__).resolve().parent.parent.parent
    to_stderr = args.html == "-"
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr if to_stderr else sys.stdout, force=True)

    logger.info("==================================================================")
    logger.info("           AUDITORÍA DE TOKENS, HIGIENE Y HARNESS (AECB)          ")
    logger.info("==================================================================")
    logger.info("Raíz de trabajo: %s\n", root)

    # 1. Higiene
    logger.info("=== [1/4] HIGIENE DEL WORKSPACE ===")
    hygiene = scan_hygiene(root)
    logger.info("Backups detectados: %d", len(hygiene.backups))
    logger.info("Cachés detectadas: %d", len(hygiene.caches))
    logger.info("Directorios vacíos: %d", len(hygiene.empty_dirs))
    if args.clean and hygiene.all_targets():
        logger.info("Limpiando elementos temporales...")
        clean_targets(hygiene.all_targets())

    # 2. Objetivos de tokens
    targets = [AgentTarget("AECB Root", root, include_rules=True)]
    global_plugin = Path.home() / ".gemini" / "config" / "plugins" / PLUGIN_NAME_AECB
    if global_plugin.is_dir():
        targets.append(AgentTarget(f"Global Plugin ({PLUGIN_NAME_AECB})", global_plugin, include_rules=True, is_plugin=True))
    elif (root / PLUGIN_NAME_AECB).is_dir():
        targets.append(AgentTarget(f"{PLUGIN_NAME_AECB} distribution", root / PLUGIN_NAME_AECB, include_rules=True, is_plugin=True))
    _append_addon_targets(root, targets)

    total_violations, budgets = _audit_targets_budget(targets)

    docs_map_issues = _audit_docs_map_integrity(root)
    for dm_issue in docs_map_issues:
        logger.warning("  [DOCS-MAP] %s", dm_issue)
    checks = {
        "docs-map": len(docs_map_issues), "skeleton": _audit_workflow_skeleton(root),
        "consumer-refs": _audit_consumer_refs(root), "descriptions": _audit_catalog_descriptions(root),
        "scoped-rules": _audit_scoped_rules(root), "review-md": _audit_review_docs(root),
        KEY_POSTMORTEMS: _audit_postmortems(root), "prompts": _audit_prompts(root),
    }
    import language_purity  # noqa: PLC0415
    purity_issues = language_purity.check_language_purity(root)
    for item in purity_issues[:20]:
        logger.warning("  [LANGUAGE-PURITY] %s (%s) - %s", item.path, item.rule, item.message)
    checks["language-purity"] = len(purity_issues)
    total_violations += sum(v for k, v in checks.items() if k != KEY_POSTMORTEMS)

    # 3. Artefactos muertos
    logger.info("\n=== [3/4] ARTEFACTOS MUERTOS O HUÉRFANOS ===")
    dead_report = scan_dead_artifacts(targets)
    logger.info("Skills huérfanas / Agentes inválidos / Reglas vacías: %d", dead_report.total_issues)
    for orphan in dead_report.orphan_skill_dirs:
        logger.warning("  [DEAD SKILL] %s", orphan)
    for agent_path, reason in dead_report.invalid_agents:
        logger.warning("  [INVALID AGENT] %s: %s", agent_path, reason)
    for rule in dead_report.empty_rules:
        logger.warning("  [EMPTY RULE] %s", rule)

    exit_code = 1 if (total_violations > 0 or dead_report.total_issues > 0) else 0

    delegated_code = _run_delegated_checks(root, args.skip_sonar, args.skip_security, to_stderr=to_stderr)
    if delegated_code != 0:
        exit_code = delegated_code
    if args.html is not None:
        import audit_html  # noqa: PLC0415
        audit_html.emit_html(audit_html.render_workspace_report(root, hygiene, budgets, checks, dead_report, exit_code == 0), args.html)

    if exit_code == 0:
        logger.info("\n[PASS] Todas las comprobaciones de higiene y presupuesto de tokens cumplen exitosamente.")
    else:
        logger.error("\n[FAIL] Se detectaron violaciones en las reglas de calidad del workspace.")

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
