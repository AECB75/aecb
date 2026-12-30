#!/usr/bin/env python3
"""Tests unitarios para scripts/py/git_flow_helper.py."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_SCRIPTS_DIR = _REPO_ROOT / "scripts" / "py"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import git_flow_helper  # noqa: E402


def _init_git_repo(repo: Path) -> None:
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run([*git, "init", "-q", "-b", "main", str(repo)], check=True)
    (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
    subprocess.run([*git, "-C", str(repo), "add", "-A"], check=True)
    subprocess.run([*git, "-C", str(repo), "commit", "-q", "--no-verify", "-m", "init"], check=True)


def test_status_action(tmp_path: Path, capsys) -> None:
    _init_git_repo(tmp_path)
    assert git_flow_helper.main(["--action", "status", "--repo", str(tmp_path)]) == 0
    assert "Estado de Estrategia Git" in capsys.readouterr().out


def test_new_branch_rejects_undeclared_project(tmp_path: Path, capsys) -> None:
    _init_git_repo(tmp_path)
    (tmp_path / ".governance").mkdir()
    (tmp_path / ".governance" / "aecb.json").write_text(json.dumps({"projects": ["api"]}), encoding="utf-8")
    assert git_flow_helper.main(["--action", "new-branch", "--project", "other", "--name", "x", "--repo", str(tmp_path)]) == 1
    assert "no declarado" in capsys.readouterr().err


def test_create_pr_rejects_main(tmp_path: Path, capsys) -> None:
    _init_git_repo(tmp_path)
    assert git_flow_helper.main(["--action", "create-pr", "--title", "[feat]-[api]: x", "--repo", str(tmp_path)]) == 1
    assert "protegida" in capsys.readouterr().err


def test_promote_dry_run_reads_config_hosts(tmp_path: Path, monkeypatch, capsys) -> None:
    _init_git_repo(tmp_path)
    monkeypatch.setenv("AECB_HOSTS_SANDBOX", "sbx.example.internal")
    code = git_flow_helper.main([
        "--action", "promote", "--tag", "v1.0.0-sandbox", "--deploy", "--dry-run", "--repo", str(tmp_path),
    ])
    assert code == 0
    assert "sbx.example.internal" in capsys.readouterr().out


def test_promote_missing_host_fails(tmp_path: Path, monkeypatch, capsys) -> None:
    _init_git_repo(tmp_path)
    for key in list(os.environ):
        if key.startswith("AECB_HOSTS"):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv("AECB_ENV_DIR", raising=False)
    code = git_flow_helper.main([
        "--action", "promote", "--tag", "v1.0.0-sandbox", "--deploy", "--dry-run", "--repo", str(tmp_path),
    ])
    assert code == 1
    assert "hosts.sandbox" in capsys.readouterr().err


def test_complete_task_delegates_to_aecb_py(tmp_path: Path, monkeypatch) -> None:
    _init_git_repo(tmp_path)
    captured = {}

    def fake_run(cmd, cwd, check=True, capture=False):
        captured["cmd"] = list(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(git_flow_helper, "_run", fake_run)
    code = git_flow_helper.main([
        "--action", "complete-task", "--title", "[feat]-[aecb]: test", "--review-only", "--repo", str(tmp_path),
    ])
    assert code == 0
    assert "complete-task-pr" in captured["cmd"] and "--review-only" in captured["cmd"]


def test_no_shell_true_or_hardcoded_hosts() -> None:
    import ast

    tree = ast.parse((_REPO_ROOT / "aecb-factory" / "scripts" / "py" / "git_flow_helper.py").read_text(encoding="utf-8"))
    assert not any(
        isinstance(node, ast.keyword) and node.arg == "shell" and isinstance(node.value, ast.Constant) and node.value.value
        for node in ast.walk(tree)
    )
    assert not any(
        isinstance(node, ast.Attribute) and node.attr == "system"
        for node in ast.walk(tree)
    )
    with pytest.raises(ValueError):
        git_flow_helper._deploy_host("sandbox", Path("/nonexistent/repo"))


def test_promote_ff_dry_run_and_same_branch_guard(tmp_path: Path, capsys) -> None:
    _init_git_repo(tmp_path)
    code = git_flow_helper.main([
        "--action", "promote-ff", "--from-branch", "main", "--to-branch", "sandbox",
        "--tag", "v1.2.0-sandbox", "--dry-run", "--repo", str(tmp_path),
    ])
    assert code == 0
    out = capsys.readouterr().out
    assert "fast-forward origin/main -> origin/sandbox" in out
    assert "v1.2.0-sandbox" in out

    same = git_flow_helper.main([
        "--action", "promote-ff", "--from-branch", "main", "--to-branch", "main",
        "--dry-run", "--repo", str(tmp_path),
    ])
    assert same == 1
