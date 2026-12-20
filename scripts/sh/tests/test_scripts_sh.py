from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
SH_DIR = REPO_ROOT / "scripts" / "sh"

EXPECTED_SH_SCRIPTS = [
    "git-flow-helper.sh",
    "install-git-hooks.sh",
    "lint-markdown.sh",
]


def test_sh_scripts_exist():
    assert SH_DIR.is_dir(), f"scripts/sh directory must exist at {SH_DIR}"
    for script_name in EXPECTED_SH_SCRIPTS:
        script_path = SH_DIR / script_name
        assert script_path.is_file(), f"Expected sh script missing: {script_name}"


def test_sh_scripts_have_shebang_and_lf():
    for script_name in EXPECTED_SH_SCRIPTS:
        script_path = SH_DIR / script_name
        raw = script_path.read_bytes()
        assert len(raw) > 0, f"Script {script_name} must not be empty"
        assert raw.startswith(b"#!/"), f"Script {script_name} must begin with shebang #!/"
        assert b"\r\n" not in raw, f"Script {script_name} must use strict LF line endings"
