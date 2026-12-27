#!/usr/bin/env python3
"""Pruebas de la paridad 1:1 entre /aecb-doctor y /aecb-doctor y de la exclusión del espejo."""

from __future__ import annotations

from pathlib import Path
import shutil
import sys

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_SCRIPTS_DIR = _REPO_ROOT / "scripts" / "py"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from audit_plugin_parity import _check_doctor_parity, audit_parity  # noqa: E402
from sync_harness import compare, sync  # noqa: E402

DOCTOR_FILES = (
    Path("scripts/py/doctor_core.py"),
    Path("scripts/py/doctor_agy.py"),
    Path("aecb-cc/scripts/py/doctor_claude.py"),
)


def _copy_doctors(dest: Path) -> None:
    for rel in DOCTOR_FILES:
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(_REPO_ROOT / rel, dest / rel)


def test_real_repo_parity_passes():
    result = audit_parity(_REPO_ROOT)
    assert result.is_valid, result.discrepancies


def test_doctor_parity_ok_and_skipped_without_doctors(tmp_path: Path):
    problems: list = []
    _check_doctor_parity(tmp_path, problems)
    assert problems == []
    _copy_doctors(tmp_path)
    _check_doctor_parity(tmp_path, problems)
    assert problems == []


def test_doctor_parity_requires_both_doctors(tmp_path: Path):
    _copy_doctors(tmp_path)
    (tmp_path / "aecb-cc" / "scripts" / "py" / "doctor_claude.py").unlink()
    problems: list = []
    _check_doctor_parity(tmp_path, problems)
    assert problems and "doctor_claude.py" in problems[0]


def test_doctor_parity_detects_divergent_ids(tmp_path: Path):
    _copy_doctors(tmp_path)
    ecc = tmp_path / "aecb-cc" / "scripts" / "py" / "doctor_claude.py"
    ecc.write_text(
        ecc.read_text(encoding="utf-8").replace(
            "    def check_repo(self, ctx: EccContext) -> core.CheckResult:\n        return check_repo(ctx)\n",
            "",
        ),
        encoding="utf-8",
    )
    problems: list = []
    _check_doctor_parity(tmp_path, problems)
    assert any("checks distintos" in p for p in problems)
    assert any("doctor_claude.py" in p and "catálogo" in p for p in problems)


def test_doctor_parity_checks_synthetic_registered_harness(tmp_path: Path):
    import json  # noqa: PLC0415

    _copy_doctors(tmp_path)
    reg = json.loads((_REPO_ROOT / "harnesses.json").read_text(encoding="utf-8"))
    reg["harnesses"]["codex"] = {
        "name": "Codex",
        "dir": "aecb-codex",
        "plugin_id": "aecb-codex",
        "manifest": "plugin.json",
        "hooks": "hooks.json",
    }
    (tmp_path / "harnesses.json").write_text(json.dumps(reg), encoding="utf-8")

    missing_problems: list = []
    _check_doctor_parity(tmp_path, missing_problems)
    assert any("doctor_codex.py" in p for p in missing_problems)

    codex_doc = tmp_path / "aecb-codex" / "scripts" / "py" / "doctor_codex.py"
    codex_doc.parent.mkdir(parents=True, exist_ok=True)
    codex_doc.write_text(
        "import doctor_core as core\n"
        "REGISTRY = {cid: (lambda ctx, c=cid: core.result(c, core.STATUS_PASS, 'ok')) for cid in core.CATALOG_IDS}\n",
        encoding="utf-8",
    )
    ok_problems: list = []
    _check_doctor_parity(tmp_path, ok_problems)
    assert ok_problems == []


def test_sync_harness_check_passes_on_real_repo():
    import sync_harness  # noqa: PLC0415

    assert sync_harness.main(["--check", "--repo-root", str(_REPO_ROOT)]) == 0


def test_adapter_skills_live_in_aecb_agy_and_are_not_mirrored(tmp_path: Path):
    """Las skills del adaptador de Antigravity viven en aecb-agy/skills: la raíz es genérica y el espejo no las ve."""
    (tmp_path / "skills" / "tdd-workflow").mkdir(parents=True)
    (tmp_path / "skills" / "tdd-workflow" / "SKILL.md").write_text("# tdd\n", encoding="utf-8")
    (tmp_path / "aecb-agy" / "skills" / "aecb-doctor").mkdir(parents=True)
    (tmp_path / "aecb-agy" / "skills" / "aecb-doctor" / "SKILL.md").write_text("# doctor\n", encoding="utf-8")
    (tmp_path / "aecb-cc").mkdir()
    (tmp_path / "harnesses.json").write_text(
        (Path(__file__).resolve().parents[3] / "harnesses.json").read_text(encoding="utf-8"), encoding="utf-8")
    sync(tmp_path)
    assert (tmp_path / "aecb-cc" / "skills" / "tdd-workflow" / "SKILL.md").is_file()
    assert not (tmp_path / "aecb-cc" / "skills" / "aecb-doctor").exists()
    assert compare(tmp_path).in_sync
    stray = tmp_path / "aecb-cc" / "skills" / "aecb-doctor"
    stray.mkdir()
    (stray / "SKILL.md").write_text("# no debe estar\n", encoding="utf-8")
    assert compare(tmp_path).extra == ("skills/aecb-doctor/SKILL.md",)
