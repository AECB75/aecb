from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
PS1_DIR = REPO_ROOT / "scripts" / "ps1"

EXPECTED_PS1_SCRIPTS = [
    "git-flow-helper.ps1",
    "install-git-hooks.ps1",
    "lint-markdown.ps1",
]


def test_ps1_scripts_exist():
    assert PS1_DIR.is_dir(), f"scripts/ps1 directory must exist at {PS1_DIR}"
    for script_name in EXPECTED_PS1_SCRIPTS:
        script_path = PS1_DIR / script_name
        assert script_path.is_file(), f"Expected pwsh script missing: {script_name}"


def test_ps1_scripts_valid_structure():
    for script_name in EXPECTED_PS1_SCRIPTS:
        script_path = PS1_DIR / script_name
        content = script_path.read_text(encoding="utf-8")
        assert len(content.strip()) > 0, f"Script {script_name} must not be empty"
        assert (
            "param(" in content.lower()
            or "[CmdletBinding()]" in content
            or "$ErrorActionPreference" in content
            or ".SYNOPSIS" in content
        ), f"Script {script_name} must contain PowerShell structure or documentation"
