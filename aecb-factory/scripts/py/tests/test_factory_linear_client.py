#!/usr/bin/env python3
"""Tests para factory_linear_client.py (cliente GraphQL headless 100 % offline)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import factory_linear_client as lclient  # noqa: E402
import factory_linear_outbox as lob  # noqa: E402


def _mock_transport(calls: list[dict[str, Any]], fail_first: int = 0):
    state = {"n": 0}

    def _run(_url: str, _headers: dict[str, str], body: bytes, _timeout: float) -> tuple[int, str]:
        state["n"] += 1
        if state["n"] <= fail_first:
            return 429, "rate limited"
        req = json.loads(body.decode("utf-8"))
        calls.append(req)
        q = req["query"]
        if "query($id: String!)" in q:
            return 200, json.dumps({
                "data": {
                    "issue": {
                        "id": "uuid-issue-1",
                        "identifier": "AEC-1",
                        "team": {
                            "id": "uuid-team-1",
                            "key": "AEC",
                            "states": {"nodes": [
                                {"id": "st-prog", "name": "In Progress", "type": "started"},
                                {"id": "st-done", "name": "Done", "type": "completed"},
                            ]},
                            "labels": {"nodes": [{"id": "lbl-1", "name": "factory:ci-failed"}]},
                        },
                        "labels": {"nodes": []},
                    }
                }
            })
        if "query($key: String!)" in q:
            return 200, json.dumps({"data": {"teams": {"nodes": [{"id": "uuid-team-1", "key": "AEC"}]}}})
        if "issueUpdate" in q:
            return 200, json.dumps({"data": {"issueUpdate": {"success": True}}})
        if "commentCreate" in q:
            return 200, json.dumps({"data": {"commentCreate": {"success": True}}})
        if "attachmentLinkURL" in q:
            return 200, json.dumps({"data": {"attachmentLinkURL": {"success": True}}})
        if "issueCreate" in q:
            return 200, json.dumps({"data": {"issueCreate": {"success": True, "issue": {"identifier": "AEC-2"}}}})
        if "projectUpdateCreate" in q:
            return 200, json.dumps({"data": {"projectUpdateCreate": {"success": True}}})
        return 400, "unexpected"

    return _run


def test_validate_api_url_and_token_bounds() -> None:
    assert lclient.validate_api_url(lclient.DEFAULT_API_URL) == lclient.DEFAULT_API_URL
    with pytest.raises(ValueError):
        lclient.validate_api_url("http://api.linear.app/graphql")
    with pytest.raises(ValueError):
        lclient.validate_api_url("https://user:pass@api.linear.app/graphql")
    with pytest.raises(ValueError):
        lclient.LinearClient("")
    with pytest.raises(ValueError):
        lclient.LinearClient("tok", timeout_s=15.0)


def test_client_applies_all_ops_and_retries_429() -> None:
    calls: list[dict[str, Any]] = []
    sleeps: list[float] = []
    client = lclient.LinearClient(
        "test-token",
        transport=_mock_transport(calls, fail_first=1),
        sleep_fn=sleeps.append,
    )
    ops = [
        lob.make_op(lob.K_TRANSITION, "AEC-1", "released", {"name": "Done", "type": "completed"}),
        lob.make_op(lob.K_COMMENT, "AEC-1", "released", {"body": "ok"}),
        lob.make_op(lob.K_LABEL_ADD, "AEC-1", "ci_failed", {"label": "factory:ci-failed"}),
        lob.make_op(lob.K_LINK, "AEC-1", "pr_opened", {"url": "https://example.test/pr/1", "title": "PR"}),
        lob.make_op(lob.K_CREATE_ISSUE, "AEC-1", "deploy_gate_failed", {"title": "Bug", "description": "d", "team_key": "AEC", "priority": 1}),
        lob.make_op(lob.K_PROJECT_UPDATE, "", "released", {"project_id": "p-1", "body": "ok", "health": "onTrack"}),
    ]
    results = [client.apply(op) for op in ops]
    assert all(r.ok for r in results), results
    assert len(sleeps) == 1
    # issue metadata se cachea: solo 1 consulta de issue para 5 operaciones sobre AEC-1
    issue_queries = [c for c in calls if "query($id: String!)" in c["query"]]
    assert len(issue_queries) == 1


def test_from_env_fails_when_missing() -> None:
    with pytest.raises(ValueError):
        lclient.from_env("LINEAR_API_KEY", environ={})
