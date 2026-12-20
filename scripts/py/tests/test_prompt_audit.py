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


def test_detects_dynamic_data_in_markdown_static_prefix(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    (repo / "AGENTS.md").write_text(
        "# Rules\n\n"
        "Current date: 2026-12-20T08:00:00Z\n"
        "Branch: $(git rev-parse --abbrev-ref HEAD)\n"
        "Template: {{timestamp}}\n"
        "tokens_used: 1234\n",
        encoding="utf-8",
    )
    (repo / "CLAUDE.md").write_text(
        "# CLAUDE\n"
        "Active branch: ${CURRENT_BRANCH}\n",
        encoding="utf-8",
    )
    findings = [f for f in pa.audit_repo(repo) if f.family == pa.FAM_CACHE_HYGIENE]
    assert len(findings) == 5
    assert all(f.severity == pa.SEV_HIGH for f in findings)
    assert all("<system-reminder>" in f.message for f in findings)
    assert {f.path for f in findings} == {"AGENTS.md", "CLAUDE.md"}


def test_exempts_system_reminder_and_contextual_suffix_and_late_lines(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    padding = "\n".join(f"- rule {i}" for i in range(32))
    (repo / "AGENTS.md").write_text(
        "# Rules\n"
        "<system-reminder>Timestamp: 2026-12-20T08:00:00Z</system-reminder>\n"
        "<system-reminder>\n"
        "Branch: $(git branch --show-current)\n"
        "</system-reminder>\n"
        "## 2. Dynamic Task Lifecycle (Contextual Suffix)\n"
        "Updated: 2026-12-20\n"
        "tokens_used: 99\n",
        encoding="utf-8",
    )
    (repo / "CLAUDE.md").write_text(
        f"# CLAUDE\n{padding}\n2026-12-20\n",
        encoding="utf-8",
    )
    findings = [f for f in pa.audit_repo(repo) if f.family == pa.FAM_CACHE_HYGIENE]
    assert findings == []


def test_detects_dynamic_data_in_inline_prefix_even_with_trailing_reminder(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    (repo / "AGENTS.md").write_text(
        "Header {{timestamp}} <system-reminder>ok</system-reminder>\n",
        encoding="utf-8",
    )
    findings = [f for f in pa.audit_repo(repo) if f.family == pa.FAM_CACHE_HYGIENE]
    assert len(findings) == 1
    assert "{{timestamp}}" in findings[0].message


def test_detects_dynamic_data_in_session_start_rules_static_prefix(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    hook = repo / "aecb-cc" / "scripts" / "hooks" / "session_start_rules.py"
    hook.parent.mkdir(parents=True)
    hook.write_text(
        '"""Docstring with 2026-12-20 ignored."""\n'
        '# Comment with datetime.now() ignored\n'
        'HEADER = f"Rules {datetime.now()}"\n'
        'def backlog_brief(cwd):\n'
        '    return f"2026-12-20"\n'
        'def build_response(extra=""):\n'
        '    parts = ["git branch --show-current"]\n'
        '    if extra:\n'
        '        parts.append(f"<system-reminder>{extra}</system-reminder>")\n'
        '    return parts\n',
        encoding="utf-8",
    )
    findings = [f for f in pa.audit_repo(repo) if f.family == pa.FAM_CACHE_HYGIENE]
    assert [f.line for f in findings] == [3, 7]
    assert all(f.path == "aecb-cc/scripts/hooks/session_start_rules.py" for f in findings)
    assert all("<system-reminder>" in f.message for f in findings)


def test_session_start_rules_wraps_dynamic_extra_in_system_reminder(tmp_path: Path) -> None:
    hooks_dir = Path(__file__).resolve().parents[3] / "aecb-cc" / "scripts" / "hooks"
    if str(hooks_dir) not in sys.path:
        sys.path.insert(0, str(hooks_dir))
    import session_start_rules as ssr  # noqa: E402

    rules = tmp_path / "AGENTS.md"
    rules.write_text("# Static Rules\n- keep cached\n", encoding="utf-8")
    out = ssr.build_response(rules, extra="Backlog: 1 pendiente")
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert ctx.startswith(f"{ssr.HEADER}:\n\n# Static Rules")
    assert "<system-reminder>\nBacklog: 1 pendiente\n</system-reminder>" in ctx
    assert ssr.wrap_system_reminder("") == ""
    wrapped = "<system-reminder>\nya envuelto\n</system-reminder>"
    assert ssr.wrap_system_reminder(wrapped) == wrapped


def test_warns_when_bulk_search_agent_uses_non_lightweight_model(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    (repo / "agents" / "repo-explorer.md").write_text(
        "---\n"
        "name: repo-explorer\n"
        'description: "Fast repository search and bulk-read helper."\n'
        "model: inherit\n"
        "tools: Read, Grep, Glob\n"
        "effort: low\n"
        "---\n\n"
        "Searches files quickly.\n",
        encoding="utf-8",
    )
    (repo / "agents" / "doc-scout.md").write_text(
        "---\n"
        "name: doc-scout\n"
        'description: "Subagente de lectura masiva y búsqueda en documentación."\n'
        "tools: Read, Grep, Glob\n"
        "---\n\n"
        "Reads docs.\n",
        encoding="utf-8",
    )
    (repo / "agents" / "heavy-lookup.md").write_text(
        "---\n"
        "name: heavy-lookup\n"
        'description: "API lookup helper."\n'
        'model: "opus"\n'
        "---\n",
        encoding="utf-8",
    )
    findings = [f for f in pa.audit_repo(repo) if f.family == pa.FAM_SUBAGENT_MODEL]
    assert len(findings) == 3
    assert all(f.severity == pa.SEV_MEDIUM for f in findings)
    assert {f.path for f in findings} == {
        "agents/repo-explorer.md",
        "agents/doc-scout.md",
        "agents/heavy-lookup.md",
    }
    assert any("inherit" in f.message for f in findings)
    assert any("omitido" in f.message for f in findings)
    assert any("opus" in f.message for f in findings)
    # Non-blocking warning: --check must still pass with 0 HIGH findings
    assert pa.main(["--repo", str(repo), "--check"]) == 0


def test_subagent_model_rule_exempts_lightweight_and_non_search_agents(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    (repo / "agents" / "code-explorer.md").write_text(
        "---\n"
        "name: code-explorer\n"
        'description: "Explores codebase paths."\n'
        "model: flash\n"
        "---\n",
        encoding="utf-8",
    )
    (repo / "agents" / "docs-lookup.md").write_text(
        "---\n"
        "name: docs-lookup\n"
        'description: "Looks up docs."\n'
        "model: haiku\n"
        "---\n",
        encoding="utf-8",
    )
    (repo / "agents" / "architect.md").write_text(
        "---\n"
        "name: architect\n"
        'description: "Read-only software architect for system design and ADRs."\n'
        "model: inherit\n"
        "---\n",
        encoding="utf-8",
    )
    (repo / "agents" / "README.md").write_text("# Agents\n", encoding="utf-8")
    findings = [f for f in pa.audit_repo(repo) if f.family == pa.FAM_SUBAGENT_MODEL]
    assert findings == []
