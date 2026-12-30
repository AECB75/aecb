#!/usr/bin/env python3
"""Instalador raíz único y multiplataforma de aecb (install.py).

Sustituye ``install.ps1`` e ``install.sh`` para desplegar cualquiera de los
5 plugins autocontenidos del ecosistema:
  - ``aecb-agy`` (alias: ``agy``)
  - ``aecb-cc``  (alias: ``cc``, deprecado: ``claude``)
  - ``aecb-llm`` (alias: ``llm``)
  - ``aecb-secdev`` (alias: ``secdev``)
  - ``aecb-factory`` (alias: ``factory``)

Solo Python 3.12+ stdlib pura; cero dependencias externas y cero ``shell=True``.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence

REPO_ROOT = Path(__file__).resolve().parent
DIR_SCRIPTS = "scripts"
FLAG_REPO_ROOT = "--repo-root"
FLAG_PYTHON = "--python"
FLAG_DRY_RUN = "--dry-run"
FLAG_FORCE = "--force"
FLAG_CLEAN = "--clean"
DRY_RUN_PREFIX = "[dry-run] "
SCRIPTS_PY = REPO_ROOT / DIR_SCRIPTS / "py"
if str(SCRIPTS_PY) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_PY))

import aecb_python  # noqa: E402
import harness_registry  # noqa: E402

ENCODING = "utf-8"
DEFAULT_PYTHON_BIN = "python3"
DEFAULT_TARGET = "aecb-agy"
DEPRECATED_ALIASES: dict[str, str] = {
    "claude": "El target 'claude' está deprecado; usa 'aecb-cc' o 'cc'.",
}
PROFILE_MINIMAL = "minimal"
PROFILE_FULL = "full"
FILE_HOOKS_JSON = "hooks.json"
FILE_MCP_JSON = ".mcp.json"
DIR_CLAUDE = ".claude"
CLAUDE_PLUGINS_CACHE = Path(DIR_CLAUDE, "plugins", "cache")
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
DEFAULT_PLUGINS_HOME = Path(".gemini", "config", "plugins")
CLEANUP_DIRS = frozenset({"__pycache__", "tests"})
ADDON_MANAGED_DIRS: tuple[str, ...] = ("skills", "agents", "commands", "rules", "scripts", "templates", "hooks", ".claude-plugin")
ENV_NO_PLUGIN = "AECB_NO_PLUGIN"
ENV_NO_REGISTER_MCP = "AECB_NO_REGISTER_MCP"
MODE_MIRROR_HARNESS = "mirror_harness"
MODE_SYNC_HARNESS = "sync_harness"
MODE_ADDON = "addon"
STATUS_MISSING = "no instalado"


@dataclass(frozen=True)
class TargetSpec:
    canonical: str
    mode: str
    harness: harness_registry.Harness | None = None
    addon: harness_registry.Addon | None = None


@dataclass(frozen=True)
class InstallContext:
    repo_root: Path
    destination: Path | None
    profile: str
    no_plugin: bool
    no_register_mcp: bool
    python: str | None = None
    dry_run: bool = False
    force: bool = False
    clean: bool = False


TargetInstaller = Callable[[TargetSpec, InstallContext], int]


def _load_registry(repo_root: Path) -> harness_registry.Registry:
    try:
        return harness_registry.load(repo_root)
    except ValueError:
        return harness_registry.load(REPO_ROOT)


def _register_aliases(aliases: dict[str, TargetSpec], spec: TargetSpec, *names: str) -> None:
    for name in names:
        if name and name not in aliases:
            aliases[name] = spec


def build_target_map(registry: harness_registry.Registry) -> tuple[dict[str, TargetSpec], tuple[str, ...]]:
    """Construye el mapa de alias -> TargetSpec desde harnesses.json."""
    aliases: dict[str, TargetSpec] = {}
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


def _register_claude_plugin(source_dir: Path, plugin_ref: str, no_plugin: bool) -> int:
    if no_plugin:
        print("[i] --no-plugin: se omite la instalación del plugin en Claude Code.")
        return 0
    claude_bin = shutil.which("claude")
    if claude_bin:
        print(f"[+] Registrando marketplace local e instalando {plugin_ref} en Claude Code...")
        for cmd in (
            [claude_bin, "plugin", "marketplace", "add", str(source_dir)],
            [claude_bin, "plugin", "install", plugin_ref],
        ):
            proc = subprocess.run(cmd, check=False)
            if proc.returncode != 0:
                print(
                    f"[ERROR] Falló '{' '.join(cmd)}' (exit {proc.returncode}). "
                    "Reintenta el comando o usa --no-plugin para omitir el registro en Claude Code.",
                    file=sys.stderr,
                )
                return int(proc.returncode)
        return 0
    print("[!] No se encontró el CLI 'claude'. Instala el plugin manualmente con:")
    print(f'    claude plugin marketplace add "{source_dir}"')
    print(f"    claude plugin install {plugin_ref}")
    return 0


def _copy_addon_tree(src: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dest, dirs_exist_ok=True)
    for item in sorted(dest.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        if item.is_dir() and item.name in CLEANUP_DIRS:
            shutil.rmtree(item, ignore_errors=True)


def _copy_template_file(
    src: Path,
    dst: Path,
    *,
    preserve: bool,
    dry_run: bool,
    force: bool,
) -> None:
    prefix = DRY_RUN_PREFIX if dry_run else ""
    if preserve and dst.exists() and not force:
        print(f"{prefix}[i] Se conserva {dst} existente (usa {FLAG_FORCE} para sobrescribir).")
        return
    if dry_run:
        print(f"{prefix}[+] {dst}")
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def _copy_project_template(
    source_dir: Path,
    destination: Path,
    *,
    dry_run: bool = False,
    force: bool = False,
) -> None:
    template_dir = source_dir / "project-template"
    prefix = DRY_RUN_PREFIX if dry_run else ""
    print(f"{prefix}[+] Copiando plantilla de proyecto ({FILE_CLAUDE_MD} + .claude/) a: {destination}")
    src_claude_md = template_dir / FILE_CLAUDE_MD
    if src_claude_md.is_file():
        _copy_template_file(src_claude_md, destination / FILE_CLAUDE_MD, preserve=True, dry_run=dry_run, force=force)
    src_review = template_dir / FILE_REVIEW_MD
    if src_review.is_file():
        _copy_template_file(src_review, destination / FILE_REVIEW_MD, preserve=True, dry_run=dry_run, force=force)
    src_claude = template_dir / DIR_CLAUDE
    dst_claude = destination / DIR_CLAUDE
    if not src_claude.is_dir():
        return
    if not dry_run:
        dst_claude.mkdir(parents=True, exist_ok=True)
    base_resolved = dst_claude.resolve()
    for src_file in sorted(src_claude.rglob("*")):
        if not src_file.is_file():
            continue
        rel = src_file.relative_to(src_claude)
        dst_file = (dst_claude / rel).resolve()
        if base_resolved not in dst_file.parents:
            raise ValueError(f"Ruta fuera del destino de plantilla: {rel}")
        _copy_template_file(
            src_file,
            dst_file,
            preserve=(rel.as_posix() in PRESERVED_TEMPLATE_FILES),
            dry_run=dry_run,
            force=force,
        )


def _install_mirror_harness(spec: TargetSpec, ctx: InstallContext) -> int:
    assert spec.harness is not None
    harness = spec.harness
    source_dir = harness.root(ctx.repo_root)
    has_template = ctx.destination is not None and (source_dir / "project-template").is_dir()
    if ctx.dry_run:
        print(f"{DRY_RUN_PREFIX}[+] Sincronizando {harness.plugin_id} desde la raíz del repositorio (omitido en dry-run).")
        if harness.marketplace and not ctx.no_plugin:
            print(f"{DRY_RUN_PREFIX}[+] Registrando {harness.plugin_id}@{harness.marketplace} en Claude Code (omitido en dry-run).")
        if has_template:
            _copy_project_template(source_dir, ctx.destination, dry_run=True, force=ctx.force)
        print(f"{DRY_RUN_PREFIX}Distribución {harness.plugin_id} simulada sin escribir cambios.")
        return 0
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
        rc_plugin = _register_claude_plugin(source_dir, f"{harness.plugin_id}@{harness.marketplace}", ctx.no_plugin)
        if rc_plugin != 0:
            return rc_plugin
    if has_template:
        _copy_project_template(source_dir, ctx.destination, force=ctx.force)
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
    argv = ["--phase", phase, "--dest", str(dest), "--aecb-root", str(ctx.repo_root)]
    if ctx.python:
        argv.extend([FLAG_PYTHON, ctx.python])
    argv.extend(flag for flag, on in ((FLAG_DRY_RUN, ctx.dry_run), (FLAG_FORCE, ctx.force), (FLAG_CLEAN, ctx.clean)) if on)
    rc = _run_py(sync_script, argv)
    if rc == 0 and ctx.dry_run:
        print(f"{DRY_RUN_PREFIX}Plugin {harness.plugin_id} simulado en {harness.name} bajo perfil '{ctx.profile}'.")
    elif rc == 0:
        print(f"[OK] Plugin {harness.plugin_id} instalado en {harness.name} bajo perfil '{ctx.profile}'.")
    return rc


def _default_addon_dest(addon: harness_registry.Addon) -> Path:
    raw = addon.install_dirs.get("agy") or next(iter(addon.install_dirs.values()), "")
    return Path(raw).expanduser() if raw else Path.home() / DEFAULT_PLUGINS_HOME / addon.plugin_id


def _rewrite_installed_mcp_json(mcp_path: Path, python: str | None) -> None:
    """Reescribe ``command`` en la copia instalada de ``.mcp.json`` con el intérprete resuelto."""
    data = json.loads(mcp_path.read_text(encoding=ENCODING))
    servers = data.get("mcpServers") if isinstance(data, dict) else None
    if isinstance(servers, dict):
        resolved = aecb_python.normalize_python_path(python)
        for entry in servers.values():
            if isinstance(entry, dict) and entry.get("command") in ("python", "python3", aecb_python.PYTHON_TOKEN):
                entry["command"] = resolved
    mcp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding=ENCODING)


def _render_addon_files(addon: harness_registry.Addon, dest: Path, python: str | None) -> None:
    hooks_dst = dest / addon.hooks.get("agy", FILE_HOOKS_JSON)
    if hooks_dst.is_file():
        hooks_text = aecb_python.render_hooks_json(hooks_dst.read_text(encoding=ENCODING), dest, python)
        hooks_dst.write_text(hooks_text, encoding=ENCODING)
    mcp_dst = dest / FILE_MCP_JSON
    if mcp_dst.is_file():
        _rewrite_installed_mcp_json(mcp_dst, python)


def _register_addon_mcp(addon: harness_registry.Addon, dest: Path, ctx: InstallContext) -> int:
    addon_cli = dest / DIR_SCRIPTS / "py" / f"{addon.plugin_id.replace('-', '_')}.py"
    if not addon.mcp_server or ctx.no_register_mcp or not addon_cli.is_file():
        return 0
    argv = ["register-agy"]
    if ctx.python:
        argv.extend([FLAG_PYTHON, aecb_python.normalize_python_path(ctx.python)])
    rc = _run_py(addon_cli, argv, check_ok=False)
    if rc != 0:
        print(
            f"[ERROR] No se pudo registrar {addon.plugin_id} en mcp_config.json (exit {rc}). "
            "Reintenta el registro o usa --no-register-mcp para omitirlo.",
            file=sys.stderr,
        )
    return rc


def _clean_addon_dirs(dest: Path) -> None:
    """Limpia los subdirectorios gestionados del addon preservando datos de usuario (p. ej. .data/)."""
    for name in ADDON_MANAGED_DIRS:
        sub = dest / name
        if sub.is_dir():
            shutil.rmtree(sub)


def _install_addon(spec: TargetSpec, ctx: InstallContext) -> int:
    assert spec.addon is not None
    addon = spec.addon
    addon_src = addon.root(ctx.repo_root)
    if not addon_src.is_dir():
        print(f"[ERROR] No se encontró el addon {addon.dir}/ en {ctx.repo_root}.", file=sys.stderr)
        return 1
    dest = ctx.destination if ctx.destination is not None else _default_addon_dest(addon)
    if ctx.dry_run:
        clean_note = " tras limpiar subdirectorios gestionados" if ctx.clean else ""
        print(f"{DRY_RUN_PREFIX}[+] Antigravity: {addon.plugin_id} se copiaría a {dest}{clean_note} (sin escribir cambios).")
        return 0
    sync_script = ctx.repo_root / DIR_SCRIPTS / "py" / "sync_harness.py"
    if addon.mcp_server and sync_script.is_file():
        rc = _run_py(sync_script, [FLAG_REPO_ROOT, str(ctx.repo_root)])
        if rc != 0:
            return rc
    if ctx.clean and dest.is_dir():
        print(f"[+] Antigravity: limpiando subdirectorios gestionados de {addon.plugin_id} en {dest}")
        _clean_addon_dirs(dest)
    print(f"[+] Antigravity: copiando {addon.plugin_id} a {dest}")
    _copy_addon_tree(addon_src, dest)
    _render_addon_files(addon, dest, ctx.python)
    rc = _register_addon_mcp(addon, dest, ctx)
    if rc == 0 and "claude" in addon.manifests:
        rc = _register_claude_plugin(addon_src, f"{addon.plugin_id}@{addon.plugin_id}", ctx.no_plugin)
    if rc != 0:
        return rc
    hint = " Configúralo con: python3 scripts/py/aecb.py llm setup --url <url /v1> --tool <modelo>" if addon.mcp_server else ""
    print(f"[OK] {addon.plugin_id} listo.{hint}")
    return 0


INSTALL_STRATEGIES: dict[str, TargetInstaller] = {
    MODE_MIRROR_HARNESS: _install_mirror_harness,
    MODE_SYNC_HARNESS: _install_sync_harness,
    MODE_ADDON: _install_addon,
}


def _install_target(spec: TargetSpec, ctx: InstallContext) -> int:
    return INSTALL_STRATEGIES[spec.mode](spec, ctx)


def _banner_name(spec: TargetSpec, profile: str) -> str:
    if spec.mode == MODE_SYNC_HARNESS:
        return f"{spec.canonical} | Perfil: {profile}"
    if spec.mode == MODE_MIRROR_HARNESS:
        return f"{spec.canonical} | Perfil: {PROFILE_FULL}"
    return spec.canonical


def _looks_like_path(raw: str) -> bool:
    return "/" in raw or "\\" in raw or raw.startswith((".", "~")) or Path(raw).expanduser().exists()


def _claude_cache_matches(plugin_id: str) -> list[Path]:
    cache_base = Path.home() / CLAUDE_PLUGINS_CACHE
    return sorted(p for p in cache_base.glob(f"*/{plugin_id}/*") if p.is_dir())


def _harness_status(harness: harness_registry.Harness, repo_root: Path) -> tuple[bool, str]:
    if not harness.mirror:
        dest = Path.home() / DEFAULT_PLUGINS_HOME / harness.plugin_id
        if harness.install_dir and not harness.install_dir.startswith("~"):
            dest = Path(harness.install_dir)
        ok = (dest / harness.manifest).is_file()
        return ok, str(dest) if ok else STATUS_MISSING
    cache = _claude_cache_matches(harness.plugin_id)
    if cache:
        return True, str(cache[-1])
    if (harness.root(repo_root) / harness.manifest).is_file():
        return True, "espejo local listo"
    return False, STATUS_MISSING


def _addon_status(addon: harness_registry.Addon) -> tuple[bool, str]:
    raw = addon.install_dirs.get("agy", "")
    dest = Path(raw) if raw and not raw.startswith("~") else Path.home() / DEFAULT_PLUGINS_HOME / addon.plugin_id
    cache = _claude_cache_matches(addon.plugin_id)
    parts = [f"agy={dest}"] if (dest / addon.manifests.get("agy", "plugin.json")).is_file() else []
    parts += [f"claude={cache[-1]}"] if cache else []
    return bool(parts), ", ".join(parts) or STATUS_MISSING


def _print_status(registry: harness_registry.Registry, repo_root: Path) -> int:
    print("=================================================================")
    print("              AECB INSTALLATION STATUS (HARNESS & ADDONS)        ")
    print("=================================================================")
    for harness in registry.harnesses.values():
        ok, detail = _harness_status(harness, repo_root)
        print(f"  [{'OK' if ok else '--'}] {harness.plugin_id:<12} {harness.name}: {detail}")
    for addon in registry.addons.values():
        ok, detail = _addon_status(addon)
        print(f"  [{'OK' if ok else '--'}] {addon.plugin_id:<12} Addon: {detail}")
    return 0


def _resolve_targets(
    args: argparse.Namespace, registry: harness_registry.Registry
) -> tuple[list[TargetSpec], Path | None]:
    """Resuelve los alias pedidos y el destino; lanza ``ValueError`` si un target no existe."""
    target_map, available = build_target_map(registry)
    dest_raw = args.destination
    raw_items = list(available) if args.install_all else list(args.targets) or [_default_target(registry)]
    if (
        len(raw_items) == 2
        and dest_raw is None
        and raw_items[0] in target_map
        and raw_items[1] not in target_map
        and _looks_like_path(raw_items[1])
    ):
        dest_raw = raw_items.pop()
    specs: list[TargetSpec] = []
    for raw in raw_items:
        spec = target_map.get(raw)
        if spec is None:
            raise ValueError(f"Target desconocido: '{raw}'. Usa {', '.join(available)}.")
        if raw in DEPRECATED_ALIASES:
            print(f"[!] Aviso: {DEPRECATED_ALIASES[raw]}", file=sys.stderr)
        if spec not in specs:
            specs.append(spec)
    return specs, Path(dest_raw).expanduser() if dest_raw else None


def _install_many(specs: Sequence[TargetSpec], ctx: InstallContext) -> int:
    """Instala varios targets, cada uno en su subcarpeta del destino, y resume el resultado."""
    results: list[tuple[str, int]] = []
    for spec in specs:
        dest = ctx.destination
        if dest is not None and spec.mode != MODE_MIRROR_HARNESS:
            dest = dest / spec.canonical
        results.append((spec.canonical, _install_target(spec, replace(ctx, destination=dest))))
    print("-----------------------------------------------------------------")
    print("Resumen de instalación:")
    for canonical, rc in results:
        print(f"  [{'OK' if rc == 0 else 'ERROR'}] {canonical}")
    return 0 if all(rc == 0 for _, rc in results) else 1


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Instalador multiplataforma del ecosistema aecb (100 % Python).")
    parser.add_argument("targets", nargs="*", help="Uno o más targets declarados en harnesses.json (p. ej. aecb-agy, aecb-cc, aecb-llm, aecb-secdev y alias).")
    parser.add_argument("--all", dest="install_all", action="store_true", help="Instala todos los harnesses y addons.")
    parser.add_argument("--status", action="store_true", help="Muestra el estado de instalación sin modificar archivos.")
    parser.add_argument("--destination", "-d", default=None, help="Directorio destino del plugin o proyecto.")
    parser.add_argument("--profile", choices=(PROFILE_MINIMAL, PROFILE_FULL), default=PROFILE_MINIMAL,
                        help="minimal (perfil generic) o full (catálogo completo).")
    parser.add_argument("--no-plugin", action="store_true", help="Omitir instalación en Claude Code CLI.")
    parser.add_argument("--no-register-mcp", action="store_true", help="Addons MCP: no registrar servidor MCP.")
    parser.add_argument(FLAG_PYTHON, default=sys.executable or DEFAULT_PYTHON_BIN,
                        help="Ruta del intérprete Python para hooks y MCP instalados.")
    parser.add_argument(FLAG_DRY_RUN, action="store_true", help="Muestra las acciones previstas sin escribir cambios.")
    parser.add_argument(FLAG_FORCE, action="store_true", help="Sobrescribe ficheros preservados o editados a mano.")
    parser.add_argument(FLAG_CLEAN, action="store_true", help="Limpia subdirectorios gestionados (aecb-agy y addons) preservando .data/.")
    parser.add_argument(FLAG_REPO_ROOT, type=Path, default=REPO_ROOT, help="Raíz del repositorio aecb.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding=ENCODING)
    args = parse_args(argv)
    repo_root = args.repo_root.resolve()
    registry = _load_registry(repo_root)
    if args.status:
        return _print_status(registry, repo_root)
    try:
        specs, destination = _resolve_targets(args, registry)
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    ctx = InstallContext(
        repo_root=repo_root,
        destination=destination,
        profile=args.profile,
        no_plugin=args.no_plugin or _env_flag(ENV_NO_PLUGIN),
        no_register_mcp=args.no_register_mcp or _env_flag(ENV_NO_REGISTER_MCP),
        python=args.python,
        dry_run=args.dry_run,
        force=args.force,
        clean=args.clean,
    )
    print("=================================================================")
    print("       ANYTHING EVERYTHING CAN BELIEVE (AECB-* INSTALLER)        ")
    print("=================================================================")
    print(f"Distribución seleccionada: {', '.join(_banner_name(s, ctx.profile) for s in specs)}")
    rc = _install_target(specs[0], ctx) if len(specs) == 1 else _install_many(specs, ctx)
    if rc == 0:
        print("=================================================================")
        print("Operación completada exitosamente.")
    return rc


if __name__ == "__main__":
    sys.exit(main())
