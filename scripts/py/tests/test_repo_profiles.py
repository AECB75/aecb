#!/usr/bin/env python3
"""Pruebas de repo_profiles.py: perfiles de stack declarados por el repositorio consumidor."""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_SCRIPTS_DIR = _REPO_ROOT / "scripts" / "py"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import repo_profiles as rp  # noqa: E402
import stack_profiles as sp  # noqa: E402

FAKE_PROFILES = {
    "generic": sp.ProfileSpec(skills=("base",), agents=("planner.md",)),
    "go": sp.ProfileSpec(skills=("golang", "base"), agents=("go-reviewer.md", "planner.md")),
    "python": sp.ProfileSpec(skills=("py-patterns",), agents=("py-reviewer.md",)),
}


@pytest.fixture()
def aecb(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(sp, "PROFILES", FAKE_PROFILES)
    root = tmp_path / "aecb"
    for skill in ("base", "golang", "py-patterns"):
        (root / "skills" / skill).mkdir(parents=True)
        (root / "skills" / skill / "SKILL.md").write_text(f"# {skill}\n", encoding="utf-8")
    (root / "agents").mkdir()
    for agent in ("planner.md", "go-reviewer.md", "py-reviewer.md"):
        (root / "agents" / agent).write_text(f"# {agent}\n", encoding="utf-8")
    return root


def _repo(tmp_path: Path, profiles: object) -> Path:
    repo = tmp_path / "consumer"
    (repo / ".governance").mkdir(parents=True)
    (repo / ".governance" / "aecb-profiles.json").write_text(json.dumps({"profiles": profiles}), encoding="utf-8")
    return repo


def test_install_excludes_global_profile_and_writes_lock_and_gitignore(tmp_path: Path, aecb: Path) -> None:
    repo = _repo(tmp_path, ["go", "python"])
    selection, warnings = rp.install(repo, aecb)
    assert warnings == []
    assert selection.skills == ("golang", "py-patterns")
    assert selection.agents == ("go-reviewer.md", "py-reviewer.md")
    assert (repo / ".agents" / "skills" / "golang" / "SKILL.md").is_file()
    assert not (repo / ".agents" / "skills" / "base").exists()
    lock = json.loads((repo / ".agents" / rp.LOCK_FILE).read_text(encoding="utf-8"))
    assert lock["profiles"] == ["go", "python"]
    ignore = (repo / ".agents" / ".gitignore").read_text(encoding="utf-8")
    assert "/skills/golang/" in ignore and "/agents/py-reviewer.md" in ignore


def test_reinstall_prunes_removed_profile_and_keeps_own_items(tmp_path: Path, aecb: Path) -> None:
    repo = _repo(tmp_path, ["go", "python"])
    own = repo / ".agents" / "skills" / "golang-own"
    own.mkdir(parents=True)
    (repo / ".agents" / ".gitignore").write_text("own-entry\n", encoding="utf-8")
    rp.install(repo, aecb)
    (repo / ".governance" / "aecb-profiles.json").write_text(json.dumps({"profiles": ["go"]}), encoding="utf-8")
    selection, _ = rp.install(repo, aecb)
    assert selection.skills == ("golang",)
    assert not (repo / ".agents" / "skills" / "py-patterns").exists()
    assert own.is_dir()
    ignore = (repo / ".agents" / ".gitignore").read_text(encoding="utf-8")
    assert ignore.startswith("own-entry\n")
    assert ignore.count(rp.BLOCK_BEGIN) == 1 and "py-patterns" not in ignore


def test_unmanaged_item_with_same_name_is_not_overwritten(tmp_path: Path, aecb: Path) -> None:
    repo = _repo(tmp_path, ["go"])
    own = repo / ".agents" / "skills" / "golang"
    own.mkdir(parents=True)
    (own / "SKILL.md").write_text("propia\n", encoding="utf-8")
    selection, warnings = rp.install(repo, aecb)
    assert "golang" not in selection.skills
    assert warnings and (own / "SKILL.md").read_text(encoding="utf-8") == "propia\n"


@pytest.mark.parametrize("profiles", [["generic"], ["all"], ["unknown"], "go", [1]])
def test_invalid_declarations_are_rejected(tmp_path: Path, aecb: Path, profiles: object) -> None:
    repo = _repo(tmp_path, profiles)
    with pytest.raises(ValueError):
        rp.install(repo, aecb)


def test_missing_manifest_fails_with_exit_code(tmp_path: Path, aecb: Path) -> None:
    assert rp.main(["install", "--repo", str(tmp_path), "--aecb-root", str(aecb)]) == 1


STACK_CASES = {"generic", "network-infra", "java-spring", "angular", "go", "python"}


def test_real_profiles_are_stack_named_and_agnostic() -> None:
    assert set(sp.PROFILES) == STACK_CASES
    for profile in sp.STACK_PROFILES:
        assert rp.expected_catalog(_REPO_ROOT, profile) is not None, profile
    assert sp.validate_profiles(_REPO_ROOT) == ()


# --- auto-escaneo (#173) ---------------------------------------------------------


def test_auto_installs_detected_profiles_without_writing_governance(tmp_path: Path, aecb: Path) -> None:
    repo = tmp_path / "consumer"
    repo.mkdir()
    (repo / "go.mod").write_text("module x\n", encoding="utf-8")
    selection, _ = rp.install(repo, aecb, auto=True)
    assert selection.profiles == ("go",) and selection.skills == ("golang",)
    assert not (repo / ".governance").exists()
    lock = json.loads((repo / ".agents" / rp.LOCK_FILE).read_text(encoding="utf-8"))
    assert lock["source"] == rp.SOURCE_DETECTED


def test_auto_respects_declared_profiles(tmp_path: Path, aecb: Path) -> None:
    repo = _repo(tmp_path, ["python"])
    (repo / "go.mod").write_text("module x\n", encoding="utf-8")
    selection, _ = rp.install(repo, aecb, auto=True)
    assert selection.profiles == ("python",)
    lock = json.loads((repo / ".agents" / rp.LOCK_FILE).read_text(encoding="utf-8"))
    assert lock["source"] == rp.SOURCE_DECLARED


def test_auto_without_stack_installs_nothing(tmp_path: Path, aecb: Path, capsys: pytest.CaptureFixture) -> None:
    repo = tmp_path / "vacio"
    repo.mkdir()
    assert rp.main(["install", "--auto", "--repo", str(repo), "--aecb-root", str(aecb)]) == 0
    assert "ningún stack" in capsys.readouterr().out
    assert not (repo / ".agents").exists()


def test_detect_action_prints_json_and_writes_nothing(tmp_path: Path, aecb: Path, capsys: pytest.CaptureFixture) -> None:
    repo = tmp_path / "consumer"
    repo.mkdir()
    (repo / "pyproject.toml").write_text("", encoding="utf-8")
    assert rp.main(["detect", "--repo", str(repo), "--aecb-root", str(aecb)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["detected"] == ["python"] and data["declared"] is None
    assert sorted(p.name for p in repo.iterdir()) == ["pyproject.toml"]
