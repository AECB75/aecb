#!/usr/bin/env python3
"""Pruebas de aecb_migrate.py con un HOME y un repo falsos (los nombres anteriores son intencionados)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import aecb_migrate as mig  # noqa: E402


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@pytest.fixture
def home(tmp_path: Path) -> Path:
    h = tmp_path / "home"
    old = h / ".gemini" / "config" / "plugins" / "aagy"
    _write(old / "skills" / "s1" / "SKILL.md", "plugin")
    _write(old / "rules" / "AGENTS.md", "editado a mano")
    _write(old / ".data" / "instincts" / "i.json", "{}")
    _write(old / ".aagy-install.json", json.dumps({"files": {"skills/s1/SKILL.md": _sha("plugin"),
                                                             "rules/AGENTS.md": _sha("original")}}))
    _write(h / ".gemini" / "antigravity" / "mcp_config.json",
           json.dumps({"mcpServers": {"aagy-local": {"command": "python"}, "otro": {}}}))
    _write(h / ".claude.json", json.dumps({"mcpServers": {"aagy-local": {}}}))
    _write(h / ".claude" / "plugins" / "installed_plugins.json",
           json.dumps({"version": 2, "plugins": {"aagy-ecc@aagy-ecc": [], "aagy-ecc-go@aagy-ecc": [], "otro@x": []}}))
    _write(h / ".claude" / "plugins" / "known_marketplaces.json", json.dumps({"aagy-ecc": {}, "x": {}}))
    _write(h / ".claude" / "settings.json", json.dumps({"env": {"AAGY_BUDGET": "0", "OTRA": "1"},
                                                         "enabledPlugins": {"aagy-ecc@aagy-ecc": True, "otro@x": True}}))
    _write(h / ".aagy" / "memory" / "team" / "a.md", "memoria")
    _write(h / ".bashrc", "export AAGY_ENV_DIR=/cfg\nexport PATH=$PATH:/bin\n")
    return h


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(r)], check=True)
    _write(r / ".governance" / "aagy.json", json.dumps({"projects": ["aagy", "aagy-ecc"]}))
    _write(r / ".governance" / "aagy-profiles.json", json.dumps({"profiles": ["go"]}))
    _write(r / ".agents" / ".aagy-profiles.lock.json", "{}")
    _write(r / ".agents" / ".gitignore", "# BEGIN aagy-profiles\nx\n# END aagy-profiles\n")
    _write(r / "CLAUDE.md", "Usa /aagy-ecc-doctor\n")
    subprocess.run(["git", "-C", str(r), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(r), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init"], check=True)
    _write(r / ".git" / "aagy-backlog" / "state.json", "{}")
    return r


def _env(home: Path, repo: Path = None, calls: list = None, cfg: Path = None) -> mig.Env:
    environ = {"AAGY_ENV_DIR": str(cfg)} if cfg else {}
    recorder = calls if calls is not None else []
    return mig.Env(home=home, repo=repo, environ=environ, claude_cli="claude", is_windows=False,
                   run=lambda argv: recorder.append(list(argv)) or 0)


def test_plan_lists_everything_and_touches_nothing(home: Path, repo: Path, capsys):
    before = sorted(p.as_posix() for p in home.rglob("*"))
    code = mig.main(["--dry-run"], env=_env(home, repo))
    assert code == mig.EXIT_OK
    out = capsys.readouterr().out
    for step in ("M-1", "M-2", "M-3", "M-4", "M-5", "M-6"):
        assert step in out
    assert sorted(p.as_posix() for p in home.rglob("*")) == before


def test_without_tty_nothing_changes_and_exit_3(home: Path):
    assert mig.main([], env=_env(home), interactive=False) == mig.EXIT_NOT_CONFIRMED
    assert (home / ".gemini" / "config" / "plugins" / "aagy").is_dir()


def test_declined_confirmation_changes_nothing(home: Path):
    assert mig.main([], env=_env(home), ask=lambda: False, interactive=True) == mig.EXIT_NOT_CONFIRMED
    assert (home / ".aagy").is_dir()


def test_confirmed_migration_is_complete_and_idempotent(home: Path, repo: Path, tmp_path: Path):
    cfg = tmp_path / "cfg"
    _write(cfg / "aagy" / "env.json", "{}")
    calls: list = []
    env = _env(home, repo, calls, cfg)
    assert mig.main([], env=env, ask=lambda: True, interactive=True) == mig.EXIT_OK

    plugins = home / ".gemini" / "config" / "plugins"
    assert not (plugins / "aagy").exists()
    assert (plugins / "aecb-agy" / "rules" / "AGENTS.md").read_text(encoding="utf-8") == "editado a mano"
    assert (plugins / "aecb-agy" / ".data" / "instincts" / "i.json").is_file()
    assert not (plugins / "aecb-agy" / "skills").exists()  # lo del plugin lo pone la instalación nueva
    assert ["claude", "plugin", "uninstall", "aagy-ecc@aagy-ecc"] in calls
    assert ["claude", "plugin", "marketplace", "remove", "aagy-ecc"] in calls
    assert "aagy-local" not in json.loads((home / ".gemini" / "antigravity" / "mcp_config.json").read_text())["mcpServers"]
    assert "aagy-local" not in json.loads((home / ".claude.json").read_text())["mcpServers"]
    settings = json.loads((home / ".claude" / "settings.json").read_text())
    assert settings["env"] == {"OTRA": "1", "AECB_BUDGET": "0"} and "aagy-ecc@aagy-ecc" not in settings["enabledPlugins"]
    assert (home / ".aecb" / "memory" / "team" / "a.md").is_file() and not (home / ".aagy").exists()
    assert "export AECB_ENV_DIR=/cfg" in (home / ".bashrc").read_text()
    assert "AAGY_ENV_DIR" in (home / ".bashrc.bak").read_text()
    assert (cfg / "aecb" / "env.json").is_file() and not (cfg / "aagy").exists()

    assert json.loads((repo / ".governance" / "aecb.json").read_text()) == {"projects": ["aecb", "aecb-cc"]}
    assert (repo / ".governance" / "aecb-profiles.json").is_file()
    assert (repo / ".agents" / ".aecb-profiles.lock.json").is_file()
    assert "BEGIN aecb-profiles" in (repo / ".agents" / ".gitignore").read_text()
    assert "/aecb-doctor" in (repo / "CLAUDE.md").read_text()
    assert (repo / ".git" / "aecb-backlog" / "state.json").is_file()

    # Segunda pasada: nada que hacer (los plugins viejos se dan por desinstalados).
    _write(home / ".claude" / "plugins" / "installed_plugins.json", json.dumps({"plugins": {}}))
    _write(home / ".claude" / "plugins" / "known_marketplaces.json", "{}")
    assert mig.plan(_env(home, repo, cfg=None)) == []


def test_merge_move_keeps_both_on_conflict(tmp_path: Path):
    src, dst = tmp_path / "src", tmp_path / "dst"
    _write(src / "a.txt", "nuevo")
    _write(src / "b.txt", "b")
    _write(dst / "a.txt", "distinto")
    conflicts = mig.merge_move(src, dst)
    assert conflicts == ["a.txt"]
    assert (dst / "b.txt").is_file() and (dst / "a.txt").read_text() == "distinto"
    assert (src / "a.txt").is_file()


def test_without_claude_cli_the_step_is_manual(home: Path):
    env = _env(home)
    env.claude_cli = None
    steps = [s for s in mig.plan(env) if s.id == "M-1"]
    assert steps and steps[0].apply is None and "claude plugin uninstall aagy-ecc@aagy-ecc" in steps[0].detail


def test_live_variables_not_in_profiles_are_reported(tmp_path: Path):
    home = tmp_path / "h"
    home.mkdir()
    env = mig.Env(home=home, environ={"AAGY_X": "1"}, is_windows=False)
    steps = mig.plan(env)
    assert len(steps) == 1 and steps[0].apply is None and "AAGY_X" in steps[0].detail
    assert mig.main([], env=env, interactive=True, ask=lambda: True) == mig.EXIT_NOT_CONFIRMED


def test_clean_machine_has_empty_plan(tmp_path: Path, capsys):
    home = tmp_path / "limpio"
    home.mkdir()
    assert mig.main([], env=mig.Env(home=home, environ={}, is_windows=False)) == mig.EXIT_OK
    assert "Nada que migrar" in capsys.readouterr().out


def test_json_lists_steps(home: Path, capsys):
    assert mig.main(["--json"], env=_env(home)) == mig.EXIT_OK
    data = json.loads(capsys.readouterr().out)
    assert {"M-1", "M-2", "M-4"} <= {s["id"] for s in data}


def test_migrates_old_aecb_paths_and_restores_antigravity(tmp_path: Path):
    home = tmp_path / "home"
    plugins = home / ".gemini" / "config" / "plugins"
    _write(plugins / "antigravity" / "rules" / "AGENTS.md", "custom rules")
    _write(plugins / "antigravity" / ".data" / "instincts" / "i.json", "{}")
    _write(home / ".claude" / "plugins" / "installed_plugins.json",
           json.dumps({"version": 2, "plugins": {"claude@aecb": [], "claude-go@aecb": []}}))
    calls: list = []
    env = _env(home, calls=calls)
    assert mig.main(["--yes"], env=env) == mig.EXIT_OK
    assert not (plugins / "antigravity").exists()
    assert (plugins / "aecb-agy" / "rules" / "AGENTS.md").read_text(encoding="utf-8") == "custom rules"
    assert ["claude", "plugin", "uninstall", "claude@aecb"] in calls
    assert ["claude", "plugin", "uninstall", "claude-go@aecb"] in calls
    assert mig.main(["--restore"], env=env) == mig.EXIT_OK
    assert (plugins / "antigravity" / "rules" / "AGENTS.md").is_file()
    assert not (plugins / "aecb-agy").exists()
