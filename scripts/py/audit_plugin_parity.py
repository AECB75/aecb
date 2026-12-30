#!/usr/bin/env python3
"""
Módulo de auditoría de paridad multi-harness entre Anything Everything Can Believe (aecb)
y el subplugin para Claude Code (claude) (audit_plugin_parity.py).

Verifica la simetría y coherencia estructural entre el arnés Antigravity/Gemini
y el arnés Claude Code para garantizar capacidades equivalentes sin deriva.
Cumple con SonarQube Quality Gate A (S3776 <= 15, S1192 sin duplicados).
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import importlib.util
import json
import logging
from pathlib import Path
import re
import subprocess
import sys
from typing import Any
from collections.abc import Sequence

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from sync_harness import addon_compare as sync_addon_compare, compare as sync_compare  # noqa: E402
import consumer_refs  # noqa: E402
import harness_registry  # noqa: E402
import workflow_skeleton  # noqa: E402

# Constantes de Estado y Literales para SonarQube (S1192)
STATUS_PASS = "PASS"
STATUS_FAIL = "FAIL"
STATUS_SKIPPED = "SKIPPED"

PLUGIN_NAME_AECB = "aecb-agy"
PLUGIN_NAME_AECB_CLAUDE = "aecb-cc"

FILE_PLUGIN_JSON = "plugin.json"
FILE_MARKETPLACE_JSON = "marketplace.json"
FILE_PACKAGE_JSON = "package.json"
DIR_SKILLS = "skills"
DIR_AGENTS = "agents"
DIR_PACKS = "packs"
DIR_CLAUDE_PLUGIN = ".claude-plugin"
DIR_AECB_CLAUDE = "aecb-cc"
DIR_AECB_AGY = "aecb-agy"
SYNC_HARNESS_HINT = "Ejecuta python3 scripts/py/aecb.py sync-harness."
PLUGIN_ROOT_REF = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT\}/([A-Za-z0-9_./-]+)")
DIR_SCRIPTS_PY = Path("scripts", "py")
DOCTOR_AECB = DIR_SCRIPTS_PY / "doctor_agy.py"
DOCTOR_AECB_CLAUDE = Path(DIR_AECB_CLAUDE) / DIR_SCRIPTS_PY / "doctor_claude.py"
DOCTOR_CATALOG = DIR_SCRIPTS_PY / "doctor_core.py"
DOCTOR_REGISTRY_ID = re.compile(r'^\s*"(DOC-\d{2})"\s*:', re.MULTILINE)
DOCTOR_CATALOG_ID = re.compile(r'CheckSpec\("(DOC-\d{2})"')

# Configuración de codificación UTF-8
logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("audit-plugin-parity")

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError) as exc:
        logger.debug("sys.stdout reconfigure skipped: %s", exc)


@dataclass(frozen=True)
class ParityAuditResult:
    """Resultado estructurado de la auditoría de paridad multi-harness."""
    status: str
    is_valid: bool
    root_plugin_name: str
    claude_plugin_name: str
    skills_count: int
    claude_skills_count: int
    discrepancies: tuple[str, ...]
    agents_count: int = 0
    claude_agents_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        """Serializa a diccionario."""
        return asdict(self)


def _load_json_file(file_path: Path) -> dict[str, Any] | None:
    """Carga y parsea un archivo JSON de forma segura."""
    if not file_path.is_file():
        return None
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
        return None
    except Exception:
        return None


def _check_root_plugin(repo_root: Path, discrepancies: list[str]) -> str:
    """Valida el manifiesto plugin.json del plugin de Antigravity (antigravity/)."""
    if (repo_root / FILE_PLUGIN_JSON).is_file():
        discrepancies.append(f"La raíz es genérica y no se instala: '{FILE_PLUGIN_JSON}' va en '{DIR_AECB_AGY}/'.")
    root_manifest = repo_root / DIR_AECB_AGY / FILE_PLUGIN_JSON
    root_data = _load_json_file(root_manifest)
    if not root_data:
        discrepancies.append(f"No se encontró o es inválido '{DIR_AECB_AGY}/{FILE_PLUGIN_JSON}'.")
        return ""

    root_name = str(root_data.get("name", "")).strip()
    if root_name != PLUGIN_NAME_AECB:
        discrepancies.append(
            f"El nombre del plugin de Antigravity ('{root_name}') no coincide con '{PLUGIN_NAME_AECB}'."
        )
    return root_name


def _count_dirs(base: Path) -> int:
    return sum(1 for p in base.iterdir() if p.is_dir()) if base.is_dir() else 0


def _count_md(base: Path) -> int:
    return sum(1 for p in base.glob("*.md") if p.is_file()) if base.is_dir() else 0


def _count_claude_skills(claude_dir: Path) -> int:
    total = _count_dirs(claude_dir / DIR_SKILLS)
    packs_dir = claude_dir / DIR_PACKS
    if packs_dir.is_dir():
        total += sum(_count_dirs(pack / DIR_SKILLS) for pack in packs_dir.iterdir() if pack.is_dir())
    return total


def _count_claude_agents(claude_dir: Path) -> int:
    total = _count_md(claude_dir / DIR_AGENTS)
    packs_dir = claude_dir / DIR_PACKS
    if packs_dir.is_dir():
        total += sum(_count_md(pack / DIR_AGENTS) for pack in packs_dir.iterdir() if pack.is_dir())
    return total


def _load_claude_manifest(claude_dir: Path, discrepancies: list[str]) -> dict[str, Any]:
    claude_data = _load_json_file(claude_dir / DIR_CLAUDE_PLUGIN / FILE_PLUGIN_JSON)
    if claude_data:
        return claude_data
    discrepancies.append(f"No se encontró manifiesto válido de plugin en '{claude_dir.name}/{DIR_CLAUDE_PLUGIN}/{FILE_PLUGIN_JSON}'.")
    return {}


def _check_marketplace(claude_dir: Path, discrepancies: list[str]) -> None:
    market = _load_json_file(claude_dir / DIR_CLAUDE_PLUGIN / FILE_MARKETPLACE_JSON)
    if market is None:
        return
    names = [str(p.get("name", "")) for p in market.get("plugins", []) if isinstance(p, dict)]
    if PLUGIN_NAME_AECB_CLAUDE not in names:
        discrepancies.append(
            f"'{FILE_MARKETPLACE_JSON}' no publica un plugin llamado '{PLUGIN_NAME_AECB_CLAUDE}' (encontrado: {names})."
        )


def _check_hook_targets(claude_dir: Path, discrepancies: list[str]) -> None:
    """Cada script referenciado con ${CLAUDE_PLUGIN_ROOT} en hooks.json debe existir dentro del plugin."""
    hooks_file = claude_dir / "hooks" / FILE_HOOKS
    if not hooks_file.is_file():
        discrepancies.append(f"No se encontró '{DIR_AECB_CLAUDE}/hooks/hooks.json'.")
        return
    text = hooks_file.read_text(encoding="utf-8")
    for rel in sorted(set(PLUGIN_ROOT_REF.findall(text))):
        if not (claude_dir / rel).is_file():
            discrepancies.append(f"El hook referencia '{rel}', que no existe dentro de '{DIR_AECB_CLAUDE}/'.")


def _check_mirror(repo_root: Path, discrepancies: list[str]) -> None:
    """Cada harness con espejo generado (mirror: true en harnesses.json) y cada addon está al día con la raíz."""
    try:
        mirrored = harness_registry.load(repo_root).mirrored()
    except ValueError:
        mirrored = ()
    for harness in mirrored:
        report = sync_compare(repo_root, harness.id)
        if report.in_sync:
            continue
        discrepancies.append(
            f"Espejo de '{harness.dir}/' desincronizado: {len(report.missing)} faltan, "
            f"{len(report.changed)} distintos, {len(report.extra)} sobrantes. {SYNC_HARNESS_HINT}"
        )
    addon_report = sync_addon_compare(repo_root)
    if not addon_report.in_sync:
        discrepancies.append(
            f"Espejo de addons desincronizado: {len(addon_report.missing)} faltan, "
            f"{len(addon_report.changed)} distintos. {SYNC_HARNESS_HINT}"
        )


def _check_addons_distribution(repo_root: Path, discrepancies: list[str]) -> None:
    """Valida distribución propia (README >=40 palabras, icon.png) y agentes nativos en addons."""
    if not (repo_root / harness_registry.REGISTRY_FILE).is_file():
        return
    try:
        addons = harness_registry.load(repo_root).addons.values()
    except ValueError:
        return
    import workspace_audit as wa  # noqa: PLC0415

    for addon in addons:
        base = addon.root(repo_root)
        if not base.is_dir():
            continue
        readme = base / "README.md"
        if not readme.is_file() or len(readme.read_text(encoding="utf-8", errors="replace").split()) < 40:
            discrepancies.append(f"[addon {addon.id}] falta 'README.md' o tiene < 40 palabras.")
        if not (base / DIR_CLAUDE_PLUGIN / "icon.png").is_file():
            discrepancies.append(f"[addon {addon.id}] falta '{DIR_CLAUDE_PLUGIN}/icon.png'.")
        for agent_md in sorted((base / DIR_AGENTS).glob("*.md")) if (base / DIR_AGENTS).is_dir() else ():
            fm = wa.read_frontmatter(agent_md.read_text(encoding="utf-8", errors="replace"))
            _chars, issues = wa.check_agent(f"{addon.id}/{agent_md.name}", fm)
            discrepancies.extend(issues)


def _check_registry(repo_root: Path, discrepancies: list[str]) -> None:
    """Todos los harnesses de harnesses.json implementan las mismas capacidades (o declaran la asimetría)."""
    try:
        discrepancies.extend(harness_registry.check(repo_root))
    except ValueError as exc:
        discrepancies.append(str(exc))
    _check_addons_distribution(repo_root, discrepancies)


def _doctor_ids(path: Path, pattern: "re.Pattern[str]") -> tuple[str, ...]:
    return tuple(sorted(set(pattern.findall(path.read_text(encoding="utf-8")))))


def _expected_doctors(repo_root: Path) -> dict[str, Path]:
    """Mapa {doctor_<id>.py: ruta} para los harnesses declarados en harnesses.json (o fallback agy/claude)."""
    try:
        registry = harness_registry.load(repo_root)
    except ValueError:
        return {"doctor_agy.py": repo_root / DOCTOR_AECB, "doctor_claude.py": repo_root / DOCTOR_AECB_CLAUDE}
    doctors: dict[str, Path] = {}
    for harness in registry.harnesses.values():
        name = f"doctor_{harness.id}.py"
        in_harness = harness.root(repo_root) / DIR_SCRIPTS_PY / name
        in_root = repo_root / DIR_SCRIPTS_PY / name
        doctors[name] = in_harness if in_harness.is_file() else (in_root if in_root.is_file() else in_harness)
    return doctors


def _load_doctor_ids(path: Path) -> tuple[tuple[str, ...] | None, str | None]:
    """Inspecciona el adaptador HarnessDoctor / REGISTRY de ``path`` para obtener sus DOC-*."""
    parent_dir = str(path.resolve().parent)
    added = parent_dir not in sys.path
    if added:
        sys.path.insert(0, parent_dir)
    mod_name = f"_parity_doctor_{path.stem}_{abs(hash(str(path.resolve())))}"
    try:
        spec = importlib.util.spec_from_file_location(mod_name, path)
        if spec is None or spec.loader is None:
            return None, f"No se pudo cargar '{path.name}'."
        module = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = module
        spec.loader.exec_module(module)
    except Exception as exc:  # noqa: BLE001 - el archivo puede estar roto en una prueba
        fallback = _doctor_ids(path, DOCTOR_REGISTRY_ID)
        return (fallback, None) if fallback else (None, f"No se pudo importar '{path.name}': {exc}")
    finally:
        sys.modules.pop(mod_name, None)
        if added and parent_dir in sys.path:
            sys.path.remove(parent_dir)

    doctor = getattr(module, "DOCTOR", None)
    if doctor is not None and callable(getattr(doctor, "registry", None)):
        return tuple(sorted(doctor.registry())), None
    reg = getattr(module, "REGISTRY", None)
    if isinstance(reg, dict):
        return tuple(sorted(reg)), None
    return _doctor_ids(path, DOCTOR_REGISTRY_ID), None


def _check_doctor_parity(repo_root: Path, discrepancies: list[str]) -> None:
    """Todos los adaptadores doctor_<id>.py registrados deben implementar el catálogo DOC-* (1:1)."""
    doctors = _expected_doctors(repo_root)
    present = {name: path for name, path in doctors.items() if path.is_file()}
    if not present:
        return
    if len(present) != len(doctors):
        missing = sorted(set(doctors) - set(present))
        discrepancies.append(f"Falta el doctor hermano {missing}: todos los harnesses registrados deben tener doctor.")
        return
    catalog_file = repo_root / DOCTOR_CATALOG
    catalog = _doctor_ids(catalog_file, DOCTOR_CATALOG_ID) if catalog_file.is_file() else ()
    ids: dict[str, tuple[str, ...]] = {}
    for name, path in present.items():
        found, err = _load_doctor_ids(path)
        if err:
            discrepancies.append(err)
            continue
        assert found is not None
        ids[name] = found
    if len(ids) > 1 and len(set(ids.values())) != 1:
        discrepancies.append(f"Los doctors implementan checks distintos: {ids}.")
    for name, found in ids.items():
        if catalog and found != catalog:
            discrepancies.append(f"'{name}' no implementa el catálogo DOC-* de doctor_core.py: {found} != {catalog}.")


def _check_claude_plugin(repo_root: Path, root_version: str, discrepancies: list[str]) -> tuple[str, int, int]:
    """Valida el subplugin claude para Claude Code."""
    claude_dir = repo_root / DIR_AECB_CLAUDE
    if not claude_dir.is_dir():
        discrepancies.append(f"No se encontró el subdirectorio del plugin Claude Code '{DIR_AECB_CLAUDE}/'.")
        return "", 0, 0

    claude_data = _load_claude_manifest(claude_dir, discrepancies)
    claude_name = str(claude_data.get("name", "")).strip()
    if claude_name and claude_name != PLUGIN_NAME_AECB_CLAUDE:
        discrepancies.append(f"El nombre del plugin Claude Code ('{claude_name}') no es '{PLUGIN_NAME_AECB_CLAUDE}'.")

    claude_version = str(claude_data.get("version", "")).strip()
    if claude_data and root_version and claude_version != root_version:
        discrepancies.append(
            f"Versión de '{PLUGIN_NAME_AECB_CLAUDE}' ('{claude_version}') distinta de la de '{PLUGIN_NAME_AECB}' ('{root_version}')."
        )

    if not (claude_dir / DIR_SKILLS).is_dir():
        discrepancies.append(f"No existe '{DIR_AECB_CLAUDE}/{DIR_SKILLS}/': Claude Code no cargaría ninguna skill.")

    _check_marketplace(claude_dir, discrepancies)
    _check_hook_targets(claude_dir, discrepancies)
    if (repo_root / DIR_SKILLS).is_dir():
        _check_mirror(repo_root, discrepancies)

    return claude_name, _count_claude_skills(claude_dir), _count_claude_agents(claude_dir)


CI_TEMPLATE = Path("templates") / "github-actions" / "ci-quality-gate.yml"
_RUN_LINE = re.compile(r"^\s*(?:-\s*)?run:\s*(\|)?\s*(.*)$")
_ALLOWED_RUN = re.compile(r"^(npm install|python -m pip install|pip install|python scripts/py/ci_local\.py run)")
_PAID_HINT = re.compile(r"(EXA_API_KEY|FIRECRAWL_API_KEY|exa MCP|firecrawl|stitch\.google\.com/loop)", re.IGNORECASE)


def _template_commands(text: str) -> list[str]:
    """Comandos de los pasos ``run:`` de un workflow (una línea o bloque ``|``)."""
    commands: list[str] = []
    lines = text.splitlines()
    for idx, line in enumerate(lines):
        match = _RUN_LINE.match(line)
        if not match:
            continue
        if match.group(2):
            commands.append(match.group(2).strip())
            continue
        indent = len(line) - len(line.lstrip())
        for nxt in lines[idx + 1:]:
            if nxt.strip() and len(nxt) - len(nxt.lstrip()) <= indent:
                break
            if nxt.strip():
                commands.append(nxt.strip())
    return commands


def _check_ci_template(repo_root: Path, discrepancies: list[str]) -> None:
    """La plantilla de Actions solo puede llamar a ci_local.py (paridad con el pre-push local)."""
    template = repo_root / CI_TEMPLATE
    if not template.is_file():
        return
    text = template.read_text(encoding="utf-8", errors="replace")
    extra = [cmd for cmd in _template_commands(text) if not _ALLOWED_RUN.match(cmd)]
    if extra:
        discrepancies.append(f"'{CI_TEMPLATE.as_posix()}' ejecuta pasos que ci_local.py no ejecuta: {extra[0]}")
    if "ci_local.py run" not in text:
        discrepancies.append(f"'{CI_TEMPLATE.as_posix()}' no llama a 'python scripts/py/ci_local.py run'.")


def _check_paid_skills(repo_root: Path, discrepancies: list[str]) -> None:
    """Toda skill que dependa de una API de pago declara ``cost: paid`` (presupuesto 0 $)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import aecb_config  # noqa: PLC0415

    for skill_md in sorted((repo_root / DIR_SKILLS).glob("*/SKILL.md")):
        name = skill_md.parent.name
        head = skill_md.read_text(encoding="utf-8", errors="replace")[:600]
        if _PAID_HINT.search(head) and aecb_config.skill_cost(skill_md) != "paid":
            discrepancies.append(f"La skill '{name}' usa una API de pago y no declara 'cost: paid' en su frontmatter.")


