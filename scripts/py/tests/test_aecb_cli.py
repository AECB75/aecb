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


def test_llm_command_forwards_to_located_script(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_llm = tmp_path / "aecb-llm"
    cli = fake_llm / "scripts" / "py" / "aecb_llm.py"
    cli.parent.mkdir(parents=True)
    cli.write_text("import sys; print('ARGS:' + ' '.join(sys.argv[1:])); sys.exit(0)\n", encoding="utf-8")
    (fake_llm / "scripts" / "py" / "aecb_llm_mcp.py").write_text("# mcp\n", encoding="utf-8")

    captured: list[list[str]] = []
    real_run = subprocess.run

    def fake_run(argv: list[str], check: bool = False) -> object:
        captured.append(list(argv))
        return real_run(argv, capture_output=True, text=True, check=False)

    monkeypatch.setattr(aecb.aecb_llm_locate, "find", lambda environ=None, here=None: fake_llm)
    monkeypatch.setattr(aecb.subprocess, "run", fake_run)
    assert aecb.main(["llm", "status"]) == 0
    assert captured == [[sys.executable, str(cli), "status"]]


def test_llm_command_exits_cleanly_with_hint_when_missing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(aecb.aecb_llm_locate, "find", lambda environ=None, here=None: None)
    assert aecb.main(["llm", "status"]) == 1
    err = capsys.readouterr().err
    assert "aecb-llm" in err
    assert "install.py aecb-llm" in err

