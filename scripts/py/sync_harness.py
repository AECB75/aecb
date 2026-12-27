#!/usr/bin/env python3
"""
Sincronizador de la distribución hermana claude (Claude Code) (sync_harness.py).

Claude Code solo carga los archivos que viven dentro de la carpeta del plugin,
así que claude/ necesita su propia copia de las skills, subagentes, reglas y
motores Python que usan sus hooks. Este script la genera desde la raíz del
repositorio (fuente única de verdad) y, con --check, detecta deriva sin escribir.

Para no cargar el catálogo completo en cada sesión, el reparto sigue los perfiles
de stack de scripts/py/stack_profiles.py (ADR-0004): el plugin núcleo claude lleva el
perfil global `generic`; cada perfil de stack se publica como paquete opcional
claude/packs/<perfil>/ (plugin `claude-<perfil>`) y lo que no está en ningún
perfil va al paquete `extras`. Cada usuario o repo habilita solo los paquetes que
necesita. Sin stack_profiles.py todo va al núcleo.

Uso:
  python scripts/py/sync_harness.py            # regenera los espejos
  python scripts/py/sync_harness.py --check    # solo verifica (exit 0 / 1)
  python scripts/py/sync_harness.py --json     # informe estructurado
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import logging
from pathlib import Path
import shutil
import sys
from collections.abc import Iterable, Sequence

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("sync-harness")

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
import aecb_config  # noqa: E402
import harness_registry  # noqa: E402
import stack_profiles  # noqa: E402

DEFAULT_HARNESS = "claude"
STATUS_IN_SYNC = "IN_SYNC"
STATUS_DRIFT = "DRIFT"
STATUS_SYNCED = "SYNCED"

# Motores Python que necesitan los hooks y comandos de claude (con sus dependencias).
MIRRORED_PY_MODULES: tuple[str, ...] = (
    "self_improve.py",
    "self_improve_capture.py",
    "self_improve_promote.py",
    "self_improve_score.py",
    "harness_registry.py",
    "aecb_doctor.py",
    "aecb_config.py",
    "aecb_statusline.py",
    "aecb_notify.py",
    "aecb_python.py",
    "aecb_ui.py",
    "aecb_ccusage.py",
    "ci_local.py",
    "aecb_private.py",
    "aecb_llm_locate.py",
    "aecb_llm_private_guard.py",
    "instinct_manager.py",
    "security_audit.py",
    "security_policy.py",
    "security_governance.py",
    "security_md.py",
    "supply_chain_audit.py",
    "sast_adapters.py",
    "security_events.py",
    "hook_supply_guard.py",
    "hook_manifest_guard.py",
    "hook_mode_guard.py",
    "workflow_mode.py",
    "workspace_audit.py",
    "docs_map.py",
    "doc_templates.py",
    "hook_safety.py",
    "hook_pretool.py",
    "hook_post_write.py",
    "hook_config_change.py",
    "workflow_skeleton.py",
    "consumer_refs.py",
    "doctor_core.py",
    "doctor_checks.py",
    "install_manifest.py",
    "backlog.py",
    "backlog_domain.py",
    "backlog_ports.py",
    "backlog_store.py",
    "backlog_sqlite.py",
    "backlog_worktree.py",
    "backlog_ops.py",
    "backlog_gh.py",
    "backlog_issue_body.py",
    "file_lock.py",
    "bookmarks.py",
    "tracker_adapter.py",
    "gh_projects_sync.py",
    "archive_todo.py",
    "sync_ideas_todo.py",
    "new_lifecycle_task.py",
    "validate_branch.py",
    "push_guard.py",
    "complete_task_pr.py",
    "pr_metadata_check.py",
    "pr_steward.py",
    "pr_steward_ops.py",
    "generate_postmortem.py",
    "agent_worktree.py",
    "agent_worktree_base.py",
    "agent_worktree_guard.py",
    "agent_worktree_provision.py",
    "live_status.py",
    "live_status_collect.py",
    "live_status_render.py",
    "stack_detect.py",
    "feature_list.py",
    "session_init.py",
    "session_gate.py",
    "mutation_gate.py",
    "arch_fitness.py",
    "codemod_gate.py",
    "runtime_probe.py",
    "drift_gc.py",
    "autonomous_loop.py",
    "chaos_loop.py",
    "task_graph.py",
    "workflow_patterns.py",
    "prompt_audit.py",
    "harness_audit.py",
    "env_issue_report.py",
    "mods_check.py",
    "audit_eval.py",
    "audit_html.py",
    "eval_split.py",
    "stack_profiles.py",
    "aecb_sync.py",
    "aecb.py",
    "aecb_registry.py",
    "markdown_lint.py",
    "install_git_hooks.py",
    "git_flow_helper.py",
    "language_purity.py",
    "agy_sdk_adapter.py",
    "agy_sdk_hooks.py",
    "agent_runner.py",
    "skill_router.py",
    "next_steps.py",
)

# Plantillas del lifecycle: el plugin las trae por si el repo consumidor no tiene las suyas.
LIFECYCLE_TEMPLATES_SRC = "doc/00-governance/templates"
LIFECYCLE_TEMPLATES_DST = "templates/lifecycle"
LIFECYCLE_TEMPLATES: tuple[str, ...] = (
    "TEMPLATE_BASE.md",
    "01_TOMA_REQUISITOS_E_IMPACTO.md",
    "02_PLAN_ACCION_ARQUITECTURA.md",
    "03_DOCUMENTACION_Y_RELEASE_NOTES.md",
    "04_PROPUESTA_COMMITS_PR.md",
    "TEMPLATE_ADR.md",
    "TEMPLATE_POSTMORTEM.md",
    "TEMPLATE_DAFO_PROYECTO.md",
    "TEMPLATE_DAFO_PLAN.md",
    "design/DESIGN.md.tmpl",
    "extensions/EXAMPLE_impact_matrix.md",
    "security/README.md",
    "security/EXCEPTIONS.md",
    "security/SECURITY.md.tmpl",
    "security/SECURITY.component.md.tmpl",
    "security/VERIFICATION_MATRIX.md",
    "security/SECURITY_BACKLOG.md",
    "security/evidences/README.md",
)

MIRRORED_FILES: tuple[tuple[str, str], ...] = tuple(
    (f"scripts/py/{name}", f"scripts/py/{name}") for name in MIRRORED_PY_MODULES
) + tuple(
    (f"{LIFECYCLE_TEMPLATES_SRC}/{name}", f"{LIFECYCLE_TEMPLATES_DST}/{name}") for name in LIFECYCLE_TEMPLATES
) + (
    ("rules/AGENTS.md", "rules/AGENTS.md"),
)

# Addons con código propio que necesitan módulos genéricos de la raíz (sin depender de
# los plugins de harness): se copian a <addon>/scripts/py/ y --check vigila la deriva.
ADDON_MIRRORS: dict[str, tuple[str, ...]] = {
    "aecb-llm": ("aecb_config.py", "aecb_private.py"),
}

CORE_PROFILE = "generic"
PACK_EXTRAS = "extras"
PACK_SHARED = "shared"
DIR_PACKS = "packs"
DIR_SKILLS = "skills"
DIR_AGENTS = "agents"
PACK_PREFIX = "aecb-"  # por defecto; cada harness declara el suyo en harnesses.json
FILE_PLUGIN_MANIFEST = ".claude-plugin/plugin.json"
FILE_MARKETPLACE = ".claude-plugin/marketplace.json"
FILE_ICON = ".claude-plugin/icon.png"
FILE_README = "README.md"
PY_DIR = Path("scripts", "py")
PROFILES_MODULE = Path("scripts", "py", "stack_profiles.py")
MANIFEST_SHARED_KEYS = ("author", "homepage", "repository", "license", "icon")

Source = Path | bytes
Catalog = tuple[set[str], set[str]]

IGNORED_NAMES = frozenset({"__pycache__", ".pytest_cache", ".DS_Store", "Thumbs.db"})
IGNORED_SUFFIXES = (".pyc", ".pyo")


@dataclass(frozen=True)
class SyncReport:
    """Resultado de comparar (o sincronizar) los espejos de claude."""
    status: str
    missing: tuple[str, ...]
    changed: tuple[str, ...]
    extra: tuple[str, ...]

    @property
    def in_sync(self) -> bool:
        return not (self.missing or self.changed or self.extra)

    def to_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["in_sync"] = self.in_sync
        return data


def _is_ignored(path: Path) -> bool:
    return any(part in IGNORED_NAMES for part in path.parts) or path.suffix in IGNORED_SUFFIXES


def _list_files(base: Path) -> dict[str, Path]:
    if not base.is_dir():
        return {}
    files: dict[str, Path] = {}
    for path in sorted(base.rglob("*")):
        rel = path.relative_to(base)
        if path.is_file() and not _is_ignored(rel):
            files[rel.as_posix()] = path
    return files


def _normalized_bytes(path: Path) -> bytes:
    """Contenido con CRLF normalizado a LF, para no marcar deriva por finales de línea de Windows."""
    return path.read_bytes().replace(b"\r\n", b"\n")


def read_profiles(repo_root: Path) -> dict[str, Catalog]:
    """Perfiles {nombre: (skills, agentes .md)} desde stack_profiles.py; {} si no existe en repo_root."""
    if not (repo_root / PROFILES_MODULE).is_file():
        return {}
    return stack_profiles.profiles_as_sets()


def _available(repo_root: Path) -> Catalog:
    skills_dir, agents_dir = repo_root / DIR_SKILLS, repo_root / DIR_AGENTS
    skills = {p.name for p in skills_dir.iterdir() if p.is_dir()} if skills_dir.is_dir() else set()
    agents = {p.name for p in agents_dir.glob("*.md")} if agents_dir.is_dir() else set()
    return skills, agents


def plan_packs(repo_root: Path) -> dict[str, Catalog]:
    """
    Reparto {paquete: (skills, agentes)}; la clave "" es el núcleo claude.
    Cada skill y cada agente vive en un solo paquete: lo que comparten dos o más
    stacks va al paquete "shared" (se instala junto al del stack) y nunca se repite
    lo que ya trae el núcleo. Lo que no está en ningún perfil va a extras, igual que
    las skills de pago: el espejo versionado no depende del presupuesto de cada máquina,
    así que solo llegan a quien instala extras a propósito.
    """
    skills, agents = _available(repo_root)
    paid = set(aecb_config.paid_skills(repo_root / DIR_SKILLS))
    profiles = {name: (s - paid, a) for name, (s, a) in read_profiles(repo_root).items()}
    if CORE_PROFILE not in profiles:
        return {"": (skills, agents)}
    core_skills = profiles[CORE_PROFILE][0] & skills
    core_agents = profiles[CORE_PROFILE][1] & agents
    stacks = {name: ((s & skills) - core_skills, (a & agents) - core_agents)
              for name, (s, a) in profiles.items() if name != CORE_PROFILE}
    shared = (_in_two_or_more(c[0] for c in stacks.values()), _in_two_or_more(c[1] for c in stacks.values()))
    packs: dict[str, Catalog] = {"": (core_skills, core_agents)}
    for name, (p_skills, p_agents) in stacks.items():
        pack = (p_skills - shared[0], p_agents - shared[1])
        if pack[0] or pack[1]:
            packs[name] = pack
    if shared[0] or shared[1]:
        packs[PACK_SHARED] = shared
    used_skills = set().union(*(c[0] for c in packs.values()))
    used_agents = set().union(*(c[1] for c in packs.values()))
    extras = (skills - used_skills, agents - used_agents)
    if extras[0] or extras[1]:
        packs[PACK_EXTRAS] = extras
    return packs


def _in_two_or_more(groups: Iterable[set[str]]) -> set[str]:
    seen: set[str] = set()
    repeated: set[str] = set()
    for group in groups:
        repeated |= seen & group
        seen |= group
    return repeated


def pack_root(pack: str) -> str:
    """Ruta del paquete relativa a claude/ ("" para el núcleo)."""
    return f"{DIR_PACKS}/{pack}/" if pack else ""


def _load_json(path: Path) -> dict[str, object]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _json_bytes(data: object) -> bytes:
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


K_VERSION = "version"
K_DESCRIPTION = "description"


def pack_manifest(core: dict[str, object], pack: str, prefix: str = PACK_PREFIX) -> dict[str, object]:
    """plugin.json de un paquete: nombre propio, misma versión, autoría y relevance (si aplica)."""
    owner = str(core.get("name") or prefix.rstrip("-"))
    manifest: dict[str, object] = {
        "name": f"{prefix}{pack}",
        K_VERSION: core.get(K_VERSION, "0.0.0"),
        K_DESCRIPTION: f"Paquete opcional de {owner} con las skills y subagentes del perfil '{pack}'. Requiere {owner}.",
    }
    manifest.update({k: core[k] for k in MANIFEST_SHARED_KEYS if k in core})
    relevance = stack_profiles.pack_relevance(pack)
    if relevance is not None:
        manifest["relevance"] = relevance
    return manifest


def marketplace_with_packs(market: dict[str, object], core: dict[str, object], packs: Sequence[str],
                           prefix: str = PACK_PREFIX) -> dict[str, object]:
    """Conserva (o reconstruye) la entrada del núcleo (source './') y regenera los packs sin campos inválidos."""
    entries = market.get("plugins", [])
    plugins = [p for p in entries if isinstance(p, dict) and str(p.get("source", "")) == "./"]
    if not plugins and core.get("name"):
        root_entry: dict[str, object] = {
            "name": core["name"],
            K_VERSION: core.get(K_VERSION, "0.0.0"),
            K_DESCRIPTION: core.get(K_DESCRIPTION, ""),
        }
        root_entry.update({k: core[k] for k in MANIFEST_SHARED_KEYS if k in core and k != "icon"})
        root_entry.update({"source": "./", "category": "workflow", "strict": False})
        plugins.append(root_entry)
    for pack in packs:
        entry = pack_manifest(core, pack, prefix)
        entry.pop("icon", None)
        entry.update({"source": f"./{DIR_PACKS}/{pack}", "category": "workflow", "strict": False})
        plugins.append(entry)
    return {**market, "plugins": plugins}


def _harness(repo_root: Path, harness_id: str) -> harness_registry.Harness:
    return harness_registry.load(repo_root).get(harness_id)


def build_mapping(repo_root: Path, harness_id: str = DEFAULT_HARNESS) -> tuple[dict[str, Source], list[str]]:
    """
    Devuelve el mapa {ruta destino relativa a aecb-<harness>: archivo origen o contenido generado}
    y la lista de directorios espejo (relativos a aecb-<harness>) gestionados por completo.
    """
    mapping: dict[str, Source] = {}
    managed_dirs: list[str] = []
    packs = plan_packs(repo_root)
    for pack, catalog in packs.items():
        root = pack_root(pack)
        for kind, names in zip((DIR_SKILLS, DIR_AGENTS), catalog):
            managed_dirs.append(f"{root}{kind}")
            for rel, src in _list_files(repo_root / kind).items():
                if rel.split("/", 1)[0] in names:
                    mapping[f"{root}{kind}/{rel}"] = src
    for src_rel, dst_rel in MIRRORED_FILES:
        src = repo_root / src_rel
        if src.is_file():
            mapping[dst_rel] = src
    _add_pack_manifests(repo_root, _harness(repo_root, harness_id), [p for p in packs if p], mapping)
    return mapping, managed_dirs


def _pack_readme_bytes(core: dict[str, object], pack: str, prefix: str) -> bytes:
    """README autónomo mínimo (>= 40 palabras + comando de instalación) para validar el pack."""
    owner = str(core.get("name") or prefix.rstrip("-"))
    name = f"{prefix}{pack}"
    text = (
        f"# `{name}`\n\n"
        f"Paquete opcional del ecosistema agnóstico **Anything Everything Can Believe (`aecb`)** "
        f"con las habilidades especializadas, subagentes y flujos de trabajo del perfil `{pack}` para Claude Code. "
        f"Requiere el núcleo `{owner}` instalado y mantiene la misma versión y licencia MIT que el plugin principal.\n\n"
        f"```text\n/plugin install {name} --marketplace aecb\n```\n"
    )
    return text.encode("utf-8")


def _add_pack_manifests(repo_root: Path, harness: harness_registry.Harness, stacks: Sequence[str],
                        mapping: dict[str, Source]) -> None:
    if not stacks or not harness.pack_prefix:
        return
    target = harness.root(repo_root)
    core = _load_json(target / harness.manifest)
    icon_src = target / FILE_ICON
    for pack in stacks:
        root_rel = pack_root(pack)
        mapping[f"{root_rel}{harness.manifest}"] = _json_bytes(pack_manifest(core, pack, harness.pack_prefix))
        mapping[f"{root_rel}{FILE_README}"] = _pack_readme_bytes(core, pack, harness.pack_prefix)
        if icon_src.is_file():
            mapping[f"{root_rel}{FILE_ICON}"] = icon_src
    market = _load_json(target / FILE_MARKETPLACE)
    if market:
        mapping[FILE_MARKETPLACE] = _json_bytes(marketplace_with_packs(market, core, stacks, harness.pack_prefix))


def _source_bytes(src: Source) -> bytes:
    return src if isinstance(src, bytes) else _normalized_bytes(src)


def compare(repo_root: Path, harness_id: str = DEFAULT_HARNESS) -> SyncReport:
    """Compara el espejo de un harness con la raíz sin modificar nada."""
    ecc_root = _harness(repo_root, harness_id).root(repo_root)
    mapping, managed_dirs = build_mapping(repo_root, harness_id)
    missing: list[str] = []
    changed: list[str] = []
    for dst_rel, src in sorted(mapping.items()):
        dst = ecc_root / dst_rel
        if not dst.is_file():
            missing.append(dst_rel)
        elif _normalized_bytes(dst) != _source_bytes(src):
            changed.append(dst_rel)
    extra: list[str] = []
    for managed in managed_dirs:
        for rel in _list_files(ecc_root / managed):
            dst_rel = f"{managed}/{rel}"
            if dst_rel not in mapping:
                extra.append(dst_rel)
    report = SyncReport(STATUS_IN_SYNC, tuple(missing), tuple(changed), tuple(sorted(extra)))
    if report.in_sync:
        return report
    return SyncReport(STATUS_DRIFT, report.missing, report.changed, report.extra)


def _prune_empty_dirs(base: Path) -> None:
    if not base.is_dir():
        return
    for path in sorted(base.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()


def sync(repo_root: Path, harness_id: str = DEFAULT_HARNESS) -> SyncReport:
    """Regenera el espejo de un harness y devuelve qué se ha corregido."""
    before = compare(repo_root, harness_id)
    ecc_root = _harness(repo_root, harness_id).root(repo_root)
    mapping, managed_dirs = build_mapping(repo_root, harness_id)
    for dst_rel in before.missing + before.changed:
        dst = ecc_root / dst_rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        src = mapping[dst_rel]
        if isinstance(src, bytes):
            dst.write_bytes(src)
        else:
            shutil.copyfile(src, dst)
    for dst_rel in before.extra:
        (ecc_root / dst_rel).unlink()
    for managed in managed_dirs:
        _prune_empty_dirs(ecc_root / managed)
    status = STATUS_IN_SYNC if before.in_sync else STATUS_SYNCED
    return SyncReport(status, before.missing, before.changed, before.extra)


def addon_compare(repo_root: Path) -> SyncReport:
    """Compara las copias de los addons con la raíz sin modificar nada."""
    missing: list[str] = []
    changed: list[str] = []
    for addon, names in ADDON_MIRRORS.items():
        if not (repo_root / addon).is_dir():
            continue
        for name in names:
            dst = repo_root / addon / PY_DIR / name
            src = repo_root / PY_DIR / name
            if not dst.is_file():
                missing.append(f"{addon}/scripts/py/{name}")
            elif _normalized_bytes(dst) != _normalized_bytes(src):
                changed.append(f"{addon}/scripts/py/{name}")
    status = STATUS_IN_SYNC if not missing and not changed else STATUS_DRIFT
    return SyncReport(status, tuple(missing), tuple(changed), ())


def addon_sync(repo_root: Path) -> SyncReport:
    """Regenera las copias de los addons."""
    before = addon_compare(repo_root)
    for rel in before.missing + before.changed:
        dst = repo_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(repo_root / PY_DIR / Path(rel).name, dst)
    return SyncReport(STATUS_IN_SYNC if before.in_sync else STATUS_SYNCED, before.missing, before.changed, ())


def print_report(report: SyncReport, checking: bool, label: str = "claude") -> None:
    verb = "Faltan" if checking else "Copiados"
    logger.info("Estado %s: [%s]", label, report.status)
    for title, items in ((verb, report.missing), ("Distintos" if checking else "Actualizados", report.changed),
                         ("Sobrantes" if checking else "Eliminados", report.extra)):
        if items:
            logger.info("  %s: %d", title, len(items))
            for item in items[:20]:
                logger.info("    - %s", item)
            if len(items) > 20:
                logger.info("    ... y %d más", len(items) - 20)


def parse_args(args: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Genera, desde la raíz genérica, el espejo de cada harness de harnesses.json que lo declare (mirror: true).")
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parent.parent.parent,
                        help="Raíz del repositorio aecb (por defecto, la de este script).")
    parser.add_argument("--harness", default=None, help="Solo este harness (por defecto, todos los que llevan espejo).")
    parser.add_argument("--check", action="store_true", help="Solo verifica la deriva (exit 1 si la hay).")
    parser.add_argument("--json", action="store_true", help="Salida JSON estructurada.")
    return parser.parse_args(args)


def main(args: Sequence[str] | None = None) -> int:
    parsed = parse_args(args)
    repo_root = parsed.repo_root.resolve()
    try:
        registry = harness_registry.load(repo_root)
        targets = [registry.get(parsed.harness)] if parsed.harness else registry.mirrored()
    except (ValueError, KeyError) as exc:
        logger.error("%s", exc)
        return 1
    reports: dict[str, SyncReport] = {}
    for harness in targets:
        if not harness.root(repo_root).is_dir():
            logger.error("No se encontró '%s/' en %s", harness.dir, repo_root)
            return 1
        reports[harness.id] = compare(repo_root, harness.id) if parsed.check else sync(repo_root, harness.id)
    if not parsed.harness:
        reports["addons"] = addon_compare(repo_root) if parsed.check else addon_sync(repo_root)
    if parsed.json:
        print(json.dumps({k: r.to_dict() for k, r in reports.items()}, indent=2, ensure_ascii=False))
    else:
        for harness_id, report in reports.items():
            label = "addons" if harness_id == "addons" else registry.get(harness_id).dir
            print_report(report, parsed.check, label)
    ok = all(r.in_sync for r in reports.values())
    return 0 if (ok or not parsed.check) else 1


if __name__ == "__main__":
    sys.exit(main())
