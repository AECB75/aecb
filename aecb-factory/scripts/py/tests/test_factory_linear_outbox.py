#!/usr/bin/env python3
"""Tests para factory_linear_outbox.py (idempotencia, persistencia atómica y plan MCP)."""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import factory_linear_outbox as lob  # noqa: E402


def test_make_op_is_deterministic_and_validates_kind() -> None:
    op1 = lob.make_op(lob.K_COMMENT, "AEC-1", "pr_opened", {"body": "hola"})
    op2 = lob.make_op(lob.K_COMMENT, "AEC-1", "pr_opened", {"body": "hola"})
    op3 = lob.make_op(lob.K_COMMENT, "AEC-1", "pr_opened", {"body": "hola"}, salt="abc")
    assert op1.op_id == op2.op_id
    assert op1.op_id != op3.op_id
    with pytest.raises(ValueError):
        lob.make_op("invalid_kind", "AEC-1", "pr_opened", {})


def test_outbox_enqueue_dedup_save_reload_and_ack(tmp_path: Path) -> None:
    box = lob.Outbox.open(tmp_path, ".agents/factory-linear-outbox.json")
    op1 = lob.make_op(lob.K_TRANSITION, "AEC-1", "pr_opened", {"name": "In Review", "type": "started"})
    op2 = lob.make_op(lob.K_LINK, "AEC-1", "pr_opened", {"url": "https://example.test/pr/1", "title": "PR"})
    assert box.enqueue([op1, op1, op2]) == 2
    box.save()

    reloaded = lob.Outbox.open(tmp_path, ".agents/factory-linear-outbox.json")
    assert len(reloaded.pending()) == 2
    assert reloaded.ack([op1.op_id]) == 1
    assert reloaded.ack([op1.op_id]) == 0
    reloaded.save()

    again = lob.Outbox.open(tmp_path, ".agents/factory-linear-outbox.json")
    assert [op.op_id for op in again.pending()] == [op2.op_id]
    assert again.enqueue([op1]) == 0


def test_to_mcp_covers_all_operation_kinds() -> None:
    samples = [
        lob.make_op(lob.K_TRANSITION, "AEC-1", "pr_opened", {"name": "In Review", "type": "started"}),
        lob.make_op(lob.K_COMMENT, "AEC-1", "pr_opened", {"body": "ok"}),
        lob.make_op(lob.K_LABEL_ADD, "AEC-1", "ci_failed", {"label": "factory:ci-failed"}),
        lob.make_op(lob.K_LABEL_REMOVE, "AEC-1", "ci_passed", {"label": "factory:ci-failed"}),
        lob.make_op(lob.K_LINK, "AEC-1", "pr_opened", {"url": "https://example.test/pr/1", "title": "PR"}),
        lob.make_op(lob.K_CREATE_ISSUE, "AEC-1", "deploy_gate_failed", {"title": "Bug", "description": "x", "team_key": "AEC", "priority": 1}),
        lob.make_op(lob.K_PROJECT_UPDATE, "", "released", {"project_id": "p-1", "body": "v1", "health": "onTrack"}),
    ]
    tools = [lob.to_mcp(op)["call"]["tool"] for op in samples]
    assert tools == ["UpdateIssue", "PostComment", "UpdateIssue", "UpdateIssue", "UpdateIssue", "CreateIssue", "CreateProjectUpdate"]
    assert lob.to_mcp(samples[-1])["resolve"] == []
    assert lob.to_mcp(samples[0])["resolve"][0]["tool"] == "RetrieveEntities"
