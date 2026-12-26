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
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Dict, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parent
DIR_SCRIPTS = "scripts"
FLAG_REPO_ROOT = "--repo-root"
FLAG_PYTHON = "--python"
SCRIPTS_PY = REPO_ROOT / DIR_SCRIPTS / "py"
if str(SCRIPTS_PY) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_PY))

ENCODING = "utf-8"
DEFAULT_PYTHON_BIN = "python3"
TARGET_AGY = "aecb-agy"
TARGET_CC = "aecb-cc"
TARGET_LLM = "aecb-llm"
TARGET_SECDEV = "aecb-secdev"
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
FILE_MCP_JSON = ".mcp.json"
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


def _install_agy(
    repo_root: Path,
    destination: Optional[Path],
    profile: str,
    python: Optional[str] = None,
) -> int:
    dest = destination if destination is not None else Path.home() / DEFAULT_PLUGINS_HOME / TARGET_AGY
    phase = "all" if profile == PROFILE_FULL else "generic"
    print(f"[+] Desplegando plugin {TARGET_AGY} en: {dest}")
    sync_script = repo_root / DIR_SCRIPTS / "py" / "aecb_sync.py"
    argv = ["--phase", phase, "--dest", str(dest), "--aecb-root", str(repo_root), "--clean"]
    if python:
        argv.extend([FLAG_PYTHON, python])
    rc = _run_py(sync_script, argv)
    if rc == 0:
        print(f"[OK] Plugin {TARGET_AGY} instalado en Antigravity bajo perfil '{profile}'.")
    return rc


def _rewrite_installed_mcp_json(mcp_path: Path, python: Optional[str]) -> None:
    """Reescribe ``command`` en la copia instalada de ``.mcp.json`` con el intérprete resuelto."""
    import aecb_python  # noqa: PLC0415

    data = json.loads(mcp_path.read_text(encoding=ENCODING))
    servers = data.get("mcpServers") if isinstance(data, dict) else None
    if isinstance(servers, dict):
        resolved = aecb_python.normalize_python_path(python)
        for entry in servers.values():
            if isinstance(entry, dict) and entry.get("command") in ("python", "python3", aecb_python.PYTHON_TOKEN):
                entry["command"] = resolved
    mcp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding=ENCODING)


def _install_llm(
    repo_root: Path,
    destination: Optional[Path],
    no_plugin: bool,
    no_register_mcp: bool,
    python: Optional[str] = None,
) -> int:
    import aecb_python  # noqa: PLC0415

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
        hooks_text = aecb_python.render_hooks_json(hooks_dst.read_text(encoding=ENCODING), dest, python)
        hooks_dst.write_text(hooks_text, encoding=ENCODING)
    mcp_dst = dest / FILE_MCP_JSON
    if mcp_dst.is_file():
        _rewrite_installed_mcp_json(mcp_dst, python)
    if not no_register_mcp:
        llm_cli = dest / DIR_SCRIPTS / "py" / "aecb_llm.py"
        if llm_cli.is_file():
            reg_argv = ["register-agy"]
            if python:
                reg_argv.extend([FLAG_PYTHON, aecb_python.normalize_python_path(python)])
            rc_mcp = _run_py(llm_cli, reg_argv, check_ok=False)
            if rc_mcp != 0:
                print("[!] No se pudo registrar aecb-llm en mcp_config.json.", file=sys.stderr)
    _register_claude_plugin(llm_src, f"{TARGET_LLM}@{TARGET_LLM}", no_plugin)
    print(f"[OK] {TARGET_LLM} listo. Configúralo con: python3 {dest / DIR_SCRIPTS / 'py' / 'aecb_llm.py'} setup --url <url /v1> --tool <modelo>")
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


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Instalador multiplataforma del ecosistema aecb (100 % Python).")
    parser.add_argument("target", nargs="?", default=TARGET_AGY, help="aecb-agy | aecb-cc | aecb-llm | aecb-secdev (y alias).")
    parser.add_argument("dest_pos", nargs="?", default=None, help="Ruta destino opcional posicional.")
    parser.add_argument("--destination", "-d", default=None, help="Directorio destino del plugin o proyecto.")
    parser.add_argument("--profile", choices=(PROFILE_MINIMAL, PROFILE_FULL), default=PROFILE_MINIMAL,
                        help="minimal (perfil generic) o full (catálogo completo).")
    parser.add_argument("--no-plugin", action="store_true", help="Omitir instalación en Claude Code CLI.")
    parser.add_argument("--no-register-mcp", action="store_true", help="aecb-llm: no registrar servidor MCP.")
    parser.add_argument(
        FLAG_PYTHON,
        default=sys.executable or DEFAULT_PYTHON_BIN,
        help="Ruta del intérprete Python para hooks y MCP instalados.",
    )
    parser.add_argument(FLAG_REPO_ROOT, type=Path, default=REPO_ROOT, help="Raíz del repositorio aecb.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding=ENCODING)
    args = parse_args(argv)
    canonical = TARGET_ALIASES.get(args.target)
    if canonical is None:
        print(f"[ERROR] Target desconocido: '{args.target}'. Usa aecb-agy, aecb-cc, aecb-llm o aecb-secdev.", file=sys.stderr)
        return 1
    if args.target == "claude":
        print("[!] Aviso: el target 'claude' está deprecado; usa 'aecb-cc' o 'cc'.", file=sys.stderr)
    dest_raw = args.destination or args.dest_pos
    destination = Path(dest_raw).expanduser() if dest_raw else None
    no_plugin = args.no_plugin or _env_flag(ENV_NO_PLUGIN)
    no_register_mcp = args.no_register_mcp or _env_flag(ENV_NO_REGISTER_MCP)
    repo_root = args.repo_root.resolve()
    print("=================================================================")
    print("       ANYTHING EVERYTHING CAN BELIEVE (AECB-* INSTALLER)        ")
    print("=================================================================")
    print(f"Distribución seleccionada: {canonical} | Perfil: {args.profile}")
    if canonical == TARGET_CC:
        rc = _install_cc(repo_root, destination, no_plugin)
    elif canonical == TARGET_AGY:
        rc = _install_agy(repo_root, destination, args.profile, python=args.python)
    elif canonical == TARGET_LLM:
        rc = _install_llm(repo_root, destination, no_plugin, no_register_mcp, python=args.python)
    else:
        rc = _install_secdev(repo_root, destination, no_plugin)
    if rc == 0:
        print("=================================================================")
        print("Operación completada exitosamente.")
    return rc


if __name__ == "__main__":
    sys.exit(main())
