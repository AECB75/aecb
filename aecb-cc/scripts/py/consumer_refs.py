#!/usr/bin/env python3
"""
Referencias a proyectos consumidores (consumer_refs.py, RF-14).

El plugin no nombra a ningún proyecto, máquina ni usuario que lo use. Este check
falla si reaparece una referencia. Tiene dos capas (DOC-17):

1. **Patrones genéricos** versionados aquí, que funcionan en cualquier máquina y
   en CI: rutas absolutas de usuario (``C:\\Users\\<x>``, ``/home/<x>/``,
   ``/Users/<x>/``), UUIDs en ``doc/`` (IDs locales de sesión) y sufijos de dominio
   privados (``.lan``, ``.home.arpa``, ``.ts.net``, ``duckdns``). Se ignoran
   los nombres de ejemplo (``user``, ``you``…) y los ficheros bajo ``tests/`` o
   ``fixtures/``, que necesitan rutas de muestra.
2. **Términos concretos** (nombres de proyectos, hosts, rutas de una máquina),
   que no se versionan: se declaran en ``consumer_refs`` de la capa de entorno
   (``<AECB_ENV_DIR>/aecb/env.json``) y, si un repo consumidor lo quiere, de su
   capa de proyecto (``.governance/aecb.json``). Se unen las dos y se buscan como
   texto literal, sin distinguir mayúsculas. Se excluye el fichero que declara la lista.

Uso::

    python consumer_refs.py [--repo <raíz>] [--json]

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Iterable, Iterator, List, Optional, Pattern, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import aecb_config  # noqa: E402

ENCODING = "utf-8"
KEY = "consumer_refs"
SKIP_DIRS = frozenset({".git", "node_modules", ".pytest_cache", "__pycache__", ".venv"})
MAX_BYTES = 2_000_000

# Patrones genéricos (nombre, regex sobre la línea normalizada, prefijo de ruta al que se limitan).
# La línea normalizada está en minúsculas y con ``\\`` convertido en ``/``.
GENERIC_PATTERNS: Tuple[Tuple[str, Pattern[str], str], ...] = (
    ("ruta-de-usuario", re.compile(r"\b[a-z]:/+users/+(?P<name>[a-z0-9][\w.-]*)"), ""),
    ("ruta-de-usuario", re.compile(r"(?<![\w.-])/(?:home|users)/(?P<name>[a-z0-9][\w.-]*)/"), ""),
    ("uuid-de-sesion", re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\b"), "doc/"),
    ("dominio-privado", re.compile(r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:lan|home\.arpa|ts\.net)\b|\bduckdns\.org\b"), ""),
)
# Nombres de ejemplo que no identifican a nadie.
PLACEHOLDER_NAMES = frozenset({
    "user", "username", "usuario", "you", "your-user", "me", "x", "name", "example", "runner", "foo", "bob", "alice",
})
FIXTURE_DIRS = frozenset({"tests", "test", "fixtures"})


@dataclass(frozen=True)
class Hit:
    path: str
    line: int
    term: str


def declared_terms(repo_root: Path) -> Tuple[str, ...]:
    """Unión de ``consumer_refs`` de las capas de proyecto y de entorno, sin vacíos ni duplicados."""
    cfg = aecb_config.load(repo_root)
    terms: List[str] = []
    for layer in (cfg.project, cfg.env):
        value = layer.data.get(KEY)
        if isinstance(value, list):
            terms.extend(str(t).strip() for t in value if str(t).strip())
    return tuple(dict.fromkeys(terms))


def _git_files(repo_root: Path) -> Optional[List[Path]]:
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=repo_root, capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return [repo_root / p for p in out.stdout.decode(ENCODING, "replace").split("\0") if p]


def _walk(repo_root: Path) -> Iterator[Path]:
    for path in repo_root.rglob("*"):
        if path.is_file() and not SKIP_DIRS.intersection(path.relative_to(repo_root).parts):
            yield path


def candidate_files(repo_root: Path) -> Iterable[Path]:
    tracked = _git_files(repo_root)
    return tracked if tracked is not None else _walk(repo_root)


def _normal(text: str) -> str:
    """Minúsculas y ``\\`` como ``/``: ``C:\\Ruta`` casa también con ``c:/ruta``."""
    return text.lower().replace("\\", "/")


def generic_hits(rel: str, line: str) -> List[str]:
    """Nombres de los patrones genéricos que casan con ``line`` (ya normalizada) en el fichero ``rel``."""
    if FIXTURE_DIRS.intersection(rel.split("/")[:-1]):
        return []
    found: List[str] = []
    for name, pattern, prefix in GENERIC_PATTERNS:
        if prefix and not rel.startswith(prefix):
            continue
        for match in pattern.finditer(line):
            user = match.groupdict().get("name")
            if user is None or user not in PLACEHOLDER_NAMES:
                found.append(name)
                break
    return list(dict.fromkeys(found))


def _text_lines(path: Path) -> Optional[List[str]]:
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        return None
    data = path.read_bytes()
    if b"\0" in data[:4096]:
        return None
    return _normal(data.decode(ENCODING, "replace")).splitlines()


def scan(repo_root: Path, terms: Sequence[str], exclude: Sequence[Path] = (), generic: bool = False) -> List[Hit]:
    """Apariciones de ``terms`` (y, con ``generic``, de los patrones genéricos) en los ficheros de texto del repo."""
    lowered = [(t, _normal(t)) for t in terms]
    skipped = {p.resolve() for p in exclude}
    hits: List[Hit] = []
    for path in candidate_files(repo_root):
        if path.resolve() in skipped:
            continue
        lines = _text_lines(path)
        if lines is None:
            continue
        rel = path.relative_to(repo_root).as_posix()
        for number, line in enumerate(lines, 1):
            hits.extend(Hit(rel, number, term) for term, low in lowered if low in line)
            if generic:
                hits.extend(Hit(rel, number, name) for name in generic_hits(rel, line))
    return hits


def audit(repo_root: Path) -> Tuple[Tuple[str, ...], List[Hit]]:
    """(términos declarados, apariciones de esos términos y de los patrones genéricos)."""
    terms = declared_terms(repo_root)
    declaring = aecb_config.find_project_file(repo_root)
    return terms, scan(repo_root, terms, [declaring] if declaring else [], generic=True)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Falla si el repo nombra a un proyecto consumidor.")
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    terms, hits = audit(args.repo.resolve())
    if args.json:
        print(json.dumps([h.__dict__ for h in hits], ensure_ascii=False, indent=2))
    else:
        for hit in hits[:50]:
            print(f"[FAIL] {hit.path}:{hit.line}: '{hit.term}'")
        if not terms:
            print(f"[consumer-refs] Solo patrones genéricos: sin '{KEY}' en la capa de entorno ni en {aecb_config.PROJECT_FILE.as_posix()}.")
        print(f"[consumer-refs] {len(GENERIC_PATTERNS)} patrones genéricos, {len(terms)} términos, {len(hits)} apariciones")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