# Eventos de Claude Code sin equivalente en Antigravity (asimetría documentada en
# MANUAL_aecb_claude_parity_and_migration.md): se cubren con Stop + TTL y con `claim`. Notification
# (avisos de permiso) lo suple la status line del CLI de Antigravity (MANUAL_ui.md §4.1).
HOOK_ASYMMETRY_EVENTS = frozenset({
    "PreCompact", "SessionEnd", "Notification", "ConfigChange", "StopFailure", "Interrupt",
})
# Scripts de hook exclusivos de Claude Code (asimetría documentada: Antigravity carga
# rules/AGENTS.md de forma nativa; Claude Code inyecta un índice condensado en SessionStart).
HOOK_ASYMMETRY_SCRIPTS: dict[str, frozenset[str]] = {
    "SessionStart": frozenset({"session_start_rules.py"}),
}
# Asimetría de intérprete (#143, P-07): claude usa `P=$(command -v python || command -v python3)`
# porque Claude Code lanza los hooks en un shell POSIX (Git Bash en Windows). Antigravity no garantiza
# ese shell en Windows, así que aecb-agy/hooks.json usa `${AECB_PYTHON}` (resuelto al instalar).
AGY_HOOK_INTERPRETER = "${AECB_PYTHON} "
AGY_HOOK_INTERPRETERS: tuple[str, ...] = (AGY_HOOK_INTERPRETER, "python ")
_POSIX_SUBSHELL = "$("
AGY_PLUGIN_ROOT_REF = "${AECB_PLUGIN_ROOT}/"
FILE_HOOKS = "hooks.json"
AGY_HOOKS = Path(DIR_AECB_AGY, FILE_HOOKS)
DIR_SCRIPTS_PREFIX = "scripts/"
_HOOK_PY = re.compile(r"scripts/(?:py|hooks)/([A-Za-z0-9_]+\.py)")


