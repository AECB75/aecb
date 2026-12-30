#!/usr/bin/env python3
"""Tests para scripts/py/aecb_sync.py (RF-01, CA-01)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_PY_DIR = _REPO_ROOT / "scripts" / "py"
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import aecb_sync as sync_mod  # noqa: E402
import install_manifest as im  # noqa: E402
import stack_profiles as sp  # noqa: E402


def test_sync_generic_and_stack_profile_and_status(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    dest = tmp_path / "plugin"
    rc = sync_mod.main(["--phase", "generic", "--dest", str(dest), "--aecb-root", str(_REPO_ROOT)])
    assert rc == 0
    assert (dest / "plugin.json").is_file()
    assert (dest / "rules" / "AGENTS.md").is_file()
    hooks_text = (dest / "hooks.json").read_text(encoding="utf-8")
    assert "${AECB_PLUGIN_ROOT}" not in hooks_text
    assert dest.as_posix() in hooks_text

    manifest = im.read_manifest(dest)
    assert manifest is not None and manifest.profile == "generic"

    capsys.readouterr()
    assert sync_mod.main(["status", str(dest)]) == 0
    out = capsys.readouterr().out
    assert "security-review" in out and "planner.md" in out

    # Install a stack profile in the same destination preserving generic
    assert sync_mod.main(["--phase", "python", "--dest", str(dest), "--aecb-root", str(_REPO_ROOT)]) == 0
    assert (dest / "skills" / "python-patterns" / "SKILL.md").is_file()
    assert (dest / "skills" / "security-review" / "SKILL.md").is_file()


def test_sync_all_respects_budget_zero(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_repo = tmp_path / "repo"
    (fake_repo / "skills" / "free-skill").mkdir(parents=True)
    (fake_repo / "skills" / "free-skill" / "SKILL.md").write_text("---\nname: free\ncost: free\n---\n", encoding="utf-8")
    (fake_repo / "skills" / "paid-skill").mkdir(parents=True)
    (fake_repo / "skills" / "paid-skill" / "SKILL.md").write_text("---\nname: paid\ncost: paid\n---\n", encoding="utf-8")
    (fake_repo / "agents").mkdir(parents=True)
    (fake_repo / "agents" / "planner.md").write_text("---\nname: planner\n---\n", encoding="utf-8")
    (fake_repo / "rules").mkdir(parents=True)
    (fake_repo / "rules" / "AGENTS.md").write_text("# rules\n", encoding="utf-8")

    dest = tmp_path / "dest-zero"
    monkeypatch.setenv("AECB_BUDGET", "0")
    assert sync_mod.main(["--phase", "all", "--dest", str(dest), "--aecb-root", str(fake_repo)]) == 0
    assert (dest / "skills" / "free-skill").is_dir()
    assert not (dest / "skills" / "paid-skill").exists()

    dest_paid = tmp_path / "dest-paid"
    monkeypatch.setenv("AECB_BUDGET", "10")
    assert sync_mod.main(["--phase", "all", "--dest", str(dest_paid), "--aecb-root", str(fake_repo)]) == 0
    assert (dest_paid / "skills" / "paid-skill").is_dir()


def test_sync_dry_run_hard_force_and_retired_phase(tmp_path: Path) -> None:
    dest = tmp_path / "dry"
    assert sync_mod.main(["--phase", "generic", "--dest", str(dest), "--dry-run", "--aecb-root", str(_REPO_ROOT)]) == 0
    assert not (dest / "plugin.json").exists()

    assert sync_mod.main(["--phase", "infra", "--dest", str(dest), "--aecb-root", str(_REPO_ROOT)]) == 1
    assert sync_mod.main(["--phase", "no-existe", "--dest", str(dest), "--aecb-root", str(_REPO_ROOT)]) == 1


def test_sync_repo_auto_detects_python_stack(tmp_path: Path) -> None:
    consumer = tmp_path / "consumer"
    consumer.mkdir()
    (consumer / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
    rc = sync_mod.main(["--repo", str(consumer), "--auto", "--aecb-root", str(_REPO_ROOT)])
    assert rc == 0
    lock = json.loads((consumer / ".agents" / ".aecb-profiles.lock.json").read_text(encoding="utf-8"))
    assert lock["profiles"] == ["python"]
    assert lock["source"] == "detected"
    assert set(sp.get_profile("python").skills) - set(sp.get_profile("generic").skills) <= set(lock["skills"])


@pytest.mark.parametrize(
    "raw_python,expected_prefix",
    [
        ("/usr/bin/python3", "/usr/bin/python3 "),
        ("/opt/my env/bin/python3", '"/opt/my env/bin/python3" '),
        (r"C:\Program Files\Python312\python.exe", '"C:/Program Files/Python312/python.exe" '),
    ],
)
def test_sync_substitutes_python_placeholder_in_hooks_json(
    tmp_path: Path,
    raw_python: str,
    expected_prefix: str,
) -> None:
    dest = tmp_path / "plugin"
    rc = sync_mod.main([
        "--phase", "generic",
        "--dest", str(dest),
        "--aecb-root", str(_REPO_ROOT),
        "--python", raw_python,
    ])
    assert rc == 0
    hooks_raw = (dest / "hooks.json").read_text(encoding="utf-8")
    assert "${AECB_PYTHON}" not in hooks_raw
    assert "${AECB_PLUGIN_ROOT}" not in hooks_raw
    data = json.loads(hooks_raw)
    commands = [
        h["command"]
        for group in data.values()
        for entries in group.values()
        for entry in entries
        for h in entry.get("hooks", [])
    ]
    assert len(commands) == 29
    assert all(cmd.startswith(expected_prefix) for cmd in commands)

