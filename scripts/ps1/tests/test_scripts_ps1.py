from __future__ import annotations

from pathlib import Path
import shutil

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
PS1_DIR = REPO_ROOT / "scripts" / "ps1"

EXPECTED_PS1_SCRIPTS = [
    "aecb.ps1",
    "aecb-sync.ps1",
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


@pytest.mark.skipif(shutil.which("pwsh") is None, reason="necesita pwsh")
def test_launcher_is_agnostic_and_forwards_to_python():
    import subprocess
    launcher = PS1_DIR / "aecb.ps1"
    content = launcher.read_text(encoding="utf-8")
    assert not [w for w in _consumer_terms() if w in content.lower()]
    assert "../py" in content
    cmd = ['pwsh', '-NoProfile', '-File'] + [str(launcher)]
    listed = subprocess.run(cmd + ["help"], capture_output=True, text=True, check=False)
    assert listed.returncode == 0 and "complete-task-pr" in listed.stdout
    ran = subprocess.run(cmd + ["validate-branch", "--branch", "feat/app/x"], capture_output=True, text=True, check=False)
    assert ran.returncode == 0 and "PASS" in ran.stdout
    unknown = subprocess.run(cmd + ["no-existe"], capture_output=True, text=True, check=False)
    assert unknown.returncode == 2


@pytest.mark.skipif(shutil.which("pwsh") is None or shutil.which("git") is None, reason="necesita pwsh y git")
def test_sync_repo_without_phase_installs_profiles(tmp_path):
    """-Repo sin -Phase instala directamente: sin aecb-profiles.json lo pide (ya no hay migración previa)."""
    import subprocess
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    cmd = ["pwsh", "-NoProfile", "-File", str(PS1_DIR / "aecb-sync.ps1"), "-Repo", str(tmp_path)]
    ran = subprocess.run(cmd, capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL)
    out = ran.stdout + ran.stderr
    assert ran.returncode != 0
    assert "aecb-profiles.json" in out


def _consumer_terms():
    """Términos de consumer_refs del repo (.governance/aecb.json): el plugin no los conoce."""
    import json
    cfg = Path(__file__).resolve().parents[3] / ".governance" / "aecb.json"
    data = json.loads(cfg.read_text(encoding="utf-8")) if cfg.is_file() else {}
    return [str(t).lower() for t in data.get("consumer_refs", [])]
