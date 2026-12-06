#!/usr/bin/env python3
"""Pruebas del paso ``llm`` de la migración (modelo local de los harness → addon llm; CA-11, CA-12)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
from typing import Dict, List

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import aecb_llm_locate  # noqa: E402
import aecb_migrate as mig  # noqa: E402
import aecb_migrate_llm as llm  # noqa: E402
import audit_plugin_parity as parity  # noqa: E402

_REPO_ROOT = _SCRIPTS_DIR.parent.parent


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _read(path: Path) -> Dict:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def machine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(aecb_llm_locate, "find", lambda *_a, **_k: None)
    home = tmp_path / "home"
    cfg = tmp_path / "cfg"
    _write(cfg / "aecb" / "env.json", json.dumps({
        "local_model": {"url": "http://localhost:11434", "tool": "gemma:12b", "num_ctx": 8192},
        "ui": {"segments": ["branch", "local", "task"]}, "hosts": {"a": 1}}))
    _write(home / ".bashrc", "export AECB_OLLAMA_URL=http://h:1\nexport AECB_LOCAL_MODEL=tool\n"
                             "export AECB_LOCAL_NUM_CTX=4096\nexport AECB_BUDGET=0\n")
    _write(home / ".gemini" / "antigravity" / "mcp_config.json",
           json.dumps({"mcpServers": {"aecb-local": {"command": "python"}, "otro": {}}}))
    _write(home / ".claude" / "settings.json", json.dumps({"env": {"AECB_LOCAL_MODEL_NAME": "m", "OTRA": "1"}}))
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    _write(repo / ".governance" / "aecb.json", json.dumps({"local_model": {"private_globs": ["s/**"]},
                                                          "llm": {"mode": "tool"}}))
    _write(repo / ".git" / "aecb-local" / "sessions" / "a.json", "{}")
    env = mig.Env(home=home, repo=repo, environ={"AECB_ENV_DIR": str(cfg)}, claude_cli="claude",
                  is_windows=False, run=lambda _argv: 0)
    return env, cfg


def test_env_names_and_profiles() -> None:
    assert llm.new_env_name("AECB_LOCAL_MODEL") == "AECB_LLM_MODE"
    assert llm.new_env_name("AECB_LOCAL_MODEL_NAME") == "AECB_LLM_TOOL"
    assert llm.new_env_name("AECB_OLLAMA_URL") == "AECB_LLM_URL"
    assert llm.new_env_name("AECB_LOCAL_TIMEOUT_S") == "AECB_LLM_TIMEOUT_S"
    assert llm.new_env_name("AECB_LOCAL_NUM_CTX") is None
    assert llm.new_env_name("AECB_BUDGET") is None
    text = llm.rename_env_text("export AECB_LOCAL_FIM_MODEL=x\nexport AECB_LOCAL_NUM_CTX=1\n# AECB_LOCAL_NUM_CTX\n")
    assert text.startswith("export AECB_LLM_FIM=x\n# (llm: ya no se usa) export")
    assert llm.renamed_env({"AECB_OLLAMA_URL": "u", "AECB_LOCAL_NUM_CTX": "1"}) == {"AECB_LLM_URL": "u"}


def test_config_section_keeps_new_values_and_adds_v1() -> None:
    out, changed = llm.migrate_config({"local_model": {"url": "http://h:1/", "num_ctx": 1, "tool": "a"},
                                       "llm": {"tool": "b"}})
    assert changed and "local_model" not in out
    assert out["llm"] == {"url": "http://h:1/v1", "tool": "b"}
    assert llm.migrate_config({"llm": {"url": "x"}}) == ({"llm": {"url": "x"}}, False)
    assert llm.migrate_section({"url": "http://h/v1"})["url"] == "http://h/v1"


def test_plan_shows_everything_and_touches_nothing(machine, capsys) -> None:
    env, cfg = machine
    before = (cfg / "aecb" / "env.json").read_text(encoding="utf-8")
    assert mig.main(["--dry-run"], env=env) == mig.EXIT_OK
    out = capsys.readouterr().out
    for step in ("L-0", "L-1", "L-2", "L-4", "L-5", "L-6"):
        assert step in out
    assert (cfg / "aecb" / "env.json").read_text(encoding="utf-8") == before
    assert mig.main([], env=env, interactive=False) == mig.EXIT_NOT_CONFIRMED
    assert mig.main([], env=env, ask=lambda: False, interactive=True) == mig.EXIT_NOT_CONFIRMED
    assert (cfg / "aecb" / "env.json").read_text(encoding="utf-8") == before


def test_migration_applies_is_idempotent_and_restores(machine, capsys) -> None:
    env, cfg = machine
    home, repo = env.home, env.repo
    env_json = cfg / "aecb" / "env.json"
    originals = {p: p.read_text(encoding="utf-8") for p in (
        env_json, home / ".bashrc", home / ".gemini" / "antigravity" / "mcp_config.json",
        home / ".claude" / "settings.json", repo / ".governance" / "aecb.json")}
    assert mig.main(["--yes"], env=env) == mig.EXIT_NOT_CONFIRMED  # L-0 queda manual (instalar el addon)
    data = _read(env_json)
    assert data["llm"] == {"url": "http://localhost:11434/v1", "tool": "gemma:12b"}
    assert data["ui"]["segments"] == ["branch", "llm", "task"] and data["hosts"] == {"a": 1}
    assert _read(repo / ".governance" / "aecb.json")["llm"] == {"private_globs": ["s/**"], "mode": "tool"}
    bashrc = (home / ".bashrc").read_text(encoding="utf-8")
    assert "AECB_LLM_URL=http://h:1" in bashrc and "AECB_LLM_MODE=tool" in bashrc and "AECB_BUDGET=0" in bashrc
    assert "aecb-local" not in _read(home / ".gemini" / "antigravity" / "mcp_config.json")["mcpServers"]
    assert _read(home / ".claude" / "settings.json")["env"] == {"OTRA": "1", "AECB_LLM_TOOL": "m"}
    assert (repo / ".git" / "aecb-llm" / "sessions" / "a.json").is_file()
    assert not (repo / ".git" / "aecb-local").exists()
    assert [s.id for s in mig.plan(env) if s.id.startswith("L-")] == []
    capsys.readouterr()
    assert mig.main(["--restore"], env=env) == mig.EXIT_OK
    assert "deshecha" in capsys.readouterr().out
    for path, text in originals.items():
        assert path.read_text(encoding="utf-8") == text, path
    assert (repo / ".git" / "aecb-local" / "sessions" / "a.json").is_file()
    assert mig.main(["--restore"], env=env) == mig.EXIT_OK
    assert "No hay migración" in capsys.readouterr().out


def test_state_merge_keeps_conflicts_and_addon_skips_install_step(machine, monkeypatch) -> None:
    env, _cfg = machine
    _write(env.repo / ".git" / "aecb-llm" / "sessions" / "a.json", "distinto")
    monkeypatch.setattr(aecb_llm_locate, "find", lambda *_a, **_k: Path("/addon"))
    steps = mig.plan(env)
    assert "L-0" not in [s.id for s in steps]
    done, errors = mig.apply_plan(steps)
    assert not errors and any("1 ficheros distintos" in line for line in done)


def test_windows_env_step_uses_injected_registry(tmp_path: Path) -> None:
    calls: List = []
    ctx = llm.Context(tmp_path, None, {}, mig.Step)
    steps = llm.windows_env_steps(ctx, lambda: {"AECB_OLLAMA_URL": "u", "AECB_BUDGET": "0"},
                                  lambda new, old: calls.append((new, old)))
    assert len(steps) == 1 and "AECB_OLLAMA_URL" in steps[0].detail
    steps[0].apply()
    assert calls == [({"AECB_LLM_URL": "u"}, {"AECB_OLLAMA_URL": "u"})]
    done = llm.restore(tmp_path, lambda new, old: calls.append((new, old)))
    assert calls[-1] == ({"AECB_OLLAMA_URL": "u"}, {"AECB_LLM_URL": "u"}) and done
    failing = llm.windows_env_steps(ctx, lambda: (_ for _ in ()).throw(OSError("x")), lambda *_: None)
    assert failing == []


def test_repo_has_no_old_connector_names_ca12() -> None:
    assert parity.llm_legacy_hits(_REPO_ROOT) == []


def test_guard_flags_old_names(tmp_path: Path) -> None:
    _write(tmp_path / "README.md", "usa local_run\n")
    _write(tmp_path / "doc" / "LOG.md", "local_run en el historial\n")
    _write(tmp_path / "doc" / "06-backlog" / "done" / "x.md", "aecb-local\n")
    _write(tmp_path / "local_model.py", "")
    assert sorted(parity.llm_legacy_hits(tmp_path)) == ["README.md", "local_model.py"]


def test_migrates_old_llm_plugin_dir_and_mcp_server_with_restore(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    plugins = home / ".gemini" / "config" / "plugins"
    _write(plugins / "llm" / "scripts" / "py" / "aecb_llm_mcp.py", "# srv")
    _write(home / ".gemini" / "antigravity" / "mcp_config.json", json.dumps({
        "mcpServers": {"llm": {"command": "python", "args": [str(plugins / "llm" / "scripts" / "py" / "aecb_llm_mcp.py")]}}
    }))
    _write(home / ".claude.json", json.dumps({"mcpServers": {"llm": {"type": "http", "url": "http://127.0.0.1:9/mcp"}}}))
    monkeypatch.setattr(aecb_llm_locate, "find", lambda *_a, **_k: plugins / "aecb-llm")
    env = mig.Env(home=home, repo=None, environ={}, claude_cli=None, is_windows=False)
    assert mig.main(["--yes"], env=env) == mig.EXIT_OK
    assert not (plugins / "llm").exists()
    assert (plugins / "aecb-llm" / "scripts" / "py" / "aecb_llm_mcp.py").is_file()
    agy_servers = _read(home / ".gemini" / "antigravity" / "mcp_config.json")["mcpServers"]
    assert "llm" not in agy_servers and "aecb-llm" in agy_servers
    assert "/aecb-llm/" in agy_servers["aecb-llm"]["args"][0].replace("\\", "/")
    assert "aecb-llm" in _read(home / ".claude.json")["mcpServers"]
    assert mig.main(["--restore"], env=env) == mig.EXIT_OK
    assert (plugins / "llm" / "scripts" / "py" / "aecb_llm_mcp.py").is_file()
    assert "llm" in _read(home / ".gemini" / "antigravity" / "mcp_config.json")["mcpServers"]