def hook_coverage(repo_root: Path) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """{evento: scripts de scripts/py} de antigravity y de claude."""
    agy: dict[str, set[str]] = {}
    for group in (_load_json_file(repo_root / AGY_HOOKS) or {}).values():
        for event, entries in (group.items() if isinstance(group, dict) else ()):
            agy.setdefault(event, set()).update(_HOOK_PY.findall(json.dumps(entries)))
    ecc_hooks = (_load_json_file(repo_root / DIR_AECB_CLAUDE / "hooks" / FILE_HOOKS) or {}).get("hooks") or {}
    ecc = {event: set(_HOOK_PY.findall(json.dumps(entries))) for event, entries in ecc_hooks.items()}
    return agy, ecc


_HOOK_COMMAND = re.compile(r'"command":\s*("(?:[^"\\]|\\.)*")')


def _agy_hook_commands(repo_root: Path) -> list[str]:
    """Todos los `command` de aecb-agy/hooks.json (misma técnica que hook_coverage: JSON serializado)."""
    raw = json.dumps(_load_json_file(repo_root / AGY_HOOKS) or {})
    return [json.loads(match) for match in _HOOK_COMMAND.findall(raw)]


_HOOK_TARGET = re.compile(r"\$\{(?:AECB|CLAUDE)_PLUGIN_ROOT\}/((?:scripts)/[A-Za-z0-9_./-]+\.py)")


