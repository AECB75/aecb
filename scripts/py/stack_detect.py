#!/usr/bin/env python3
"""
Detección determinista del stack de un repositorio (stack_detect.py, #173).

Mira solo nombres de fichero, sin leer su contenido ni escribir nada, y devuelve los
perfiles de ``scripts/py/stack_profiles.py`` que encajan (``pom.xml`` → ``java-spring``,
``go.mod`` → ``go``...). Lo usan:

- ``repo_profiles.py install --auto`` (``aecb_sync.py --repo <ruta> --auto``): instala los
  perfiles detectados si el repo no declara ``.governance/aecb-profiles.json``.
- Los hooks ``SessionStart`` de los dos harnesses: si hay stack sin perfiles declarados ni
  instalados, avisan con una línea. Nunca instalan nada por su cuenta.

Una declaración en ``.governance/aecb-profiles.json`` siempre manda sobre la detección.

Uso:
  python scripts/py/stack_detect.py --repo <ruta> [--json]
  python scripts/py/stack_detect.py --hook --format claude|agy   # SessionStart, fail-open
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
from pathlib import Path
import sys
from typing import Any, Dict, Iterator, Optional, Sequence, Tuple

ENCODING = "utf-8"
PROFILES_FILE = ".governance/aecb-profiles.json"
LOCK_PATH = ".agents/.aecb-profiles.lock.json"
KEY_PROFILES = "profiles"
MAX_DEPTH = 2
MAX_ENTRIES = 5000
FORMAT_CLAUDE = "claude"
FORMAT_AGY = "agy"
IGNORED_DIRS = frozenset({"node_modules", "vendor", "target", "build", "dist", "venv", "__pycache__", "packs"})

# Orden estable: el mismo que los perfiles de stack_profiles.py.
MARKERS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("network-infra", ("Dockerfile", "Containerfile", "docker-compose.y*ml", "compose.y*ml", "Chart.yaml",
                       "kustomization.y*ml", "*.tf")),
    ("java-spring", ("pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts")),
    ("angular", ("angular.json",)),
    ("go", ("go.mod",)),
    ("python", ("pyproject.toml", "setup.py", "setup.cfg", "requirements.txt", "Pipfile")),
)


def _names(repo: Path) -> Iterator[str]:
    """Nombres de fichero hasta ``MAX_DEPTH`` carpetas, sin ocultas ni de dependencias."""
    seen = 0
    base_depth = len(repo.parts)
    for folder, dirs, files in os.walk(repo):
        depth = len(Path(folder).parts) - base_depth
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in IGNORED_DIRS and depth < MAX_DEPTH)
        for name in files:
            seen += 1
            if seen > MAX_ENTRIES:
                return
            yield name


def detect(repo: Path) -> Tuple[str, ...]:
    """Perfiles de stack que encajan con los ficheros del repositorio, en orden estable."""
    if not repo.is_dir():
        return ()
    names = set(_names(repo))
    found = []
    for profile, patterns in MARKERS:
        if any(fnmatch.filter(names, pattern) for pattern in patterns):
            found.append(profile)
    return tuple(found)


def _read_profiles(path: Path) -> Optional[Tuple[str, ...]]:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding=ENCODING))
    except (OSError, ValueError):
        return ()
    raw = data.get(KEY_PROFILES) if isinstance(data, dict) else None
    return tuple(p for p in raw if isinstance(p, str) and p) if isinstance(raw, list) else ()


def declared(repo: Path) -> Optional[Tuple[str, ...]]:
    """Perfiles de ``.governance/aecb-profiles.json``; ``None`` si el repo no los declara."""
    return _read_profiles(repo / PROFILES_FILE)


def installed(repo: Path) -> Tuple[str, ...]:
    """Perfiles que ``repo_profiles.py`` dejó instalados en ``.agents/``."""
    return _read_profiles(repo / LOCK_PATH) or ()


def session_hint(repo: Path) -> str:
    """Aviso de una línea si hay stack sin perfiles declarados ni instalados; ``""`` si no."""
    if declared(repo) is not None:
        return ""
    found = detect(repo)
    if not found or set(found) == set(installed(repo)):
        return ""
    return (f"[aecb] Stack detectado sin perfiles declarados: {', '.join(found)}. Para sus skills y agentes: "
            f"`python3 scripts/py/aecb_sync.py --repo <ruta> --auto`, o decláralos en `{PROFILES_FILE}`.")


def _hook_repo(payload: Dict[str, Any]) -> Path:
    paths = payload.get("workspacePaths")
    first = paths[0] if isinstance(paths, list) and paths else ""
    return Path(str(payload.get("cwd") or first or Path.cwd()))


def _read_stdin() -> Dict[str, Any]:
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def hook_output(hint: str, fmt: str) -> str:
    if not hint:
        return ""
    if fmt == FORMAT_CLAUDE:
        return json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": hint}})
    return hint


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Detecta el stack de un repositorio sin escribir nada.")
    parser.add_argument("--repo", type=Path, default=None, help="Raíz del repositorio (por defecto, el actual).")
    parser.add_argument("--json", action="store_true", help="Salida JSON.")
    parser.add_argument("--hook", action="store_true", help="Modo hook SessionStart (lee la entrada por stdin).")
    parser.add_argument("--format", choices=(FORMAT_CLAUDE, FORMAT_AGY), default=FORMAT_CLAUDE)
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    if args.hook:
        try:
            payload = _read_stdin()
            text = hook_output(session_hint(args.repo or _hook_repo(payload)), args.format)
        except Exception:  # noqa: BLE001 - un hook de arranque nunca rompe la sesión
            text = ""
        if text:
            print(text)
        return 0
    repo = (args.repo or Path.cwd()).resolve()
    found = detect(repo)
    if args.json:
        listed = declared(repo)
        print(json.dumps({"detected": list(found), "declared": list(listed) if listed is not None else None,
                          "installed": list(installed(repo)), "hint": session_hint(repo)}))
        return 0
    print(f"Stack detectado: {', '.join(found) or '(ninguno)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
