#!/usr/bin/env python3
"""Lanzador CLI único y multiplataforma de aecb.

Ejecuta ``scripts/py/<comando>.py``, el motor propio de un harness o el script de un addon declarado en
``harnesses.json``, convirtiendo guiones en guiones bajos y propagando el código de salida del subproceso.

Uso:
  python3 scripts/py/aecb.py help [--all]
  python3 scripts/py/aecb.py <comando> [args...]
  python3 scripts/py/aecb.py llm <subcomando> [args...]
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
from typing import List, Mapping, Optional, Sequence

PY_DIR = Path(__file__).resolve().parent
if str(PY_DIR) not in sys.path:
    sys.path.insert(0, str(PY_DIR))

import aecb_llm_locate  # noqa: E402
import aecb_registry as registry  # noqa: E402

HELP_TOKENS = frozenset({"help", "-h", "--help"})
ALL_FLAGS = frozenset({"--all", "-a"})
CMD_LLM = "llm"
EXIT_USAGE, EXIT_ERROR, EXIT_OK = 2, 1, 0


def list_commands(
    py_dir: Path = PY_DIR, harness_dirs: registry.DirArg = None, addon_dirs: Optional[Sequence[Path]] = None,
    *, repo_root: Optional[Path] = None, include_hidden: bool = True,
) -> List[str]:
    """Lista en kebab-case los scripts ejecutables del núcleo, los harnesses y los addons."""
    entries = registry.discover_commands(py_dir, harness_dirs, addon_dirs, repo_root=repo_root)
    return [entry.name for entry in entries if include_hidden or not entry.internal]


def resolve_command(
    command: str, py_dir: Path = PY_DIR, harness_dirs: registry.DirArg = None, addon_dirs: Optional[Sequence[Path]] = None,
    *, repo_root: Optional[Path] = None,
) -> Optional[Path]:
    """Resuelve ``<comando>`` en las carpetas registradas bloqueando path traversal."""
    if not command or "/" in command or "\\" in command or ".." in command:
        return None
    filename = f"{command.replace('-', '_')}.py"
    for base, _ in registry.search_dirs(py_dir, harness_dirs, addon_dirs, repo_root=repo_root):
        candidate = base / filename
        if candidate.is_file() and candidate.resolve().is_relative_to(base.resolve()):
            return candidate
    return None


def suggest_commands(command: str, py_dir: Path = PY_DIR, limit: int = registry.MAX_SUGGESTIONS) -> List[str]:
    return registry.suggest_commands(command, list_commands(py_dir), limit=limit)


def print_help(
    py_dir: Path = PY_DIR, harness_dirs: registry.DirArg = None, addon_dirs: Optional[Sequence[Path]] = None,
    *, show_all: bool = False,
) -> int:
    entries = registry.discover_commands(py_dir, harness_dirs, addon_dirs)
    print(registry.format_help(entries, show_all=show_all))
    print(f"\n  {CMD_LLM} <subcomando>  (reenvía al addon opcional aecb-llm)")
    return EXIT_OK


def forward_llm(subargs: Sequence[str], environ: Optional[Mapping[str, str]] = None, here: Optional[Path] = None) -> int:
    """Reenvía ``aecb llm <subcomando>`` al script ``aecb_llm.py`` localizado."""
    root = aecb_llm_locate.find(environ=environ, here=here or PY_DIR)
    cli = (root / aecb_llm_locate.CLI_SCRIPT) if root is not None else None
    if cli is None or not cli.is_file():
        print("[aecb] El addon opcional 'aecb-llm' no está instalado. Instálalo con: python3 install.py aecb-llm", file=sys.stderr)
        return EXIT_ERROR
    return int(subprocess.run([sys.executable, str(cli), *subargs], check=False).returncode)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    cmd = args[0] if args else "help"
    if cmd in HELP_TOKENS:
        return print_help(PY_DIR, show_all=any(token in ALL_FLAGS for token in args[1:]))
    if cmd == CMD_LLM:
        return forward_llm(args[1:])
    script = resolve_command(cmd, PY_DIR)
    if script is None:
        print(f"[aecb] Comando desconocido: '{cmd}'. Ejecuta 'aecb help'.", file=sys.stderr)
        suggestions = suggest_commands(cmd, PY_DIR)
        if suggestions:
            print(f"[aecb] ¿Quisiste decir?: {', '.join(suggestions)}", file=sys.stderr)
        return EXIT_USAGE
    return subprocess.run([sys.executable, str(script), *args[1:]], env=registry.subprocess_env(script, PY_DIR), check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