def missing_hook_scripts(repo_root: Path) -> list[str]:
    """RF-14 (#141): cada script que nombran los hooks existe en el plugin que lo llama.

    Un hook que apunta a un script inexistente bloquea todas las sesiones (caché 4.4.0, #122).
    """
    problems: list[str] = []
    for hooks_file, plugin_root in ((repo_root / AGY_HOOKS, repo_root),
                                    (repo_root / DIR_AECB_CLAUDE / "hooks" / FILE_HOOKS, repo_root / DIR_AECB_CLAUDE)):
        if not hooks_file.is_file():
            continue
        text = hooks_file.read_text(encoding="utf-8")
        for rel in sorted(set(_HOOK_TARGET.findall(text))):
            if not (plugin_root / rel).is_file():
                problems.append(f"{hooks_file.relative_to(repo_root).as_posix()} apunta a un script inexistente: {rel}.")
    return problems


def _check_hook_parity(repo_root: Path, discrepancies: list[str]) -> None:
    """RF-11: mismos momentos y mismos motores Python en los dos plugins, salvo la asimetría declarada."""
    agy, ecc = hook_coverage(repo_root)
    if not agy or not ecc:
        return
    shared = set(ecc) - HOOK_ASYMMETRY_EVENTS
    if set(agy) != shared:
        discrepancies.append(f"Eventos de hooks distintos: aecb={sorted(agy)}, claude sin asimetrías={sorted(shared)}.")
    for event in sorted(shared & set(agy)):
        ecc_expected = ecc[event] - HOOK_ASYMMETRY_SCRIPTS.get(event, frozenset())
        if agy[event] != ecc_expected:
            discrepancies.append(f"Hooks '{event}' con motores distintos: aecb={sorted(agy[event])}, claude={sorted(ecc_expected)}.")
    for command in _agy_hook_commands(repo_root):
        if not command.startswith(AGY_HOOK_INTERPRETERS) or _POSIX_SUBSHELL in command:
            discrepancies.append(f"hooks.json debe lanzar '{AGY_HOOK_INTERPRETER.strip()}' sin sintaxis POSIX: {command[:80]}")
    discrepancies.extend(missing_hook_scripts(repo_root))
    agy_file = repo_root / AGY_HOOKS
    raw = agy_file.read_text(encoding="utf-8") if agy_file.is_file() else ""
    if DIR_SCRIPTS_PREFIX in raw.replace(AGY_PLUGIN_ROOT_REF + DIR_SCRIPTS_PREFIX, ""):
        discrepancies.append(f"hooks.json usa rutas relativas: usa '{AGY_PLUGIN_ROOT_REF}scripts/py/...'.")


