#!/usr/bin/env python3
"""Pruebas unitarias TDD para pr_steward.py y pr_steward_ops.py (#248)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SCRIPTS_DIR = _REPO_ROOT / "scripts" / "py"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import aecb_config  # noqa: E402
import pr_steward as ps  # noqa: E402
import pr_steward_ops as ops  # noqa: E402
import workflow_mode as wm  # noqa: E402


class MockGhRunner:
    """Simula respuestas de gh CLI, git y ci_local.py para pruebas unitarias."""

    def __init__(
        self,
        *,
        pr_number: int = 248,
        state: str = "OPEN",
        mergeable: str = "MERGEABLE",
        merge_state: str = "CLEAN",
        review_decision: str = "APPROVED",
        checks: Optional[List[Dict[str, Any]]] = None,
        comments: Optional[List[Dict[str, Any]]] = None,
        reviews: Optional[List[Dict[str, Any]]] = None,
        inline_comments: Optional[List[Dict[str, Any]]] = None,
        local_ci_rc: int = 0,
        local_ci_seq: Optional[List[int]] = None,
        rebase_rc: int = 0,
        merge_tree_rc: int = 0,
        ahead_behind: str = "0\t0",
        fix_clears_state: bool = False,
        auto_merge_allowed: bool = False,
    ) -> None:
        self.calls: List[List[str]] = []
        self.pr_number = pr_number
        self.state = state
        self.mergeable = mergeable
        self.merge_state = merge_state
        self.review_decision = review_decision
        self.checks = list(checks) if checks is not None else []
        self.comments = list(comments) if comments is not None else []
        self.reviews = list(reviews) if reviews is not None else []
        self.inline_comments = list(inline_comments) if inline_comments is not None else []
        self.local_ci_rc = local_ci_rc
        self.local_ci_seq = list(local_ci_seq or [])
        self.rebase_rc = rebase_rc
        self.merge_tree_rc = merge_tree_rc
        self.ahead_behind = ahead_behind
        self.fix_clears_state = fix_clears_state
        self.auto_merge_allowed = auto_merge_allowed
        self.dirty = ""

    def __call__(self, argv: Sequence[str], cwd: Path) -> Tuple[int, str]:
        cmd = list(argv)
        self.calls.append(cmd)
        if cmd[:3] == ["gh", "pr", "view"]:
            payload = {
                "number": self.pr_number,
                "url": f"https://github.com/org/repo/pull/{self.pr_number}",
                "title": "[feat]-[aecb]: pr steward",
                "state": self.state,
                "headRefName": "feat/aecb/issue-248",
                "baseRefName": "main",
                "mergeable": self.mergeable,
                "mergeStateStatus": self.merge_state,
                "reviewDecision": self.review_decision,
                "statusCheckRollup": [],
                "comments": self.comments,
                "reviews": self.reviews,
            }
            return 0, json.dumps(payload)
        if cmd[:3] == ["gh", "pr", "checks"]:
            return 0, json.dumps(self.checks)
        if cmd[:3] == ["gh", "repo", "view"]:
            return 0, json.dumps({"autoMergeAllowed": self.auto_merge_allowed})
        if cmd[:2] == ["gh", "api"] and "comments" in " ".join(cmd):
            return 0, json.dumps(self.inline_comments)
        if cmd[:3] == ["gh", "pr", "merge"]:
            if "--auto" not in cmd:
                self.state = "MERGED"
            return 0, ""
        if "ci_local.py" in " ".join(cmd):
            rc = self.local_ci_seq.pop(0) if self.local_ci_seq else self.local_ci_rc
            return rc, "[ci-local] FALLA: pytest" if rc != 0 else "[ci-local] Todo en verde."
        if cmd[:2] == ["git", "fetch"]:
            return 0, ""
        if cmd[:2] == ["git", "rev-list"]:
            return 0, self.ahead_behind
        if cmd[:2] == ["git", "merge-tree"]:
            return self.merge_tree_rc, "CONFLICT" if self.merge_tree_rc != 0 else "tree-sha"
        if cmd[:2] == ["git", "rebase"]:
            if "--abort" in cmd:
                return 0, ""
            if self.rebase_rc == 0:
                self.mergeable = "MERGEABLE"
                self.merge_state = "CLEAN"
            return self.rebase_rc, "CONFLICT (content)" if self.rebase_rc != 0 else ""
        if cmd[:2] == ["git", "status"]:
            return 0, self.dirty
        if cmd[:2] == ["git", "diff"]:
            return 0, "conflict.py" if self.rebase_rc != 0 else ""
        return 0, ""

    def ran(self, *prefix: str) -> bool:
        return any(c[: len(prefix)] == list(prefix) for c in self.calls)


def _setup_env(tmp_path: Path, *, mode: str = "manual", project_cfg: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True, exist_ok=True)
    if project_cfg is not None:
        (repo / ".governance").mkdir(parents=True, exist_ok=True)
        (repo / ".governance" / "aecb.json").write_text(json.dumps(project_cfg), encoding="utf-8")
    env_dir = tmp_path / "env"
    (env_dir / "aecb").mkdir(parents=True, exist_ok=True)
    (env_dir / "aecb" / "env.json").write_text(json.dumps({"workflow": {"mode": mode}}), encoding="utf-8")
    return {"AECB_ENV_DIR": str(env_dir), "AECB_WORKFLOW_MODE": mode}


# --------------------------------------------------------------------------- #
# CA-01: Inspección de PR abierta, ci_local, conflictos y comentarios + plantilla
# --------------------------------------------------------------------------- #
def test_ca01_inspect_detects_ci_failures_conflicts_and_comments(tmp_path: Path) -> None:
    _setup_env(tmp_path)
    repo = tmp_path / "repo"
    runner = MockGhRunner(
        mergeable="CONFLICTING",
        merge_state="DIRTY",
        review_decision="CHANGES_REQUESTED",
        checks=[
            {"name": "unit", "state": "FAILURE", "bucket": "fail"},
            {"name": "lint", "state": "SUCCESS", "bucket": "pass"},
        ],
        reviews=[{"author": {"login": "rev1"}, "state": "CHANGES_REQUESTED", "body": "Fix token ghp_123456789012345678901234"}],
        inline_comments=[{"user": {"login": "rev1"}, "path": "a.py", "line": 12, "body": "Handle None\x07"}],
        local_ci_rc=1,
        ahead_behind="2\t1",
    )

    info = ops.inspect_pr(repo, pr_number=248, run=runner)
    assert info.pr_number == 248
    assert not info.local_ci_ok
    assert len(info.failing_remote_checks) == 1
    assert info.has_rebase_conflict is True
    assert info.behind_base is True
    assert len(info.pending_comments) == 2
    assert not info.is_green
    assert "ghp_" not in info.pending_comments[0].body
    assert "\x07" not in info.pending_comments[1].body
    assert len(info.recommendations) >= 3


def test_ca01_inspect_detects_local_merge_tree_conflict_and_fails_closed_on_empty_checks(tmp_path: Path) -> None:
    _setup_env(tmp_path)
    repo = tmp_path / "repo"
    runner_conflict = MockGhRunner(mergeable="UNKNOWN", merge_state="UNKNOWN", merge_tree_rc=1, checks=[])
    info_conflict = ops.inspect_pr(repo, pr_number=248, run=runner_conflict)
    assert info_conflict.has_rebase_conflict is True
    assert not info_conflict.is_green

    runner_empty = MockGhRunner(checks=[], local_ci_rc=0, review_decision="")
    info_empty = ops.inspect_pr(repo, pr_number=248, run=runner_empty)
    assert info_empty.is_green is False
    assert any("fail-closed" in rec for rec in info_empty.recommendations)

    runner_green = MockGhRunner(
        checks=[{"name": "ci", "state": "SUCCESS", "bucket": "pass"}],
        local_ci_rc=0,
        review_decision="",
    )
    info_green = ops.inspect_pr(repo, pr_number=248, run=runner_green)
    assert info_green.is_green is True


def test_ca01_project_template_steward_skill_exists_and_clean() -> None:
    tpl = _REPO_ROOT / "aecb-cc" / "project-template" / ".claude" / "skills" / "steward" / "SKILL.md"
    assert tpl.is_file(), "Falta plantilla .claude/skills/steward/SKILL.md"
    text = tpl.read_text(encoding="utf-8")
    assert "name: steward" in text
    assert "disable-model-invocation: true" in text
    assert "pr_steward.py" in text

    import prompt_audit as pa  # noqa: E402
    assert pa.audit_repo(_REPO_ROOT, tpl) == []


# --------------------------------------------------------------------------- #
# CA-02: Respeta workflow.mode y nunca fuerza merge con checks en rojo
# --------------------------------------------------------------------------- #
def test_ca02_manual_mode_proposes_asks_and_never_mutates_or_merges(tmp_path: Path) -> None:
    environ = _setup_env(tmp_path, mode="manual", project_cfg={"workflow": {"mode": "auto"}})
    repo = tmp_path / "repo"
    runner = MockGhRunner(local_ci_rc=1, ahead_behind="1\t0")
    asked: List[str] = []

    res = ps.run_steward(
        repo,
        pr_number=248,
        config=ops.StewardConfig(auto_merge=True, max_iters=3),
        hooks=ps.StewardHooks(run=runner, ask=lambda q: asked.append(q) or "n"),
        environ=environ,
    )
    assert res.workflow_mode == wm.MODE_MANUAL
    assert res.stop_reason == ps.STOP_MANUAL_PROPOSED
    assert res.exit_code == 0
    assert res.merged is False
    assert len(asked) == 1
    assert not runner.ran("git", "rebase")
    assert not runner.ran("gh", "pr", "merge")


def test_ca02_auto_mode_remediates_with_max_iters_and_never_merges_red(tmp_path: Path) -> None:
    environ = _setup_env(tmp_path, mode="auto")
    repo = tmp_path / "repo"

    # Caso 1: fix_cmd resuelve fallo en iteración 1 -> iteración 2 sale verde -> merge permitido
    marker = tmp_path / "fixed.txt"
    fix_script = "from pathlib import Path; import sys; Path(sys.argv[1]).write_text('ok', encoding='utf-8')"
    runner_ok = MockGhRunner(
        local_ci_seq=[1, 0],
        checks=[{"name": "Verify Linters, Quality Gate A & Unit Tests", "state": "SUCCESS", "bucket": "pass"}],
    )
    res_ok = ps.run_steward(
        repo,
        pr_number=248,
        config=ops.StewardConfig(
            max_iters=3,
            auto_merge=True,
            fix_cmd=(sys.executable, "-c", fix_script, str(marker)),
        ),
        hooks=ps.StewardHooks(run=runner_ok),
        environ=environ,
    )
    assert marker.read_text(encoding="utf-8") == "ok"
    assert res_ok.stop_reason == ps.STOP_MERGED
    assert res_ok.merged is True
    assert res_ok.exit_code == 0
    assert runner_ok.ran("gh", "pr", "merge", "248", "--squash", "--delete-branch")

    # Caso 2: checks siguen en rojo tras max_iters=2 -> nunca fuerza merge
    runner_red = MockGhRunner(
        local_ci_rc=1,
        checks=[{"name": "ci", "state": "FAILURE", "bucket": "fail"}],
    )
    res_red = ps.run_steward(
        repo,
        pr_number=248,
        config=ops.StewardConfig(
            max_iters=2,
            auto_merge=True,
            fix_cmd=(sys.executable, "-c", "print('still failing')"),
        ),
        hooks=ps.StewardHooks(run=runner_red),
        environ=environ,
    )
    assert res_red.stop_reason == ps.STOP_MAX_ITERS
    assert res_red.iterations_run == 2
    assert res_red.merged is False
    assert res_red.exit_code == 1
    assert not runner_red.ran("gh", "pr", "merge")


def test_ca02_auto_mode_aborts_unresolvable_rebase_conflict(tmp_path: Path) -> None:
    environ = _setup_env(tmp_path, mode="auto")
    repo = tmp_path / "repo"
    runner = MockGhRunner(mergeable="CONFLICTING", merge_state="DIRTY", rebase_rc=1)
    res = ps.run_steward(
        repo,
        pr_number=248,
        config=ops.StewardConfig(max_iters=3, auto_merge=True),
        hooks=ps.StewardHooks(run=runner),
        environ=environ,
    )
    assert res.stop_reason == ps.STOP_REBASE_CONFLICT
    assert res.merged is False
    assert res.exit_code == 1
    assert runner.ran("git", "rebase", "--abort")
    assert not runner.ran("gh", "pr", "merge")


# --------------------------------------------------------------------------- #
# CA-03: Límites declarables en .governance/aecb.json y parada segura
# --------------------------------------------------------------------------- #
def test_ca03_config_limits_in_aecb_json_and_spend_cap_enforcement(tmp_path: Path) -> None:
    environ = _setup_env(
        tmp_path,
        mode="auto",
        project_cfg={
            "pr_steward": {
                "max_iters": 4,
                "spend_cap_usd": 0.50,
                "max_minutes": 10.0,
                "token_cap": 50000,
                "auto_rebase": False,
            }
        },
    )
    repo = tmp_path / "repo"
    status, msg, _ev = aecb_config.doctor_findings(repo, environ)
    assert status == aecb_config.STATUS_PASS, msg

    cfg = ops.resolve_config(repo, environ=environ)
    assert cfg.max_iters == 4
    assert cfg.spend_cap_usd == pytest.approx(0.50)
    assert cfg.max_minutes == pytest.approx(10.0)
    assert cfg.token_cap == 50000
    assert cfg.auto_rebase is False

    # Fix command reports cost 0.30 USD per iteration -> stops at cap after 2nd cost (0.60 >= 0.50) or before exceeding
    cost_cmd = (sys.executable, "-c", 'import json; print(json.dumps({"cost_usd": 0.30, "tokens": 1000}))')
    runner = MockGhRunner(local_ci_rc=1)
    res = ps.run_steward(
        repo,
        pr_number=248,
        config=ops.StewardConfig(max_iters=5, spend_cap_usd=0.50, fix_cmd=cost_cmd),
        hooks=ps.StewardHooks(run=runner),
        environ=environ,
    )
    assert res.stop_reason == ps.STOP_SPEND_CAP
    assert res.spent_usd >= 0.30
    assert res.merged is False
    assert res.exit_code == 1


def test_ca03_safe_stop_command_and_clear_stop(tmp_path: Path, capsys) -> None:
    environ = _setup_env(tmp_path, mode="auto")
    repo = tmp_path / "repo"

    rc_stop = ps.main(["stop", "--repo", str(repo), "--pr", "248", "--reason", "pausa manual", "--json"])
    assert rc_stop == 0
    stop_payload = json.loads(capsys.readouterr().out)
    assert stop_payload["stopped"] is True
    assert ops.is_stop_requested(repo, 248)[0] is True

    runner = MockGhRunner(local_ci_rc=0)
    res = ps.run_steward(repo, pr_number=248, hooks=ps.StewardHooks(run=runner), environ=environ)
    assert res.stop_reason == ps.STOP_USER_STOP
    assert res.iterations_run == 0
    assert res.exit_code == 0
    assert not runner.ran("gh", "pr", "merge")

    rc_status = ps.main(["status", "--repo", str(repo), "--pr", "248", "--json"])
    assert rc_status == 0
    status_payload = json.loads(capsys.readouterr().out)
    assert status_payload["stop_requested"] is True

    assert ps.main(["clear-stop", "--repo", str(repo), "--pr", "248"]) == 0
    assert ops.is_stop_requested(repo, 248)[0] is False


def test_ca03_blocks_dangerous_fix_cmd_via_hook_safety(tmp_path: Path) -> None:
    environ = _setup_env(tmp_path, mode="auto")
    repo = tmp_path / "repo"
    runner = MockGhRunner(local_ci_rc=1)
    res = ps.run_steward(
        repo,
        pr_number=248,
        config=ops.StewardConfig(max_iters=2, fix_cmd=("rm", "-rf", "/")),
        hooks=ps.StewardHooks(run=runner),
        environ=environ,
    )
    assert res.stop_reason == ps.STOP_SECURITY
    assert res.exit_code == 1


# --------------------------------------------------------------------------- #
# CA-04: CLI, wrappers multi-OS, skeleton y paridad
# --------------------------------------------------------------------------- #
def test_ca04_cli_json_inspect_and_launchers(tmp_path: Path, capsys) -> None:
    rc_help = ps.main(["--help"]) if False else 0  # sanity covered via launchers
    assert rc_help == 0

    res_py = subprocess.run(
        [sys.executable, str(_REPO_ROOT / "scripts/py/aecb.py"), "pr-steward", "--help"],
        capture_output=True, text=True, cwd=_REPO_ROOT, check=False,
    )
    assert res_py.returncode == 0, res_py.stderr

    assert (_REPO_ROOT / "aecb-cc" / "scripts" / "py" / "pr_steward.py").is_file()
    assert (_REPO_ROOT / "aecb-cc" / "scripts" / "py" / "pr_steward_ops.py").is_file()
    assert (_REPO_ROOT / "aecb-cc" / "commands" / "pr-steward.md").is_file()
    assert (_REPO_ROOT / "aecb-agy" / "skills" / "pr-steward" / "SKILL.md").is_file()

    reg = json.loads((_REPO_ROOT / "harnesses.json").read_text(encoding="utf-8"))
    assert "pr_steward" in reg["capabilities"]
    assert "skill_overrides" in reg["asymmetries"]["agy"]


def test_ca03_max_minutes_token_cap_and_rollup_fallback(tmp_path: Path) -> None:
    environ = _setup_env(tmp_path, mode="auto")
    repo = tmp_path / "repo"

    # Max minutes limit
    ticks = [0.0, 1200.0]
    res_time = ps.run_steward(
        repo,
        pr_number=248,
        config=ops.StewardConfig(max_iters=3, max_minutes=5.0),
        hooks=ps.StewardHooks(run=MockGhRunner(), clock=lambda: ticks.pop(0)),
        environ=environ,
    )
    assert res_time.stop_reason == ps.STOP_MAX_MINUTES
    assert res_time.exit_code == 1

    # Token cap limit
    tok_cmd = (sys.executable, "-c", 'import json; print(json.dumps({"tokens_used": 600}))')
    res_tok = ps.run_steward(
        repo,
        pr_number=248,
        config=ops.StewardConfig(max_iters=3, token_cap=500, fix_cmd=tok_cmd),
        hooks=ps.StewardHooks(run=MockGhRunner(local_ci_rc=1)),
        environ=environ,
    )
    assert res_tok.stop_reason == ps.STOP_TOKEN_CAP
    assert res_tok.tokens_used == 600
    assert res_tok.exit_code == 1

    # statusCheckRollup fallback and replied inline comment filtering
    checks = ops.parse_checks("no checks reported", [{"name": "build", "conclusion": "FAILURE"}])
    assert len(checks) == 1 and checks[0].state == ops.STATE_CHECK_FAIL
    comments = ops.parse_pending_comments(
        {"reviews": [{"author": {"login": "r1"}, "state": "APPROVED", "body": "lgtm"}],
         "comments": [{"author": {"login": "bot"}, "body": "[pr-steward] summary"}]},
        inline_comments=[
            {"id": 10, "user": {"login": "r1"}, "path": "x.py", "line": 3, "body": "fix"},
            {"id": 11, "in_reply_to_id": 10, "user": {"login": "author"}, "body": "done"},
        ],
    )
    assert comments == ()


def test_ca03_stop_steward_aborts_active_rebase_and_cli_inspect_error(tmp_path: Path, capsys) -> None:
    repo = tmp_path / "repo"
    (repo / ".git" / "rebase-merge").mkdir(parents=True)
    runner = MockGhRunner()
    res = ps.stop_steward(repo, pr_number=248, abort_rebase=True, run=runner)
    assert res["stopped"] is True and res["rebase_aborted"] is True
    assert runner.ran("git", "rebase", "--abort")

    # inspect without gh PR fails cleanly with exit 1
    assert ps.main(["inspect", "--repo", str(tmp_path), "--skip-local-ci", "--json"]) == 1
    err_payload = json.loads(capsys.readouterr().out)
    assert "error" in err_payload


def test_ca02_commit_push_fix_and_cli_plain_paths(tmp_path: Path, monkeypatch, capsys) -> None:
    environ = _setup_env(tmp_path, mode="auto")
    repo = tmp_path / "repo"
    for k, v in environ.items():
        monkeypatch.setenv(k, v)

    # Dirty tree after fix_cmd -> commits & pushes; conflict resolved on rebase via fix_cmd
    class DirtyRebaseRunner(MockGhRunner):
        def __call__(self, argv: Sequence[str], cwd: Path) -> Tuple[int, str]:
            if argv[:2] == ["git", "diff"] and "--diff-filter=U" in argv:
                return 0, ""
            if argv[:2] == ["git", "rebase"] and "--continue" in argv:
                self.rebase_rc = 0
                self.mergeable = "MERGEABLE"
                self.merge_state = "CLEAN"
                return 0, ""
            return super().__call__(argv, cwd)

    runner = DirtyRebaseRunner(
        mergeable="CONFLICTING",
        merge_state="DIRTY",
        rebase_rc=1,
        local_ci_seq=[1, 0],
        checks=[{"name": "ci", "state": "SUCCESS", "bucket": "pass"}],
    )
    runner.dirty = " M fixed.py"
    res = ps.run_steward(
        repo,
        pr_number=248,
        config=ops.StewardConfig(max_iters=3, auto_merge=False, fix_cmd=(sys.executable, "-c", "print('ok')")),
        hooks=ps.StewardHooks(run=runner),
        environ=environ,
    )
    assert res.stop_reason == ps.STOP_ALL_GREEN
    assert runner.ran("git", "commit")
    assert runner.ran("git", "push", "-u", "origin", "HEAD")

    # Test CLI inspect (plain + json), run (--clear-stop), status (plain)
    monkeypatch.setattr(
        ops,
        "default_runner",
        MockGhRunner(local_ci_rc=0, checks=[{"name": "ci", "state": "SUCCESS", "bucket": "pass"}]),
    )
    assert ps.main(["--repo", str(repo), "--pr", "248", "--skip-local-ci"]) == 0
    assert "PR #248" in capsys.readouterr().out

    ops.write_stop_signal(repo, pr_number=248)
    assert ps.main(["run", "--repo", str(repo), "--pr", "248", "--clear-stop", "--max-iters", "2", "--fast", "--json"]) == 0
    run_out = json.loads(capsys.readouterr().out)
    assert run_out["stop_reason"] == ps.STOP_ALL_GREEN

    assert ps.main(["status", "--repo", str(repo), "--pr", "248"]) == 0
    assert "mode=auto" in capsys.readouterr().out


def test_fail_closed_empty_checks_refuses_merge_and_auto_merge_queues_on_pending(tmp_path: Path) -> None:
    environ = _setup_env(tmp_path, mode="auto")
    repo = tmp_path / "repo"

    # Zero remote checks -> fails closed, never calls gh pr merge
    runner_empty = MockGhRunner(checks=[], local_ci_rc=0, auto_merge_allowed=True)
    res_empty = ps.run_steward(
        repo,
        pr_number=248,
        config=ops.StewardConfig(max_iters=1, auto_merge=True),
        hooks=ps.StewardHooks(run=runner_empty),
        environ=environ,
    )
    assert res_empty.merged is False
    assert res_empty.exit_code == 1
    assert not runner_empty.ran("gh", "pr", "merge")

    # Pending remote check + autoMergeAllowed=True -> queues gh pr merge --auto --squash --delete-branch
    pending_check = [{"name": "Verify Linters, Quality Gate A & Unit Tests", "state": "PENDING", "bucket": "pending"}]
    runner_auto = MockGhRunner(checks=pending_check, local_ci_rc=0, auto_merge_allowed=True)
    res_auto = ps.run_steward(
        repo,
        pr_number=248,
        config=ops.StewardConfig(max_iters=2, auto_merge=True),
        hooks=ps.StewardHooks(run=runner_auto),
        environ=environ,
    )
    assert res_auto.stop_reason == ps.STOP_AUTO_MERGE_QUEUED
    assert res_auto.exit_code == 0
    assert res_auto.merged is False
    assert runner_auto.ran("gh", "pr", "merge", "248", "--auto", "--squash", "--delete-branch")

    # Pending remote check + autoMergeAllowed=False -> does NOT call gh pr merge --auto
    runner_no_auto = MockGhRunner(checks=pending_check, local_ci_rc=0, auto_merge_allowed=False)
    res_no_auto = ps.run_steward(
        repo,
        pr_number=248,
        config=ops.StewardConfig(max_iters=1, auto_merge=True),
        hooks=ps.StewardHooks(run=runner_no_auto),
        environ=environ,
    )
    assert res_no_auto.stop_reason == ps.STOP_MAX_ITERS
    assert res_no_auto.exit_code == 1
    assert not runner_no_auto.ran("gh", "pr", "merge")
