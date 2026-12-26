#!/usr/bin/env python3
"""Instalador raíz único y multiplataforma de aecb (install.py).

Sustituye ``install.ps1`` e ``install.sh`` para desplegar cualquiera de los
4 plugins autocontenidos del ecosistema:
  - ``aecb-agy`` (alias: ``agy``)
  - ``aecb-cc``  (alias: ``cc``, deprecado: ``claude``)
  - ``aecb-llm`` (alias: ``llm``)
  - ``aecb-secdev`` (alias: ``secdev``)

Solo Python 3.12+ stdlib pura; cero dependencias externas y cero ``shell=True``.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Callable, Dict, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent
DIR_SCRIPTS = "scripts"
FLAG_REPO_ROOT = "--repo-root"
SCRIPTS_PY = REPO_ROOT / DIR_SCRIPTS / "py"
if str(SCRIPTS_PY) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_PY))

import harness_registry  # noqa: E402

ENCODING = "utf-8"
DEFAULT_TARGET = "aecb-agy"
DEPRECATED_ALIASES: Dict[str, str] = {
    "claude": "El target 'claude' está deprecado; usa 'aecb-cc' o 'cc'.",
}
PROFILE_MINIMAL = "minimal"
PROFILE_FULL = "full"
FILE_HOOKS_JSON = "hooks.json"
FILE_REVIEW_MD = "REVIEW.md"
FILE_SETTINGS_JSON = "settings.json"
FILE_CLAUDE_MD = "CLAUDE.md"
FILE_LOOP_MD = "loop.md"
PRESERVED_TEMPLATE_FILES = frozenset({
    FILE_SETTINGS_JSON,
    FILE_LOOP_MD,
    "security-patterns.yaml",
    "claude-security-guidance.md",
    "managed-mcp.example.json",
})
PLUGIN_ROOT_TOKEN = "${AECB_PLUGIN_ROOT}"
DEFAULT_PLUGINS_HOME = Path(".gemini", "config", "plugins")
CLEANUP_DIRS = frozenset({"__pycache__", "tests"})
ENV_NO_PLUGIN = "AECB_NO_PLUGIN"
ENV_NO_REGISTER_MCP = "AECB_NO_REGISTER_MCP"
MODE_MIRROR_HARNESS = "mirror_harness"
MODE_SYNC_HARNESS = "sync_harness"
MODE_ADDON = "addon"


@dataclass(frozen=True)
class TargetSpec:
    canonical: str
    mode: str
    harness: Optional[harness_registry.Harness] = None
    addon: Optional[harness_registry.Addon] = None


@dataclass(frozen=True)
class InstallContext:
    repo_root: Path
    destination: Optional[Path]
    profile: str
    no_plugin: bool
    no_register_mcp: bool


TargetInstaller = Callable[[TargetSpec, InstallContext], int]


def _load_registry(repo_root: Path) -> harness_registry.Registry:
    try:
        return harness_registry.load(repo_root)
    except ValueError:
        return harness_registry.load(REPO_ROOT)


def _register_aliases(aliases: Dict[str, TargetSpec], spec: TargetSpec, *names: str) -> None:
    for name in names:
        if name and name not in aliases:
            aliases[name] = spec


def build_target_map(registry: harness_registry.Registry) -> Tuple[Dict[str, TargetSpec], Tuple[str, ...]]:
    """Construye el mapa de alias -> TargetSpec desde harnesses.json."""
    aliases: Dict[str, TargetSpec] = {}
    canonicals: list[str] = []
    for harness in registry.harnesses.values():
        mode = MODE_MIRROR_HARNESS if harness.mirror else MODE_SYNC_HARNESS
        spec = TargetSpec(canonical=harness.plugin_id, mode=mode, harness=harness)
        canonicals.append(harness.plugin_id)
        short = harness.plugin_id.removeprefix("aecb-") if harness.plugin_id.startswith("aecb-") else ""
        _register_aliases(aliases, spec, harness.plugin_id, harness.dir, harness.id, short)
    for addon in registry.addons.values():
        spec = TargetSpec(canonical=addon.plugin_id, mode=MODE_ADDON, addon=addon)
        canonicals.append(addon.plugin_id)
        short = addon.plugin_id.removeprefix("aecb-") if addon.plugin_id.startswith("aecb-") else ""
        _register_aliases(aliases, spec, addon.plugin_id, addon.dir, addon.id, short)
    return aliases, tuple(canonicals)


def _default_target(registry: harness_registry.Registry) -> str:
    for harness in registry.harnesses.values():
        if not harness.mirror:
            return harness.plugin_id
    first = next(iter(registry.harnesses.values()), None)
    return first.plugin_id if first is not None else DEFAULT_TARGET


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip() == "1"


def _run_py(script: Path, argv: Sequence[str], *, check_ok: bool = True) -> int:
    proc = subprocess.run([sys.executable, str(script), *argv], check=False)
    if check_ok and proc.returncode != 0:
        print(f"[ERROR] Falló {script.name} (exit {proc.returncode}).", file=sys.stderr)
    return int(proc.returncode)


def _register_claude_plugin(source_dir: Path, plugin_ref: str, no_plugin: bool) -> None:
    if no_plugin:
        print("[i] --no-plugin: se omite la instalación del plugin en Claude Code.")
        return
    claude_bin = shutil.which("claude")
    if claude_bin:
        print(f"[+] Registrando marketplace local e instalando {plugin_ref} en Claude Code...")
        subprocess.run([claude_bin, "plugin", "marketplace", "add", str(source_dir)], check=False)
        subprocess.run([claude_bin, "plugin", "install", plugin_ref], check=False)
        return
    print("[!] No se encontró el CLI 'claude'. Instala el plugin manualmente con:")
    print(f'    claude plugin marketplace add "{source_dir}"')
    print(f"    claude plugin install {plugin_ref}")


def _copy_addon_tree(src: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dest, dirs_exist_ok=True)
    for item in sorted(dest.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        if item.is_dir() and item.name in CLEANUP_DIRS:
            shutil.rmtree(item, ignore_errors=True)


def _copy_project_template(source_dir: Path, destination: Path) -> None:
    template_dir = source_dir / "project-template"
    print(f"[+] Copiando plantilla de proyecto ({FILE_CLAUDE_MD} + .claude/) a: {destination}")
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copy2(template_dir / FILE_CLAUDE_MD, destination / FILE_CLAUDE_MD)
    src_review = template_dir / FILE_REVIEW_MD
    dst_review = destination / FILE_REVIEW_MD
    if src_review.is_file() and not dst_review.exists():
        shutil.copy2(src_review, dst_review)
    src_claude = template_dir / ".claude"
    dst_claude = destination / ".claude"
    dst_claude.mkdir(parents=True, exist_ok=True)
    if not src_claude.is_dir():
        return
    base_resolved = dst_claude.resolve()
    for src_file in sorted(src_claude.rglob("*")):
        if not src_file.is_file():
            continue
        rel = src_file.relative_to(src_claude)
        dst_file = (dst_claude / rel).resolve()
        if base_resolved not in dst_file.parents:
            raise ValueError(f"Ruta fuera del destino de plantilla: {rel}")
        if rel.as_posix() in PRESERVED_TEMPLATE_FILES and dst_file.exists():
            print(f"[i] Se conserva {dst_file} existente.")
            continue
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_file, dst_file)


def _install_mirror_harness(spec: TargetSpec, ctx: InstallContext) -> int:
    assert spec.harness is not None
    harness = spec.harness
    source_dir = harness.root(ctx.repo_root)
    sync_script = ctx.repo_root / DIR_SCRIPTS / "py" / "sync_harness.py"
    print(f"[+] Sincronizando {harness.plugin_id} desde la raíz del repositorio...")
    rc = _run_py(sync_script, [FLAG_REPO_ROOT, str(ctx.repo_root)])
    if rc != 0:
        return rc
    manifest_script = ctx.repo_root / DIR_SCRIPTS / "py" / "install_manifest.py"
    if manifest_script.is_file():
        _run_py(
            manifest_script,
            ["write", "--dest", str(source_dir), "--harness", harness.id, "--profile", PROFILE_FULL, FLAG_REPO_ROOT, str(ctx.repo_root)],
            check_ok=False,
        )
    runtime_agents = source_dir / ".agents"
    if runtime_agents.is_dir():
        shutil.rmtree(runtime_agents, ignore_errors=True)
    if harness.marketplace:
        _register_claude_plugin(source_dir, f"{harness.plugin_id}@{harness.marketplace}", ctx.no_plugin)
    if ctx.destination is not None and (source_dir / "project-template").is_dir():
        _copy_project_template(source_dir, ctx.destination)
    print(f"[OK] Distribución {harness.plugin_id} lista.")
    return 0


def _install_sync_harness(spec: TargetSpec, ctx: InstallContext) -> int:
    assert spec.harness is not None
    harness = spec.harness
    default_dest = Path(harness.install_dir).expanduser() if harness.install_dir else Path.home() / DEFAULT_PLUGINS_HOME / harness.plugin_id
    dest = ctx.destination if ctx.destination is not None else default_dest
    phase = "all" if ctx.profile == PROFILE_FULL else "generic"
    print(f"[+] Desplegando plugin {harness.plugin_id} en: {dest}")
    sync_script = ctx.repo_root / DIR_SCRIPTS / "py" / "aecb_sync.py"
    rc = _run_py(sync_script, ["--phase", phase, "--dest", str(dest), "--aecb-root", str(ctx.repo_root), "--clean"])
    if rc == 0:
        print(f"[OK] Plugin {harness.plugin_id} instalado en {harness.name} bajo perfil '{ctx.profile}'.")
    return rc


def _default_addon_dest(addon: harness_registry.Addon) -> Path:
    raw = addon.install_dirs.get("agy") or next(iter(addon.install_dirs.values()), "")
    return Path(raw).expanduser() if raw else Path.home() / DEFAULT_PLUGINS_HOME / addon.plugin_id


def _install_addon(spec: TargetSpec, ctx: InstallContext) -> int:
    assert spec.addon is not None
    addon = spec.addon
    addon_src = addon.root(ctx.repo_root)
    if not addon_src.is_dir():
        print(f"[ERROR] No se encontró el addon {addon.dir}/ en {ctx.repo_root}.", file=sys.stderr)
        return 1
    sync_script = ctx.repo_root / DIR_SCRIPTS / "py" / "sync_harness.py"
    if addon.mcp_server and sync_script.is_file():
        rc = _run_py(sync_script, [FLAG_REPO_ROOT, str(ctx.repo_root)])
        if rc != 0:
            return rc
    dest = ctx.destination if ctx.destination is not None else _default_addon_dest(addon)
    print(f"[+] Antigravity: copiando {addon.plugin_id} a {dest}")
    _copy_addon_tree(addon_src, dest)
    hooks_rel = addon.hooks.get("agy", FILE_HOOKS_JSON)
    hooks_dst = dest / hooks_rel
    if hooks_dst.is_file():
        hooks_text = hooks_dst.read_text(encoding=ENCODING).replace(PLUGIN_ROOT_TOKEN, dest.as_posix())
        hooks_dst.write_text(hooks_text, encoding=ENCODING)
    if addon.mcp_server and not ctx.no_register_mcp:
        addon_cli = dest / DIR_SCRIPTS / "py" / f"{addon.plugin_id.replace('-', '_')}.py"
        if addon_cli.is_file():
            rc_mcp = _run_py(addon_cli, ["register-agy"], check_ok=False)
            if rc_mcp != 0:
                print(f"[!] No se pudo registrar {addon.plugin_id} en mcp_config.json.", file=sys.stderr)
    if "claude" in addon.manifests:
        _register_claude_plugin(addon_src, f"{addon.plugin_id}@{addon.plugin_id}", ctx.no_plugin)
    print(f"[OK] {addon.plugin_id} listo.")
    return 0


INSTALL_STRATEGIES: Dict[str, TargetInstaller] = {
    MODE_MIRROR_HARNESS: _install_mirror_harness,
    MODE_SYNC_HARNESS: _install_sync_harness,
    MODE_ADDON: _install_addon,
}


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Instalador multiplataforma del ecosistema aecb (100 % Python).")
    parser.add_argument("target", nargs="?", default=None, help="Target declarado en harnesses.json (p. ej. aecb-agy, aecb-cc, aecb-llm, aecb-secdev y alias).")
    parser.add_argument("dest_pos", nargs="?", default=None, help="Ruta destino opcional posicional.")
    parser.add_argument("--destination", "-d", default=None, help="Directorio destino del plugin o proyecto.")
    parser.add_argument("--profile", choices=(PROFILE_MINIMAL, PROFILE_FULL), default=PROFILE_MINIMAL,
                        help="minimal (perfil generic) o full (catálogo completo).")
    parser.add_argument("--no-plugin", action="store_true", help="Omitir instalación en Claude Code CLI.")
    parser.add_argument("--no-register-mcp", action="store_true", help="Addons MCP: no registrar servidor MCP.")
    parser.add_argument(FLAG_REPO_ROOT, type=Path, default=REPO_ROOT, help="Raíz del repositorio aecb.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding=ENCODING)
    args = parse_args(argv)
    repo_root = args.repo_root.resolve()
    registry = _load_registry(repo_root)
    target_map, available = build_target_map(registry)
    requested = args.target if args.target is not None else _default_target(registry)
    spec = target_map.get(requested)
    if spec is None:
        print(f"[ERROR] Target desconocido: '{requested}'. Usa {', '.join(available)}.", file=sys.stderr)
        return 1
    if requested in DEPRECATED_ALIASES:
        print(f"[!] Aviso: {DEPRECATED_ALIASES[requested]}", file=sys.stderr)
    dest_raw = args.destination or args.dest_pos
    destination = Path(dest_raw).expanduser() if dest_raw else None
    ctx = InstallContext(
        repo_root=repo_root,
        destination=destination,
        profile=args.profile,
        no_plugin=args.no_plugin or _env_flag(ENV_NO_PLUGIN),
        no_register_mcp=args.no_register_mcp or _env_flag(ENV_NO_REGISTER_MCP),
    )
    print("=================================================================")
    print("       ANYTHING EVERYTHING CAN BELIEVE (AECB-* INSTALLER)        ")
    print("=================================================================")
    print(f"Distribución seleccionada: {spec.canonical} | Perfil: {ctx.profile}")
    rc = INSTALL_STRATEGIES[spec.mode](spec, ctx)
    if rc == 0:
        print("=================================================================")
        print("Operación completada exitosamente.")
    return rc


if __name__ == "__main__":
    sys.exit(main())
