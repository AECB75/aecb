#!/usr/bin/env python3
"""Lanzador CLI único y multiplataforma de aecb (aecb.py).

Reemplaza ``scripts/ps1/aecb.ps1`` y ``scripts/sh/aecb.sh``.
Ejecuta ``scripts/py/<comando>.py`` (o ``aecb-cc/scripts/py/<comando>.py`` para
motores propios del harness Claude Code como ``doctor_claude``) convirtiendo
guiones en guiones bajos y propagando exactamente el código de salida del
subproceso (``0``, ``1``, ``2``, ...).

Uso:
  python3 scripts/py/aecb.py help
  python3 scripts/py/aecb.py <comando> [args...]
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
from typing import List, Optional, Sequence

ENCODING = "utf-8"
HELP_TOKENS = frozenset({"help", "-h", "--help"})
PY_DIR = Path(__file__).resolve().parent
CC_PY_DIR = PY_DIR.parent.parent / "aecb-cc" / "scripts" / "py"
EXIT_USAGE = 2
EXIT_OK = 0


def list_commands(py_dir: Path = PY_DIR) -> List[str]:
    """Lista los scripts ejecutables (con ``__main__``) en ``py_dir`` en formato kebab-case."""
    if not py_dir.is_dir():
        return []
    commands: List[str] = []
    for path in sorted(py_dir.glob("*.py")):
        if path.name == Path(__file__).name:
            continue
        try:
            text = path.read_text(encoding=ENCODING)
        except OSError:
            continue
        if "__main__" in text:
            commands.append(path.stem.replace("_", "-"))
    return commands


def resolve_command(command: str, py_dir: Path = PY_DIR, cc_py_dir: Path = CC_PY_DIR) -> Optional[Path]:
    """Resuelve ``<comando>`` en ``py_dir`` o ``cc_py_dir`` bloqueando path traversal."""
    if not command or "/" in command or "\\" in command or ".." in command:
        return None
    filename = f"{command.replace('-', '_')}.py"
    for base in (py_dir, cc_py_dir):
        candidate = base / filename
        if candidate.is_file():
            return candidate
    return None


def print_help(py_dir: Path = PY_DIR) -> int:
    print("Uso: aecb <comando> [args]   (ej. aecb complete-task-pr --review-only)")
    print("Comandos:")
    for cmd in list_commands(py_dir):
        print(f"  {cmd}")
    return EXIT_OK


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    cmd = args[0] if args else "help"
    if cmd in HELP_TOKENS:
        return print_help(PY_DIR)
    script = resolve_command(cmd, PY_DIR, CC_PY_DIR)
    if script is None:
        print(f"[aecb] Comando desconocido: '{cmd}'. Ejecuta 'aecb help'.", file=sys.stderr)
        return EXIT_USAGE
    proc = subprocess.run([sys.executable, str(script), *args[1:]], check=False)
    return int(proc.returncode)


if __name__ == "__main__":
    sys.exit(main())
