"""Tests unitarios para los Git hooks en Python 3 puro e instalador."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_SCRIPTS_PY_DIR = REPO_ROOT / "scripts" / "py"
if str(_SCRIPTS_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_PY_DIR))

import install_git_hooks  # noqa: E402

HOOKS_DIR = REPO_ROOT / "scripts" / "py" / "hooks"


def test_hook_files_exist_with_python_shebang():
    for name in ("pre-commit", "commit-msg", "pre-push"):
        hook = HOOKS_DIR / name
        assert hook.is_file(), f"Hook {name} debe existir en scripts/py/hooks/"
        content = hook.read_text(encoding="utf-8")
        assert content.startswith("#!/usr/bin/env python3"), f"{name} debe usar shebang Python 3"


def test_commit_msg_hook_validation(tmp_path: Path):
    format_commit = REPO_ROOT / "aecb-factory" / "scripts" / "py" / "format_commit.py"
    invalid_file = tmp_path / "msg_invalid.txt"
    invalid_file.write_text("wip", encoding="utf-8")
    proc_invalid = subprocess.run(
        [sys.executable, str(format_commit), "--validate-file", str(invalid_file), "--strict"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_invalid.returncode != 0

    valid_file = tmp_path / "msg_valid.txt"
    valid_file.write_text(
        "[feat]-[aecb]: implementacion de nueva funcionalidad\n\n"
        "Cuerpo explicativo detallado con mas de veinte caracteres para pasar el modo strict.",
        encoding="utf-8",
    )
    proc_valid = subprocess.run(
        [sys.executable, str(format_commit), "--validate-file", str(valid_file), "--strict"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_valid.returncode == 0, proc_valid.stderr


def test_installer_script_exists():
    assert (_SCRIPTS_PY_DIR / "install_git_hooks.py").is_file()
    assert not (REPO_ROOT / "scripts" / "ps1").exists()
    assert not (REPO_ROOT / "scripts" / "sh").exists()


def test_hook_content_matches_requirements():
    pre_text = (HOOKS_DIR / "pre-commit").read_text(encoding="utf-8")
    msg_text = (HOOKS_DIR / "commit-msg").read_text(encoding="utf-8")
    push_text = (HOOKS_DIR / "pre-push").read_text(encoding="utf-8")
    assert "GIT_HOOKS_BYPASS" in pre_text and "security_events.py" in pre_text
    assert "hook_manifest_guard.py" in pre_text and "markdown_lint" in pre_text
    assert "GIT_HOOKS_BYPASS" in msg_text and "format_commit.py" in msg_text
    assert "GIT_HOOKS_BYPASS" in push_text and "ci_local.py" in push_text


def test_py_installer_works_from_worktree(tmp_path: Path):
    import shutil

    main = tmp_path / "aecb"
    (main / "scripts" / "py").mkdir(parents=True)
    shutil.copytree(HOOKS_DIR, main / "scripts" / "py" / "hooks")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run([*git, "init", "-q", str(main)], check=True, timeout=30)
    subprocess.run([*git, "-C", str(main), "add", "-A"], check=True, timeout=30)
    subprocess.run([*git, "-C", str(main), "commit", "-q", "--no-verify", "-m", "init"], check=True, timeout=30)
    worktree = tmp_path / "aecb-wt"
    subprocess.run([*git, "-C", str(main), "worktree", "add", "-q", "--detach", str(worktree)], check=True, timeout=30)
    assert install_git_hooks.install_hooks(worktree) == 0
    for name in ("pre-commit", "commit-msg", "pre-push"):
        hook = main / ".git" / "hooks" / name
        assert hook.is_file()
        assert hook.read_text(encoding="utf-8").startswith(f"#!{Path(sys.executable).as_posix()}")
