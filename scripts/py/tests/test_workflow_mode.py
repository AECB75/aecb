#!/usr/bin/env python3
"""Modos de operación auto/manual (#175): resolución, guardarraíl PreToolUse, fase 4 y automejora."""

from __future__ import annotations

import io
import json
from pathlib import Path
import sys
from unittest.mock import patch

import pytest

_PY = Path(__file__).resolve().parent.parent
if str(_PY) not in sys.path:
    sys.path.insert(0, str(_PY))

import complete_task_pr as ctp  # noqa: E402
import hook_mode_guard as guard  # noqa: E402
import hook_pretool  # noqa: E402
import self_improve  # noqa: E402
import workflow_mode as wm  # noqa: E402
from test_complete_task_pr import FakeRunner, TITLE  # noqa: E402


def _layers(tmp_path: Path, project: object = None, env: object = None) -> dict[str, str]:
    repo = tmp_path / "repo"
    (repo / ".governance").mkdir(parents=True, exist_ok=True)
    if project is not None:
        (repo / ".governance" / "aecb.json").write_text(json.dumps({"workflow": {"mode": project}}), encoding="utf-8")
    env_dir = tmp_path / "env"
    (env_dir / "aecb").mkdir(parents=True, exist_ok=True)
    if env is not None:
        (env_dir / "aecb" / "env.json").write_text(json.dumps({"workflow": {"mode": env}}), encoding="utf-8")
    return {"AECB_ENV_DIR": str(env_dir)}


# --- resolución -----------------------------------------------------------------


def test_default_is_manual(tmp_path: Path) -> None:
    assert wm.resolve(tmp_path / "repo", _layers(tmp_path)) == wm.MODE_MANUAL


@pytest.mark.parametrize(("project", "env", "var", "expected"), [
    (None, "auto", None, "auto"),
    (None, None, "auto", "auto"),
    ("auto", None, None, "manual"),
    ("manual", "auto", None, "manual"),
    ("manual", None, "auto", "manual"),
    (None, "rara", None, "manual"),
])
def test_project_layer_can_only_harden(tmp_path: Path, project, env, var, expected) -> None:
    environ = _layers(tmp_path, project, env)
    if var:
        environ[wm.ENV_VAR] = var
    assert wm.resolve(tmp_path / "repo", environ) == expected


# --- guardarraíl PreToolUse ---------------------------------------------------------


@pytest.mark.parametrize("command", [
    "git commit -m x", "git -C repo commit -am x", "git push origin HEAD", "gh pr create --fill",
    "gh pr merge 7 --squash", "gh api -X PUT repos/o/r/pulls/7/merge", "git reset --hard HEAD~1",
    "git push --force origin x", "git branch -D x", "rm -rf build", "git clean -fdx",
])
def test_manual_mode_asks_before_each_action(command: str) -> None:
    decision = guard.decide(command, wm.MODE_MANUAL)
    assert decision is not None and decision[0] == guard.ASK


@pytest.mark.parametrize("command", ["git commit -m x", "git push origin HEAD", "gh pr create --fill"])
def test_auto_mode_lets_publish_steps_through(command: str) -> None:
    assert guard.decide(command, wm.MODE_AUTO) is None


@pytest.mark.parametrize("command", ["gh pr merge 7", "git reset --hard", "git push -f origin x", "rm -r dist"])
def test_auto_mode_still_asks_for_merges_outside_gate_and_destructive(command: str) -> None:
    decision = guard.decide(command, wm.MODE_AUTO)
    assert decision is not None and decision[0] == guard.ASK


@pytest.mark.parametrize("command", ["git status", "git log --oneline", "ls -la", "echo 'git commit'", "pytest -q"])
def test_read_only_commands_pass(command: str) -> None:
    assert guard.decide(command, wm.MODE_MANUAL) is None


