#!/usr/bin/env python3
"""Tests para install.py (RF-02, CA-02)."""

from __future__ import annotations

from pathlib import Path
import shutil
import sys

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import install as installer  # noqa: E402


def test_install_agy_minimal_and_full(tmp_path: Path) -> None:
    dest = tmp_path / "agy-min"
    assert installer.main(["aecb-agy", "--destination", str(dest), "--profile", "minimal", "--no-plugin"]) == 0
    assert (dest / "plugin.json").is_file()
    assert (dest / "skills" / "tdd-workflow" / "SKILL.md").is_file()
    assert "${AECB_PLUGIN_ROOT}" not in (dest / "hooks.json").read_text(encoding="utf-8")

    dest_full = tmp_path / "agy-full"
    assert installer.main(["agy", "--destination", str(dest_full), "--profile", "full", "--no-plugin"]) == 0
    assert (dest_full / "skills" / "golang-patterns" / "SKILL.md").is_file()


def test_install_cc_preserves_settings_and_review_md(tmp_path: Path) -> None:
    fake_repo = tmp_path / "aecb"
    (fake_repo / "scripts" / "py").mkdir(parents=True)
    for mod in ("sync_harness.py", "install_manifest.py"):
        (fake_repo / "scripts" / "py" / mod).write_text("import sys; sys.exit(0)\n", encoding="utf-8")
    shutil.copytree(_REPO_ROOT / "aecb-cc" / "project-template", fake_repo / "aecb-cc" / "project-template")

    proj = tmp_path / "proj"
    (proj / ".claude").mkdir(parents=True)
    custom_settings = '{"keep": true}\n'
    custom_review = "# custom review\n"
    custom_patterns = "version: 1\nopt_in: true\npatterns: []\n"
    custom_guidance = "# custom guidance\n"
    custom_mcp = '{"allowManagedPermissionRulesOnly": false}\n'
    custom_loop = "# custom loop\n"
    (proj / ".claude" / "settings.json").write_text(custom_settings, encoding="utf-8")
    (proj / ".claude" / "security-patterns.yaml").write_text(custom_patterns, encoding="utf-8")
    (proj / ".claude" / "claude-security-guidance.md").write_text(custom_guidance, encoding="utf-8")
    (proj / ".claude" / "managed-mcp.example.json").write_text(custom_mcp, encoding="utf-8")
    (proj / ".claude" / "loop.md").write_text(custom_loop, encoding="utf-8")
    (proj / "REVIEW.md").write_text(custom_review, encoding="utf-8")

    rc = installer.main(["aecb-cc", "--destination", str(proj), "--no-plugin", "--repo-root", str(fake_repo)])
    assert rc == 0
    assert (proj / "CLAUDE.md").is_file()
    assert (proj / ".claude" / "settings.json").read_text(encoding="utf-8") == custom_settings
    assert (proj / ".claude" / "security-patterns.yaml").read_text(encoding="utf-8") == custom_patterns
    assert (proj / ".claude" / "claude-security-guidance.md").read_text(encoding="utf-8") == custom_guidance
    assert (proj / ".claude" / "managed-mcp.example.json").read_text(encoding="utf-8") == custom_mcp
    assert (proj / ".claude" / "loop.md").read_text(encoding="utf-8") == custom_loop
    assert (proj / "REVIEW.md").read_text(encoding="utf-8") == custom_review


def test_install_cc_copies_loop_md_template_when_missing(tmp_path: Path) -> None:
    tpl_loop = _REPO_ROOT / "aecb-cc" / "project-template" / ".claude" / "loop.md"
    assert tpl_loop.is_file(), "Falta aecb-cc/project-template/.claude/loop.md"
    content = tpl_loop.read_text(encoding="utf-8")
    assert len(content.encode("utf-8")) < 25_000
    assert "/loop" in content
    assert "aecb.py" in content
    assert ".ps1" not in content and ".sh" not in content
    assert "loop.md" in installer.PRESERVED_TEMPLATE_FILES

    fake_repo = tmp_path / "aecb"
    (fake_repo / "scripts" / "py").mkdir(parents=True)
    for mod in ("sync_harness.py", "install_manifest.py"):
        (fake_repo / "scripts" / "py" / mod).write_text("import sys; sys.exit(0)\n", encoding="utf-8")
    shutil.copytree(_REPO_ROOT / "aecb-cc" / "project-template", fake_repo / "aecb-cc" / "project-template")

    proj = tmp_path / "fresh-proj"
    rc = installer.main(["aecb-cc", "--destination", str(proj), "--no-plugin", "--repo-root", str(fake_repo)])
    assert rc == 0
    assert (proj / ".claude" / "loop.md").is_file()


def test_install_llm_and_secdev_clean_cache_and_expand_hooks(tmp_path: Path) -> None:
    llm_dest = tmp_path / "llm"
    rc_llm = installer.main(["llm", "--destination", str(llm_dest), "--no-plugin", "--no-register-mcp"])
    assert rc_llm == 0
    assert not list(llm_dest.rglob("__pycache__"))
    assert not list(llm_dest.rglob("tests"))
    hooks_text = (llm_dest / "hooks.json").read_text(encoding="utf-8")
    assert "${AECB_PLUGIN_ROOT}" not in hooks_text
    assert llm_dest.as_posix() in hooks_text

    sec_dest = tmp_path / "secdev"
    rc_sec = installer.main(["secdev", "--destination", str(sec_dest), "--no-plugin"])
    assert rc_sec == 0
    assert (sec_dest / "plugin.json").is_file()
    assert not list(sec_dest.rglob("__pycache__"))
    assert not list(sec_dest.rglob("tests"))


def test_install_unknown_target_returns_1(capsys: pytest.CaptureFixture[str]) -> None:
    assert installer.main(["invalid-target"]) == 1
    assert "desconocido" in capsys.readouterr().err.lower()


def test_install_registers_claude_marketplace_when_available(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(installer.shutil, "which", lambda name: "/usr/bin/claude" if name == "claude" else None)
    monkeypatch.setattr(installer.subprocess, "run", lambda argv, check=False: calls.append(list(argv)) or type("P", (), {"returncode": 0})())
    sec_dest = tmp_path / "secdev"
    assert installer.main(["aecb-secdev", "--destination", str(sec_dest)]) == 0
    assert any(c[:4] == ["/usr/bin/claude", "plugin", "marketplace", "add"] for c in calls)
    assert any(c[:4] == ["/usr/bin/claude", "plugin", "install", "aecb-secdev@aecb-secdev"] for c in calls)
