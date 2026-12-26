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
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent
DIR_SCRIPTS = "scripts"
FLAG_REPO_ROOT = "--repo-root"
SCRIPTS_PY = REPO_ROOT / DIR_SCRIPTS / "py"
if str(SCRIPTS_PY) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_PY))

ENCODING = "utf-8"
TARGET_AGY = "aecb-agy"
TARGET_CC = "aecb-cc"
TARGET_LLM = "aecb-llm"
TARGET_SECDEV = "aecb-secdev"
ALL_TARGETS: Tuple[str, ...] = (TARGET_AGY, TARGET_CC, TARGET_LLM, TARGET_SECDEV)
DIR_CLAUDE = ".claude"
CLAUDE_PLUGINS_CACHE = Path(DIR_CLAUDE, "plugins", "cache")
FILE_PLUGIN_JSON = "plugin.json"
TARGET_ALIASES: Dict[str, str] = {
    "agy": TARGET_AGY,
    TARGET_AGY: TARGET_AGY,
    "cc": TARGET_CC,
    TARGET_CC: TARGET_CC,
    "claude": TARGET_CC,
    "llm": TARGET_LLM,
    TARGET_LLM: TARGET_LLM,
    "secdev": TARGET_SECDEV,
    TARGET_SECDEV: TARGET_SECDEV,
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
    src_claude = template_dir / DIR_CLAUDE
    dst_claude = destination / DIR_CLAUDE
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


def _install_cc(repo_root: Path, destination: Optional[Path], no_plugin: bool) -> int:
    source_dir = repo_root / TARGET_CC
    sync_script = repo_root / DIR_SCRIPTS / "py" / "sync_harness.py"
    print("[+] Sincronizando aecb-cc desde la raíz del repositorio...")
    rc = _run_py(sync_script, [FLAG_REPO_ROOT, str(repo_root)])
    if rc != 0:
        return rc
    manifest_script = repo_root / DIR_SCRIPTS / "py" / "install_manifest.py"
    _run_py(
        manifest_script,
        ["write", "--dest", str(source_dir), "--harness", "claude", "--profile", PROFILE_FULL, FLAG_REPO_ROOT, str(repo_root)],
        check_ok=False,
    )
    runtime_agents = source_dir / ".agents"
    if runtime_agents.is_dir():
        shutil.rmtree(runtime_agents, ignore_errors=True)
    _register_claude_plugin(source_dir, f"{TARGET_CC}@aecb", no_plugin)
    if destination is not None:
        _copy_project_template(source_dir, destination)
    print(f"[OK] Distribución {TARGET_CC} lista.")
    return 0


def _install_agy(repo_root: Path, destination: Optional[Path], profile: str) -> int:
    dest = destination if destination is not None else Path.home() / DEFAULT_PLUGINS_HOME / TARGET_AGY
    phase = "all" if profile == PROFILE_FULL else "generic"
    print(f"[+] Desplegando plugin {TARGET_AGY} en: {dest}")
    sync_script = repo_root / DIR_SCRIPTS / "py" / "aecb_sync.py"
    rc = _run_py(sync_script, ["--phase", phase, "--dest", str(dest), "--aecb-root", str(repo_root), "--clean"])
    if rc == 0:
        print(f"[OK] Plugin {TARGET_AGY} instalado en Antigravity bajo perfil '{profile}'.")
    return rc


def _install_llm(repo_root: Path, destination: Optional[Path], no_plugin: bool, no_register_mcp: bool) -> int:
    llm_src = repo_root / TARGET_LLM
    sync_script = repo_root / DIR_SCRIPTS / "py" / "sync_harness.py"
    rc = _run_py(sync_script, [FLAG_REPO_ROOT, str(repo_root)])
    if rc != 0:
        return rc
    dest = destination if destination is not None else Path.home() / DEFAULT_PLUGINS_HOME / TARGET_LLM
    print(f"[+] Antigravity: copiando {TARGET_LLM} a {dest}")
    _copy_addon_tree(llm_src, dest)
    hooks_dst = dest / FILE_HOOKS_JSON
    if hooks_dst.is_file():
        hooks_text = hooks_dst.read_text(encoding=ENCODING).replace(PLUGIN_ROOT_TOKEN, dest.as_posix())
        hooks_dst.write_text(hooks_text, encoding=ENCODING)
    if not no_register_mcp:
        llm_cli = dest / DIR_SCRIPTS / "py" / "aecb_llm.py"
        if llm_cli.is_file():
            rc_mcp = _run_py(llm_cli, ["register-agy"], check_ok=False)
            if rc_mcp != 0:
                print("[!] No se pudo registrar aecb-llm en mcp_config.json.", file=sys.stderr)
    _register_claude_plugin(llm_src, f"{TARGET_LLM}@{TARGET_LLM}", no_plugin)
    print(f"[OK] {TARGET_LLM} listo. Configúralo con: python3 scripts/py/aecb.py llm setup --url <url /v1> --tool <modelo>")
    return 0


def _install_secdev(repo_root: Path, destination: Optional[Path], no_plugin: bool) -> int:
    sec_src = repo_root / TARGET_SECDEV
    if not sec_src.is_dir():
        print(f"[ERROR] No se encontró el addon {TARGET_SECDEV}/ en {repo_root}.", file=sys.stderr)
        return 1
    dest = destination if destination is not None else Path.home() / DEFAULT_PLUGINS_HOME / TARGET_SECDEV
    print(f"[+] Antigravity: copiando {TARGET_SECDEV} a {dest}")
    _copy_addon_tree(sec_src, dest)
    _register_claude_plugin(sec_src, f"{TARGET_SECDEV}@{TARGET_SECDEV}", no_plugin)
    print(f"[OK] {TARGET_SECDEV} listo (autónomo con coste 0 $).")
    return 0


def _looks_like_path(raw: str) -> bool:
    return "/" in raw or "\\" in raw or raw.startswith((".", "~")) or Path(raw).expanduser().exists()


def _claude_cache_matches(home: Path, plugin_id: str) -> List[Path]:
    cache_base = home / CLAUDE_PLUGINS_CACHE
    if not cache_base.is_dir():
        return []
    return sorted(p for p in cache_base.glob(f"*/{plugin_id}/*") if p.is_dir())


def _print_status(repo_root: Path) -> int:
    home = Path.home()
    plugins_home = home / DEFAULT_PLUGINS_HOME
    print("=================================================================")
    print("              AECB INSTALLATION STATUS (HARNESS & ADDONS)        ")
    print("=================================================================")
    agy_dir = plugins_home / TARGET_AGY
    agy_ok = (agy_dir / FILE_PLUGIN_JSON).is_file()
    print(f"  [{'OK' if agy_ok else '--'}] {TARGET_AGY:<12} Antigravity: {agy_dir if agy_ok else 'no instalado'}")

    cc_cache = _claude_cache_matches(home, TARGET_CC)
    cc_mirror = (repo_root / TARGET_CC / ".claude-plugin" / FILE_PLUGIN_JSON).is_file()
    cc_state = str(cc_cache[-1]) if cc_cache else ("espejo local listo" if cc_mirror else "no instalado")
    print(f"  [{'OK' if (cc_cache or cc_mirror) else '--'}] {TARGET_CC:<12} Claude Code: {cc_state}")

    for addon in (TARGET_LLM, TARGET_SECDEV):
        agy_addon = plugins_home / addon
        agy_installed = (agy_addon / FILE_PLUGIN_JSON).is_file()
        cc_addon = _claude_cache_matches(home, addon)
        parts: List[str] = []
        if agy_installed:
            parts.append(f"agy={agy_addon}")
        if cc_addon:
            parts.append(f"claude={cc_addon[-1]}")
        detail = ", ".join(parts) if parts else "no instalado"
        print(f"  [{'OK' if parts else '--'}] {addon:<12} Addon:       {detail}")
    return 0


def _resolve_targets_and_dest(args: argparse.Namespace) -> Tuple[Optional[List[str]], Optional[Path]]:
    if args.install_all:
        dest_raw = args.destination
        return list(ALL_TARGETS), (Path(dest_raw).expanduser() if dest_raw else None)

    raw_items = list(args.targets or [])
    dest_raw = args.destination
    if not raw_items:
        raw_items = [TARGET_AGY]
    elif (
        len(raw_items) == 2
        and dest_raw is None
        and raw_items[0] in TARGET_ALIASES
        and raw_items[1] not in TARGET_ALIASES
        and _looks_like_path(raw_items[1])
    ):
        dest_raw = raw_items[1]
        raw_items = [raw_items[0]]

    resolved: List[str] = []
    for raw in raw_items:
        canonical = TARGET_ALIASES.get(raw)
        if canonical is None:
            print(
                f"[ERROR] Target desconocido: '{raw}'. Usa aecb-agy, aecb-cc, aecb-llm o aecb-secdev.",
                file=sys.stderr,
            )
            return None, None
        if raw == "claude":
            print("[!] Aviso: el target 'claude' está deprecado; usa 'aecb-cc' o 'cc'.", file=sys.stderr)
        if canonical not in resolved:
            resolved.append(canonical)
    destination = Path(dest_raw).expanduser() if dest_raw else None
    return resolved, destination


def _install_target(
    canonical: str,
    repo_root: Path,
    destination: Optional[Path],
    profile: str,
    no_plugin: bool,
    no_register_mcp: bool,
) -> int:
    if canonical == TARGET_CC:
        return _install_cc(repo_root, destination, no_plugin)
    if canonical == TARGET_AGY:
        return _install_agy(repo_root, destination, profile)
    if canonical == TARGET_LLM:
        return _install_llm(repo_root, destination, no_plugin, no_register_mcp)
    return _install_secdev(repo_root, destination, no_plugin)


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Instalador multiplataforma del ecosistema aecb (100 % Python).")
    parser.add_argument(
        "targets",
        nargs="*",
        help="Uno o más targets: aecb-agy | aecb-cc | aecb-llm | aecb-secdev (y alias).",
    )
    parser.add_argument("--all", dest="install_all", action="store_true",
                        help="Instala el conjunto completo de plugins (aecb-agy, aecb-cc, aecb-llm, aecb-secdev).")
    parser.add_argument("--status", action="store_true",
                        help="Muestra el estado de instalación de harnesses y addons sin modificar archivos.")
    parser.add_argument("--destination", "-d", default=None, help="Directorio destino del plugin o proyecto.")
    parser.add_argument("--profile", choices=(PROFILE_MINIMAL, PROFILE_FULL), default=PROFILE_MINIMAL,
                        help="minimal (perfil generic) o full (catálogo completo).")
    parser.add_argument("--no-plugin", action="store_true", help="Omitir instalación en Claude Code CLI.")
    parser.add_argument("--no-register-mcp", action="store_true", help="aecb-llm: no registrar servidor MCP.")
    parser.add_argument(FLAG_REPO_ROOT, type=Path, default=REPO_ROOT, help="Raíz del repositorio aecb.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding=ENCODING)
    args = parse_args(argv)
    repo_root = args.repo_root.resolve()
    if args.status:
        return _print_status(repo_root)

    targets, destination = _resolve_targets_and_dest(args)
    if targets is None:
        return 1

    no_plugin = args.no_plugin or _env_flag(ENV_NO_PLUGIN)
    no_register_mcp = args.no_register_mcp or _env_flag(ENV_NO_REGISTER_MCP)
    print("=================================================================")
    print("       ANYTHING EVERYTHING CAN BELIEVE (AECB-* INSTALLER)        ")
    print("=================================================================")
    print(f"Distribución seleccionada: {', '.join(targets)} | Perfil: {args.profile}")

    results: List[Tuple[str, int]] = []
    multi = len(targets) > 1
    for canonical in targets:
        target_dest = (destination / canonical) if (multi and destination is not None and canonical != TARGET_CC) else destination
        rc = _install_target(canonical, repo_root, target_dest, args.profile, no_plugin, no_register_mcp)
        results.append((canonical, rc))

    if multi:
        print("-----------------------------------------------------------------")
        print("Resumen de instalación:")
        for canonical, rc in results:
            print(f"  [{'OK' if rc == 0 else 'ERROR'}] {canonical}")

    overall = 0 if all(rc == 0 for _, rc in results) else 1
    if overall == 0:
        print("=================================================================")
        print("Operación completada exitosamente.")
    return overall


if __name__ == "__main__":
    sys.exit(main())
