#!/usr/bin/env python3
"""Lanzador CLI único y multiplataforma de aecb (aecb.py).

Ejecuta ``scripts/py/<comando>.py`` (o ``aecb-cc/scripts/py/<comando>.py`` para
motores de Claude Code como ``doctor_claude``) y reenvía ``llm`` al addon
opcional ``aecb-llm``, propagando exactamente el código de salida.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
from typing import List, Mapping, Optional, Sequence

ENCODING = "utf-8"
HELP_TOKENS = frozenset({"help", "-h", "--help"})
PY_DIR = Path(__file__).resolve().parent
if str(PY_DIR) not in sys.path:
    sys.path.insert(0, str(PY_DIR))

import aecb_llm_locate  # noqa: E402

CC_PY_DIR = PY_DIR.parent.parent / "aecb-cc" / "scripts" / "py"
CMD_LLM = "llm"
EXIT_USAGE, EXIT_ERROR, EXIT_OK = 2, 1, 0


def list_commands(py_dir: Path = PY_DIR) -> List[str]:
    """Lista los scripts ejecutables (con ``__main__``) en ``py_dir`` en formato kebab-case."""
    if not py_dir.is_dir():
        return []
    commands: List[str] = []
    for path in sorted(py_dir.glob("*.py")):
        if path.name == Path(__file__).name:
            continue
        try:
            if "__main__" in path.read_text(encoding=ENCODING):
                commands.append(path.stem.replace("_", "-"))
        except OSError:
            continue
    return commands


def resolve_command(command: str, py_dir: Path = PY_DIR, cc_py_dir: Path = CC_PY_DIR) -> Optional[Path]:
    """Resuelve ``<comando>`` en ``py_dir`` o ``cc_py_dir`` bloqueando path traversal."""
    if not command or "/" in command or "\\" in command or ".." in command:
        return None
    filename = f"{command.replace('-', '_')}.py"
    return next((base / filename for base in (py_dir, cc_py_dir) if (base / filename).is_file()), None)


def forward_llm(subargs: Sequence[str], environ: Optional[Mapping[str, str]] = None, here: Optional[Path] = None) -> int:
    """Reenvía ``aecb llm <subcomando>`` al script ``aecb_llm.py`` localizado."""
    root = aecb_llm_locate.find(environ=environ, here=here or PY_DIR)
    cli = (root / aecb_llm_locate.CLI_SCRIPT) if root is not None else None
    if cli is None or not cli.is_file():
        print("[aecb] El addon opcional 'aecb-llm' no está instalado. Instálalo con: python3 install.py aecb-llm", file=sys.stderr)
        return EXIT_ERROR
    return int(subprocess.run([sys.executable, str(cli), *subargs], check=False).returncode)


def print_help(py_dir: Path = PY_DIR) -> int:
    print("Uso: aecb <comando> [args]   (ej. aecb complete-task-pr --review-only)")
    print("Comandos:")
    print(f"  {CMD_LLM}  (reenvía al addon opcional aecb-llm)")
    for cmd in list_commands(py_dir):
        print(f"  {cmd}")
    return EXIT_OK


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    cmd = args[0] if args else "help"
    if cmd in HELP_TOKENS:
        return print_help(PY_DIR)
    if cmd == CMD_LLM:
        return forward_llm(args[1:])
    script = resolve_command(cmd, PY_DIR, CC_PY_DIR)
    if script is None:
        print(f"[aecb] Comando desconocido: '{cmd}'. Ejecuta 'aecb help'.", file=sys.stderr)
        return EXIT_USAGE
    return int(subprocess.run([sys.executable, str(script), *args[1:]], check=False).returncode)


if __name__ == "__main__":
    sys.exit(main())
