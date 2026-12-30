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
    for mod in ("markdown_lint.py", "aecb_config.py", "security_events.py", "file_lock.py"):
        src = _SCRIPTS_DIR / mod
        if src.is_file():
            shutil.copy2(src, repo / "scripts" / "py" / mod)
    factory_fmt = _REPO_ROOT / "aecb-factory" / "scripts" / "py" / "format_commit.py"
    if factory_fmt.is_file():
        dst = repo / "aecb-factory" / "scripts" / "py"
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(factory_fmt, dst / "format_commit.py")
        for helper in ("aecb_config.py", "aecb_private.py", "file_lock.py"):
            helper_src = _SCRIPTS_DIR / helper
            if helper_src.is_file():
                shutil.copy2(helper_src, dst / helper)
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


def test_pre_push_blocks_protected_and_invalid_branches_allows_ff_promote(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    shutil.copy2(_SCRIPTS_DIR / "validate_branch.py", repo / "scripts" / "py" / "validate_branch.py")
    (repo / ".governance").mkdir(exist_ok=True)
    (repo / ".governance" / "aecb.json").write_text(
        json.dumps({"git": {"model": "tbd-env-ff", "protected_branches": ["main", "sandbox"], "allow_patch": True}}),
        encoding="utf-8",
    )
    (repo / "scripts" / "py" / "ci_local.py").write_text("import sys; sys.exit(0)\n", encoding="utf-8")
    assert install_git_hooks.install_hooks(repo, force=True) == 0
    hook = repo / ".git" / "hooks" / "pre-push"

    sha1 = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    (repo / "extra.txt").write_text("ok\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "extra.txt"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--no-verify", "-m", "c2"],
        check=True,
    )
    sha2 = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()

    direct_main = f"refs/heads/main {sha2} refs/heads/main {sha1}\n"
    res_main = subprocess.run([sys.executable, str(hook)], cwd=repo, input=direct_main, capture_output=True, text=True, check=False)
    assert res_main.returncode == 1 and "protegida" in res_main.stderr

    bad_branch = f"refs/heads/claude/tmp {sha2} refs/heads/claude/tmp {'0' * 40}\n"
    res_bad = subprocess.run([sys.executable, str(hook)], cwd=repo, input=bad_branch, capture_output=True, text=True, check=False)
    assert res_bad.returncode == 1 and "rechazada" in res_bad.stderr

    ff_sandbox = f"refs/heads/main {sha2} refs/heads/sandbox {sha1}\n"
    env_ff = {**os.environ, "AECB_PROMOTE_FF": "1"}
    res_ff = subprocess.run([sys.executable, str(hook)], cwd=repo, env=env_ff, input=ff_sandbox, capture_output=True, text=True, check=False)
    assert res_ff.returncode == 0


def test_commit_msg_bypass_logs_security_event(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    assert install_git_hooks.install_hooks(repo, force=True) == 0
    hook = repo / ".git" / "hooks" / "commit-msg"
    bad = tmp_path / "bad_msg.txt"
    bad.write_text("wip", encoding="utf-8")

    env = {**os.environ, "GIT_HOOKS_BYPASS": "1"}
    res = subprocess.run([sys.executable, str(hook), str(bad)], cwd=repo, env=env, capture_output=True, text=True, check=False)
    assert res.returncode == 0
    events_file = repo / ".git" / "aecb-security" / "events.jsonl"
    assert events_file.is_file()
    record = json.loads(events_file.read_text(encoding="utf-8").splitlines()[-1])
    assert record["source"] == "commit-msg" and record["action"] == "GIT_HOOKS_BYPASS=1"


def test_pre_commit_checks_staged_python_syntax_and_security(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    shutil.copy2(_SCRIPTS_DIR / "security_audit.py", repo / "scripts" / "py" / "security_audit.py")
    assert install_git_hooks.install_hooks(repo, force=True) == 0
    hook = repo / ".git" / "hooks" / "pre-commit"

    bad_syntax = repo / "broken.py"
    bad_syntax.write_text("def broken(:\n    pass\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "broken.py"], check=True)
    res_syntax = subprocess.run([sys.executable, str(hook)], cwd=repo, capture_output=True, text=True, check=False)
    assert res_syntax.returncode == 1
    assert "sintaxis" in res_syntax.stdout.lower()

    bad_syntax.write_text("import os\nos.system('ls')\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "broken.py"], check=True)
    res_sec = subprocess.run([sys.executable, str(hook)], cwd=repo, capture_output=True, text=True, check=False)
    assert res_sec.returncode == 1
    assert "SEC-INJECTION-SHELL" in res_sec.stdout

    bad_syntax.write_text("def ok() -> int:\n    return 42\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "broken.py"], check=True)
    res_ok = subprocess.run([sys.executable, str(hook)], cwd=repo, capture_output=True, text=True, check=False)
    assert res_ok.returncode == 0

def test_pre_push_ci_env_drops_repo_bound_git_vars() -> None:
    import importlib.machinery
    import importlib.util

    loader = importlib.machinery.SourceFileLoader("aecb_pre_push", str(_SCRIPTS_DIR / "hooks" / "pre-push"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    hook = importlib.util.module_from_spec(spec)
    loader.exec_module(hook)
    environ = {"GIT_DIR": "/repo/.git", "GIT_INDEX_FILE": "/repo/.git/index", "GIT_WORK_TREE": "/repo",
               "GIT_COMMON_DIR": "/repo/.git", "PATH": "/bin", "GIT_HOOKS_BYPASS": "0"}
    env = hook._ci_env(environ)
    assert not {"GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE", "GIT_COMMON_DIR"} & env.keys()
    assert env["PATH"] == "/bin" and env["GIT_HOOKS_BYPASS"] == "0"
