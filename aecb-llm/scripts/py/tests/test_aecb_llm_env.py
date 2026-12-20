#!/usr/bin/env python3
"""Pruebas de la capa de entorno y del directorio de estado de llm (RF-17)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

_PY_DIR = Path(__file__).resolve().parent.parent
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import aecb_llm_env as env  # noqa: E402


def _write_env(tmp_path: Path, data: object) -> dict:
    target = tmp_path / "envrepo" / "aecb" / "env.json"
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps(data), encoding="utf-8")
    return {env.ENV_DIR_VAR: str(tmp_path / "envrepo")}


def test_env_file_needs_env_dir() -> None:
    assert env.env_file({}) is None


def test_env_file_points_to_aecb_env_json(tmp_path: Path) -> None:
    path = env.env_file({env.ENV_DIR_VAR: str(tmp_path)})
    assert path == tmp_path / "aecb" / "env.json"


def test_load_env_layer_missing_file_is_empty(tmp_path: Path) -> None:
    assert env.load_env_layer({env.ENV_DIR_VAR: str(tmp_path)}) == {}


def test_load_env_layer_reads_object(tmp_path: Path) -> None:
    environ = _write_env(tmp_path, {"mcp_proxy": {"catalog_ttl_s": 5}})
    assert env.section(environ, "mcp_proxy") == {"catalog_ttl_s": 5}


@pytest.mark.parametrize("payload", ["[1, 2]", "{roto"])
def test_load_env_layer_rejects_broken_file(tmp_path: Path, payload: str) -> None:
    target = tmp_path / "aecb" / "env.json"
    target.parent.mkdir(parents=True)
    target.write_text(payload, encoding="utf-8")
    with pytest.raises(env.EnvLayerError):
        env.load_env_layer({env.ENV_DIR_VAR: str(tmp_path)})


def test_section_ignores_non_object(tmp_path: Path) -> None:
    environ = _write_env(tmp_path, {"mcp_proxy": "no"})
    assert env.section(environ, "mcp_proxy") == {}


def test_registry_path_off_by_default(tmp_path: Path) -> None:
    environ = _write_env(tmp_path, {"llm": {}})
    assert env.registry_path(environ) is None
    assert env.registry_path({}) is None


def test_registry_path_from_key_relative_to_env_file(tmp_path: Path) -> None:
    environ = _write_env(tmp_path, {"mcp_proxy": {"registry": "reg/mcp.json"}})
    reg = tmp_path / "envrepo" / "aecb" / "reg" / "mcp.json"
    reg.parent.mkdir(parents=True)
    reg.write_text("{}", encoding="utf-8")
    assert env.registry_path(environ) == reg


def test_registry_path_declared_but_missing_is_an_error(tmp_path: Path) -> None:
    environ = _write_env(tmp_path, {"mcp_proxy": {"registry": "nope.json"}})
    with pytest.raises(env.EnvLayerError):
        env.registry_path(environ)


def test_registry_path_default_file_next_to_env_json(tmp_path: Path) -> None:
    environ = _write_env(tmp_path, {})
    default = tmp_path / "envrepo" / "aecb" / env.REGISTRY_FILE
    default.write_text("{}", encoding="utf-8")
    assert env.registry_path(environ) == default


def test_env_file_and_registry_path_from_xdg_without_env_dir(tmp_path: Path) -> None:
    xdg = tmp_path / "xdg"
    env_path = xdg / "aecb" / "env.json"
    env_path.parent.mkdir(parents=True)
    env_path.write_text("{}", encoding="utf-8")
    reg = xdg / "aecb" / env.REGISTRY_FILE
    reg.write_text("{}", encoding="utf-8")
    environ = {"XDG_CONFIG_HOME": str(xdg)}
    assert env.env_file(environ) == env_path
    assert env.registry_path(environ) == reg


def test_git_common_dir_plain_repo(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)
    assert env.git_common_dir(nested) == tmp_path / ".git"


def test_git_common_dir_worktree(tmp_path: Path) -> None:
    main_git = tmp_path / "main" / ".git"
    wt_git = main_git / "worktrees" / "wt"
    wt_git.mkdir(parents=True)
    (wt_git / "commondir").write_text("../..\n", encoding="utf-8")
    worktree = tmp_path / "wt"
    worktree.mkdir()
    (worktree / ".git").write_text(f"gitdir: {wt_git}\n", encoding="utf-8")
    assert env.git_common_dir(worktree) == main_git.resolve()


def test_git_common_dir_gitfile_without_commondir(tmp_path: Path) -> None:
    gitdir = tmp_path / "real"
    gitdir.mkdir()
    (tmp_path / ".git").write_text("gitdir: real\n", encoding="utf-8")
    assert env.git_common_dir(tmp_path) == gitdir.resolve()


def test_git_common_dir_ignores_bad_gitfile(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").write_text("basura\n", encoding="utf-8")
    assert env.git_common_dir(repo) is None


def test_state_dir_inside_git(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    assert env.state_dir(tmp_path) == tmp_path / ".git" / "aecb-llm"


def test_state_dir_outside_git_never_writes_in_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(env, "git_common_dir", lambda _start: None)
    state = env.state_dir(tmp_path)
    assert tmp_path not in state.parents
    assert state.name.startswith("aecb-llm-")