def test_pretool_renders_ask_for_both_harnesses(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("AECB_ENV_DIR", str(tmp_path / "env"))
    monkeypatch.delenv(wm.ENV_VAR, raising=False)
    monkeypatch.chdir(tmp_path)
    claude = {"tool_name": "Bash", "tool_input": {"command": "git push origin HEAD"}, "cwd": str(tmp_path)}
    decision = hook_pretool.decide(claude, "", "claude", "claude", ["mode"])
    assert decision is not None and decision[0] == "ask"
    agy = {"toolCall": {"name": "run_command", "args": {"CommandLine": "git push origin HEAD"}}}
    decision = hook_pretool.decide(agy, "", "agy", "agy", ["mode"])
    assert decision is not None and decision[0] == "force_ask"


def test_deny_from_safety_still_wins(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("AECB_ENV_DIR", str(tmp_path / "env"))
    payload = {"tool_name": "Bash", "tool_input": {"command": "git push origin HEAD:bad-branch"}, "cwd": str(tmp_path)}
    decision = hook_pretool.decide(payload, "", "claude", "claude")
    assert decision is not None and decision[0] == "deny"


# --- fase 4 ---------------------------------------------------------------------------


def test_auto_mode_merges_when_gate_is_green(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.setenv(wm.ENV_VAR, wm.MODE_AUTO)
    run = FakeRunner(dirty=" M a.py")
    args = ctp.parse_args(["--repo", str(tmp_path), "--title", TITLE])
    assert ctp.run_phase(args, run, run, ask=lambda _q: pytest.fail("auto no pregunta")) == 0
    assert run.ran("gh", "pr", "merge", "7", "--squash", "--delete-branch")
    assert "modo auto" in capsys.readouterr().out


def test_auto_mode_never_merges_without_gate(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv(wm.ENV_VAR, wm.MODE_AUTO)
    run = FakeRunner()
    assert ctp.run_phase(ctp.parse_args(["--repo", str(tmp_path), "--title", TITLE, "--skip-gate"]), run, run) == 0
    assert not run.ran("gh", "pr", "merge")
    run = FakeRunner(dirty=" M a.py", fail=("ci_local.py",))
    with pytest.raises(ctp.PhaseError, match="gate"):
        ctp.run_phase(ctp.parse_args(["--repo", str(tmp_path), "--title", TITLE]), run, run)
    assert not run.ran("gh", "pr", "merge") and not run.ran("git", "commit")


def test_manual_mode_keeps_confirmation_and_no_merge(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv(wm.ENV_VAR, wm.MODE_MANUAL)
    run = FakeRunner()
    args = ctp.parse_args(["--repo", str(tmp_path), "--title", TITLE])
    assert ctp.run_phase(args, run, run, ask=lambda _q: "n") == 0
    assert not run.ran("git", "push")


# --- automejora -------------------------------------------------------------------------


def test_auto_mode_counts_as_confirmation_for_promote(tmp_path: Path, monkeypatch) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    data = tmp_path / "data"
    for _ in range(2):
        self_improve.record_observation(repo_root=repo, pattern_id="pre-pr-tests", trigger="Pre-PR verification",
                                        learning="Run pytest before every PR.", domain="workflow", plugin_data_dir=data)
    argv = ["--repo-root", str(repo), "--plugin-data", str(data), "--promote", "pre-pr-tests", "--tier", "script",
            "--json"]
    monkeypatch.setenv(wm.ENV_VAR, wm.MODE_MANUAL)
    with patch.object(sys, "stdout", io.StringIO()) as out:
        self_improve.main(argv)
    assert json.loads(out.getvalue())["status"] == self_improve.STATUS_PENDING_CONFIRMATION
    monkeypatch.setenv(wm.ENV_VAR, wm.MODE_AUTO)
    with patch.object(sys, "stdout", io.StringIO()) as out:
        self_improve.main(argv)
    assert json.loads(out.getvalue())["status"] == self_improve.STATUS_PROMOTED


def test_doctor_warns_when_project_asks_for_auto(tmp_path: Path) -> None:
    import aecb_config  # noqa: PLC0415

    environ = _layers(tmp_path, project="auto")
    status, message, _ = aecb_config.doctor_findings(tmp_path / "repo", environ)
    assert status == aecb_config.STATUS_WARN and "workflow.mode=auto" in message
