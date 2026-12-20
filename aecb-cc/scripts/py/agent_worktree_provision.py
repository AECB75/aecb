#!/usr/bin/env python3
"""
Preparación de un worktree de agente tras crearlo o reciclarlo (agent_worktree.py):

- **Configuración**: los ficheros ignorados por git que casan con `copy` (por defecto
  `.env` y `.env.*`) se copian del checkout principal.
- **Generados**: `node_modules` y `.venv` no se copian; se regeneran con el instalador
  de su lockfile, y solo si el principal los tiene. Maven, Gradle y Go usan cachés
  globales del usuario, así que no hay nada que regenerar por worktree.

Configurable en `.governance/agent-worktrees.json` (ver MANUAL_agent_worktrees.md).
"""

from __future__ import annotations

import fnmatch
import os
import re
import shlex
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from agent_worktree_base import (
    DEFAULT_CONFIG,
    ENCODING,
    GENERATED_DIRS,
    K_COPY,
    K_COPY_EXCLUDE,
    K_EXTRA_INSTALL,
    K_INSTALL,
    K_INSTALL_TIMEOUT,
    NODE_MODULES,
    VENV_DIRS,
    git,
    git_out,
    run,
)

FROZEN = "--frozen-lockfile"
INSTALL = "install"
WORKTREE_INCLUDE_FILE = ".worktreeinclude"
_WARN_PREFIX = "AVISO: "
_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:")
_PATH_SEP_RE = re.compile(r"[/\\]")
_GLOB_CHARS = frozenset("*?[")
Step = Tuple[Path, List[str]]


@dataclass(frozen=True)
class WorktreeInclude:
    includes: Tuple[str, ...]
    excludes: Tuple[str, ...]
    warnings: Tuple[str, ...]

# (lockfile, comando) en orden de preferencia para node_modules.
NODE_INSTALLERS: Tuple[Tuple[Tuple[str, ...], List[str]], ...] = (
    (("pnpm-lock.yaml",), ["pnpm", INSTALL, FROZEN]),
    (("yarn.lock",), ["yarn", INSTALL, FROZEN]),
    (("bun.lockb", "bun.lock"), ["bun", INSTALL, FROZEN]),
    (("package-lock.json",), ["npm", "ci"]),
    (("package.json",), ["npm", INSTALL, "--no-package-lock"]),  # sin lockfile en git: no crear uno
)


