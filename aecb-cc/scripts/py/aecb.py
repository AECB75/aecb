#!/usr/bin/env python3
"""Lanzador CLI único y multiplataforma de aecb (aecb.py)."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
from typing import Dict, List, Optional, Sequence

PY_DIR = Path(__file__).resolve().parent
if str(PY_DIR) not in sys.path:
    sys.path.insert(0, str(PY_DIR))

import aecb_registry as registry  # noqa: E402

HELP_TOKENS = frozenset({"help", "-h", "--help"})
ALL_FLAGS = frozenset({"--all", "-a"})
CC_PY_DIR = PY_DIR.parent.parent / "aecb-cc" / "scripts" / "py"
EXIT_USAGE = 2
EXIT_OK = 0


def _resolve_cc_dir(py_dir: Path, cc_py_dir: Optional[Path]) -> Path:
    if cc_py_dir is not None:
        return cc_py_dir
    if py_dir == PY_DIR and CC_PY_DIR.is_dir():
        return CC_PY_DIR
    return registry.default_cc_py_dir(py_dir)


def list_commands(py_dir: Path = PY_DIR, cc_py_dir: Optional[Path] = None, addon_dirs: Optional[Sequence[Path]] = None, *, include_hidden: bool = True) -> List[str]:
    entries = registry.discover_commands(py_dir, _resolve_cc_dir(py_dir, cc_py_dir), addon_dirs)
    return [entry.name for entry in entries if include_hidden or not entry.internal]


def resolve_command(command: str, py_dir: Path = PY_DIR, cc_py_dir: Optional[Path] = None, addon_dirs: Optional[Sequence[Path]] = None) -> Optional[Path]:
    if not command or "/" in command or "\\" in command or ".." in command:
        return None
    resolved_cc = _resolve_cc_dir(py_dir, cc_py_dir)
    resolved_addons = registry.default_addon_dirs(py_dir) if addon_dirs is None else tuple(addon_dirs)
    filename = f"{command.replace('-', '_')}.py"
    for base in (py_dir, resolved_cc, *resolved_addons):
        candidate = base / filename
        if candidate.is_file():
            return candidate
    return None


def suggest_commands(command: str, py_dir: Path = PY_DIR, limit: int = registry.MAX_SUGGESTIONS) -> List[str]:
    return registry.suggest_commands(command, list_commands(py_dir, include_hidden=True), limit=limit)


def print_help(py_dir: Path = PY_DIR, cc_py_dir: Optional[Path] = None, addon_dirs: Optional[Sequence[Path]] = None, *, show_all: bool = False) -> int:
    entries = registry.discover_commands(py_dir, _resolve_cc_dir(py_dir, cc_py_dir), addon_dirs)
    print(registry.format_help(entries, show_all=show_all))
    return EXIT_OK


def _subprocess_env(script: Path) -> Optional[Dict[str, str]]:
    if script.parent == PY_DIR:
        return None
    env = dict(os.environ)
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{PY_DIR}{os.pathsep}{existing}" if existing else str(PY_DIR)
    return env


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    cmd = args[0] if args else "help"
    if cmd in HELP_TOKENS:
        return print_help(PY_DIR, show_all=any(token in ALL_FLAGS for token in args[1:]))
    script = resolve_command(cmd, PY_DIR)
    if script is None:
        print(f"[aecb] Comando desconocido: '{cmd}'. Ejecuta 'aecb help'.", file=sys.stderr)
        suggestions = suggest_commands(cmd, PY_DIR)
        if suggestions:
            print(f"[aecb] ¿Quisiste decir?: {', '.join(suggestions)}", file=sys.stderr)
        return EXIT_USAGE
    proc = subprocess.run([sys.executable, str(script), *args[1:]], env=_subprocess_env(script), check=False)
    return int(proc.returncode)


if __name__ == "__main__":
    sys.exit(main())