AGY_ROOT_REF = re.compile(r"\$\{AECB_PLUGIN_ROOT\}/([A-Za-z0-9_./-]+)")


def _check_agy_hook_targets(repo_root: Path, discrepancies: list[str]) -> None:
    """H-13 (#122): cada script de aecb-agy/hooks.json debe existir (se instala desde la raíz genérica). Un hook
    que apunta a un script borrado hace que Python salga con 2, que en PreToolUse se lee como bloqueo."""
    agy_file = repo_root / AGY_HOOKS
    if not agy_file.is_file():
        return
    for rel in sorted(set(AGY_ROOT_REF.findall(agy_file.read_text(encoding="utf-8")))):
        if not (repo_root / rel).is_file():
            discrepancies.append(f"hooks.json referencia '{rel}', que no existe en el plugin aecb.")


def _check_workflow_skeleton(repo_root: Path, discrepancies: list[str]) -> None:
    """RF-05/RF-06: todos los workflows (propios y heredados) cumplen el esqueleto común."""
    for item in workflow_skeleton.audit(repo_root):
        discrepancies.append(f"El workflow '{item.key}' no sigue el esqueleto común: {'; '.join(item.problems)}")


PLUGIN_TREES: tuple[str, ...] = (
    "aecb-cc/", "aecb-agy/", "aecb-llm/", "aecb-secdev/", "aecb-factory/",
    "skills/", "agents/", "rules/", DIR_SCRIPTS_PREFIX, "templates/",
)


