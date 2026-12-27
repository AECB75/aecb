#!/usr/bin/env python3
"""Sincronizador multiplataforma de aecb en Python puro (aecb_sync.py).

Reemplaza ``scripts/sh/aecb-sync.sh`` y ``scripts/ps1/aecb-sync.ps1`` (ADR-0001,
ADR-0004). Prepara la copia nueva en un directorio temporal y la aplica al destino
mediante ``install_manifest.py``, respetando ``AECB_BUDGET`` / ``paid_allowed()``
y expandiendo ``${AECB_PLUGIN_ROOT}`` en ``hooks.json``.

Uso:
  python3 scripts/py/aecb_sync.py --phase generic --dest ~/.gemini/config/plugins/aecb-agy
  python3 scripts/py/aecb_sync.py --phase all --dry-run
  python3 scripts/py/aecb_sync.py --repo /ruta/a/repo [--auto]
  python3 scripts/py/aecb_sync.py status [--dest <dir>]
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import shutil
import sys
import tempfile
from collections.abc import Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_config  # noqa: E402
import aecb_python  # noqa: E402
import install_manifest  # noqa: E402
import repo_profiles  # noqa: E402
import stack_profiles  # noqa: E402

ENCODING = "utf-8"
DEFAULT_REPO_ROOT = _HERE.parent.parent
DEFAULT_PLUGIN_SUBPATH = Path(".gemini", "config", "plugins", "aecb-agy")
DIR_ADAPTER = "aecb-agy"
DIR_SKILLS = "skills"
DIR_AGENTS = "agents"
DIR_RULES = "rules"
DIR_SCRIPTS = "scripts"
DIR_PY = "py"
DIR_CLAUDE_PLUGIN = ".claude-plugin"
DIR_TEMPLATES_SRC = Path("doc", "00-governance", "templates")
DIR_TEMPLATES_DST = Path("templates", "lifecycle")
DIR_INSTINCTS = Path(".data", "instincts")
FILE_PLUGIN_JSON = "plugin.json"
FILE_HOOKS_JSON = "hooks.json"
PLUGIN_ROOT_TOKEN = "${AECB_PLUGIN_ROOT}"
HARNESS_AGY = "agy"
PHASE_STATUS = stack_profiles.PHASE_STATUS
PHASE_ALL = stack_profiles.PHASE_ALL
NOTE_PAID_SKIPPED = "[-] Skill de pago omitida (presupuesto 0 $): "
VALID_PHASES: tuple[str, ...] = (PHASE_STATUS, *stack_profiles.ALL_PROFILE_NAMES, PHASE_ALL)


def default_dest(home: Path | None = None) -> Path:
    return (home or Path.home()) / DEFAULT_PLUGIN_SUBPATH


def _copy_dir(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)


def _stage_skills_and_agents(repo_root: Path, stage: Path, phase: str) -> list[str]:
    notes: list[str] = []
    skills_src = repo_root / DIR_SKILLS
    agents_src = repo_root / DIR_AGENTS
    skills_dst = stage / DIR_SKILLS
    agents_dst = stage / DIR_AGENTS
    if phase == PHASE_ALL:
        notes.extend(_stage_all_catalog(skills_src, agents_src, skills_dst, agents_dst, repo_root))
        return notes
    spec = stack_profiles.get_profile(phase)
    if spec is None:
        raise ValueError(f"Perfil desconocido: '{phase}'.")
    blocked = stack_profiles.blocked_paid_skills(repo_root)
    for skill in spec.skills:
        src = skills_src / skill
        if skill in blocked:
            notes.append(f"{NOTE_PAID_SKIPPED}{skill}")
        elif src.is_dir():
            _copy_dir(src, skills_dst / skill)
            notes.append(f"[+] Skill instalada ({phase}): {skill}")
    for agent in spec.agents:
        src = agents_src / agent
        if src.is_file():
            shutil.copy2(src, agents_dst / agent)
            notes.append(f"[+] Agente instalado ({phase}): {agent}")
    return notes


def _stage_all_catalog(
    skills_src: Path,
    agents_src: Path,
    skills_dst: Path,
    agents_dst: Path,
    repo_root: Path,
) -> list[str]:
    notes = ["[+] Sincronizando catálogo completo optimizado..."]
    if skills_src.is_dir():
        for entry in sorted(skills_src.iterdir()):
            if entry.is_dir():
                _copy_dir(entry, skills_dst / entry.name)
    if agents_src.is_dir():
        for agent in sorted(agents_src.glob("*.md")):
            shutil.copy2(agent, agents_dst / agent.name)
    for paid in sorted(stack_profiles.blocked_paid_skills(repo_root)):
        target = skills_dst / paid
        if target.exists():
            shutil.rmtree(target)
            notes.append(f"{NOTE_PAID_SKIPPED}{paid}")
    notes.append("[OK] Catálogo completo optimizado sincronizado.")
    return notes


def _stage_adapter_assets(
    repo_root: Path,
    stage: Path,
    dest: Path,
    python: str | None = None,
) -> list[str]:
    notes: list[str] = []
    adapter_skills_dir = repo_root / DIR_ADAPTER / DIR_SKILLS
    if adapter_skills_dir.is_dir():
        for entry in sorted(adapter_skills_dir.iterdir()):
            if entry.is_dir():
                _copy_dir(entry, stage / DIR_SKILLS / entry.name)
                notes.append(f"[+] Skill del adaptador {DIR_ADAPTER}: {entry.name}")
    rules_src = repo_root / DIR_RULES
    if rules_src.is_dir():
        for rule in sorted(rules_src.glob("*.md")):
            shutil.copy2(rule, stage / DIR_RULES / rule.name)
        notes.append(f"[+] Reglas sincronizadas -> {stage / DIR_RULES}")
    plugin_json = repo_root / DIR_ADAPTER / FILE_PLUGIN_JSON
    if plugin_json.is_file():
        shutil.copy2(plugin_json, stage / FILE_PLUGIN_JSON)
    plugin_meta = repo_root / DIR_ADAPTER / DIR_CLAUDE_PLUGIN
    if plugin_meta.is_dir():
        _copy_dir(plugin_meta, stage / DIR_CLAUDE_PLUGIN)
    hooks_src = repo_root / DIR_ADAPTER / FILE_HOOKS_JSON
    if hooks_src.is_file():
        text = aecb_python.render_hooks_json(hooks_src.read_text(encoding=ENCODING), dest, python)
        (stage / FILE_HOOKS_JSON).write_text(text, encoding=ENCODING)
    return notes


def _stage_scripts_and_templates(repo_root: Path, stage: Path) -> None:
    py_dst = stage / DIR_SCRIPTS / DIR_PY
    py_dst.mkdir(parents=True, exist_ok=True)
    py_src = repo_root / DIR_SCRIPTS / DIR_PY
    if py_src.is_dir():
        for script in sorted(py_src.glob("*.py")):
            if script.is_file():
                shutil.copy2(script, py_dst / script.name)
    templates_src = repo_root / DIR_TEMPLATES_SRC
    if templates_src.is_dir():
        _copy_dir(templates_src, stage / DIR_TEMPLATES_DST)


def stage_plugin(
    repo_root: Path,
    stage: Path,
    dest: Path,
    phase: str,
    python: str | None = None,
) -> list[str]:
    """Prepara el árbol completo del plugin en ``stage`` para ``phase``."""
    for subdir in (DIR_SKILLS, DIR_AGENTS, DIR_RULES):
        (stage / subdir).mkdir(parents=True, exist_ok=True)
    notes = _stage_skills_and_agents(repo_root, stage, phase)
    notes.extend(_stage_adapter_assets(repo_root, stage, dest, python=python))
    _stage_scripts_and_templates(repo_root, stage)
    return notes


def _clean_dest(dest: Path) -> None:
    print(f"[+] Limpiando directorio destino: {dest}")
    for sub in (DIR_SKILLS, DIR_AGENTS, DIR_RULES):
        old = dest / sub
        if old.exists():
            shutil.rmtree(old)


def print_status(dest: Path) -> int:
    skills_dir = dest / DIR_SKILLS
    agents_dir = dest / DIR_AGENTS
    skills = sorted(p.name for p in skills_dir.iterdir() if p.is_dir()) if skills_dir.is_dir() else []
    agents = sorted(p.name for p in agents_dir.glob("*.md")) if agents_dir.is_dir() else []
    print(f"=== Anything Everything Can Believe (aecb) Status ({dest}) ===")
    print(f"Skills ({len(skills)}):")
    for name in skills:
        print(f"  {name}")
    print(f"Agents ({len(agents)}):")
    for name in agents:
        print(f"  {name}")
    return 0


@dataclass(frozen=True)
class SyncOptions:
    """Opciones de sincronización para ``sync_phase``."""

    hard: bool = False
    force: bool = False
    dry_run: bool = False
    clean: bool = False
    python: str | None = None


def sync_phase(
    repo_root: Path,
    dest: Path,
    phase: str,
    options: SyncOptions | None = None,
) -> int:
    """Sincroniza ``phase`` desde ``repo_root`` hacia ``dest`` usando install_manifest."""
    opts = options or SyncOptions()
    if phase in stack_profiles.RETIRED_PHASES:
        names = ", ".join(stack_profiles.STACK_PROFILES)
        print(f"[!] La fase '{phase}' se retiró: usa los perfiles de stack ({names}).", file=sys.stderr)
        return 1
    if phase not in stack_profiles.ALL_PROFILE_NAMES and phase != PHASE_ALL:
        print(f"[ERROR] Fase desconocida: '{phase}'. Válidas: {', '.join(VALID_PHASES)}.", file=sys.stderr)
        return 1
    if opts.clean and not opts.dry_run:
        _clean_dest(dest)
    with tempfile.TemporaryDirectory(prefix="aecb-sync-") as tmp:
        stage = Path(tmp)
        for note in stage_plugin(repo_root, stage, dest, phase, python=opts.python):
            print(note)
        if not opts.dry_run:
            (dest / DIR_INSTINCTS).mkdir(parents=True, exist_ok=True)
        argv = [
            "apply",
            "--stage",
            str(stage),
            "--dest",
            str(dest),
            "--harness",
            HARNESS_AGY,
            "--profile",
            phase,
            "--repo-root",
            str(repo_root),
        ]
        if opts.hard:
            argv.append("--hard")
        if opts.force:
            argv.append("--force")
        if opts.dry_run:
            argv.append("--dry-run")
        rc = install_manifest.main(argv)
    if rc == 0:
        print(f"[OK] aecb-sync terminado ({dest}).")
    return rc


def _delegate_repo(repo: Path, aecb_root: Path, phase_opt: str | None, auto: bool) -> int:
    action = "status" if phase_opt == PHASE_STATUS else "install"
    argv = [action, "--repo", str(repo), "--aecb-root", str(aecb_root)]
    if auto and action == "install":
        argv.append("--auto")
    return repo_profiles.main(argv)


def _normalize_positional(args: argparse.Namespace) -> tuple[str, Path]:
    phase = args.phase or args.phase_pos or PHASE_STATUS
    dest_raw = args.dest or args.dest_pos
    dest = Path(dest_raw).expanduser() if dest_raw else default_dest()
    return phase, dest


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sincronizador de aecb (100 % Python stdlib).")
    parser.add_argument("phase_pos", nargs="?", default=None, help="Fase opcional posicional (status, generic, all...).")
    parser.add_argument("dest_pos", nargs="?", default=None, help="Directorio destino opcional posicional.")
    parser.add_argument("--phase", default=None, help=f"Fase o perfil: {', '.join(VALID_PHASES)}.")
    parser.add_argument("--dest", default=None, help="Directorio destino del plugin aecb-agy.")
    parser.add_argument("--repo", type=Path, default=None, help="Repositorio consumidor para instalar perfiles declarados.")
    parser.add_argument("--aecb-root", type=Path, default=DEFAULT_REPO_ROOT, help="Raíz del repositorio aecb.")
    parser.add_argument("--auto", action="store_true", help="Con --repo y sin declaración, detecta perfiles.")
    parser.add_argument("--clean", action="store_true", help="Limpia skills/agents/rules antes de sincronizar.")
    parser.add_argument("--hard", action="store_true", help="Borra los ficheros que el perfil ya no trae.")
    parser.add_argument("--force", action="store_true", help="Pisa también los ficheros editados a mano.")
    parser.add_argument("--dry-run", action="store_true", help="Muestra qué cambiaría sin escribir.")
    parser.add_argument(
        "--python",
        default=sys.executable or aecb_python.DEFAULT_PYTHON_BIN,
        help="Ruta del intérprete Python para sustituir ${AECB_PYTHON} en hooks.json.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding=ENCODING)
    args = parse_args(argv)
    aecb_root = args.aecb_root.resolve()
    if args.repo is not None:
        phase_opt = args.phase or args.phase_pos
        return _delegate_repo(args.repo.resolve(), aecb_root, phase_opt, args.auto)
    phase, dest = _normalize_positional(args)
    if phase == PHASE_STATUS:
        return print_status(dest)
    return sync_phase(
        aecb_root,
        dest,
        phase,
        SyncOptions(
            hard=args.hard,
            force=args.force,
            dry_run=args.dry_run,
            clean=args.clean,
            python=args.python,
        ),
    )


if __name__ == "__main__":
    sys.exit(main())
