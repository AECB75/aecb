#!/usr/bin/env python3
"""
Puertos Protocol (stdlib) para inyección de dependencias del backlog compartido (backlog_ports.py).

Define los contratos de almacenamiento de estado, GitHub CLI, git y ficheros de relevo
para desacoplar las reglas de dominio de la E/S y permitir tests aislados sin monkeypatches.
Python 3.12+ stdlib pura. Se espeja en aecb-cc/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any, Protocol


class BacklogStateStore(Protocol):
    """Puerto para persistencia y bloqueo exclusivo del estado compartido del backlog."""

    def load(self) -> dict[str, Any]: ...

    def save(self, state: dict[str, Any]) -> None: ...

    def lock(self) -> AbstractContextManager[None]: ...


class GitHubGateway(Protocol):
    """Puerto para operaciones contra GitHub CLI (gh)."""

    def run(self, cwd: Path, *args: str) -> str | None: ...

    def run_result(self, cwd: Path, *args: str) -> tuple[int, str, str]: ...

    def fetch_issues(self, cwd: Path) -> list[dict[str, Any]] | None: ...


class GitRunner(Protocol):
    """Puerto para ejecutar comandos git en repositorios y worktrees."""

    def run(self, cwd: Path, *args: str) -> str | None: ...


class HandoffStore(Protocol):
    """Puerto para lectura, escritura y borrado de ficheros HANDOFF_<task_id>.md."""

    def read(self, task_id: str) -> str | None: ...

    def write(self, task_id: str, content: str) -> Path: ...

    def delete(self, task_id: str) -> None: ...