def _check_consumer_refs(repo_root: Path, discrepancies: list[str]) -> None:
    """RF-14: ninguno de los dos plugins nombra a un proyecto consumidor (``consumer_refs``)."""
    _terms, hits = consumer_refs.audit(repo_root)
    in_plugins = [h for h in hits if h.path.startswith(PLUGIN_TREES)]
    for hit in in_plugins[:10]:
        discrepancies.append(f"Referencia a un proyecto consumidor en {hit.path}:{hit.line} ('{hit.term}').")
    if len(in_plugins) > 10:
        discrepancies.append(f"... y {len(in_plugins) - 10} referencias más (python scripts/py/consumer_refs.py).")


_IGNORED_PARTS = frozenset({".git", "__pycache__", ".pytest_cache", "node_modules"})


def _repo_files(repo_root: Path) -> list[str]:
    """Ficheros versionados (git ls-files) o, fuera de git, todos menos los ignorados."""
    try:
        out = subprocess.run(["git", "-C", str(repo_root), "ls-files", "-z"], capture_output=True, text=True, check=True)
        files = [f for f in out.stdout.split("\0") if f]
    except (OSError, subprocess.CalledProcessError):
        files = []
    if files:
        return files
    return [p.relative_to(repo_root).as_posix() for p in repo_root.rglob("*")
            if p.is_file() and not _IGNORED_PARTS.intersection(p.relative_to(repo_root).parts)]


