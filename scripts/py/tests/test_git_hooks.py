"""
Tests unitarios para la infraestructura de Git hooks (pre-commit, commit-msg, instalador).
"""
import os
from pathlib import Path
import subprocess
import sys


REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_SCRIPTS_PY_DIR = REPO_ROOT / "scripts" / "py"
if str(_SCRIPTS_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_PY_DIR))

import doctor_core  # noqa: E402

HOOKS_DIR = REPO_ROOT / "scripts" / "py" / "hooks"
SCRIPTS_PS1_DIR = REPO_ROOT / "scripts" / "ps1"
SCRIPTS_SH_DIR = REPO_ROOT / "scripts" / "sh"


def test_hook_files_exist_and_executable():
    pre_commit = HOOKS_DIR / "pre-commit"
    commit_msg = HOOKS_DIR / "commit-msg"

    assert pre_commit.exists(), "Hook pre-commit debe existir en scripts/py/hooks/"
    assert commit_msg.exists(), "Hook commit-msg debe existir en scripts/py/hooks/"

    pre_content = pre_commit.read_text(encoding="utf-8")
    msg_content = commit_msg.read_text(encoding="utf-8")

    assert pre_content.startswith("#!/bin/sh"), "pre-commit debe ser un script POSIX sh"
    assert msg_content.startswith("#!/bin/sh"), "commit-msg debe ser un script POSIX sh"


def test_commit_msg_hook_validation(tmp_path):
    commit_msg = HOOKS_DIR / "commit-msg"
    format_commit = REPO_ROOT / "scripts" / "py" / "format_commit.py"

    # Caso 1: Mensaje inválido (wip)
    invalid_file = tmp_path / "msg_invalid.txt"
    invalid_file.write_text("wip", encoding="utf-8")

    proc_invalid = subprocess.run(
        [sys.executable, str(format_commit), "--validate-file", str(invalid_file), "--strict"],
        capture_output=True,
        text=True,
    )
    assert proc_invalid.returncode != 0, "Mensaje 'wip' debe ser rechazado en modo strict"

    # Caso 2: Mensaje válido con cuerpo explicativo
    valid_file = tmp_path / "msg_valid.txt"
    valid_content = (
        "[feat]-[aecb]: implementacion de nueva funcionalidad\n\n"
        "Cuerpo explicativo detallado con mas de veinte caracteres para pasar el modo strict."
    )
    valid_file.write_text(valid_content, encoding="utf-8")

    proc_valid = subprocess.run(
        [sys.executable, str(format_commit), "--validate-file", str(valid_file), "--strict"],
        capture_output=True,
        text=True,
    )
    assert proc_valid.returncode == 0, f"Mensaje válido debe ser aceptado. Error: {proc_valid.stderr}"


def test_installer_scripts_exist():
    ps1_installer = SCRIPTS_PS1_DIR / "install-git-hooks.ps1"
    sh_installer = SCRIPTS_SH_DIR / "install-git-hooks.sh"

    assert ps1_installer.exists(), "install-git-hooks.ps1 debe existir en scripts/ps1/"
    assert sh_installer.exists(), "install-git-hooks.sh debe existir en scripts/sh/"


def test_hook_content_matches_requirements():
    pre_commit = HOOKS_DIR / "pre-commit"
    commit_msg = HOOKS_DIR / "commit-msg"

    pre_text = pre_commit.read_text(encoding="utf-8")
    msg_text = commit_msg.read_text(encoding="utf-8")

    assert "GIT_HOOKS_BYPASS" in pre_text, "pre-commit debe soportar variable GIT_HOOKS_BYPASS"
    assert "GIT_HOOKS_BYPASS" in msg_text, "commit-msg debe soportar variable GIT_HOOKS_BYPASS"
    assert "format_commit.py" in msg_text, "commit-msg debe invocar format_commit.py"
    assert "lint-markdown" in pre_text, "pre-commit debe invocar lint-markdown"



def test_pre_push_runs_local_ci():
    pre_push = (HOOKS_DIR / "pre-push").read_text(encoding="utf-8")
    assert "GIT_HOOKS_BYPASS" in pre_push and "ci_local.py" in pre_push
    for installer in (SCRIPTS_PS1_DIR / "install-git-hooks.ps1", SCRIPTS_SH_DIR / "install-git-hooks.sh"):
        assert "pre-push" in installer.read_text(encoding="utf-8-sig")


def test_sh_installer_works_from_worktree(tmp_path):
    """#210: desde un worktree (.git es un fichero) instala en el common dir del checkout principal."""
    import shutil
    import pytest
    sh = doctor_core.posix_shell("sh")
    if shutil.which("git") is None or sh is None:
        pytest.skip("necesita git y sh")
    main = tmp_path / "aecb"
    (main / "scripts" / "sh").mkdir(parents=True)
    shutil.copy2(SCRIPTS_SH_DIR / "install-git-hooks.sh", main / "scripts" / "sh")
    shutil.copytree(HOOKS_DIR, main / "scripts" / "py" / "hooks")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run([*git, "init", "-q", str(main)], check=True, timeout=30)
    subprocess.run([*git, "-C", str(main), "add", "-A"], check=True, timeout=30)
    subprocess.run([*git, "-C", str(main), "commit", "-q", "--no-verify", "-m", "init"], check=True, timeout=30)
    worktree = tmp_path / "aecb-claude"
    subprocess.run([*git, "-C", str(main), "worktree", "add", "-q", "--detach", str(worktree)], check=True, timeout=30)
    proc = subprocess.run([sh, str(worktree / "scripts" / "sh" / "install-git-hooks.sh")],
                          capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    for name in ("pre-commit", "commit-msg", "pre-push"):
        assert (main / ".git" / "hooks" / name).is_file()
