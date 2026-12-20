#!/usr/bin/env python3
"""Unit tests for the 4 ported Python stdlib skill scripts (RF-05, CA-05)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SKILLS_DIR = REPO_ROOT / "skills"


def _load_script_module(rel_dir: str, module_name: str):
    target = str(SKILLS_DIR / rel_dir / "scripts")
    if target not in sys.path:
        sys.path.insert(0, target)
    return __import__(module_name)


rwc = _load_script_module("council-multi-model", "review_with_codex")
ce = _load_script_module("frontend-design-direction", "check_evidence")
ld = _load_script_module("story-lifecycle", "ledger")
ot = _load_script_module("terminal-opener", "open_terminal")


def test_no_js_scripts_remain_in_skills_or_extras() -> None:
    assert list(SKILLS_DIR.rglob("*.js")) == []
    extras = REPO_ROOT / "aecb-cc" / "packs" / "extras" / "skills"
    if extras.is_dir():
        assert list(extras.rglob("*.js")) == []


# --------------------------------------------------------------------------- review_with_codex

def test_codex_parse_args_and_labels() -> None:
    with pytest.raises(rwc.UsageError):
        rwc.parse_args(["--host-provider", "anthropic"])
    with pytest.raises(rwc.UsageError):
        rwc.parse_args(["--consent-to-openai", "--host-provider", "other"])
    with pytest.raises(rwc.UsageError):
        rwc.parse_args(["--consent-to-openai", "--host-provider", "anthropic", "--timeout-seconds", "5"])
    opts = rwc.parse_args(["--consent-to-openai", "--host-provider", "anthropic", "--timeout-seconds", "30"])
    assert opts.consent is True and opts.timeout_s == 30
    assert rwc.provider_label("anthropic") == "cross-provider external critique"
    assert rwc.provider_label("openai") == "same-provider external critique"
    assert rwc.provider_label("unknown") == "provider relationship unverified"
    assert rwc.main(["--help"]) == 0


def test_codex_build_args_and_env() -> None:
    args = rwc.build_codex_args("/tmp/dir", "/tmp/dir/out.txt")
    for feat in rwc.REQUIRED_TOOLLESS_FEATURES:
        assert "--disable" in args and feat in args
    assert "read-only" in args
    env = rwc.build_environment({"PATH": "/usr/bin", "SECRET_TOKEN": "nope", "HOME": "/home/u"})
    assert env == {"PATH": "/usr/bin", "HOME": "/home/u"}


def test_codex_verify_and_run_review() -> None:
    features_out = "\n".join(f"{f} stable true" for f in rwc.REQUIRED_TOOLLESS_FEATURES)

    def fake_runner(argv, _cwd, _env, _timeout, _stdin):
        if argv[1] == "--version":
            return subprocess.CompletedProcess(argv, 0, f"codex-cli {rwc.SUPPORTED_CODEX_VERSION}\n", "")
        if argv[1:3] == ["features", "list"]:
            return subprocess.CompletedProcess(argv, 0, features_out, "")
        out_idx = argv.index("--output-last-message") + 1
        Path(argv[out_idx]).write_text("Critique body", encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, "", "")

    opts = rwc.ReviewOptions(consent=True, host_provider="anthropic", timeout_s=30)
    result = rwc.run_review("review packet", opts, runner=fake_runner, env={"PATH": "/bin"})
    assert result == "cross-provider external critique\nCritique body"

    with pytest.raises(rwc.ReviewError, match="empty"):
        rwc.run_review("   ", opts, runner=fake_runner, env={})
    with pytest.raises(rwc.ReviewError, match="exceeds"):
        rwc.run_review("x" * (rwc.MAX_PROMPT_BYTES + 1), opts, runner=fake_runner, env={})


def test_codex_verify_rejects_wrong_version() -> None:
    def bad_runner(argv, *_args):
        return subprocess.CompletedProcess(argv, 0, "codex-cli 0.0.1\n", "")

    with pytest.raises(rwc.ReviewError, match="unsupported Codex version"):
        rwc.verify_toolless_support(runner=bad_runner, env={})


# --------------------------------------------------------------------------- check_evidence

def _valid_report() -> dict:
    return {
        "contract": "design-contract.md",
        "targetViewports": ["390x844", "1440 x 900"],
        "accessibility": {"status": "pass", "evidence": "Keyboard tab order OK"},
        "responsive": {"status": "pass", "evidence": "No horizontal overflow"},
        "contentStates": {
            "loading": {"status": "pass", "evidence": "Skeleton rendered"},
            "empty": {"status": "pass", "evidence": "CTA visible"},
            "error": {"status": "pass", "evidence": "Retry button works"},
            "partial": {"status": "not-applicable", "reason": "Single atomic payload"},
            "success": {"status": "pass", "evidence": "Toast shown"},
            "permission": {"status": "not-applicable", "reason": "Public view"},
        },
        "renderedEvidence": [
            {"viewport": "390x844", "artifact": "mobile.png", "observation": "Fits cleanly"},
            {"viewport": "1440x900", "artifact": "desktop.png", "observation": "Balanced grid"},
        ],
    }


def test_check_evidence_valid_and_errors(tmp_path: Path) -> None:
    report = _valid_report()
    assert ce.check_evidence(report) == []
    (tmp_path / "mobile.png").write_bytes(b"png")
    (tmp_path / "desktop.png").write_bytes(b"png")
    report_path = tmp_path / "report.json"
    report_path.write_text(json.dumps(report), encoding="utf-8")
    assert ce.main([str(report_path)]) == 0

    bad = dict(report)
    bad["renderedEvidence"] = [{"viewport": "390x844", "artifact": "../escape.png", "observation": "x"}]
    report_path.write_text(json.dumps(bad), encoding="utf-8")
    assert ce.main([str(report_path)]) == 1
    assert ce.check_evidence("not-an-object") == ["report must be an object"]


# --------------------------------------------------------------------------- ledger

def test_ledger_full_lifecycle(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert ld.main(["init", "--root", str(tmp_path)]) == 0
    capsys.readouterr()
    epic_md = (
        "# Epic: Demo\n\n**Slug:** demo\n**Status:** ready\n**Created:** 2026-12-20\n\n"
        "## Stories\n\n<!-- Derived from story files -->\n| ID | Title | Status |\n| --- | --- | --- |\n"
    )
    sprint_md = (
        "# Sprint 1\n\n**Start:** 2026-12-20\n**End:** 2026-12-27\n**Goal:** Ship\n\n"
        "## Stories\n\n<!-- Derived from story files -->\n| ID | Title | Points | Status |\n| --- | --- | --- | --- |\n\n"
        "## Total Points: 0\n"
    )
    batch1 = tmp_path / "b1.json"
    batch1.write_text(json.dumps({"create": {"epics/demo.md": epic_md, "sprints/sprint-1.md": sprint_md}}), encoding="utf-8")
    assert ld.main(["apply", "--root", str(tmp_path), "--input", str(batch1)]) == 0
    capsys.readouterr()

    assert ld.main(["allocate", "--root", str(tmp_path), "--epic", "demo", "--count", "1"]) == 0
    ids = json.loads(capsys.readouterr().out)["ids"]
    assert ids == ["demo-1"]

    story_todo = (
        "# Story: First\n\n**ID:** demo-1\n**Epic:** demo\n**Sprint:** 1\n**Status:** todo\n**Points:** 3\n"
    )
    batch2 = tmp_path / "b2.json"
    batch2.write_text(json.dumps({"create": {"demo-1.md": story_todo}}), encoding="utf-8")
    assert ld.main(["apply", "--root", str(tmp_path), "--input", str(batch2)]) == 0
    capsys.readouterr()

    assert "| demo-1 | First | todo |" in (tmp_path / ".stories" / "epics" / "demo.md").read_text(encoding="utf-8")
    assert "## Total Points: 3" in (tmp_path / ".stories" / "sprints" / "sprint-1.md").read_text(encoding="utf-8")

    # Skipping status todo -> done must fail
    story_done = story_todo.replace("**Status:** todo", "**Status:** done")
    batch_bad = tmp_path / "bad.json"
    batch_bad.write_text(json.dumps({"update": {"demo-1.md": story_done}}), encoding="utf-8")
    assert ld.main(["apply", "--root", str(tmp_path), "--input", str(batch_bad)]) != 0
    capsys.readouterr()

    assert ld.main(["status", "--root", str(tmp_path)]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["recoveryPending"] is False and len(status["stories"]) == 1

    # Symlink escape rejected
    with pytest.raises(ld.LedgerError):
        ld.resolve_ledger_path(tmp_path / ".stories", "../secret.md")


# --------------------------------------------------------------------------- open_terminal

def test_open_terminal_parse_plan_and_launch() -> None:
    opts = ot.parse_args(["--cwd", "/tmp", "--json", "--", "ssh", "host"], env={})
    plan = ot.build_launch_plan(opts)
    assert plan["ok"] is True and plan["command"] == "wezterm" and plan["dryRun"] is True
    assert plan["args"][:4] == ["cli", "spawn", "--new-window", "--cwd"]

    with pytest.raises(ValueError, match="interpolated shell"):
        ot.parse_args(["--cwd", "/tmp", "--", "echo hi; rm -rf /"], env={})
    with pytest.raises(ValueError, match="mutually exclusive"):
        ot.parse_args(["--launch", "--dry-run", "--cwd", "/tmp", "--", "ls"], env={})

    unsupported = ot.build_launch_plan(ot.parse_args(["--terminal", "other", "--cwd", "/tmp", "--detect"], env={}))
    assert unsupported["ok"] is False and unsupported["reason"] == "unsupported-terminal"

    spawned: list = []

    def fake_run(argv, _cwd=None):
        if argv == ["wezterm", "--version"]:
            return subprocess.CompletedProcess(argv, 0, "wezterm 20260101\n", "")
        return subprocess.CompletedProcess(argv, 1, "", "no mux")

    res = ot.launch(plan, runner=fake_run, popen=lambda argv, cwd: spawned.append((argv, cwd)))
    assert res["strategy"] == "detached-fallback" and len(spawned) == 1
    assert "Mux launch failed" in ot.format_launch_result(plan, res, json_output=False)
