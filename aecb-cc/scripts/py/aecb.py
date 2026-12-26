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
from typing import List, Optional, Sequence, Tuple, Union

ENCODING = "utf-8"
HELP_TOKENS = frozenset({"help", "-h", "--help"})
PY_DIR = Path(__file__).resolve().parent
if str(PY_DIR) not in sys.path:
    sys.path.insert(0, str(PY_DIR))

import harness_registry  # noqa: E402

EXIT_USAGE = 2
EXIT_OK = 0


def _repo_root(py_dir: Path = PY_DIR) -> Optional[Path]:
    for directory in (py_dir, *py_dir.parents):
        if (directory / harness_registry.REGISTRY_FILE).is_file():
            return directory
    return None


def harness_py_dirs(py_dir: Path = PY_DIR, repo_root: Optional[Path] = None) -> Tuple[Path, ...]:
    """Devuelve `<harness.dir>/scripts/py` para cada harness registrado en harnesses.json."""
    root = repo_root if repo_root is not None else _repo_root(py_dir)
    if root is None:
        return ()
    try:
        registry = harness_registry.load(root)
    except ValueError:
        return ()
    py_resolved = py_dir.resolve()
    dirs: List[Path] = []
    seen = {py_resolved}
    for harness in registry.harnesses.values():
        candidate = harness.root(root) / "scripts" / "py"
        if candidate.is_dir():
            resolved = candidate.resolve()
            if resolved not in seen:
                seen.add(resolved)
                dirs.append(candidate)
    return tuple(dirs)


def _search_dirs(
    py_dir: Path = PY_DIR,
    extra_dirs: Optional[Union[Path, Sequence[Path]]] = None,
    *,
    repo_root: Optional[Path] = None,
) -> Tuple[Path, ...]:
    if extra_dirs is None:
        extras: Tuple[Path, ...] = harness_py_dirs(py_dir, repo_root=repo_root)
    elif isinstance(extra_dirs, Path):
        extras = (extra_dirs,)
    else:
        extras = tuple(extra_dirs)
    return (py_dir, *extras)


def list_commands(
    py_dir: Path = PY_DIR,
    extra_dirs: Optional[Union[Path, Sequence[Path]]] = None,
    *,
    repo_root: Optional[Path] = None,
) -> List[str]:
    """Lista los scripts ejecutables (con ``__main__``) en ``py_dir`` y carpetas de harnesses en formato kebab-case."""
    self_name = Path(__file__).name
    commands: set[str] = set()
    for base in _search_dirs(py_dir, extra_dirs, repo_root=repo_root):
        if not base.is_dir():
            continue
        for path in sorted(base.glob("*.py")):
            if path.name == self_name:
                continue
            try:
                text = path.read_text(encoding=ENCODING)
            except OSError:
                continue
            if "__main__" in text:
                commands.add(path.stem.replace("_", "-"))
    return sorted(commands)


def resolve_command(
    command: str,
    py_dir: Path = PY_DIR,
    extra_dirs: Optional[Union[Path, Sequence[Path]]] = None,
    *,
    repo_root: Optional[Path] = None,
) -> Optional[Path]:
    """Resuelve ``<comando>`` en ``py_dir`` o carpetas de harnesses bloqueando path traversal."""
    if not command or "/" in command or "\\" in command or ".." in command:
        return None
    filename = f"{command.replace('-', '_')}.py"
    for base in _search_dirs(py_dir, extra_dirs, repo_root=repo_root):
        if not base.is_dir():
            continue
        candidate = base / filename
        if candidate.is_file():
            try:
                candidate.resolve().relative_to(base.resolve())
            except ValueError:
                continue
            return candidate
    return None


def print_help(py_dir: Path = PY_DIR, *, repo_root: Optional[Path] = None) -> int:
    print("Uso: aecb <comando> [args]   (ej. aecb complete-task-pr --review-only)")
    print("Comandos:")
    for cmd in list_commands(py_dir, repo_root=repo_root):
        print(f"  {cmd}")
    return EXIT_OK


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    cmd = args[0] if args else "help"
    if cmd in HELP_TOKENS:
        return print_help(PY_DIR)
    script = resolve_command(cmd, PY_DIR)
    if script is None:
        print(f"[aecb] Comando desconocido: '{cmd}'. Ejecuta 'aecb help'.", file=sys.stderr)
        return EXIT_USAGE
    proc = subprocess.run([sys.executable, str(script), *args[1:]], check=False)
    return int(proc.returncode)


if __name__ == "__main__":
    sys.exit(main())
