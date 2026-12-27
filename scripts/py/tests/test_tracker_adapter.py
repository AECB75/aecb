#!/usr/bin/env python3
"""Pruebas unitarias TDD para tracker_adapter.py e integración aditiva Linear ($0)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_SCRIPTS_DIR = _REPO_ROOT / "scripts" / "py"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import backlog  # noqa: E402
import backlog_store as bs  # noqa: E402
import bookmarks  # noqa: E402
import complete_task_pr as ctp  # noqa: E402
import tracker_adapter as ta  # noqa: E402


def _make_repo(tmp_path: Path, aecb_cfg: dict | None = None) -> Path:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    if aecb_cfg is not None:
        gov = repo / ".governance"
        gov.mkdir(parents=True, exist_ok=True)
        (gov / "aecb.json").write_text(json.dumps(aecb_cfg), encoding="utf-8")
    return repo


def test_resolve_tracker_config_defaults(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    cfg = ta.resolve_tracker_config(repo, environ={})
    assert cfg.provider == "github"
    assert cfg.cost == "free"
    assert cfg.linear_issue_cap == 250
    assert cfg.linear_warn_at == 200
    assert cfg.linear_auto_archive_done is True
    assert cfg.linear_team_key == ""


def test_resolve_tracker_config_overrides_and_invalid(tmp_path: Path) -> None:
    repo = _make_repo(
        tmp_path,
        {"tracker": {"provider": "dual", "linear": {"team_key": "ENG"}}},
    )
    cfg = ta.resolve_tracker_config(repo, environ={})
    assert cfg.provider == "dual"
    assert cfg.linear_team_key == "ENG"

    repo_lin = _make_repo(tmp_path / "lin", {"tracker": {"provider": "linear"}})
    assert ta.resolve_tracker_config(repo_lin, environ={}).provider == "linear"

    bad = _make_repo(tmp_path / "bad", {"tracker": {"provider": "jira"}})
    with pytest.raises(ValueError, match="provider"):
        ta.resolve_tracker_config(bad, environ={})


@pytest.mark.parametrize("good", ["ENG-12", "AECB-1", "AB12-999"])
def test_validate_linear_id_accepts_valid(good: str) -> None:
    assert ta.validate_linear_id(good) == good


@pytest.mark.parametrize("bad", ["", "eng-12", "123", "ENG-0", "ENG-1; rm -rf /", "A-1"])
def test_validate_linear_id_rejects_invalid(bad: str) -> None:
    with pytest.raises(ValueError):
        ta.validate_linear_id(bad)


def test_evaluate_linear_quota_and_can_create(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    cfg = ta.resolve_tracker_config(repo, environ={})

    ok_status = ta.evaluate_linear_quota(199)
    assert ok_status.status == "ok"
    assert ok_status.allowed is True
    assert ta.can_create_linear_issue(199, cfg)[0] is True

    warn_status = ta.evaluate_linear_quota(200)
    assert warn_status.status == "warn"
    assert warn_status.allowed is True
    assert ta.can_create_linear_issue(249, cfg)[0] is True

    blocked_status = ta.evaluate_linear_quota(250)
    assert blocked_status.status == "blocked"
    assert blocked_status.allowed is False
    allowed, reason = ta.can_create_linear_issue(250, cfg)
    assert allowed is False
    assert "250" in reason


def test_record_linear_sync_cursor_is_idempotent(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    items = [
        {"id": "ENG-1", "updatedAt": "2026-12-27T01:00:00Z"},
        {"id": "ENG-2", "updatedAt": "2026-12-27T02:00:00Z"},
    ]
    first = ta.record_linear_sync_cursor(repo, items)
    assert first.changed is True
    assert first.entry.source == bookmarks.SOURCE_TRACKER_LINEAR
    second = ta.record_linear_sync_cursor(repo, items)
    assert second.changed is False


def test_format_pr_tracker_refs() -> None:
    assert ta.format_pr_tracker_refs(gh_issue=42, linear_id="ENG-7", provider="github") == ["- Closes #42"]
    assert ta.format_pr_tracker_refs(gh_issue=42, linear_id="ENG-7", provider="linear") == ["- Linear: ENG-7"]
    assert ta.format_pr_tracker_refs(gh_issue=42, linear_id="ENG-7", provider="dual") == [
        "- Closes #42",
        "- Linear: ENG-7",
    ]


def test_backlog_parses_and_adds_optional_linear_id(tmp_path: Path) -> None:
    text = (
        "# Backlog\n\n## 1. Backlog Activo\n\n"
        "- [ ] **Tarea con Linear**\n"
        "  <!-- aecb-task: id=con-linear issue=12 linear=ENG-7 -->\n"
        "- [ ] **Tarea solo GitHub**\n"
        "  <!-- aecb-task: id=solo-gh issue=15 -->\n"
    )
    parsed = bs.parse_backlog(text)
    assert parsed.find("con-linear").linear == "ENG-7"
    assert parsed.find("con-linear").issue == 12
    assert parsed.find("solo-gh").linear is None

    repo = _make_repo(tmp_path)
    assert backlog.main(["--repo", str(repo), "init"]) == 0
    assert backlog.main(["--repo", str(repo), "add", "Nueva tarea", "--id", "nueva-tarea", "--linear", "ENG-9"]) == 0
    todo_path = bs.locate_repo(repo).todo_path
    assert "linear=ENG-9" in todo_path.read_text(encoding="utf-8")
    assert backlog.main(["--repo", str(repo), "add", "Invalida", "--id", "invalida", "--linear", "bad-id"]) == 1


def test_complete_task_pr_handles_optional_linear_ref(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    active = repo / ".governance" / "active-issue.json"
    active.parent.mkdir(parents=True, exist_ok=True)
    active.write_text(json.dumps({"issue": 10, "linear": "ENG-42"}), encoding="utf-8")

    def fake_run(argv, _cwd):
        cmd = " ".join(argv)
        if "branch --show-current" in cmd:
            return 0, "feat/aecb/demo"
        return 0, ""

    plan = ctp.build_plan(repo, fake_run, title="[feat]-[aecb]: demo")
    assert plan.issue == 10
    assert plan.linear == "ENG-42"
    assert "- Closes #10" in plan.body
    assert "- Linear: ENG-42" in plan.body
    assert ctp.with_linear_ref(plan.body, "ENG-42").count("- Linear: ENG-42") == 1
    assert any("Linear:       ENG-42" in line for line in ctp.review_lines(plan))

    explicit = ctp.build_plan(repo, fake_run, title="[feat]-[aecb]: demo", options=ctp.PrOptions(linear="ENG-99"))
    assert explicit.linear == "ENG-99"


def test_cli_subcommands(tmp_path: Path, capsys) -> None:
    repo = _make_repo(tmp_path)
    assert ta.main(["status", "--repo", str(repo), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["provider"] == "github"

    assert ta.main(["check-quota", "--active", "199", "--repo", str(repo)]) == 0
    capsys.readouterr()
    assert ta.main(["check-quota", "--active", "250", "--repo", str(repo)]) == 1
    capsys.readouterr()
    assert ta.main(["validate-id", "ENG-42"]) == 0
    capsys.readouterr()
    assert ta.main(["validate-id", "bad"]) == 1
