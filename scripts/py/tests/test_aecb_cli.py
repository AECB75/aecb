#!/usr/bin/env python3
"""Tests para scripts/py/aecb.py (RF-02, CA-02)."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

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
    assert "doctor-claude" in aecb.list_commands()


def test_resolves_and_lists_scripts_from_synthetic_harness_registry(tmp_path: Path) -> None:
    import json  # noqa: PLC0415

    py_dir = tmp_path / "scripts" / "py"
    codex_py = tmp_path / "aecb-codex" / "scripts" / "py"
    py_dir.mkdir(parents=True)
    codex_py.mkdir(parents=True)
    (py_dir / "core_cmd.py").write_text('if __name__ == "__main__":\n    pass\n', encoding="utf-8")
    (codex_py / "codex_probe.py").write_text('if __name__ == "__main__":\n    pass\n', encoding="utf-8")
    (tmp_path / "harnesses.json").write_text(json.dumps({
        "version": 1,
        "harnesses": {
            "codex": {
                "dir": "aecb-codex",
                "manifest": "plugin.json",
                "hooks": "hooks.json",
            }
        },
    }), encoding="utf-8")

    assert aecb.resolve_command("codex-probe", py_dir, repo_root=tmp_path) == codex_py / "codex_probe.py"
    assert aecb.resolve_command("core-cmd", py_dir, repo_root=tmp_path) == py_dir / "core_cmd.py"
    assert aecb.list_commands(py_dir, repo_root=tmp_path) == ["codex-probe", "core-cmd"]
    assert aecb.resolve_command("../codex-probe", py_dir, repo_root=tmp_path) is None

