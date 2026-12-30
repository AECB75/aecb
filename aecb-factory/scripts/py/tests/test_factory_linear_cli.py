#!/usr/bin/env python3
"""Tests E2E offline para la fachada CLI factory_linear.py."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import factory_linear as flin  # noqa: E402


def _setup_repo(tmp_path: Path) -> Path:
    gov = tmp_path / ".governance"
    gov.mkdir()
    (gov / "aecb.json").write_text(
        json.dumps({"tracker": {"provider": "dual", "linear": {"team_key": "AEC"}}}),
        encoding="utf-8",
    )
    return tmp_path


def test_cli_status_extract_event_sync_and_ack(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _setup_repo(tmp_path)

    assert flin.main(["status", "--repo", str(repo), "--json"]) == 0
    st = json.loads(capsys.readouterr().out)
    assert st["config"]["enabled"] is True
    assert st["pending_ops"] == 0

    assert flin.main(["extract", "--repo", str(repo), "--branch", "feat/aecb/aec-42-login", "--text", "Fixes AEC-43", "--json"]) == 0
    ex = json.loads(capsys.readouterr().out)
    assert ex["ids"] == ["AEC-42", "AEC-43"]
    assert ex["closing_ids"] == ["AEC-43"]

    assert flin.main([
        "event", "pr_opened", "--repo", str(repo), "--ids", "AEC-42",
        "--sha", "1234567890ab", "--pr-url", "https://git.example.test/pr/42", "--mcp",
    ]) == 0
    ev = json.loads(capsys.readouterr().out)
    assert ev["enqueued"] == 3
    assert len(ev["mcp_calls"]) == 3

    # Re-ejecutar el mismo evento no duplica operaciones en el outbox
    assert flin.main([
        "event", "pr_opened", "--repo", str(repo), "--ids", "AEC-42",
        "--sha", "1234567890ab", "--pr-url", "https://git.example.test/pr/42", "--json",
    ]) == 0
    ev2 = json.loads(capsys.readouterr().out)
    assert ev2["enqueued"] == 0

    assert flin.main(["sync", "--repo", str(repo), "--mcp"]) == 0
    sy = json.loads(capsys.readouterr().out)
    assert sy["pending"] == 3

    assert flin.main(["ack", "--repo", str(repo), "--all", "--json"]) == 0
    ak = json.loads(capsys.readouterr().out)
    assert ak["acked"] == 3 and ak["remaining"] == 0


def test_cli_quota_warns_and_blocks(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _setup_repo(tmp_path)
    assert flin.main(["quota", "--repo", str(repo), "--active", "210", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "warn"
    assert flin.main(["quota", "--repo", str(repo), "--active", "250", "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "blocked"
