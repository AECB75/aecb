#!/usr/bin/env python3
"""Tests de integración para install_git_hooks.py y hooks Python (pre-commit, commit-msg, pre-push)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_SCRIPTS_DIR = _REPO_ROOT / "scripts" / "py"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import install_git_hooks  # noqa: E402


def _init_repo(repo: Path) -> None:
    (repo / "scripts" / "py").mkdir(parents=True, exist_ok=True)
    for mod in ("markdown_lint.py", "format_commit.py", "aecb_config.py", "security_events.py", "file_lock.py"):
        src = _SCRIPTS_DIR / mod
        if src.is_file():
            shutil.copy2(src, repo / "scripts" / "py" / mod)
    shutil.copytree(_SCRIPTS_DIR / "hooks", repo / "scripts" / "py" / "hooks")
    (repo / ".markdownlint.json").write_text('{"default": true, "MD041": false}\n', encoding="utf-8")
    git = ["git", "-c", "user.name=test", "-c", "user.email=test@example.com"]
    subprocess.run([*git, "init", "-q", str(repo)], check=True)
    subprocess.run([*git, "-C", str(repo), "add", "-A"], check=True)
    subprocess.run([*git, "-C", str(repo), "commit", "-q", "--no-verify", "-m", "init"], check=True)


def test_install_stamps_shebang_backup_force_and_uninstall(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    existing = repo / ".git" / "hooks" / "pre-commit"
    existing.write_text("#!/bin/sh\necho old\n", encoding="utf-8")

    assert install_git_hooks.install_hooks(repo, force=False) == 0
    assert (repo / ".git" / "hooks" / "pre-commit.bak").is_file()
    expected_shebang = f"#!{Path(sys.executable).as_posix()}"
    for name in install_git_hooks.HOOK_NAMES:
        hook = repo / ".git" / "hooks" / name
        assert hook.read_text(encoding="utf-8").splitlines()[0] == expected_shebang
        if os.name != "nt":
            assert bool(hook.stat().st_mode & stat.S_IXUSR)

    assert install_git_hooks.uninstall_hooks(repo / ".git" / "hooks") == 0
    for name in install_git_hooks.HOOK_NAMES:
        assert not (repo / ".git" / "hooks" / name).exists()


def test_install_respects_core_hooks_path(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    custom = repo / ".custom-hooks"
    custom.mkdir()
    subprocess.run(["git", "-C", str(repo), "config", "core.hooksPath", str(custom)], check=True)
    assert install_git_hooks.resolve_hooks_dir(repo).resolve() == custom.resolve()
    assert install_git_hooks.install_hooks(repo, force=True) == 0
    assert (custom / "pre-commit").is_file()


def test_pre_commit_lints_staged_md_and_logs_bypass(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    assert install_git_hooks.install_hooks(repo, force=True) == 0

    bad_md = repo / "bad.md"
    bad_md.write_text("#NoSpace\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "bad.md"], check=True)

    hook = repo / ".git" / "hooks" / "pre-commit"
    res_fail = subprocess.run([sys.executable, str(hook)], cwd=repo, capture_output=True, text=True, check=False)
    assert res_fail.returncode == 1
    assert "markdown_lint" in res_fail.stdout

    env = {**os.environ, "GIT_HOOKS_BYPASS": "1"}
    res_bypass = subprocess.run([sys.executable, str(hook)], cwd=repo, env=env, capture_output=True, text=True, check=False)
    assert res_bypass.returncode == 0
    events_file = repo / ".git" / "aecb-security" / "events.jsonl"
    assert events_file.is_file()
    record = json.loads(events_file.read_text(encoding="utf-8").splitlines()[-1])
    assert record["source"] == "pre-commit" and record["action"] == "GIT_HOOKS_BYPASS=1"


def test_commit_msg_hook_executes_validator(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    assert install_git_hooks.install_hooks(repo, force=True) == 0
    hook = repo / ".git" / "hooks" / "commit-msg"

    bad = tmp_path / "bad_msg.txt"
    bad.write_text("wip", encoding="utf-8")
    assert subprocess.run([sys.executable, str(hook), str(bad)], cwd=repo, capture_output=True, text=True, check=False).returncode == 1

    good = tmp_path / "good_msg.txt"
    good.write_text("[refactor]-[aecb]: prueba hook python\n\nCuerpo explicativo con mas de veinte caracteres.\n", encoding="utf-8")
    assert subprocess.run([sys.executable, str(hook), str(good)], cwd=repo, capture_output=True, text=True, check=False).returncode == 0


def test_pre_push_hook_executes_ci_local(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "scripts" / "py" / "ci_local.py").write_text("import sys; print('MOCK CI'); sys.exit(0)\n", encoding="utf-8")
    assert install_git_hooks.install_hooks(repo, force=True) == 0
    hook = repo / ".git" / "hooks" / "pre-push"
    res = subprocess.run([sys.executable, str(hook)], cwd=repo, capture_output=True, text=True, check=False)
    assert res.returncode == 0 and "MOCK CI" in res.stdout
