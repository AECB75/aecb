#!/usr/bin/env python3
"""Instalador multiplataforma de Git hooks de aecb (install_git_hooks.py).

Reemplaza ``scripts/ps1/install-git-hooks.ps1`` y
``scripts/sh/install-git-hooks.sh``. Resuelve la ruta efectiva de hooks con
``git rev-parse --git-path hooks`` (compatible con worktrees y ``core.hooksPath``)
y estampa ``#!<sys.executable>`` en formato POSIX al instalar (P-04).

``--global-template`` deja un ``pre-push`` ligero en ``init.templateDir`` para que cada
clon nuevo nazca protegido, y ``--shim`` lo instala en un clon que ya existe (#324). Ese
``pre-push`` solo llama al que versiona el repositorio; si no hay ninguno, no hace nada.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from collections.abc import Sequence

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

ENCODING = "utf-8"
HOOK_NAMES: tuple[str, ...] = ("pre-commit", "commit-msg", "pre-push")
PRE_PUSH = "pre-push"
TEMPLATE_KEY = "init.templateDir"
SHIM_MARK = "aecb-shim: pre-push"
SHIM_TEXT = f"""#!/bin/sh
# {SHIM_MARK} (install_git_hooks.py). Llama al pre-push versionado del repositorio, si existe.
root=$(git rev-parse --show-toplevel 2>/dev/null) || exit 0
for rel in .githooks/pre-push scripts/hooks/git/pre-push scripts/py/hooks/pre-push; do
  hook="$root/$rel"
  [ -f "$hook" ] || continue
  if head -n 1 "$hook" | grep -q python; then
    for py in python python3; do
      "$py" -c "" >/dev/null 2>&1 && exec "$py" "$hook" "$@"
    done
    echo "[pre-push] Falta Python para ejecutar $rel." >&2
    exit 1
  fi
  exec sh "$hook" "$@"
done
exit 0
"""
DEFAULT_REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def resolve_hooks_dir(repo_root: Path) -> Path:
    """Devuelve la carpeta efectiva de hooks de Git para ``repo_root``."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--git-path", "hooks"],
            capture_output=True,
            text=True,
            encoding=ENCODING,
            check=False,
        )
        raw = proc.stdout.strip() if proc.returncode == 0 else ""
    except OSError:
        raw = ""
    if not raw:
        return repo_root / ".git" / "hooks"
    candidate = Path(raw)
    return candidate if candidate.is_absolute() else (repo_root / candidate)


def stamp_python_shebang(source_text: str, python_executable: str | None = None) -> str:
    """Reemplaza la línea shebang inicial por ``#!<python_executable>`` (ruta POSIX)."""
    exe = Path(python_executable or sys.executable).as_posix()
    lines = source_text.replace("\r\n", "\n").split("\n")
    if lines and lines[0].startswith("#!"):
        lines[0] = f"#!{exe}"
    else:
        lines.insert(0, f"#!{exe}")
    return "\n".join(lines)


def _make_executable(path: Path) -> None:
    if os.name == "nt":
        return
    mode = path.stat().st_mode
    path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH | 0o755)


def uninstall_hooks(hooks_dir: Path) -> int:
    """Elimina los hooks gestionados por aecb de ``hooks_dir``."""
    print(f"[+] Desinstalando Git hooks de aecb en {hooks_dir}...")
    for name in HOOK_NAMES:
        target = hooks_dir / name
        if target.exists():
            target.unlink()
            print(f"  [-] Eliminado: {name}")
    print("[OK] Git hooks desinstalados con éxito.")
    return 0


def install_hooks(repo_root: Path, force: bool = False, python_executable: str | None = None) -> int:
    """Instala los hooks Python en la carpeta efectiva de Git de ``repo_root``."""
    hooks_dir = resolve_hooks_dir(repo_root)
    source_dir = repo_root / "scripts" / "py" / "hooks"
    if not hooks_dir.is_dir():
        print(f"[ERROR] Directorio de hooks {hooks_dir} no encontrado. ¿Es {repo_root} un repositorio Git?", file=sys.stderr)
        return 1
    if not source_dir.is_dir():
        print(f"[ERROR] Directorio origen de hooks no encontrado: {source_dir}", file=sys.stderr)
        return 1

    print(f"[+] Instalando Git hooks nativos de aecb en {hooks_dir}...")
    for name in HOOK_NAMES:
        src = source_dir / name
        dst = hooks_dir / name
        if not src.is_file():
            print(f"  [!] Hook origen no encontrado: {src}", file=sys.stderr)
            continue
        if dst.exists() and not force:
            backup = Path(f"{dst}.bak")
            shutil.copy2(dst, backup)
            print(f"  [i] Backup creado: {name} -> {name}.bak")
        stamped = stamp_python_shebang(src.read_text(encoding=ENCODING), python_executable)
        dst.write_text(stamped, encoding=ENCODING, newline="\n")
        _make_executable(dst)
        print(f"  [+] Instalado y ejecutable: {name}")
    print("[OK] Git hooks (pre-commit, commit-msg, pre-push) instalados con éxito.")
    return 0


