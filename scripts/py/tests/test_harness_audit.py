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


def test_warns_missing_subagent_depth_isolation_and_memory_without_blocking(tmp_path: Path) -> None:
    repo = _write_clean_fixture(tmp_path)
    (repo / "agents" / "builder.md").write_text(
        "---\nname: builder\ntools: Read, Write, Edit, Bash\neffort: medium\n---\n",
        encoding="utf-8",
    )
    report = ha.audit_harness(repo)
    by_check = {f["check"]: f["severity"] for f in report["findings"]}
    assert report["high"] == 0
    assert report["low"] >= 3
    assert by_check["missing_subagent_depth_limit"] == "LOW"
    assert by_check["mutating_agent_without_worktree_isolation"] == "LOW"
    assert by_check["missing_agent_project_memory"] == "LOW"
    assert ha.main(["--repo", str(repo), "--check"]) == 0


def test_accepts_valid_depth_isolation_memory_and_sparse_paths(tmp_path: Path) -> None:
    repo = _write_clean_fixture(tmp_path)
    (repo / ".claude").mkdir(parents=True)
    (repo / ".claude" / "settings.json").write_text(
        json.dumps({
            "env": {"CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH": "2"},
            "worktree": {"sparsePaths": ["scripts/py", "doc"], "baseRef": "fresh"},
        }),
        encoding="utf-8",
    )
    (repo / "agents" / "builder.md").write_text(
        "---\nname: builder\ntools: Read, Write, Edit\nisolation: worktree\nmemory: project\n---\n",
        encoding="utf-8",
    )
    report = ha.audit_harness(repo)
    assert report["total"] == 0
    assert report["high"] == 0
    assert report["medium"] == 0
    assert report["low"] == 0


def test_accepts_max_depth_in_aecb_json_and_governance_sparse_paths(tmp_path: Path) -> None:
    repo = _write_clean_fixture(tmp_path)
    (repo / ".governance").mkdir(parents=True)
    (repo / ".governance" / "aecb.json").write_text(
        json.dumps({"subagents": {"max_depth": 2}}),
        encoding="utf-8",
    )
    (repo / ".governance" / "agent-worktrees.json").write_text(
        json.dumps({"sparsePaths": ["src"]}),
        encoding="utf-8",
    )
    (repo / "agents" / "builder.md").write_text(
        "---\nname: builder\ntools: Write\nisolation: worktree\nmemory: project\n---\n",
        encoding="utf-8",
    )
    report = ha.audit_harness(repo)
    assert report["total"] == 0


def test_warns_invalid_depth_isolation_memory_and_worktree_config(tmp_path: Path) -> None:
    repo = _write_clean_fixture(tmp_path)
    (repo / ".claude").mkdir(parents=True)
    (repo / ".claude" / "settings.json").write_text(
        json.dumps({
            "env": {"CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH": "0"},
            "worktree": {"sparsePaths": ["../escape", "/abs/path", ""], "baseRef": "develop"},
        }),
        encoding="utf-8",
    )
    (repo / "agents" / "weird.md").write_text(
        "---\nname: weird\ntools: Read, Write\nisolation: container\nmemory: global\n---\n",
        encoding="utf-8",
    )
    report = ha.audit_harness(repo)
    checks = {f["check"]: f["severity"] for f in report["findings"]}
    assert report["high"] == 0
    assert report["medium"] >= 4
    assert checks["invalid_subagent_depth"] == "MEDIUM"
    assert checks["invalid_worktree_sparse_paths"] == "MEDIUM"
    assert checks["invalid_worktree_base_ref"] == "MEDIUM"
    assert checks["invalid_agent_isolation"] == "MEDIUM"
    assert checks["invalid_agent_memory"] == "MEDIUM"
    assert ha.main(["--repo", str(repo), "--check"]) == 0


def test_warns_excessive_subagent_depth_and_missing_sparse_paths(tmp_path: Path) -> None:
    repo = _write_clean_fixture(tmp_path)
    (repo / ".claude").mkdir(parents=True)
    (repo / ".claude" / "settings.json").write_text(
        json.dumps({
            "env": {"CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH": "9"},
            "worktree": {},
        }),
        encoding="utf-8",
    )
    report = ha.audit_harness(repo)
    checks = {f["check"]: f["severity"] for f in report["findings"]}
    assert report["high"] == 0
    assert checks["excessive_subagent_depth"] == "MEDIUM"
    assert checks["worktree_sparse_paths_advisory"] == "LOW"


def test_read_only_agent_with_disallowed_write_skips_isolation_warning(tmp_path: Path) -> None:
    repo = _write_clean_fixture(tmp_path)
    (repo / "agents" / "reader.md").write_text(
        "---\nname: reader\ntools: Read, Grep, Glob\ndisallowedTools: Write, Edit\n---\n",
        encoding="utf-8",
    )
    report = ha.audit_harness(repo)
    assert not any(f["check"] == "mutating_agent_without_worktree_isolation" for f in report["findings"])
    assert report["high"] == 0

