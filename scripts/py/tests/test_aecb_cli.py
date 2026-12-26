#!/usr/bin/env python3
"""Tests para scripts/py/aecb.py (RF-02, CA-02)."""

from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys
import tomllib

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_PY_DIR = _REPO_ROOT / "scripts" / "py"
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import aecb  # noqa: E402


def test_help_lists_commands(capsys: pytest.CaptureFixture[str]) -> None:
    assert aecb.main(["help"]) == 0
    out = capsys.readouterr().out
    assert "complete-task-pr" in out
    assert "validate-branch" in out


def test_propagates_exit_codes_0_1_2() -> None:
    launcher = _PY_DIR / "aecb.py"
    ok = subprocess.run([sys.executable, str(launcher), "validate-branch", "--branch", "feat/app/x"],
                        capture_output=True, text=True, check=False)
    assert ok.returncode == 0 and "PASS" in ok.stdout

    fail = subprocess.run([sys.executable, str(launcher), "validate-branch", "--branch", "badbranch"],
                          capture_output=True, text=True, check=False)
    assert fail.returncode == 1

    unknown = subprocess.run([sys.executable, str(launcher), "no-existe"],
                             capture_output=True, text=True, check=False)
    assert unknown.returncode == 2


def test_blocks_path_traversal_and_resolves_cc_scripts(tmp_path: Path) -> None:
    assert aecb.resolve_command("../evil", tmp_path, tmp_path) is None
    assert aecb.resolve_command("a/b", tmp_path, tmp_path) is None
    assert aecb.resolve_command("doctor-claude") == _REPO_ROOT / "aecb-cc" / "scripts" / "py" / "doctor_claude.py"


def _local_imports(path: Path, local_modules: set[str]) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in local_modules:
                    found.add(top)
        elif isinstance(node, ast.ImportFrom) and node.module:
            top = node.module.split(".")[0]
            if top in local_modules:
                found.add(top)
    return found


def test_pyproject_py_modules_cover_local_import_closure() -> None:
    pyproject = tomllib.loads((_REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    setuptools_cfg = pyproject["tool"]["setuptools"]
    package_dir = _REPO_ROOT / setuptools_cfg["package-dir"][""]
    packaged = set(setuptools_cfg["py-modules"])
    expected_core = {
        "aecb",
        "stack_profiles",
        "aecb_sync",
        "aecb_config",
        "install_manifest",
        "repo_profiles",
        "stack_detect",
    }
    assert expected_core <= packaged

    local_modules = {p.stem for p in package_dir.glob("*.py")}
    missing: dict[str, list[str]] = {}
    for mod in sorted(packaged):
        mod_path = package_dir / f"{mod}.py"
        assert mod_path.is_file(), f"Módulo declarado en pyproject.toml no existe: {mod_path}"
        deps = _local_imports(mod_path, local_modules) - packaged
        if deps:
            missing[mod] = sorted(deps)
    assert missing == {}, f"Faltan módulos locales en pyproject.toml py-modules: {missing}"
