#!/usr/bin/env python3
"""
Guardarraíl por acción según el modo de operación (hook_mode_guard.py, #175).

Guarda ``mode`` de ``hook_pretool.py``. Mira cada segmento del comando de shell:

| Acción | ``manual`` | ``auto`` |
| :--- | :--- | :--- |
| ``git commit``, ``git push``, ``gh pr create`` (publicar) | pregunta | pasa |
| ``gh pr merge``, ``gh api ... /merge`` (fusionar fuera del gate) | pregunta | pregunta |
| ``push --force``, ``reset --hard``, ``clean -f``, ``branch -D``, ``rm -r`` (destructivo) | pregunta | pregunta |

En ``auto`` la fusión la hace ``complete_task_pr.py`` solo con el gate en verde; una fusión
directa del agente se salta ese gate, así que sigue preguntando. Las denegaciones de
``hook_safety`` (comandos catastróficos, ramas mal nombradas) van antes y siempre ganan.
Es defensa en profundidad: detecta por palabras, no es una frontera.
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import List, Optional, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import hook_safety  # noqa: E402
import workflow_mode  # noqa: E402

ASK = "ask"
KIND_PUBLISH = "publicar"
KIND_MERGE = "fusionar fuera del gate"
KIND_DESTRUCTIVE = "acción destructiva"
GIT_OPTS_WITH_VALUE = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace"})
PUSH_DESTRUCTIVE = frozenset({"-f", "--force", "--force-with-lease", "--force-if-includes", "--delete", "-d", "--mirror"})
REMOVERS = frozenset({"rm", "rmdir", "remove-item", "ri", "del", "erase", "rd"})
MERGE_METHODS = frozenset({"put", "post"})


def _git_subcommand(words: List[str]) -> Tuple[str, List[str]]:
    index = 1
    while index < len(words) and words[index].startswith("-"):
        index += 2 if words[index] in GIT_OPTS_WITH_VALUE else 1
    return (words[index].lower(), words[index + 1:]) if index < len(words) else ("", [])


def _git_kind(words: List[str]) -> str:
    sub, rest = _git_subcommand(words)
    flags = {w.lower() for w in rest if w.startswith("-")}
    if sub == "commit":
        return KIND_PUBLISH
    if sub == "push":
        refspec_forced = any(w.startswith(("+", ":")) for w in rest if not w.startswith("-"))
        return KIND_DESTRUCTIVE if flags & PUSH_DESTRUCTIVE or refspec_forced else KIND_PUBLISH
    if sub == "reset" and "--hard" in flags:
        return KIND_DESTRUCTIVE
    if sub == "clean" and any(f.startswith("-") and not f.startswith("--") and "f" in f for f in flags):
        return KIND_DESTRUCTIVE
    if sub == "branch" and ("-d" in rest and "--force" in flags or "-D" in rest):
        return KIND_DESTRUCTIVE
    return ""


def _gh_kind(words: List[str]) -> str:
    lowered = [w.lower() for w in words[1:]]
    if lowered[:2] == ["pr", "create"]:
        return KIND_PUBLISH
    if lowered[:2] == ["pr", "merge"]:
        return KIND_MERGE
    if lowered[:1] == ["api"] and any(w.rstrip("/").endswith("/merge") for w in lowered):
        method = next((lowered[i + 1] for i, w in enumerate(lowered[:-1]) if w in ("-x", "--method")), "")
        return KIND_MERGE if method in MERGE_METHODS else ""
    return ""


def classify(segment: str) -> str:
    """Tipo de acción de un segmento de comando, o ``""`` si no requiere guardarraíl."""
    words = hook_safety._words(segment.strip())  # noqa: SLF001 - mismo troceado que la guarda de seguridad
    if words and words[0].lower() == "sudo":
        words = words[1:]
    tool = words[0].lower().rsplit("/", 1)[-1] if words else ""
    if tool == "git":
        return _git_kind(words)
    if tool == "gh":
        return _gh_kind(words)
    if tool in REMOVERS and hook_safety._rm_flags(words)[0]:  # noqa: SLF001
        return KIND_DESTRUCTIVE
    return ""


def decide(command: str, mode: str) -> Optional[Tuple[str, str]]:
    """``(ask, motivo)`` si el modo pide confirmar alguna acción del comando; ``None`` si no."""
    for segment in hook_safety.SEGMENT_SPLIT.split(command or ""):
        kind = classify(segment)
        if not kind or (kind == KIND_PUBLISH and mode == workflow_mode.MODE_AUTO):
            continue
        reason = f"[aecb {mode}] Confirma antes de {kind}: {segment.strip()}"
        return ASK, hook_safety.one_line(reason)
    return None


def guard(command: str, start: Optional[Path] = None) -> Optional[Tuple[str, str]]:
    return decide(command, workflow_mode.resolve(start)) if command else None
