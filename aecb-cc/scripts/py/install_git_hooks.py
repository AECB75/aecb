#!/usr/bin/env python3
"""Instalador multiplataforma de Git hooks de aecb (install_git_hooks.py).

Reemplaza ``scripts/ps1/install-git-hooks.ps1`` y
``scripts/sh/install-git-hooks.sh``. Resuelve la ruta efectiva de hooks con
``git rev-parse --git-path hooks`` (compatible con worktrees y ``core.hooksPath``)
y estampa ``#!<sys.executable>`` en formato POSIX al instalar (P-04).
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from typing import Optional, Sequence, Tuple

ENCODING = "utf-8"
HOOK_NAMES: Tuple[str, ...] = ("pre-commit", "commit-msg", "pre-push")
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


def stamp_python_shebang(source_text: str, python_executable: Optional[str] = None) -> str:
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


def install_hooks(repo_root: Path, force: bool = False, python_executable: Optional[str] = None) -> int:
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


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Instala o desinstala los Git hooks Python de aecb.")
    parser.add_argument("--uninstall", "-u", action="store_true", help="Elimina los hooks instalados por aecb.")
    parser.add_argument("--force", "-f", action="store_true", help="Sobrescribe hooks existentes sin crear .bak.")
    parser.add_argument("--repo", type=Path, default=DEFAULT_REPO_ROOT, help="Ruta raíz del repositorio Git.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    repo_root = args.repo.resolve()
    hooks_dir = resolve_hooks_dir(repo_root)
    if args.uninstall:
        if not hooks_dir.is_dir():
            print(f"[ERROR] Directorio de hooks {hooks_dir} no encontrado.", file=sys.stderr)
            return 1
        return uninstall_hooks(hooks_dir)
    return install_hooks(repo_root, force=args.force)


if __name__ == "__main__":
    sys.exit(main())
