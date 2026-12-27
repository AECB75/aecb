#!/usr/bin/env python3
"""
Puertos Protocol (stdlib) para inyección de dependencias del backlog compartido (backlog_ports.py).

Define los contratos de almacenamiento de estado, GitHub CLI, git y ficheros de relevo
para desacoplar las reglas de dominio de la E/S y permitir tests aislados sin monkeypatches.
Python 3.12+ stdlib pura. Se espeja en aecb-cc/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, ContextManager, Dict, List, Optional, Protocol, Tuple


class BacklogStateStore(Protocol):
    """Puerto para persistencia y bloqueo exclusivo del estado compartido del backlog."""

    def load(self) -> Dict[str, Any]: ...

    def save(self, state: Dict[str, Any]) -> None: ...

    def lock(self) -> ContextManager[None]: ...


class GitHubGateway(Protocol):
    """Puerto para operaciones contra GitHub CLI (gh)."""

    def run(self, cwd: Path, *args: str) -> Optional[str]: ...

    def run_result(self, cwd: Path, *args: str) -> Tuple[int, str, str]: ...

    def fetch_issues(self, cwd: Path) -> Optional[List[Dict[str, Any]]]: ...


class GitRunner(Protocol):
    """Puerto para ejecutar comandos git en repositorios y worktrees."""

    def run(self, cwd: Path, *args: str) -> Optional[str]: ...


class HandoffStore(Protocol):
    """Puerto para lectura, escritura y borrado de ficheros HANDOFF_<task_id>.md."""

    def read(self, task_id: str) -> Optional[str]: ...

    def write(self, task_id: str, content: str) -> Path: ...

    def delete(self, task_id: str) -> None: ...
