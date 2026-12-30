"""Regression tests for Eje 1 (aecb-factory split), Eje 2 (official specs), and Eje 3 (Agy/gemma4 capture)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

_REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_REPO_ROOT / "scripts" / "py"))
sys.path.insert(0, str(_REPO_ROOT / "aecb-factory" / "scripts" / "py"))

import audit_plugin_parity as parity  # noqa: E402
import harness_audit as ha  # noqa: E402
import harness_registry as hr  # noqa: E402
import prompt_audit as pa  # noqa: E402
import self_improve as si  # noqa: E402
import self_improve_capture as sic  # noqa: E402


def test_factory_split_core_assets_and_plugin_trees() -> None:
    assert "aecb-factory/" in parity.PLUGIN_TREES
    assert "StopFailure" in parity.HOOK_ASYMMETRY_EVENTS
    assert "Interrupt" in parity.HOOK_ASYMMETRY_EVENTS
    assert hr.factory_scripts_dir(repo_root=_REPO_ROOT) == (_REPO_ROOT / "aecb-factory" / "scripts" / "py").resolve()
    assert (_REPO_ROOT / "aecb-factory" / "rules" / "WORKFLOW_RULES.md").is_file()
    for skill in (
        "engineering-lifecycle", "tdd-workflow", "verification-loop", "sonarqube-quality-gate",
        "search-first", "shared-backlog", "todo-lifecycle", "agent-worktrees", "git-workflow",
        "conventional-commit-review", "docs-governance", "stitch-loop", "pr-steward",
    ):
        assert (_REPO_ROOT / "aecb-factory" / "skills" / skill / "SKILL.md").is_file()
        assert not (_REPO_ROOT / "skills" / skill).exists()


def test_agy_plugin_json_declares_official_schema() -> None:
    data = json.loads((_REPO_ROOT / "aecb-agy" / "plugin.json").read_text(encoding="utf-8"))
    assert data["$schema"] == "https://antigravity.google/schemas/v1/plugin.json"


def test_harness_audit_flags_sandbox_credentials_none_and_memory_bloat(tmp_path: Path) -> None:
    claude_dir = tmp_path / ".claude"
    claude_dir.mkdir()
    (claude_dir / "settings.json").write_text(
        json.dumps({"sandbox": {"credentials": {"preset": "none"}}}),
        encoding="utf-8",
    )
    (claude_dir / "MEMORY.md").write_text("line\n" * 205, encoding="utf-8")
    findings = ha.audit_harness(tmp_path)["findings"]
    checks = {f["check"] for f in findings}
    assert "sandbox_credentials_disabled" in checks
    assert "memory_md_budget" in checks


def test_prompt_audit_flags_bloated_claude_md(tmp_path: Path) -> None:
    claude_md = tmp_path / "CLAUDE.md"
    claude_md.write_text("word " * 700, encoding="utf-8")
    findings = pa.audit_repo(tmp_path, path_arg=claude_md)
    assert any(f.family == pa.FAM_CLAUDE_MD_BLOAT for f in findings)


def test_extract_transcript_signals_supports_agy_format(tmp_path: Path) -> None:
    tx = tmp_path / "transcript.jsonl"
    rows = [
        {"tool_calls": [{"name": "run_command", "args": {"CommandLine": "pytest -q"}}]},
        {"error": "Authorization Bearer supersecretvalue12345 failed"},
        {"output": "Command exited with code 1\nAssertionError"},
    ]
    tx.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    cmds, errs = sic.extract_transcript_signals(str(tx))
    assert cmds == ["pytest -q"]
    assert len(errs) == 2
    assert "supersecretvalue12345" not in errs[0]


def test_extract_gemma_log_signals_and_cli_ingest(tmp_path: Path) -> None:
    log_dir = tmp_path / "log"
    log_dir.mkdir()
    entries = [
        {"status": "pending", "prompt_tokens": 100, "response_tokens": 20, "tokens_per_s": 120.0},
        {"status": "pending", "prompt_tokens": 200, "response_tokens": 40, "tokens_per_s": 140.0},
        {"status": "partial", "prompt_tokens": 150, "response_tokens": 30, "tokens_per_s": 130.0},
        {"status": "wrong", "prompt_tokens": 150, "response_tokens": 30, "tokens_per_s": 110.0},
    ]
    (log_dir / "index.jsonl").write_text("\n".join(json.dumps(e) for e in entries), encoding="utf-8")
    stats = sic.extract_gemma_log_signals(log_dir)
    assert stats["total"] == 4
    assert stats["pending"] == 2
    assert stats["response_tokens"] == 120
    assert stats["missing_model"] == 4
    assert any("gemma4-pending-backlog" in s for s in stats["signals"])
    assert any("gemma4-missing-model" in s for s in stats["signals"])
    assert any("gemma4-low-ok-rate" in s for s in stats["signals"])

    rc = si.main(["--repo-root", str(tmp_path), "--ingest-gemma-log", str(log_dir), "--dry-run", "--json"])
    assert rc == 0


def test_archive_completed_work_rule_parity() -> None:
    core_rules = (_REPO_ROOT / "rules" / "AGENTS.md").read_text(encoding="utf-8")
    cc_rules = (_REPO_ROOT / "aecb-cc" / "rules" / "AGENTS.md").read_text(encoding="utf-8")
    wf_rules = (_REPO_ROOT / "aecb-factory" / "rules" / "WORKFLOW_RULES.md").read_text(encoding="utf-8")
    todo_skill = (_REPO_ROOT / "aecb-factory" / "skills" / "todo-lifecycle" / "SKILL.md").read_text(encoding="utf-8")
    harnesses = json.loads((_REPO_ROOT / "harnesses.json").read_text(encoding="utf-8"))

    for text in (core_rules, cc_rules):
        assert "Archive Completed Work" in text
        assert "archived" in text
    assert "ConversationService/UpdateConversation" in wf_rules
    assert "ConversationService/UpdateConversation" in todo_skill
    assert "session_archival" in harnesses["asymmetries"]["claude"]
