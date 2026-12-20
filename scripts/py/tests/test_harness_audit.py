"""Tests TDD de RF-06 / CA-05 para scripts/py/harness_audit.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SCRIPTS_PY = Path(__file__).resolve().parents[1]
if str(SCRIPTS_PY) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_PY))

import env_issue_report as eir  # noqa: E402
import harness_audit as ha  # noqa: E402


def _write_clean_fixture(root: Path) -> Path:
    (root / "aecb-agy").mkdir(parents=True)
    (root / "aecb-cc" / "hooks").mkdir(parents=True)
    (root / "scripts" / "py").mkdir(parents=True)
    (root / "skills" / "security-review").mkdir(parents=True)
    (root / "agents").mkdir(parents=True)

    (root / "aecb-agy" / "hooks.json").write_text(
        json.dumps({
            "aecb-pretool-guard": {
                "PreToolUse": [{
                    "matcher": "run_command",
                    "hooks": [{"type": "command", "command": "python hook_pretool.py --fail-closed-guards all"}],
                }],
            },
        }),
        encoding="utf-8",
    )
    (root / "aecb-cc" / "hooks" / "hooks.json").write_text(
        json.dumps({
            "hooks": {
                "PreToolUse": [{
                    "matcher": "Bash",
                    "hooks": [{"type": "command", "command": "python hook_pretool.py --fail-closed-guards all", "onFailure": "block"}],
                }],
                "Stop": [{
                    "hooks": [{"type": "command", "command": "python session_gate.py", "onFailure": "block"}],
                }],
            },
        }),
        encoding="utf-8",
    )
    (root / "scripts" / "py" / "session_token_monitor.py").write_text(
        "DEFAULT_THRESHOLD = 120_000\n",
        encoding="utf-8",
    )
    (root / "scripts" / "py" / "autonomous_loop.py").write_text(
        "VARS = ('{elapsed_s}', '{remaining_s}', 'AECB_LOOP_ELAPSED_S')\n",
        encoding="utf-8",
    )
    (root / "skills" / "security-review" / "SKILL.md").write_text("# Security Review\n", encoding="utf-8")
    (root / "agents" / "reviewer.md").write_text("---\nname: reviewer\neffort: high\n---\n", encoding="utf-8")
    return root


def test_clean_harness_passes_check(tmp_path: Path) -> None:
    repo = _write_clean_fixture(tmp_path)
    report = ha.audit_harness(repo)
    assert report["total"] == 0
    assert report["high"] == 0
    assert ha.main(["--repo", str(repo), "--check"]) == 0


def test_detects_unprotected_hooks_undersized_budget_missing_signal_and_overlaps(tmp_path: Path) -> None:
    repo = _write_clean_fixture(tmp_path)

    (repo / "aecb-cc" / "hooks" / "hooks.json").write_text(
        json.dumps({
            "hooks": {
                "PreToolUse": [{
                    "matcher": "Bash",
                    "hooks": [{"type": "command", "command": "python hook_pretool.py"}],
                }],
                "PostToolUse": [{
                    "matcher": "Edit",
                    "hooks": [{"type": "command", "command": "python code_review.py"}],
                }],
            },
        }),
        encoding="utf-8",
    )
    (repo / "scripts" / "py" / "session_token_monitor.py").write_text(
        "DEFAULT_THRESHOLD = 45_000\n",
        encoding="utf-8",
    )
    (repo / "scripts" / "py" / "autonomous_loop.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "skills" / "security-scan").mkdir(parents=True)
    (repo / "skills" / "security-scan" / "SKILL.md").write_text("# Old\n", encoding="utf-8")
    (repo / "agents" / "bad.md").write_text("---\neffort: extreme\n---\nSee skills/security-scan/SKILL.md\n", encoding="utf-8")

    report = ha.audit_harness(repo)
    checks = {f["check"] for f in report["findings"]}
    assert "unprotected_critical_hook" in checks
    assert "redundant_intermediate_review" in checks
    assert "undersized_budget" in checks
    assert "missing_loop_time_signal" in checks
    assert "overlapping_skills" in checks
    assert "invalid_agent_effort" in checks
    assert "stale_skill_reference" in checks
    assert ha.main(["--repo", str(repo), "--check"]) == 1


def test_reports_recurring_env_issues(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _write_clean_fixture(tmp_path)
    for _ in range(3):
        eir.record_issue(repo, category="missing_file", summary="Falta /usr/bin/tool-x", source="ci")

    rc = ha.main(["--repo", str(repo), "--check", "--json"])
    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["recurring_env_issues"][0]["count"] == 3
    assert any(f["check"] == "recurring_env_issue" for f in payload["findings"])


def test_accepts_xhigh_and_max_effort_values(tmp_path: Path) -> None:
    repo = _write_clean_fixture(tmp_path)
    (repo / "agents" / "deep.md").write_text("---\nname: deep\neffort: xhigh\n---\n", encoding="utf-8")
    (repo / "agents" / "apex.md").write_text("---\nname: apex\neffort: max\n---\n", encoding="utf-8")
    report = ha.audit_harness(repo)
    assert report["high"] == 0
    assert not any(f["check"] == "invalid_agent_effort" for f in report["findings"])
    assert {"low", "medium", "high", "xhigh", "max"} == ha.VALID_EFFORT_VALUES