LEGACY_ROOT_DIRS: tuple[str, ...] = ("antigravity", "claude", "llm")
LEGACY_PLUGIN_NAMES: frozenset[str] = frozenset({
    "antigravity", "claude", "llm", "aecb-claude",
    "claude-angular", "claude-go", "claude-python", "claude-java-spring",
    "claude-network-infra", "claude-shared", "claude-extras",
})
_PLUGIN_MANIFEST_FILES: tuple[str, ...] = (
    FILE_PLUGIN_JSON,
    FILE_PACKAGE_JSON,
    f"{DIR_CLAUDE_PLUGIN}/{FILE_PLUGIN_JSON}",
    f"{DIR_CLAUDE_PLUGIN}/{FILE_MARKETPLACE_JSON}",
)


def _manifest_plugin_names(data: dict[str, Any]) -> list[str]:
    names = [str(data.get("name", "")).strip()]
    plugins = data.get("plugins")
    if isinstance(plugins, list):
        names.extend(str(item.get("name", "")).strip() for item in plugins if isinstance(item, dict))
    return [n for n in names if n]


def _iter_plugin_manifests(repo_root: Path) -> list[Path]:
    manifests: list[Path] = []
    for base in sorted(p for p in repo_root.glob("aecb-*") if p.is_dir()):
        for rel in _PLUGIN_MANIFEST_FILES:
            candidate = base / rel
            if candidate.is_file():
                manifests.append(candidate)
        packs_dir = base / DIR_PACKS
        if packs_dir.is_dir():
            manifests.extend(sorted(packs_dir.glob(f"*/{DIR_CLAUDE_PLUGIN}/{FILE_PLUGIN_JSON}")))
    return manifests


def _check_legacy_plugin_names(repo_root: Path, discrepancies: list[str]) -> None:
    """Vigila carpetas raíz heredadas y nombres de plugin anteriores al renombrado canónico (ADR-0009)."""
    for old_dir in LEGACY_ROOT_DIRS:
        if (repo_root / old_dir).is_dir():
            discrepancies.append(f"Directorio heredado '{old_dir}/' presente en la raíz: usa 'aecb-*' (ADR-0009).")
    for manifest in _iter_plugin_manifests(repo_root):
        data = _load_json_file(manifest) or {}
        rel = manifest.relative_to(repo_root).as_posix()
        for name in _manifest_plugin_names(data):
            if name in LEGACY_PLUGIN_NAMES:
                discrepancies.append(f"'{rel}' declara nombre heredado '{name}': usa el prefijo canónico 'aecb-*' (ADR-0009).")


CANONICAL_ORG = "AECB75"
LEGACY_ORG_TYPO = "ACB" + "75"
_ORG_TYPO_EXCLUDED: frozenset[str] = frozenset({
    "scripts/py/tests/test_audit_plugin_parity.py",
})
_MAX_ORG_TYPO_HITS = 20


def _find_org_typo_lines(path: Path) -> list[int]:
    if not path.is_file():
        return []
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []
    if LEGACY_ORG_TYPO not in text:
        return []
    return [idx for idx, line in enumerate(text.splitlines(), start=1) if LEGACY_ORG_TYPO in line]


def _check_canonical_org_refs(repo_root: Path, discrepancies: list[str]) -> None:
    """Impide regresiones del typo de organización en manifiestos y ficheros versionados."""
    candidates: list[str] = []
    seen: set[str] = set()
    for manifest in _iter_plugin_manifests(repo_root):
        rel = manifest.relative_to(repo_root).as_posix()
        seen.add(rel)
        candidates.append(rel)
    for rel in _repo_files(repo_root):
        if rel not in seen and rel not in _ORG_TYPO_EXCLUDED:
            seen.add(rel)
            candidates.append(rel)
    hits: list[tuple[str, int]] = []
    for rel in candidates:
        for line_no in _find_org_typo_lines(repo_root / rel):
            hits.append((rel, line_no))
    for rel, line_no in hits[:_MAX_ORG_TYPO_HITS]:
        discrepancies.append(
            f"Organización incorrecta '{LEGACY_ORG_TYPO}' en {rel}:{line_no}: usa '{CANONICAL_ORG}'."
        )
    if len(hits) > _MAX_ORG_TYPO_HITS:
        discrepancies.append(
            f"... y {len(hits) - _MAX_ORG_TYPO_HITS} referencias más a '{LEGACY_ORG_TYPO}' (usa '{CANONICAL_ORG}')."
        )


