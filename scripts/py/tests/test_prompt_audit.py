"""Tests TDD de RF-05 / CA-04 para scripts/py/prompt_audit.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SCRIPTS_PY = Path(__file__).resolve().parents[1]
if str(SCRIPTS_PY) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_PY))

import prompt_audit as pa  # noqa: E402


def _make_repo(tmp_path: Path) -> Path:
    (tmp_path / "rules").mkdir(parents=True)
    (tmp_path / "skills" / "demo-skill").mkdir(parents=True)
    (tmp_path / "agents").mkdir(parents=True)
    (tmp_path / "aecb-cc" / "commands").mkdir(parents=True)
    return tmp_path


def test_detects_all_five_defect_families(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    (repo / "AGENTS.md").write_text("You MUST always be thorough when reviewing.\n", encoding="utf-8")
    (repo / "rules" / "r.md").write_text("Use <brainstorm> and think step by step.\n", encoding="utf-8")
    (repo / "agents" / "rev.md").write_text("Must delegate every check to a subagent.\n", encoding="utf-8")
    (repo / "skills" / "demo-skill" / "SKILL.md").write_text(
        "Run node scripts/claw.js or /prp-pr or bash ~/.claude/skills/ghost/scripts/run.sh\n",
        encoding="utf-8",
    )
    (repo / "aecb-cc" / "commands" / "prp-commit.md").write_text(
        'Write a single-line commit message: git commit -m "<type>: msg"\n',
        encoding="utf-8",
    )

    findings = pa.audit_repo(repo)
    families = {f.family for f in findings}
    assert pa.FAM_BOOSTER in families
    assert pa.FAM_SCAFFOLD in families
    assert pa.FAM_DELEGATION in families
    assert pa.FAM_REF in families
    assert pa.FAM_CONTRA in families
    assert pa.main(["--repo", str(repo), "--check"]) == 1


def test_syntactic_exemptions_prevent_false_positives(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    (repo / "skills" / "demo-skill" / "SKILL.md").write_text(
        "### CRITICAL\n"
        "> [!IMPORTANT]\n"
        "> Quoted policy: \"CRITICAL issues fail CI.\"\n"
        "- [CRITICAL-1] Remote code execution\n"
        "| CRITICAL | Blocker |\n"
        "CRITICAL: Unauthenticated endpoint\n"
        "- **Approve**: No CRITICAL or HIGH issues\n"
        "PASS: Clean PR\n"
        "FAIL: Broken test\n"
        "Example: `MUST` is a legacy booster.\n"
        "```markdown\n"
        "You MUST ALWAYS think step by step in <brainstorm>.\n"
        "```\n",
        encoding="utf-8",
    )
    findings = pa.audit_repo(repo)
    assert findings == []
    assert pa.main(["--repo", str(repo), "--check"]) == 0


def test_broken_ref_inside_code_fence_still_flagged_and_existing_skill_script_ok(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    real_script = repo / "skills" / "demo-skill" / "scripts" / "ok.sh"
    real_script.parent.mkdir(parents=True)
    real_script.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")

    (repo / "skills" / "demo-skill" / "SKILL.md").write_text(
        "```bash\n"
        "bash ~/.claude/skills/demo-skill/scripts/ok.sh\n"
        "node scripts/setup-package-manager.js --detect\n"
        "```\n",
        encoding="utf-8",
    )
    findings = pa.audit_repo(repo)
    assert len(findings) == 1
    assert findings[0].family == pa.FAM_REF
    assert "setup-package-manager.js" in findings[0].excerpt


def test_cli_path_json_and_fix_yes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _make_repo(tmp_path)
    target = repo / "aecb-cc" / "commands" / "plan.md"
    target.write_text("Next run /prp-pr after <brainstorm>.\n", encoding="utf-8")

    rc = pa.main(["--repo", str(repo), "--path", str(target), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["total"] == 2

    rc_fix = pa.main(["--repo", str(repo), "--path", str(target), "--fix", "--yes", "--json"])
    assert rc_fix == 0
    fix_payload = json.loads(capsys.readouterr().out)
    assert fix_payload["files_fixed"] == 1
    assert fix_payload["total"] == 0
    assert "/pr" in target.read_text(encoding="utf-8")
