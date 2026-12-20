#!/usr/bin/env python3
"""Guarda de pureza 100 % Python del repositorio aecb (RF-07, CA-07).

Detecta cualquier archivo ejecutable prohibido (.ps1, .sh, .bat, .cmd, .js,
.mjs, .cjs, .ts) fuera de directorios excluidos y verifica que todo hook en
``scripts/py/hooks/`` tenga un shebang Python válido.

Solo stdlib. Se espeja en aecb-cc/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sys
from typing import Dict, List, Optional, Sequence, Tuple

ENCODING = "utf-8"
FORBIDDEN_EXTENSIONS: Tuple[str, ...] = (
    ".ps1",
    ".sh",
    ".bat",
    ".cmd",
    ".js",
    ".mjs",
    ".cjs",
    ".ts",
)
EXCLUDED_DIRS = frozenset({
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".agents",
    "node_modules",
})
HOOKS_REL = Path("scripts") / "py" / "hooks"
RULE_FORBIDDEN_EXT = "forbidden_extension"
RULE_NON_PYTHON_HOOK = "non_python_hook"


@dataclass(frozen=True)
class PurityFinding:
    """Violación de pureza de lenguaje detectada en el repositorio."""

    rule: str
    path: str
    message: str


def _is_excluded(rel_parts: Tuple[str, ...]) -> bool:
    return any(part in EXCLUDED_DIRS for part in rel_parts)


def _has_python_shebang(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            first_line = handle.readline(256).decode(ENCODING, errors="replace").strip()
    except OSError:
        return False
    return first_line.startswith("#!") and "python" in first_line.lower()


def _check_hooks(root: Path) -> List[PurityFinding]:
    hooks_dir = root / HOOKS_REL
    if not hooks_dir.is_dir():
        return []
    findings: List[PurityFinding] = []
    for entry in sorted(hooks_dir.iterdir()):
        if not entry.is_file() or entry.name.startswith("."):
            continue
        if not _has_python_shebang(entry):
            rel = entry.relative_to(root).as_posix()
            findings.append(PurityFinding(
                RULE_NON_PYTHON_HOOK,
                rel,
                "Hook en scripts/py/hooks/ sin shebang Python válido.",
            ))
    return findings


def check_language_purity(repo_root: Path) -> List[PurityFinding]:
    """Devuelve todas las violaciones de pureza 100 % Python bajo ``repo_root``."""
    root = Path(repo_root).resolve()
    findings: List[PurityFinding] = []
    if not root.is_dir():
        return findings
    for candidate in sorted(root.rglob("*")):
        if not candidate.is_file():
            continue
        rel = candidate.relative_to(root)
        if _is_excluded(rel.parts):
            continue
        suffix = candidate.suffix.lower()
        if suffix in FORBIDDEN_EXTENSIONS:
            findings.append(PurityFinding(
                RULE_FORBIDDEN_EXT,
                rel.as_posix(),
                f"Extensión prohibida '{suffix}'; el motor aecb es 100 % Python.",
            ))
    findings.extend(_check_hooks(root))
    return findings


def format_report(findings: Sequence[PurityFinding]) -> Dict[str, object]:
    """Serializa el resultado de pureza en formato estable para CLI/JSON."""
    return {
        "status": "FAIL" if findings else "PASS",
        "count": len(findings),
        "findings": [asdict(item) for item in findings],
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verifica que el repositorio sea 100 % Python (sin .ps1/.sh/.bat/.cmd/.js/.mjs/.cjs/.ts)."
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=Path(__file__).resolve().parent.parent.parent,
        help="Raíz del repositorio a auditar.",
    )
    parser.add_argument("--json", action="store_true", help="Emite salida JSON.")
    args = parser.parse_args(argv)

    findings = check_language_purity(args.repo)
    if args.json:
        print(json.dumps(format_report(findings), ensure_ascii=False, indent=2))
    elif findings:
        print(f"[language-purity] FAIL: {len(findings)} violación(es) detectada(s).")
        for item in findings:
            print(f"- [{item.rule}] {item.path} - {item.message}")
    else:
        print("[language-purity] PASS: repositorio 100 % Python sin archivos prohibidos.")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
