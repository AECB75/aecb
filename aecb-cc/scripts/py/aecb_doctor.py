#!/usr/bin/env python3
"""
/aecb-doctor: un solo doctor para todos los harnesses de aecb (aecb_doctor.py).

Cada harness tiene su implementación (``doctor_<id>.py``: ``doctor_agy.py`` en la
raíz, ``doctor_claude.py`` en claude) sobre el mismo catálogo DOC-* de
doctor_core.py. Este punto de entrada elige cuál ejecutar:

- sin ``--harness``: el harness en el que se ejecuta (Claude Code si hay
  ``CLAUDE_PLUGIN_ROOT``/``CLAUDECODE`` o si solo está ``doctor_claude.py`` al lado;
  si no, Antigravity);
- ``--harness <id>``: ese harness (``agy``, ``claude`` o los que añada harnesses.json);
- ``--harness all``: todos los disponibles; con ``--json`` devuelve ``{harness: informe}``.

El resto de argumentos pasa tal cual al doctor del harness (``--json``, ``--fix``,
``--only``, ``--plugin-dir``…). Código de salida: el peor de los harnesses.

Uso::

    python aecb_doctor.py [--harness agy|claude|all] [argumentos del doctor]

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Dict, List, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import harness_registry  # noqa: E402

HARNESS_ALL = "all"
DEFAULT_HARNESSES: Tuple[str, ...] = ("agy", "claude")
CLAUDE_MARKERS = ("CLAUDE_PLUGIN_ROOT", "CLAUDECODE")
EXIT_INTERNAL = 2


def _repo_root() -> Optional[Path]:
    for directory in (_HERE, *_HERE.parents):
        if (directory / harness_registry.REGISTRY_FILE).is_file():
            return directory
    return None


def known_harnesses(repo_root: Optional[Path]) -> Tuple[str, ...]:
    if repo_root is None:
        return DEFAULT_HARNESSES
    try:
        return tuple(harness_registry.load(repo_root).harnesses)
    except ValueError:
        return DEFAULT_HARNESSES


def doctor_path(harness_id: str, repo_root: Optional[Path]) -> Optional[Path]:
    """doctor_<id>.py junto a este script (plugin instalado) o en su carpeta del repo."""
    name = f"doctor_{harness_id}.py"
    candidates: List[Path] = [_HERE / name]
    if repo_root is not None:
        candidates.append(repo_root / "scripts" / "py" / name)
        try:
            harness = harness_registry.load(repo_root).get(harness_id)
        except (ValueError, KeyError):
            harness = None
        if harness is not None:
            candidates.append(harness.root(repo_root) / "scripts" / "py" / name)
    return next((path for path in candidates if path.is_file()), None)


def current_harness(environ: Optional[Dict[str, str]] = None) -> str:
    environ = dict(os.environ) if environ is None else environ
    if any(environ.get(marker) for marker in CLAUDE_MARKERS):
        return "claude"
    if (_HERE / "doctor_claude.py").is_file() and not (_HERE / "doctor_agy.py").is_file():
        return "claude"
    return "agy"


def split_args(argv: Sequence[str]) -> Tuple[Optional[str], List[str]]:
    """Separa --harness <id> (o --harness=<id>) del resto de argumentos."""
    rest: List[str] = []
    harness: Optional[str] = None
    items = list(argv)
    index = 0
    while index < len(items):
        item = items[index]
        if item == "--harness" and index + 1 < len(items):
            harness = items[index + 1]
            index += 2
            continue
        if item.startswith("--harness="):
            harness = item.split("=", 1)[1]
        else:
            rest.append(item)
        index += 1
    return harness, rest


def _run(path: Path, args: Sequence[str], capture: bool) -> Tuple[int, str]:
    proc = subprocess.run([sys.executable, str(path), *args], capture_output=capture, text=True, check=False)
    return proc.returncode, (proc.stdout if capture else "")


def run_all(targets: Sequence[str], repo_root: Optional[Path], args: Sequence[str]) -> int:
    as_json = "--json" in args
    worst = 0
    combined: Dict[str, object] = {}
    for harness_id in targets:
        path = doctor_path(harness_id, repo_root)
        if path is None:
            combined[harness_id] = {"status": "SKIP", "message": f"doctor_{harness_id}.py no está disponible aquí."}
            if not as_json:
                print(f"=== {harness_id}: SKIP (doctor_{harness_id}.py no está disponible aquí) ===")
            continue
        if not as_json:
            print(f"=== /aecb-doctor --harness {harness_id} ===")
        code, out = _run(path, args, capture=as_json)
        worst = max(worst, code)
        if as_json:
            try:
                combined[harness_id] = json.loads(out)
            except ValueError:
                combined[harness_id] = {"status": "ERROR", "output": out}
    if as_json:
        print(json.dumps(combined, indent=2, ensure_ascii=False))
    return worst


def main(argv: Optional[Sequence[str]] = None) -> int:
    harness, rest = split_args(sys.argv[1:] if argv is None else argv)
    repo_root = _repo_root()
    known = known_harnesses(repo_root)
    if harness == HARNESS_ALL:
        return run_all(known, repo_root, rest)
    harness = harness or current_harness()
    if harness not in known:
        print(f"[aecb-doctor] Harness desconocido '{harness}'. Usa uno de: {', '.join(known)} o all.", file=sys.stderr)
        return EXIT_INTERNAL
    path = doctor_path(harness, repo_root)
    if path is None:
        print(f"[aecb-doctor] doctor_{harness}.py no está disponible en esta instalación.", file=sys.stderr)
        return EXIT_INTERNAL
    code, _out = _run(path, rest, capture=False)
    return code


if __name__ == "__main__":
    sys.exit(main())