def audit_parity(repo_root: Path) -> ParityAuditResult:
    """
    Ejecuta la auditoría de paridad completa entre Anything Everything Can Believe y Claude Code.
    """
    discrepancies: list[str] = []

    root_name = _check_root_plugin(repo_root, discrepancies)
    root_data = _load_json_file(repo_root / DIR_AECB_AGY / FILE_PLUGIN_JSON) or {}
    root_version = str(root_data.get("version", "")).strip()
    claude_name, claude_skills_count, claude_agents_count = _check_claude_plugin(repo_root, root_version, discrepancies)
    _check_registry(repo_root, discrepancies)
    _check_doctor_parity(repo_root, discrepancies)
    _check_ci_template(repo_root, discrepancies)
    _check_paid_skills(repo_root, discrepancies)
    _check_workflow_skeleton(repo_root, discrepancies)
    _check_hook_parity(repo_root, discrepancies)
    _check_agy_hook_targets(repo_root, discrepancies)
    _check_consumer_refs(repo_root, discrepancies)
    _check_legacy_plugin_names(repo_root, discrepancies)
    _check_canonical_org_refs(repo_root, discrepancies)

    root_skills_count = _count_dirs(repo_root / DIR_SKILLS)
    root_agents_count = _count_md(repo_root / DIR_AGENTS)

    is_valid = len(discrepancies) == 0
    status = STATUS_PASS if is_valid else STATUS_FAIL

    return ParityAuditResult(
        status=status,
        is_valid=is_valid,
        root_plugin_name=root_name,
        claude_plugin_name=claude_name,
        skills_count=root_skills_count,
        claude_skills_count=claude_skills_count,
        discrepancies=tuple(discrepancies),
        agents_count=root_agents_count,
        claude_agents_count=claude_agents_count,
    )


def print_report(result: ParityAuditResult) -> None:
    """Muestra el reporte legible de paridad."""
    color_code = "\033[92m" if result.is_valid else "\033[91m"
    reset_code = "\033[0m"

    logger.info("=======================================================")
    logger.info("   AUDITORIA DE PARIDAD MULTI-HARNESS (antigravity <-> claude)   ")
    logger.info("=======================================================")
    logger.info(f"Estado de Paridad:        {color_code}[{result.status}]{reset_code}")
    logger.info(f"Plugin Antigravity:       {result.root_plugin_name or 'N/A'}")
    logger.info(f"Subplugin Claude Code:    {result.claude_plugin_name or 'N/A'}")
    logger.info(f"Habilidades Antigravity:  {result.skills_count}")
    logger.info(f"Habilidades Claude Code:  {result.claude_skills_count}")
    logger.info(f"Subagentes Antigravity:   {result.agents_count}")
    logger.info(f"Subagentes Claude Code:   {result.claude_agents_count}")

    if result.discrepancies:
        logger.info("\nDiscrepancias Detectadas:")
        for disc in result.discrepancies:
            logger.info(f"  - {disc}")
    logger.info("=======================================================\n")


def parse_args(args: Sequence[str] | None = None) -> argparse.Namespace:
    """Parsea los argumentos de línea de comandos."""
    parser = argparse.ArgumentParser(
        description="Auditoría de paridad multi-harness entre Anything Everything Can Believe (aecb) y Claude Code (claude)."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path("."),
        help="Ruta raíz del repositorio (por defecto actual)."
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Solo verifica y retorna código de salida 0 o 1 sin reporte verboso."
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Salida en formato JSON estructurado."
    )
    return parser.parse_args(args)


def main(args: Sequence[str] | None = None) -> int:
    """Punto de entrada principal."""
    parsed = parse_args(args)
    repo_root = parsed.repo_root.resolve()

    result = audit_parity(repo_root)

    if parsed.json:
        print(json.dumps(result.to_dict(), indent=2))
    elif not parsed.check_only:
        print_report(result)

    return 0 if result.is_valid else 1


if __name__ == "__main__":
    sys.exit(main())
