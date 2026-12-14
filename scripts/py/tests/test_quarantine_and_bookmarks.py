#!/usr/bin/env python3
"""Tests TDD para perfiles Quarantine-then-Act, paridad y documentación (#249)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

_REPO_ROOT = Path(__file__).resolve().parents[3]
_PY_DIR = _REPO_ROOT / "scripts" / "py"
_HOOKS_DIR = _REPO_ROOT / "aecb-cc" / "scripts" / "hooks"
for _p in (_PY_DIR, _HOOKS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import doc_templates as dt  # noqa: E402
import harness_registry as hr  # noqa: E402
import prompt_audit as pa  # noqa: E402
import session_start_rules as ssr  # noqa: E402
import sync_harness as sh  # noqa: E402
import workflow_skeleton as ws  # noqa: E402
import workspace_audit as wa  # noqa: E402


QUARANTINE_AGENT_PATHS = (
    _REPO_ROOT / "agents" / "quarantine-reader.md",
    _REPO_ROOT / "aecb-secdev" / "agents" / "secdev-quarantine-reader.md",
)


def test_quarantine_agents_exist_and_declare_strict_tool_isolation() -> None:
    for agent_path in QUARANTINE_AGENT_PATHS:
        assert agent_path.is_file(), f"Falta subagente en cuarentena: {agent_path}"
        content = agent_path.read_text(encoding="utf-8")
        fm = wa.read_frontmatter(content)
        assert fm, f"{agent_path.name} sin frontmatter"
        _chars, issues = wa.check_agent(agent_path.name, fm)
        assert issues == [], f"Violaciones en {agent_path.name}: {issues}"

        tools_val = wa.frontmatter_field(fm, "tools") or ""
        disallowed_val = wa.frontmatter_field(fm, "disallowedTools") or ""
        tool_tokens = {t.strip().lower() for t in tools_val.split(",") if t.strip()}
        assert tool_tokens == {"read", "grep", "glob"}, agent_path.name
        for forbidden in ("write", "edit", "bash"):
            assert forbidden in disallowed_val.lower(), f"{agent_path.name} debe declarar disallowedTools con {forbidden}"

        assert "untrusted" in content.lower()
        assert pa.audit_file(agent_path, _REPO_ROOT) == []


def test_workspace_audit_enforces_quarantine_tool_isolation_without_false_positive() -> None:
    good_fm = (
        'name: quarantine-reader\n'
        'description: "Read-only quarantined reader."\n'
        "tools: Read, Grep, Glob\n"
        "disallowedTools: Write, Edit, MultiEdit, Bash, PowerShell, write_file, edit_file\n"
        "model: flash\n"
    )
    assert wa.check_agent("quarantine-reader.md", good_fm)[1] == []

    bad_shell_fm = (
        'name: quarantine-reader\n'
        'description: "Read-only quarantined reader."\n'
        "tools: Read, Grep, Bash\n"
        "model: flash\n"
    )
    assert wa.check_agent("quarantine-reader.md", bad_shell_fm)[1]

    bad_write_fm = (
        'name: secdev-quarantine-reader\n'
        'description: "Read-only quarantined reader."\n'
        "tools: Read, Write\n"
        "model: flash\n"
    )
    assert wa.check_agent("secdev-quarantine-reader.md", bad_write_fm)[1]

    missing_tools_fm = (
        'name: quarantine-reader\n'
        'description: "Read-only quarantined reader."\n'
        "model: flash\n"
    )
    assert wa.check_agent("quarantine-reader.md", missing_tools_fm)[1]


def test_quarantine_agents_in_own_workflows_and_sync_profiles() -> None:
    assert "agents/quarantine-reader" in ws.OWN_WORKFLOWS
    assert "aecb-secdev/agents/secdev-quarantine-reader" in ws.OWN_WORKFLOWS
    assert ws.audit(_REPO_ROOT) == []

    sync_sh = (_REPO_ROOT / "scripts" / "sh" / "aecb-sync.sh").read_text(encoding="utf-8")
    sync_ps1 = (_REPO_ROOT / "scripts" / "ps1" / "aecb-sync.ps1").read_text(encoding="utf-8")
    assert "quarantine-reader.md" in sync_sh
    assert "quarantine-reader.md" in sync_ps1
    assert "bookmarks.py" in sh.MIRRORED_PY_MODULES


def test_harnesses_and_secdev_manifests_declare_quarantine_and_bookmarks() -> None:
    reg = json.loads((_REPO_ROOT / "harnesses.json").read_text(encoding="utf-8"))
    assert "quarantine_reader" in reg["capabilities"]
    assert "atomic_bookmarks" in reg["capabilities"]
    assert "quarantine_reader" in reg["addons"]["aecb-secdev"]["capabilities"]
    assert hr.check(_REPO_ROOT) == []

    for rel in ("aecb-secdev/plugin.json", "aecb-secdev/.claude-plugin/plugin.json"):
        data = json.loads((_REPO_ROOT / rel).read_text(encoding="utf-8"))
        assert "quarantine" in data.get("description", "").lower(), rel


def test_docs_and_rules_cover_quarantine_and_bookmarks_within_caps() -> None:
    rules_path = _REPO_ROOT / "rules" / "AGENTS.md"
    rules_text = rules_path.read_text(encoding="utf-8")
    assert "Quarantine-then-Act" in rules_text
    assert "bookmarks.py" in rules_text
    assert len(rules_text.encode("utf-8")) <= 12 * 1024
    condensed = ssr.build_response(rules_path)["hookSpecificOutput"]["additionalContext"]
    assert len(condensed.encode("utf-8")) <= 2048
    assert pa.audit_file(rules_path, _REPO_ROOT) == []

    appsec_skill = _REPO_ROOT / "aecb-secdev" / "skills" / "secdev-appsec-controls" / "SKILL.md"
    skill_text = appsec_skill.read_text(encoding="utf-8")
    assert "Quarantine-then-Act" in skill_text
    assert "secdev-quarantine-reader" in skill_text
    assert "bookmarks.py" in skill_text
    assert (_REPO_ROOT / "aecb-secdev" / "skills" / "secdev-appsec-controls" / "references" / "quarantine-then-act.md").is_file()

    for name in (
        "REQ_aecb_quarantine_and_bookmarks.md",
        "PLAN_aecb_quarantine_and_bookmarks.md",
        "DOCS_aecb_quarantine_and_bookmarks.md",
    ):
        doc_path = _REPO_ROOT / "doc" / "06-backlog" / "plans" / name
        assert doc_path.is_file(), name
        assert dt.check_template(doc_path.read_text(encoding="utf-8")) == [], name
