#!/usr/bin/env python3
"""
Pruebas unitarias para audit_plugin_parity.py.
Valida la compuerta de paridad multi-harness entre Anything Everything Can Believe (aecb)
y el plugin hermano para Claude Code (aecb).
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import pytest
from unittest.mock import patch

# Asegurar import de modulos aecb
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_SCRIPTS_DIR = _REPO_ROOT / "scripts" / "py"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from audit_plugin_parity import (
    CANONICAL_ORG,
    LEGACY_ORG_TYPO,
    ParityAuditResult,
    audit_parity,
    main,
)

SKELETON = "## When to Use\n## Usage\n## Process\n## Rules\n## Parity\n\n`claude`\n"


MINI_REGISTRY = {
    "capabilities": ["pre_tool_safety"],
    "harnesses": {
        "agy": {"dir": "aecb-agy", "plugin_id": "aecb-agy", "manifest": "plugin.json", "hooks": "hooks.json",
                "implements": {"pre_tool_safety": ["hook:PreToolUse"]}},
        "claude": {"dir": "aecb-cc", "plugin_id": "aecb-cc", "manifest": ".claude-plugin/plugin.json",
                   "hooks": "hooks/hooks.json", "mirror": True, "pack_prefix": "aecb-",
                   "implements": {"pre_tool_safety": ["hook:PreToolUse"]}},
    },
}


@pytest.fixture
def mock_repo_structure(tmp_path: Path):
    """Crea una estructura mock de repositorio con paridad aecb-agy <-> aecb-cc."""
    (tmp_path / "harnesses.json").write_text(json.dumps(MINI_REGISTRY), encoding="utf-8")
    # Plugin de Antigravity: aecb-agy/
    root_plugin = tmp_path / "aecb-agy" / "plugin.json"
    root_plugin.parent.mkdir(parents=True)
    root_plugin.write_text(json.dumps({
        "name": "aecb-agy",
        "displayName": "Anything Everything Can Believe for Google Antigravity (aecb-agy)",
        "version": "4.0.0"
    }), encoding="utf-8")
    (tmp_path / "aecb-agy" / "hooks.json").write_text(json.dumps({"g": {"PreToolUse": [{"matcher": "run_command", "hooks": [
        {"type": "command", "command": "python \"${AECB_PLUGIN_ROOT}/scripts/hooks/safety_check.py\""}
    ]}]}}), encoding="utf-8")
    (tmp_path / "scripts" / "hooks").mkdir(parents=True)
    (tmp_path / "scripts" / "hooks" / "safety_check.py").write_text("# hook", encoding="utf-8")

    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    (skills_dir / "tdd-workflow").mkdir()
    (skills_dir / "tdd-workflow" / "SKILL.md").write_text("# TDD\n" + SKELETON, encoding="utf-8")

    # Claude Code plugin aecb-cc
    claude_dir = tmp_path / "aecb-cc"
    claude_plugin_dir = claude_dir / ".claude-plugin"
    claude_plugin_dir.mkdir(parents=True)
    (claude_plugin_dir / "plugin.json").write_text(json.dumps({
        "name": "aecb-cc",
        "version": "4.0.0"
    }), encoding="utf-8")

    claude_skills_dir = claude_dir / "skills"
    claude_skills_dir.mkdir(parents=True)
    (claude_skills_dir / "tdd-workflow").mkdir()
    (claude_skills_dir / "tdd-workflow" / "SKILL.md").write_text("# TDD\n" + SKELETON, encoding="utf-8")

    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "planner.md").write_text("# planner\n" + SKELETON, encoding="utf-8")
    (claude_dir / "agents").mkdir()
    (claude_dir / "agents" / "planner.md").write_text("# planner\n" + SKELETON, encoding="utf-8")

    hooks_dir = claude_dir / "hooks"
    hooks_dir.mkdir()
    (hooks_dir / "hooks.json").write_text(json.dumps({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
        {"type": "command", "command": "python \"${CLAUDE_PLUGIN_ROOT}/scripts/hooks/safety_check.py\""}
    ]}]}}), encoding="utf-8")
    (claude_dir / "scripts" / "hooks").mkdir(parents=True)
    (claude_dir / "scripts" / "hooks" / "safety_check.py").write_text("# hook", encoding="utf-8")

    return tmp_path


def test_audit_parity_success(mock_repo_structure: Path):
    result = audit_parity(mock_repo_structure)
    assert result.is_valid is True
    assert result.status == "PASS"
    assert result.root_plugin_name == "aecb-agy"
    assert result.claude_plugin_name == "aecb-cc"
    assert len(result.discrepancies) == 0


def test_audit_parity_missing_claude_dir(tmp_path: Path):
    root_plugin = tmp_path / "aecb-agy" / "plugin.json"
    root_plugin.parent.mkdir(parents=True)
    root_plugin.write_text(json.dumps({"name": "aecb-agy"}), encoding="utf-8")

    result = audit_parity(tmp_path)
    assert result.is_valid is False
    assert result.status == "FAIL"
    assert any("aecb-cc" in d.lower() or "claude" in d.lower() for d in result.discrepancies)


def test_audit_parity_wrong_root_name(mock_repo_structure: Path):
    root_plugin = mock_repo_structure / "aecb-agy" / "plugin.json"
    root_plugin.write_text(json.dumps({"name": "wrong-name"}), encoding="utf-8")

    result = audit_parity(mock_repo_structure)
    assert result.is_valid is False
    assert any("wrong-name" in d for d in result.discrepancies)


def test_audit_parity_cli_json(mock_repo_structure: Path, capsys):
    with patch("sys.argv", ["audit_plugin_parity.py", "--repo-root", str(mock_repo_structure), "--json"]):
        exit_code = main()
        assert exit_code == 0
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        assert data["status"] == "PASS"
        assert data["root_plugin_name"] == "aecb-agy"


def test_audit_parity_cli_check_only(mock_repo_structure: Path):
    with patch("sys.argv", ["audit_plugin_parity.py", "--repo-root", str(mock_repo_structure), "--check-only"]):
        exit_code = main()
        assert exit_code == 0


def test_audit_parity_missing_claude_skills_dir_fails(mock_repo_structure: Path):
    """Sin aecb-cc/skills/ Claude Code no carga skills: no debe caer en las de la raíz."""
    import shutil
    shutil.rmtree(mock_repo_structure / "aecb-cc" / "skills")
    result = audit_parity(mock_repo_structure)
    assert result.is_valid is False
    assert result.claude_skills_count == 0
    assert any("skills" in d for d in result.discrepancies)


def test_audit_parity_detects_mirror_drift(mock_repo_structure: Path):
    (mock_repo_structure / "skills" / "tdd-workflow" / "SKILL.md").write_text("# TDD v2", encoding="utf-8")
    result = audit_parity(mock_repo_structure)
    assert result.is_valid is False
    assert any("desincronizado" in d for d in result.discrepancies)


def test_audit_parity_detects_missing_hook_script(mock_repo_structure: Path):
    (mock_repo_structure / "aecb-cc" / "scripts" / "hooks" / "safety_check.py").unlink()
    result = audit_parity(mock_repo_structure)
    assert result.is_valid is False
    assert any("scripts/hooks/safety_check.py" in d for d in result.discrepancies)


def test_audit_parity_detects_missing_agy_hook_script(mock_repo_structure: Path):
    """H-13 (#122): un script borrado en hooks.json raíz bloquearía la sesión; la auditoría lo detecta."""
    (mock_repo_structure / "aecb-agy" / "hooks.json").write_text(json.dumps({"g": {"Stop": [{"matcher": "*", "hooks": [
        {"type": "command", "command": "python \"${AECB_PLUGIN_ROOT}/scripts/py/gone.py\""}
    ]}]}}), encoding="utf-8")
    result = audit_parity(mock_repo_structure)
    assert any("scripts/py/gone.py" in d and "aecb" in d for d in result.discrepancies)
    (mock_repo_structure / "scripts" / "py").mkdir(parents=True)
    (mock_repo_structure / "scripts" / "py" / "gone.py").write_text("# hook", encoding="utf-8")
    result = audit_parity(mock_repo_structure)
    assert not any("gone.py" in d for d in result.discrepancies)


def test_audit_parity_detects_version_mismatch(mock_repo_structure: Path):
    manifest = mock_repo_structure / "aecb-cc" / ".claude-plugin" / "plugin.json"
    manifest.write_text(json.dumps({"name": "aecb-cc", "version": "9.9.9"}), encoding="utf-8")
    result = audit_parity(mock_repo_structure)
    assert result.is_valid is False
    assert any("9.9.9" in d for d in result.discrepancies)


def test_audit_parity_detects_wrong_marketplace_name(mock_repo_structure: Path):
    market = mock_repo_structure / "aecb-cc" / ".claude-plugin" / "marketplace.json"
    market.write_text(json.dumps({"name": "x", "plugins": [{"name": "aecb", "source": "./"}]}), encoding="utf-8")
    result = audit_parity(mock_repo_structure)
    assert result.is_valid is False
    assert any("marketplace.json" in d for d in result.discrepancies)


def test_audit_parity_counts_agents(mock_repo_structure: Path):
    result = audit_parity(mock_repo_structure)
    assert result.agents_count == 1
    assert result.claude_agents_count == 1


def test_audit_parity_counts_packs_skills_and_agents(mock_repo_structure: Path):
    pack = mock_repo_structure / "aecb-cc" / "packs" / "go"
    (pack / "skills" / "golang-patterns").mkdir(parents=True)
    (pack / "skills" / "golang-patterns" / "SKILL.md").write_text("# Go\n" + SKELETON, encoding="utf-8")
    (pack / "agents").mkdir(parents=True)
    (pack / "agents" / "go-reviewer.md").write_text("# Go\n" + SKELETON, encoding="utf-8")
    result = audit_parity(mock_repo_structure)
    assert result.claude_skills_count == 2
    assert result.claude_agents_count == 2


def test_audit_parity_detects_addon_mirror_drift(mock_repo_structure: Path):
    (mock_repo_structure / "scripts" / "py").mkdir(parents=True, exist_ok=True)
    (mock_repo_structure / "scripts" / "py" / "aecb_config.py").write_text("# v2\n", encoding="utf-8")
    (mock_repo_structure / "scripts" / "py" / "aecb_private.py").write_text("# p1\n", encoding="utf-8")
    addon_py = mock_repo_structure / "aecb-llm" / "scripts" / "py"
    addon_py.mkdir(parents=True)
    (addon_py / "aecb_config.py").write_text("# v1\n", encoding="utf-8")
    (addon_py / "aecb_private.py").write_text("# p1\n", encoding="utf-8")
    result = audit_parity(mock_repo_structure)
    assert result.is_valid is False
    assert any("addons" in d.lower() and "desincronizado" in d.lower() for d in result.discrepancies)


def test_audit_parity_detects_legacy_root_dir_and_manifest_name(mock_repo_structure: Path):
    (mock_repo_structure / "claude").mkdir()
    (mock_repo_structure / "aecb-cc" / "package.json").write_text(json.dumps({"name": "claude"}), encoding="utf-8")
    result = audit_parity(mock_repo_structure)
    assert result.is_valid is False
    assert any("Directorio heredado 'claude/'" in d for d in result.discrepancies)
    assert any("aecb-cc/package.json" in d and "nombre heredado" in d for d in result.discrepancies)


def test_audit_parity_accepts_canonical_org_in_manifests_and_docs(mock_repo_structure: Path):
    manifest = mock_repo_structure / "aecb-cc" / ".claude-plugin" / "plugin.json"
    manifest.write_text(json.dumps({
        "name": "aecb-cc",
        "version": "4.0.0",
        "author": {"name": CANONICAL_ORG, "url": f"https://github.com/{CANONICAL_ORG}"},
        "homepage": f"https://github.com/{CANONICAL_ORG}/aecb",
        "repository": f"https://github.com/{CANONICAL_ORG}/aecb",
    }, indent=2), encoding="utf-8")
    (mock_repo_structure / "README.md").write_text(
        f"/plugin install aecb-cc --marketplace {CANONICAL_ORG}/aecb\n",
        encoding="utf-8",
    )
    result = audit_parity(mock_repo_structure)
    assert result.is_valid is True
    assert result.discrepancies == ()


def test_audit_parity_detects_org_typo_in_manifest(mock_repo_structure: Path):
    manifest = mock_repo_structure / "aecb-cc" / ".claude-plugin" / "plugin.json"
    manifest.write_text(json.dumps({
        "name": "aecb-cc",
        "version": "4.0.0",
        "author": {"name": LEGACY_ORG_TYPO, "url": f"https://github.com/{LEGACY_ORG_TYPO}"},
    }, indent=2), encoding="utf-8")
    result = audit_parity(mock_repo_structure)
    assert result.is_valid is False
    assert any("aecb-cc/.claude-plugin/plugin.json:" in d and LEGACY_ORG_TYPO in d for d in result.discrepancies)


def test_audit_parity_detects_org_typo_in_doc_and_cli_fails(mock_repo_structure: Path):
    doc_file = mock_repo_structure / "doc" / "INDEX.md"
    doc_file.parent.mkdir(parents=True, exist_ok=True)
    doc_file.write_text(f"# Index\n\nRepo: https://github.com/{LEGACY_ORG_TYPO}/aecb\n", encoding="utf-8")
    result = audit_parity(mock_repo_structure)
    assert result.is_valid is False
    assert any("doc/INDEX.md:3" in d and LEGACY_ORG_TYPO in d for d in result.discrepancies)
    with patch("sys.argv", ["audit_plugin_parity.py", "--repo-root", str(mock_repo_structure), "--check-only"]):
        assert main() == 1
