"""Tests TDD de RF-08 / CA-07 para scripts/py/env_issue_report.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SCRIPTS_PY = Path(__file__).resolve().parents[1]
if str(SCRIPTS_PY) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_PY))

import env_issue_report as eir  # noqa: E402


EXPECTED_CATEGORIES = {
    "missing_file",
    "credential_error",
    "silent_tool_failure",
    "hook_degraded",
    "permission_blocked",
}


def test_valid_categories_and_record_load_clear(tmp_path: Path) -> None:
    assert set(eir.VALID_CATEGORIES) == EXPECTED_CATEGORIES

    entry = eir.record_issue(
        tmp_path,
        category="missing_file",
        summary="Falta scripts/py/example.py",
        source="hook:pre-tool",
        command="python3 scripts/py/example.py",
        exit_code=2,
    )
    assert entry["category"] == "missing_file"
    assert entry["source"] == "hook:pre-tool"
    assert entry["exit_code"] == 2
    assert "ts" in entry

    jsonl_path = tmp_path / ".agents" / "env-issues.jsonl"
    assert jsonl_path.is_file()

    loaded = eir.load_issues(tmp_path)
    assert len(loaded) == 1
    assert loaded[0]["summary"] == "Falta scripts/py/example.py"
    assert eir.load_issues(tmp_path, category="hook_degraded") == []
    assert len(eir.load_issues(tmp_path, category="missing_file")) == 1

    cleared = eir.clear_issues(tmp_path)
    assert cleared == 1
    assert not jsonl_path.exists()
    assert eir.clear_issues(tmp_path) == 0


def test_redacts_secrets_and_pii_and_caps_entry_bytes(tmp_path: Path) -> None:
    secret = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
    entry = eir.record_issue(
        tmp_path,
        category="credential_error",
        summary=(
            f"Fallo para alice@example.com usando token {secret} "
            + ("áéíóú " * 300)
        ),
        source="cli-auth",
        command="curl -H 'Authorization: Bearer supersecret_token_9876543210' " + ("x" * 600),
        exit_code=1,
    )
    assert secret not in entry["summary"]
    assert "alice@example.com" not in entry["summary"]
    assert "supersecret_token_9876543210" not in entry.get("command", "")

    lines = (tmp_path / ".agents" / "env-issues.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert len(lines[0].encode("utf-8")) <= 1024
    parsed = json.loads(lines[0])
    assert parsed["category"] == "credential_error"


def test_rejects_invalid_category_or_empty_summary_without_corrupting_log(tmp_path: Path) -> None:
    assert eir.main([
        "report",
        "--repo", str(tmp_path),
        "--category", "invalid_cat",
        "--summary", "Algo falló",
    ]) == 1
    jsonl_path = tmp_path / ".agents" / "env-issues.jsonl"
    assert not jsonl_path.exists()

    eir.record_issue(tmp_path, category="hook_degraded", summary="Hook previo válido")
    before = jsonl_path.read_text(encoding="utf-8")

    with pytest.raises(ValueError):
        eir.record_issue(tmp_path, category="bad_cat", summary="No debe escribirse")
    with pytest.raises(ValueError):
        eir.record_issue(tmp_path, category="silent_tool_failure", summary="   \n\t  ")

    assert eir.main([
        "report",
        "--repo", str(tmp_path),
        "--category", "permission_blocked",
        "--summary", "   ",
    ]) == 1
    assert jsonl_path.read_text(encoding="utf-8") == before


def test_cli_report_list_clear_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc_rep = eir.main([
        "report",
        "--repo", str(tmp_path),
        "--category", "silent_tool_failure",
        "--source", "ci_local",
        "--summary", "Salida vacía tras fallo",
        "--command", "python3 scripts/py/ci_local.py",
        "--exit-code", "1",
        "--json",
    ])
    assert rc_rep == 0
    rep_out = json.loads(capsys.readouterr().out)
    assert rep_out["ok"] is True
    assert rep_out["entry"]["category"] == "silent_tool_failure"

    rc_list = eir.main(["list", "--repo", str(tmp_path), "--json"])
    assert rc_list == 0
    list_out = json.loads(capsys.readouterr().out)
    assert list_out["count"] == 1
    assert list_out["issues"][0]["source"] == "ci_local"

    rc_clr = eir.main(["clear", "--repo", str(tmp_path), "--json"])
    assert rc_clr == 0
    clr_out = json.loads(capsys.readouterr().out)
    assert clr_out["cleared"] == 1
    assert eir.load_issues(tmp_path) == []