def ignored_entries(main: Path) -> List[str]:
    out = git_out(main, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory") or ""
    return [line.strip() for line in out.splitlines() if line.strip()]


def _is_safe_repo_path(path: Path, root: Path) -> bool:
    try:
        resolved_root = root.resolve()
        resolved_path = path.resolve()
        return resolved_path.is_relative_to(resolved_root)
    except (OSError, ValueError):
        return False


def _normalize_rel(pat: str) -> str:
    normed = pat.replace("\\", "/")
    while normed.startswith("./"):
        normed = normed[2:]
    return normed


def _unsafe_path_reason(raw_pat: str) -> Optional[str]:
    if not raw_pat or raw_pat in {".", "./"}:
        return "patrón vacío o inválido"
    if "\x00" in raw_pat:
        return "byte nulo no permitido"
    if raw_pat.startswith(("/", "\\")) or _DRIVE_PREFIX_RE.match(raw_pat):
        return "ruta absoluta no permitida"
    if ".." in _PATH_SEP_RE.split(raw_pat):
        return "path traversal '..' no permitido"
    normed = _normalize_rel(raw_pat)
    if not normed or normed == ".":
        return "patrón vacío o inválido"
    if normed.endswith("/"):
        return "directorio no soportado en .worktreeinclude"
    return None


def _is_safe_rel_path(rel: str) -> bool:
    return _unsafe_path_reason(rel) is None


def _parse_include_line(raw: str) -> Tuple[Optional[str], bool, Optional[str]]:
    stripped = raw.strip()
    if not stripped or stripped.startswith("#"):
        return None, False, None
    negated = stripped.startswith("!")
    body = stripped[1:].strip() if negated else stripped
    reason = _unsafe_path_reason(body)
    if reason is not None:
        return None, negated, f"{_WARN_PREFIX}patrón rechazado en {WORKTREE_INCLUDE_FILE} ({reason}): '{stripped}'."
    return _normalize_rel(body), negated, None


def load_worktreeinclude(main: Path) -> Optional[WorktreeInclude]:
    """Lee y valida `.worktreeinclude` en `main`. Devuelve None si el fichero no existe."""
    inc_path = main / WORKTREE_INCLUDE_FILE
    if not inc_path.exists() and not inc_path.is_symlink():
        return None
    if not _is_safe_repo_path(inc_path, main):
        return WorktreeInclude((), (), (
            f"{_WARN_PREFIX}{WORKTREE_INCLUDE_FILE} es un enlace simbólico fuera del repositorio; ignorado.",
        ))
    if not inc_path.is_file():
        return WorktreeInclude((), (), (
            f"{_WARN_PREFIX}{WORKTREE_INCLUDE_FILE} no es un fichero regular; ignorado.",
        ))
    try:
        content = inc_path.read_text(encoding=ENCODING)
    except (OSError, UnicodeDecodeError) as exc:
        return WorktreeInclude((), (), (
            f"{_WARN_PREFIX}no se pudo leer {WORKTREE_INCLUDE_FILE}: {exc}.",
        ))
    includes: List[str] = []
    excludes: List[str] = []
    warnings: List[str] = []
    for line in content.splitlines():
        pat, negated, warn = _parse_include_line(line)
        if warn is not None:
            warnings.append(warn)
            continue
        if pat is None:
            continue
        (excludes if negated else includes).append(pat)
    if not includes and not warnings:
        warnings.append(f"{_WARN_PREFIX}{WORKTREE_INCLUDE_FILE} vacío; no se copian ficheros ignorados.")
    return WorktreeInclude(tuple(includes), tuple(excludes), tuple(warnings))


def _match_pattern(rel: str, pat: str) -> bool:
    if "/" in pat:
        return fnmatch.fnmatch(rel, pat)
    return fnmatch.fnmatch(rel.split("/")[-1], pat) or fnmatch.fnmatch(rel, pat)


def _check_safe_ignored_file(main: Path, rel: str, warnings: List[str]) -> bool:
    if not _is_safe_rel_path(rel):
        warnings.append(f"{_WARN_PREFIX}ruta ignorada insegura omitida: '{rel}'.")
        return False
    if not _is_safe_repo_path(main / rel, main):
        warnings.append(f"{_WARN_PREFIX}enlace simbólico fuera del repositorio omitido: '{rel}'.")
        return False
    return True


def _literal_ignored_file(
    main: Path, pat: str, copy_excludes: Set[str], wi_excludes: Sequence[str], warnings: List[str]
) -> Tuple[bool, bool]:
    """Evalúa un patrón literal no listado por `--directory`. Devuelve (añadir, atendido)."""
    if any(ch in _GLOB_CHARS for ch in pat):
        return False, False
    if any(part in copy_excludes for part in pat.split("/")):
        return False, False
    if any(_match_pattern(pat, exc) for exc in wi_excludes):
        return False, True
    candidate = main / pat
    if not candidate.exists() and not candidate.is_symlink():
        return False, False
    if not _is_safe_repo_path(candidate, main):
        warnings.append(f"{_WARN_PREFIX}enlace simbólico fuera del repositorio rechazado en {WORKTREE_INCLUDE_FILE}: '{pat}'.")
        return False, True
    if candidate.is_file() and git(main, "check-ignore", "-q", "--", pat).ok:
        return True, True
    return False, False


def _match_entry_for_include(
    main: Path,
    rel: str,
    wi: WorktreeInclude,
    copy_excludes: Set[str],
    matched: Set[str],
    warnings: List[str],
) -> bool:
    if rel.endswith("/") or any(part in copy_excludes for part in rel.split("/")):
        return False
    hits = [pat for pat in wi.includes if _match_pattern(rel, pat)]
    if not hits:
        return False
    matched.update(hits)
    if any(_match_pattern(rel, exc) for exc in wi.excludes):
        return False
    return _check_safe_ignored_file(main, rel, warnings)


def _append_unmatched_literals(
    main: Path,
    wi: WorktreeInclude,
    copy_excludes: Set[str],
    matched: Set[str],
    seen: Set[str],
    found: List[str],
    warnings: List[str],
) -> None:
    for pat in wi.includes:
        if pat in matched:
            continue
        add_file, handled = _literal_ignored_file(main, pat, copy_excludes, wi.excludes, warnings)
        if add_file and pat not in seen:
            seen.add(pat)
            found.append(pat)
        if not handled:
            warnings.append(f"{_WARN_PREFIX}patrón de {WORKTREE_INCLUDE_FILE} sin coincidencias: '{pat}'.")


def _collect_from_include(main: Path, wi: WorktreeInclude, copy_excludes: Set[str]) -> Tuple[List[str], List[str]]:
    warnings = list(wi.warnings)
    found: List[str] = []
    seen: Set[str] = set()
    matched: Set[str] = set()
    for rel in ignored_entries(main):
        if _match_entry_for_include(main, rel, wi, copy_excludes, matched, warnings) and rel not in seen:
            seen.add(rel)
            found.append(rel)
    _append_unmatched_literals(main, wi, copy_excludes, matched, seen, found, warnings)
    return found, warnings


def _collect_from_config(main: Path, config: Dict[str, Any], copy_excludes: Set[str]) -> Tuple[List[str], List[str]]:
    patterns = [str(p) for p in config.get(K_COPY) or []]
    found: List[str] = []
    warnings: List[str] = []
    for rel in ignored_entries(main):
        parts = rel.split("/")
        if rel.endswith("/") or any(part in copy_excludes for part in parts):
            continue
        if any(fnmatch.fnmatch(parts[-1], pat) or fnmatch.fnmatch(rel, pat) for pat in patterns):
            if _check_safe_ignored_file(main, rel, warnings):
                found.append(rel)
    return found, warnings


def resolve_config_files(main: Path, config: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """Resuelve los ficheros ignorados a copiar (prioriza `.worktreeinclude` si existe) y sus avisos."""
    copy_excludes = {str(p) for p in config.get(K_COPY_EXCLUDE) or []}
    wi = load_worktreeinclude(main)
    if wi is not None:
        return _collect_from_include(main, wi, copy_excludes)
    return _collect_from_config(main, config, copy_excludes)


def config_files_to_copy(main: Path, config: Dict[str, Any]) -> List[str]:
    return resolve_config_files(main, config)[0]


def copy_config(
    main: Path, target: Path, config: Dict[str, Any], warnings: Optional[List[str]] = None
) -> List[str]:
    files, local_warnings = resolve_config_files(main, config)
    copied: List[str] = []
    for rel in files:
        src, dst = main / rel, target / rel
        if not _is_safe_rel_path(rel) or not _is_safe_repo_path(src, main):
            local_warnings.append(f"{_WARN_PREFIX}enlace simbólico fuera del repositorio omitido: '{rel}'.")
            continue
        if not _is_safe_repo_path(dst.parent, target) or (dst.is_symlink() and not _is_safe_repo_path(dst, target)):
            local_warnings.append(f"{_WARN_PREFIX}destino inseguro (enlace simbólico fuera del worktree) omitido: '{rel}'.")
            continue
        if src.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied.append(rel)
    if warnings is not None:
        warnings.extend(local_warnings)
    return copied


def _venv_python(venv: Path) -> Path:
    win = venv / "Scripts" / "python.exe"
    return win if os.name == "nt" or win.exists() else venv / "bin" / "python"


def _node_installer(folder: Path) -> Optional[List[List[str]]]:
    for lockfiles, argv in NODE_INSTALLERS:
        if any((folder / name).exists() for name in lockfiles):
            return [list(argv)]
    return None


def _venv_installer(folder: Path, venv_name: str) -> Optional[List[List[str]]]:
    if (folder / "uv.lock").exists():
        return [["uv", "sync"]]
    if (folder / "poetry.lock").exists():
        return [["poetry", INSTALL]]
    if (folder / "requirements.txt").exists():
        venv_py = str(_venv_python(folder / venv_name))
        return [[sys.executable or "python", "-m", "venv", venv_name], [venv_py, "-m", "pip", INSTALL, "-q", "-r", "requirements.txt"]]
    return None


def installer_for(generated: str, folder: Path) -> Optional[List[List[str]]]:
    """Comandos que regeneran `generated` (node_modules, .venv) en `folder`, según su lockfile."""
    if generated == NODE_MODULES:
        return _node_installer(folder)
    if generated in VENV_DIRS:
        return _venv_installer(folder, generated)
    return None


def _explicit_commands(target: Path, items: Sequence[Any]) -> List[Step]:
    plan: List[Step] = []
    for item in items:
        if isinstance(item, dict) and item.get("argv"):
            argv = item["argv"]
            argv = shlex.split(argv) if isinstance(argv, str) else [str(a) for a in argv]
            plan.append((target / str(item.get("cwd") or "."), argv))
    return plan


def _auto_plan(main: Path, target: Path) -> List[Step]:
    plan: List[Step] = []
    for rel in ignored_entries(main):
        parts = rel.rstrip("/").split("/")
        if not rel.endswith("/") or parts[-1] not in GENERATED_DIRS:
            continue
        if any(part in GENERATED_DIRS for part in parts[:-1]):
            continue
        folder = target.joinpath(*parts[:-1]) if len(parts) > 1 else target
        plan.extend((folder, argv) for argv in installer_for(parts[-1], folder) or [])
    return plan


def install_plan(main: Path, target: Path, config: Dict[str, Any]) -> List[Step]:
    """Regenera solo lo que el principal tiene generado (node_modules, .venv…), más lo declarado."""
    mode = config.get(K_INSTALL, "auto")
    plan: List[Step] = []
    if mode == "auto":
        plan = _auto_plan(main, target)
    elif isinstance(mode, list):
        plan = _explicit_commands(target, mode)
    return plan + _explicit_commands(target, config.get(K_EXTRA_INSTALL) or [])


def run_installs(
    main: Path, target: Path, config: Dict[str, Any], which: Callable[[str], Optional[str]] = shutil.which
) -> List[str]:
    messages: List[str] = []
    timeout = int(config.get(K_INSTALL_TIMEOUT) or DEFAULT_CONFIG[K_INSTALL_TIMEOUT])
    for folder, argv in install_plan(main, target, config):
        exe = argv[0] if Path(argv[0]).is_absolute() else which(argv[0])
        label = " ".join(argv[:3])
        rel = os.path.relpath(folder, target)
        if exe is None:
            messages.append(f"AVISO: no está {argv[0]}; no se regenera {rel}.")
            continue
        res = run([exe, *argv[1:]], folder, timeout)
        if res.ok:
            messages.append(f"Regenerado: {label} en {rel}.")
        else:
            messages.append(f"AVISO: falló {label} en {rel}: {(res.err or res.out)[-300:]}")
    return messages


def provision(main: Path, target: Path, config: Dict[str, Any], install: bool) -> List[str]:
    messages: List[str] = []
    copy_warnings: List[str] = []
    copied = copy_config(main, target, config, warnings=copy_warnings)
    messages.extend(copy_warnings)
    if copied:
        messages.append("Configuración copiada del principal: " + ", ".join(copied) + ".")
    if install:
        messages.extend(run_installs(main, target, config))
    return messages
