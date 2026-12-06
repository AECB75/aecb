#!/usr/bin/env python3
"""Pruebas de mutation_gate.py (Bloque B: RF-06, CA-04)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import mutation_gate as mg  # noqa: E402


def test_parse_mutation_score_formats() -> None:
    assert mg.parse_mutation_score("Mutation score: 82.5%") == 82.5
    assert mg.parse_mutation_score("Killed: 8, Survived: 2") == 80.0
    assert mg.parse_mutation_score("done 75%") == 75.0
    assert mg.parse_mutation_score("no score") is None


def test_skips_cleanly_without_tool_or_config(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(mg.shutil, "which", lambda _name: None)
    res = mg.run_mutation_gate(tmp_path)
    assert res.status == mg.STATUS_SKIP
    assert mg.main(["--repo", str(tmp_path)]) == 0


def test_configured_mutation_cmd_pass_and_threshold_fail(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / ".governance").mkdir()
    (tmp_path / ".governance" / "aecb.json").write_text(
        json.dumps({
            "quality_gates": {
                "mutation_cmd": [sys.executable, "-c", "print('Mutation score: 72.0%')"],
                "mutation_min_score": 60.0,
            }
        }),
        encoding="utf-8",
    )
    res_ok = mg.run_mutation_gate(tmp_path)
    assert res_ok.status == mg.STATUS_OK and res_ok.score == 72.0

    (tmp_path / ".governance" / "aecb.json").write_text(
        json.dumps({
            "quality_gates": {
                "mutation_cmd": [sys.executable, "-c", "print('Killed: 3, Survived: 7')"],
                "mutation_min_score": 50.0,
            }
        }),
        encoding="utf-8",
    )
    res_fail = mg.run_mutation_gate(tmp_path)
    assert res_fail.status == mg.STATUS_FAIL and res_fail.score == 30.0
    assert mg.main(["--repo", str(tmp_path), "--json"]) == 1


def test_rejects_dangerous_mutation_cmd(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / ".governance").mkdir()
    (tmp_path / ".governance" / "aecb.json").write_text(
        json.dumps({"quality_gates": {"mutation_cmd": ["rm", "-rf", "/"]}}),
        encoding="utf-8",
    )
    res = mg.run_mutation_gate(tmp_path)
    assert res.status == mg.STATUS_FAIL