def git_root(start: Path) -> Path | None:
    """Raíz del checkout que contiene ``start`` (en un worktree, ``.git`` es un fichero)."""
    resolved = start.resolve()
    return next((d for d in (resolved, *resolved.parents) if (d / ".git").exists()), None)


def pre_push_missing(start: Path) -> bool:
    """True si el repo declara ramas protegidas y este clon no tiene ``pre-push`` activo."""
    from validate_branch import declared_protected_branches  # noqa: PLC0415

    repo_root = git_root(start)
    if repo_root is None or not declared_protected_branches(repo_root):
        return False
    return not (resolve_hooks_dir(repo_root) / PRE_PUSH).is_file()


def _is_shim(path: Path) -> bool:
    try:
        return SHIM_MARK in path.read_text(encoding=ENCODING, errors="replace")
    except OSError:
        return False


def write_shim(hooks_dir: Path) -> bool:
    """Escribe el ``pre-push`` ligero. Devuelve False, sin tocarlo, si ya hay otro distinto."""
    target = hooks_dir / PRE_PUSH
    if target.exists() and not _is_shim(target):
        return False
    hooks_dir.mkdir(parents=True, exist_ok=True)
    target.write_text(SHIM_TEXT, encoding=ENCODING, newline="\n")
    _make_executable(target)
    return True


def install_shim(repo_root: Path) -> int:
    """Activa ``pre-push`` en un clon ya existente (idempotente)."""
    hooks_dir = resolve_hooks_dir(repo_root)
    if write_shim(hooks_dir):
        print(f"[OK] pre-push activo en {hooks_dir}.")
    else:
        print(f"[OK] {hooks_dir} ya tiene su propio pre-push: no se toca.")
    return 0


_FLAG_GLOBAL = "--global"
_GIT_CMD = "git"
_CFG_CMD = "config"


def _global_template() -> str:
    proc = subprocess.run([_GIT_CMD, _CFG_CMD, _FLAG_GLOBAL, "--type=path", "--get", TEMPLATE_KEY],
                          capture_output=True, text=True, encoding=ENCODING, check=False)
    return proc.stdout.strip()


def default_template_dir() -> Path:
    from aecb_config import default_env_dir  # noqa: PLC0415

    base = default_env_dir()
    return (base if base is not None else Path.home() / ".config" / "aecb") / "git-template"


def install_global_template() -> int:
    """Pone el ``pre-push`` ligero en ``init.templateDir``; respeta la plantilla que ya tenga el usuario."""
    configured = _global_template()
    template = Path(configured) if configured else default_template_dir()
    if not write_shim(template / "hooks"):
        print(f"[ERROR] {template} ya tiene un pre-push ajeno: no se toca.", file=sys.stderr)
        return 1
    if not configured:
        proc = subprocess.run([_GIT_CMD, _CFG_CMD, _FLAG_GLOBAL, TEMPLATE_KEY, template.as_posix()], check=False)
        if proc.returncode != 0:
            print(f"[ERROR] No se pudo escribir {TEMPLATE_KEY} en la configuración global.", file=sys.stderr)
            return 1
    print(f"[OK] Los clones nuevos nacerán con pre-push ({template}).")
    return 0


def uninstall_global_template() -> int:
    """Quita solo lo que puso ``install_global_template``."""
    configured = _global_template()
    template = Path(configured) if configured else default_template_dir()
    shim = template / "hooks" / PRE_PUSH
    if _is_shim(shim):
        shim.unlink()
    if configured and template.resolve() == default_template_dir().resolve():
        subprocess.run([_GIT_CMD, _CFG_CMD, _FLAG_GLOBAL, "--unset", TEMPLATE_KEY], check=False)
    print("[OK] Plantilla global de aecb retirada. Los clones ya creados no cambian.")
    return 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Instala o desinstala los Git hooks Python de aecb.")
    parser.add_argument("--uninstall", "-u", action="store_true", help="Elimina los hooks instalados por aecb.")
    parser.add_argument("--force", "-f", action="store_true", help="Sobrescribe hooks existentes sin crear .bak.")
    parser.add_argument("--shim", action="store_true", help="Activa el pre-push del repo en este clon, si falta.")
    parser.add_argument("--global-template", action="store_true",
                        help="Los clones nuevos de esta máquina nacen con pre-push (init.templateDir).")
    parser.add_argument("--uninstall-global-template", action="store_true", help="Retira esa plantilla global.")
    parser.add_argument("--repo", type=Path, default=DEFAULT_REPO_ROOT, help="Ruta raíz del repositorio Git.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.uninstall_global_template:
        return uninstall_global_template()
    if args.global_template:
        return install_global_template()
    repo_root = args.repo.resolve()
    if args.shim:
        return install_shim(repo_root)
    hooks_dir = resolve_hooks_dir(repo_root)
    if args.uninstall:
        if not hooks_dir.is_dir():
            print(f"[ERROR] Directorio de hooks {hooks_dir} no encontrado.", file=sys.stderr)
            return 1
        return uninstall_hooks(hooks_dir)
    return install_hooks(repo_root, force=args.force)


if __name__ == "__main__":
    sys.exit(main())
