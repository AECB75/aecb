#!/usr/bin/env python3
"""
Gestión de worktrees git para el backlog compartido (backlog_worktree.py).
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
from typing import Any

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)
import factory_core_bridge as _fcb  # noqa: E402

_fcb.ensure_core_on_path()

from backlog_store import (  # noqa: E402
    GIT_REV_PARSE,
    K_AGENT_WORKTREE,
    K_WORKTREE,
    OPT_QUIET,
    WORKTREE_SUFFIX,
    BacklogError,
    Context,
    GitRunner,
    Repo,
    SubprocessGitRunner,
    slugify,
)

_DEFAULT_GIT = SubprocessGitRunner()


def main_root(repo: Repo) -> Path:
    """Checkout principal del clon, aunque se ejecute desde un worktree."""
    return repo.state_dir.parent.parent if repo.state_dir.parent.name == ".git" else repo.root


def default_branch(repo: Repo, task_id: str) -> str:
    project = slugify(main_root(repo).name.split(WORKTREE_SUFFIX)[0]) or "repo"
    return f"feat/{project}/{task_id}"


def worktree_path(repo: Repo, task_id: str) -> Path:
    root = main_root(repo)
    return root.parent / f"{root.name}{WORKTREE_SUFFIX}" / task_id


def entry_cwd(entry: dict[str, Any], fallback: Path) -> Path:
    """Carpeta en la que trabaja la tarea: su worktree (por tarea o de agente) o la actual."""
    for key in (K_WORKTREE, K_AGENT_WORKTREE):
        if entry.get(key) and Path(entry[key]).is_dir():
            return Path(entry[key])
    return fallback


def agent_worktree_of(ctx: Context, agent: str) -> Path | None:
    """Worktree fijo del agente si la carpeta actual es ese worktree (agent_worktree.py), o None."""
    if not ctx.repo.is_git or agent not in ("claude", "agy"):
        return None
    try:
        import agent_worktree  # noqa: PLC0415 - mismo directorio; opcional

        layout = agent_worktree.find_layout(ctx.cwd)
    except Exception:  # noqa: BLE001 - sin el módulo, comportamiento clásico
        return None
    if layout is None or not layout.active or layout.role(ctx.cwd) != agent:
        return None
    return layout.worktrees[agent]


def _recycle_if_merged(ctx: Context, agent: str) -> list[str]:
    try:
        import agent_worktree  # noqa: PLC0415

        layout = agent_worktree.find_layout(ctx.cwd)
        if layout is None:
            return []
        return agent_worktree.op_recycle(layout, agent, if_merged=True)
    except Exception as exc:  # noqa: BLE001 - el reciclado nunca bloquea el backlog
        return [f"AVISO: no se recicló el worktree: {exc}"]
    finally:
        if ctx.cwd.is_dir():
            os.chdir(str(ctx.cwd))  # op_recycle cambia al principal para poder borrar en Windows


def _ref_exists(path: Path, ref: str, git: GitRunner | None = None) -> bool:
    runner = git or _DEFAULT_GIT
    return runner.run(path, GIT_REV_PARSE, "--verify", OPT_QUIET, ref) is not None


def _switch_agent_worktree(path: Path, branch: str, git: GitRunner | None = None) -> None:
    runner = git or _DEFAULT_GIT
    current = runner.run(path, "symbolic-ref", OPT_QUIET, "--short", "HEAD")
    if current == branch:
        return
    if current:
        raise BacklogError(
            f"Tu worktree {path} sigue en la rama {current}. Termina esa tarea (PR fusionada) o haz handoff antes de reclamar otra."
        )
    runner.run(path, "fetch", "--prune", "origin")
    if _ref_exists(path, f"refs/heads/{branch}", git=runner):
        args = ["switch", branch]
    elif _ref_exists(path, f"refs/remotes/origin/{branch}", git=runner):
        args = ["switch", "--track", "-c", branch, f"origin/{branch}"]
    else:
        args = ["switch", "-c", branch, "--no-track", "origin/main"]
    if runner.run(path, *args) is None:
        raise BacklogError(f"No se pudo poner {path} en la rama {branch} (¿está abierta en otro worktree?).")


def _detach_agent_worktree(entry: dict[str, Any], git: GitRunner | None = None) -> str | None:
    runner = git or _DEFAULT_GIT
    path = entry.get(K_AGENT_WORKTREE)
    if not path or not Path(path).is_dir():
        return None
    if runner.run(Path(path), "status", "--porcelain"):
        return f"El worktree {path} tiene cambios sin commit: la rama sigue abierta ahí hasta que se haga commit."
    if runner.run(Path(path), "switch", "--detach") is None:
        return f"No se pudo soltar la rama en {path}."
    return f"Rama {entry.get('branch')} liberada: el otro agente puede abrirla en su worktree."


def _ensure_worktree(repo: Repo, task_id: str, branch: str, git: GitRunner | None = None) -> Path:
    runner = git or _DEFAULT_GIT
    if not repo.is_git:
        raise BacklogError("--worktree necesita un repositorio git.")
    path = worktree_path(repo, task_id)
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    exists = _ref_exists(repo.root, f"refs/heads/{branch}", git=runner)
    args = [K_WORKTREE, "add", str(path), branch] if exists else [K_WORKTREE, "add", "-b", branch, str(path)]
    if runner.run(repo.root, *args) is None:
        raise BacklogError(f"No se pudo crear el worktree {path} en la rama {branch}.")
    return path


def _cleanup_worktree(ctx: Context, task_id: str) -> list[str]:
    entry = ctx.store.load()["tasks"].get(task_id) or {}
    path = entry.get(K_WORKTREE)
    if not path or not Path(path).is_dir():
        return []
    if ctx.git.run(ctx.repo.root, K_WORKTREE, "remove", path) is None:
        return [f"El worktree {path} tiene cambios sin commit; no se ha borrado."]
    return [f"Worktree {path} eliminado."]
