#!/usr/bin/env python3
"""Tests para factory_linear_events.py (eventos, salud sin promedios y cuota fail-closed)."""

from __future__ import annotations

from pathlib import Path
import sys

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import factory_linear_config as lcfg  # noqa: E402
import factory_linear_events as levents  # noqa: E402
import factory_linear_outbox as lob  # noqa: E402


def _cfg(**kwargs) -> lcfg.LinearFactoryConfig:
    defaults = {"provider": "dual", "team_keys": ("AEC",)}
    defaults.update(kwargs)
    return lcfg.LinearFactoryConfig(**defaults)


def test_pr_opened_plans_transition_link_and_redacted_comment() -> None:
    ctx = levents.EventContext(
        sha="abcdef1234567890",
        pr_url="https://git.example.test/org/repo/pull/42",
        ci_url="https://ci.example.test/build/9",
    )
    plan = levents.plan_event(lcfg.EV_PR_OPENED, ["AEC-7"], ctx, _cfg())
    kinds = [op.kind for op in plan.ops]
    assert kinds == [lob.K_TRANSITION, lob.K_LINK, lob.K_COMMENT]
    comment = plan.ops[-1].payload["body"]
    assert "<!-- aecb-factory:pr_opened:abcdef123456 -->" in comment
    assert "https://git.example.test/org/repo/pull/42" in comment


def test_deploy_gate_failed_bug_creation_respects_fail_closed_and_quota() -> None:
    report = {
        "environment": "sandbox",
        "ok": False,
        "failed_required": 1,
        "results": [
            {"card_id": "health", "required": True, "ok": False, "reason": "HTTP 500"},
            {"card_id": "tips", "required": False, "ok": False, "reason": "HTTP 503"},
        ],
    }
    ctx_no_active = levents.EventContext(sha="11223344", environment="sandbox", gate_report=report)
    plan_closed = levents.plan_event(lcfg.EV_GATE_FAILED, ["AEC-9"], ctx_no_active, _cfg(create_bug_issues=True))
    assert not any(op.kind == lob.K_CREATE_ISSUE for op in plan_closed.ops)
    assert any("fail-closed" in w for w in plan_closed.warnings)

    ctx_active = levents.EventContext(sha="11223344", environment="sandbox", gate_report=report, active_issues=250)
    plan_blocked = levents.plan_event(
        lcfg.EV_GATE_FAILED, ["AEC-9"], ctx_active, _cfg(create_bug_issues=True),
        quota_fn=lambda n: (n < 250, "Cuota agotada"),
    )
    assert not any(op.kind == lob.K_CREATE_ISSUE for op in plan_blocked.ops)
    assert any("Cuota agotada" in w for w in plan_blocked.warnings)

    ctx_ok = levents.EventContext(sha="11223344", environment="sandbox", gate_report=report, active_issues=12)
    plan_ok = levents.plan_event(
        lcfg.EV_GATE_FAILED, ["AEC-9"], ctx_ok, _cfg(create_bug_issues=True),
        quota_fn=lambda n: (n < 250, "OK"),
    )
    created = [op for op in plan_ok.ops if op.kind == lob.K_CREATE_ISSUE]
    assert len(created) == 1
    assert "health" in created[0].payload["title"]
    assert created[0].payload["priority"] == 1


def test_project_health_no_averaging_and_release_project_update() -> None:
    assert levents.project_health({"ok": True, "failed_required": 0, "results": [{"ok": True}]}) == levents.HEALTH_ON
    assert levents.project_health({"ok": True, "failed_required": 0, "results": [{"ok": False, "required": False}]}) == levents.HEALTH_RISK
    assert levents.project_health({"ok": False, "failed_required": 1, "results": [{"ok": False, "required": True}]}) == levents.HEALTH_OFF

    ctx = levents.EventContext(sha="deadbeef", tag="v2026.12.30.1", url="https://git.example.test/releases/v2026.12.30.1")
    plan = levents.plan_event(lcfg.EV_RELEASED, ["AEC-1"], ctx, _cfg(project_id="proj-uuid"))
    assert any(op.kind == lob.K_PROJECT_UPDATE for op in plan.ops)
    assert any(op.kind == lob.K_TRANSITION and op.payload.get("type") == "completed" for op in plan.ops)


def test_llm_audit_failed_never_leaks_untrusted_text() -> None:
    report = {
        "ok": False,
        "untrusted": True,
        "findings": [
            {"rule": "SECRET_LEAK", "line": 3, "detail": "lin_api_secret123456"},
            {"rule": "MISSING_CITATION", "line": 8, "detail": "sin cita"},
        ],
    }
    plan = levents.plan_event(lcfg.EV_AUDIT_FAILED, ["AEC-3"], levents.EventContext(audit_report=report), _cfg())
    comment = next(op.payload["body"] for op in plan.ops if op.kind == lob.K_COMMENT)
    assert "lin_api_secret123456" not in comment
    assert "`SECRET_LEAK`: 1" in comment
    assert "`MISSING_CITATION`: 1" in comment
