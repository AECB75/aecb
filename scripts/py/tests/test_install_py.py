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
    assert (dest / "skills" / "security-review" / "SKILL.md").is_file()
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


def test_install_drives_synthetic_harness_and_addon_from_registry(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import json  # noqa: PLC0415

    fake_repo = tmp_path / "synthetic-repo"
    (fake_repo / "scripts" / "py").mkdir(parents=True)
    (fake_repo / "scripts" / "py" / "aecb_sync.py").write_text(
        "import pathlib, sys\n"
        "dest = pathlib.Path(sys.argv[sys.argv.index('--dest') + 1])\n"
        "dest.mkdir(parents=True, exist_ok=True)\n"
        "(dest / 'synced.txt').write_text('ok', encoding='utf-8')\n",
        encoding="utf-8",
    )
    (fake_repo / "scripts" / "py" / "sync_harness.py").write_text("import sys; sys.exit(0)\n", encoding="utf-8")
    (fake_repo / "scripts" / "py" / "install_manifest.py").write_text("import sys; sys.exit(0)\n", encoding="utf-8")
    (fake_repo / "aecb-ws").mkdir(parents=True)
    (fake_repo / "aecb-custom").mkdir(parents=True)
    (fake_repo / "aecb-custom" / "plugin.json").write_text('{"name": "aecb-custom", "version": "1.0.0"}', encoding="utf-8")
    (fake_repo / "aecb-custom" / "hooks.json").write_text('{"cmd": "${AECB_PLUGIN_ROOT}/run.py"}', encoding="utf-8")

    manifest = {
        "version": 1,
        "capabilities": [],
        "harnesses": {
            "codex": {
                "name": "Codex CLI",
                "dir": "aecb-codex",
                "plugin_id": "aecb-codex",
                "manifest": "plugin.json",
                "hooks": "hooks.json",
                "install_dir": str(tmp_path / "default-codex"),
                "plugin_root_var": "CODEX_PLUGIN_ROOT",
                "mirror": False,
            },
            "ws": {
                "name": "Windsurf",
                "dir": "aecb-ws",
                "plugin_id": "aecb-ws",
                "manifest": ".ws-plugin/plugin.json",
                "hooks": "hooks/hooks.json",
                "mirror": True,
            },
        },
        "addons": {
            "aecb-custom": {
                "dir": "aecb-custom",
                "plugin_id": "aecb-custom",
                "manifests": {"codex": "plugin.json"},
                "hooks": {"agy": "hooks.json"},
                "install_dirs": {"agy": str(tmp_path / "default-custom")},
            },
        },
        "asymmetries": {},
    }
    (fake_repo / "harnesses.json").write_text(json.dumps(manifest), encoding="utf-8")

    # Sync harness resolved by short alias 'codex' uses install_dir from harnesses.json
    assert installer.main(["codex", "--no-plugin", "--repo-root", str(fake_repo)]) == 0
    assert (tmp_path / "default-codex" / "synced.txt").read_text(encoding="utf-8") == "ok"

    # Mirrored harness resolved by short alias 'ws'
    assert installer.main(["ws", "--no-plugin", "--repo-root", str(fake_repo)]) == 0

    # Addon resolved by short alias 'custom' uses install_dirs from harnesses.json and expands hooks
    assert installer.main(["custom", "--no-plugin", "--repo-root", str(fake_repo)]) == 0
    custom_hooks = (tmp_path / "default-custom" / "hooks.json").read_text(encoding="utf-8")
    assert "${AECB_PLUGIN_ROOT}" not in custom_hooks
    assert (tmp_path / "default-custom").as_posix() in custom_hooks

    # Deprecated 'claude' alias emits warning
    real_dest = tmp_path / "dep-proj"
    fake_cc_repo = tmp_path / "dep-repo"
    (fake_cc_repo / "scripts" / "py").mkdir(parents=True)
    for mod in ("sync_harness.py", "install_manifest.py"):
        (fake_cc_repo / "scripts" / "py" / mod).write_text("import sys; sys.exit(0)\n", encoding="utf-8")
    shutil.copytree(_REPO_ROOT / "aecb-cc" / "project-template", fake_cc_repo / "aecb-cc" / "project-template")
    assert installer.main(["claude", "--destination", str(real_dest), "--no-plugin", "--repo-root", str(fake_cc_repo)]) == 0
    assert "deprecado" in capsys.readouterr().err.lower()

def test_install_missing_claude_cli_prints_manual_instructions_and_returns_0(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(installer.shutil, "which", lambda name: None)
    sec_dest = tmp_path / "secdev"
    rc = installer.main(["aecb-secdev", "--destination", str(sec_dest)])
    captured = capsys.readouterr()
    assert rc == 0
    assert "claude plugin marketplace add" in captured.out
    assert "claude plugin install aecb-secdev@aecb-secdev" in captured.out
    assert "Operación completada exitosamente." in captured.out


@pytest.mark.parametrize("fail_step", ["marketplace", "install"])
def test_install_propagates_claude_plugin_registration_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], fail_step: str
) -> None:
    monkeypatch.setattr(installer.shutil, "which", lambda name: "/usr/bin/claude" if name == "claude" else None)

    def fake_run(argv, check=False):
        cmd = list(argv)
        if fail_step == "marketplace" and cmd[1:4] == ["plugin", "marketplace", "add"]:
            return type("P", (), {"returncode": 2})()
        if fail_step == "install" and cmd[1:3] == ["plugin", "install"]:
            return type("P", (), {"returncode": 3})()
        return type("P", (), {"returncode": 0})()

    monkeypatch.setattr(installer.subprocess, "run", fake_run)
    expected_rc = 2 if fail_step == "marketplace" else 3
    sec_dest = tmp_path / "secdev"
    rc = installer.main(["aecb-secdev", "--destination", str(sec_dest)])
    captured = capsys.readouterr()
    assert rc == expected_rc
    assert "[ERROR]" in captured.err
    assert "--no-plugin" in captured.err
    assert "[OK]" not in captured.out
    assert "Operación completada exitosamente." not in captured.out


def test_install_cc_propagates_claude_plugin_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_repo = _make_fake_cc_repo(tmp_path)
    monkeypatch.setattr(installer.shutil, "which", lambda name: "/usr/bin/claude" if name == "claude" else None)
    real_run = installer.subprocess.run

    def fake_run(argv, check=False):
        cmd = list(argv)
        if cmd[0] == "/usr/bin/claude" and cmd[1:3] == ["plugin", "install"]:
            return type("P", (), {"returncode": 4})()
        if cmd[0] == "/usr/bin/claude":
            return type("P", (), {"returncode": 0})()
        return real_run(argv, check=check)

    monkeypatch.setattr(installer.subprocess, "run", fake_run)
    rc = installer.main(["aecb-cc", "--repo-root", str(fake_repo)])
    captured = capsys.readouterr()
    assert rc == 4
    assert "[ERROR]" in captured.err
    assert "[OK]" not in captured.out
    assert "Operación completada exitosamente." not in captured.out


def test_install_llm_propagates_mcp_registration_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_repo = tmp_path / "aecb"
    (fake_repo / "scripts" / "py").mkdir(parents=True)
    (fake_repo / "scripts" / "py" / "sync_harness.py").write_text("import sys; sys.exit(0)\n", encoding="utf-8")
    llm_scripts = fake_repo / "aecb-llm" / "scripts" / "py"
    llm_scripts.mkdir(parents=True)
    (llm_scripts / "aecb_llm.py").write_text("import sys; sys.exit(5)\n", encoding="utf-8")

    dest = tmp_path / "llm-dest"
    rc = installer.main(["aecb-llm", "--destination", str(dest), "--no-plugin", "--repo-root", str(fake_repo)])
    captured = capsys.readouterr()
    assert rc == 5
    assert "[ERROR]" in captured.err
    assert "--no-register-mcp" in captured.err
    assert "[OK]" not in captured.out
    assert "Operación completada exitosamente." not in captured.out


def test_install_agy_preserves_hand_edited_rules_unless_force_or_clean(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    dest = tmp_path / "agy-safe"
    assert installer.main(["aecb-agy", "--destination", str(dest), "--profile", "minimal", "--no-plugin"]) == 0
    capfd.readouterr()

    rules_file = dest / "rules" / "AGENTS.md"
    custom_rules = "# Custom local rules edit\n"
    rules_file.write_text(custom_rules, encoding="utf-8")

    assert installer.main(["aecb-agy", "--destination", str(dest), "--profile", "minimal", "--no-plugin"]) == 0
    out_second = capfd.readouterr().out
    assert rules_file.read_text(encoding="utf-8") == custom_rules
    assert "rules/AGENTS.md" in out_second
    assert "editado a mano" in out_second
    assert "1 protegidos" in out_second

    assert installer.main(["aecb-agy", "--destination", str(dest), "--profile", "minimal", "--force", "--no-plugin"]) == 0
    capfd.readouterr()
    assert rules_file.read_text(encoding="utf-8") != custom_rules

    rules_file.write_text(custom_rules, encoding="utf-8")
    assert installer.main(["aecb-agy", "--destination", str(dest), "--profile", "minimal", "--clean", "--no-plugin"]) == 0
    capfd.readouterr()
    assert rules_file.read_text(encoding="utf-8") != custom_rules


def _make_fake_cc_repo(tmp_path: Path) -> Path:
    fake_repo = tmp_path / "aecb"
    (fake_repo / "scripts" / "py").mkdir(parents=True)
    for mod in ("sync_harness.py", "install_manifest.py"):
        (fake_repo / "scripts" / "py" / mod).write_text("import sys; sys.exit(0)\n", encoding="utf-8")
    shutil.copytree(_REPO_ROOT / "aecb-cc" / "project-template", fake_repo / "aecb-cc" / "project-template")
    return fake_repo


def test_install_cc_preserves_claude_md_unless_force(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_repo = _make_fake_cc_repo(tmp_path)
    proj = tmp_path / "proj"
    proj.mkdir()
    custom_claude = "# Custom project CLAUDE.md\n"
    (proj / "CLAUDE.md").write_text(custom_claude, encoding="utf-8")

    rc = installer.main(["aecb-cc", "--destination", str(proj), "--no-plugin", "--repo-root", str(fake_repo)])
    out = capsys.readouterr().out
    assert rc == 0
    assert (proj / "CLAUDE.md").read_text(encoding="utf-8") == custom_claude
    assert "--force" in out

    rc_force = installer.main(["aecb-cc", "--destination", str(proj), "--force", "--no-plugin", "--repo-root", str(fake_repo)])
    capsys.readouterr()
    assert rc_force == 0
    expected_tpl = (fake_repo / "aecb-cc" / "project-template" / "CLAUDE.md").read_text(encoding="utf-8")
    assert (proj / "CLAUDE.md").read_text(encoding="utf-8") == expected_tpl


def test_install_dry_run_does_not_write_files(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    agy_dest = tmp_path / "agy-dry"
    rc_agy = installer.main(["aecb-agy", "--destination", str(agy_dest), "--dry-run", "--no-plugin"])
    out_agy = capfd.readouterr().out
    assert rc_agy == 0
    assert not agy_dest.exists()
    assert "[dry-run]" in out_agy

    fake_repo = _make_fake_cc_repo(tmp_path)
    proj = tmp_path / "cc-dry"
    rc_cc = installer.main(["aecb-cc", "--destination", str(proj), "--dry-run", "--no-plugin", "--repo-root", str(fake_repo)])
    out_cc = capfd.readouterr().out
    assert rc_cc == 0
    assert not proj.exists()
    assert "[dry-run]" in out_cc
    assert "CLAUDE.md" in out_cc


def test_install_prints_accurate_profile_banner(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_repo = _make_fake_cc_repo(tmp_path)

    assert installer.main(["aecb-agy", "--destination", str(tmp_path / "agy-p"), "--dry-run", "--profile", "minimal"]) == 0
    out_agy = capsys.readouterr().out
    assert "Distribución seleccionada: aecb-agy | Perfil: minimal" in out_agy

    assert installer.main(["aecb-cc", "--dry-run", "--no-plugin", "--repo-root", str(fake_repo)]) == 0
    out_cc = capsys.readouterr().out
    assert "Distribución seleccionada: aecb-cc | Perfil: full" in out_cc

    assert installer.main(["aecb-llm", "--destination", str(tmp_path / "llm-p"), "--no-plugin", "--no-register-mcp"]) == 0
    out_llm = capsys.readouterr().out
    assert "Distribución seleccionada: aecb-llm\n" in out_llm
    assert "Perfil:" not in out_llm

    assert installer.main(["aecb-secdev", "--destination", str(tmp_path / "sec-p"), "--no-plugin"]) == 0
    out_sec = capsys.readouterr().out
    assert "Distribución seleccionada: aecb-secdev\n" in out_sec
    assert "Perfil:" not in out_sec
def test_install_multi_target_and_status(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    base_dest = tmp_path / "batch"
    rc = installer.main(["aecb-agy", "aecb-secdev", "--destination", str(base_dest), "--profile", "minimal", "--no-plugin"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Resumen de instalación:" in out
    assert "[OK] aecb-agy" in out
    assert "[OK] aecb-secdev" in out
    assert (base_dest / "aecb-agy" / "plugin.json").is_file()
    assert (base_dest / "aecb-secdev" / "plugin.json").is_file()

    # --status reports uninstalled state under isolated home without modifying files
    assert installer.main(["--status"]) == 0
    status_out = capsys.readouterr().out
    assert "aecb-agy" in status_out
    assert "aecb-cc" in status_out
    assert "aecb-llm" in status_out
    assert "aecb-secdev" in status_out
    assert "aecb-factory" in status_out
    assert not (tmp_path / ".gemini").exists()


def test_install_all_installs_full_plugin_set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    invoked: list[str] = []
    all_targets = ["aecb-agy", "aecb-cc", "aecb-llm", "aecb-secdev", "aecb-factory"]

    def fake_install_target(spec: installer.TargetSpec, ctx: installer.InstallContext) -> int:
        invoked.append(spec.canonical)
        if spec.mode != installer.MODE_MIRROR_HARNESS:
            dest = ctx.destination or (tmp_path / installer.DEFAULT_PLUGINS_HOME / spec.canonical)
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "plugin.json").write_text("{}", encoding="utf-8")
        return 0

    monkeypatch.setattr(installer, "_install_target", fake_install_target)
    rc = installer.main(["--all", "--no-plugin", "--no-register-mcp"])
    assert rc == 0
    assert invoked == all_targets
    out = capsys.readouterr().out
    for target in all_targets:
        assert f"[OK] {target}" in out

    assert installer.main(["--status"]) == 0
    status_out = capsys.readouterr().out
    assert "[OK] aecb-agy" in status_out
    assert "[OK] aecb-llm" in status_out
    assert "[OK] aecb-secdev" in status_out
    assert "[OK] aecb-factory" in status_out


def test_install_factory_addon_and_clean_preserves_data(tmp_path: Path) -> None:
    dest = tmp_path / "aecb-factory"
    stale = dest / "skills" / "obsolete-skill"
    stale.mkdir(parents=True)
    (stale / "SKILL.md").write_text("old\n", encoding="utf-8")
    user_data = dest / ".data" / "state.json"
    user_data.parent.mkdir(parents=True)
    user_data.write_text('{"keep": true}\n', encoding="utf-8")

    rc = installer.main(["factory", "--destination", str(dest), "--clean", "--no-plugin"])
    assert rc == 0
    assert (dest / "plugin.json").is_file()
    assert not stale.exists()
    assert user_data.read_text(encoding="utf-8") == '{"keep": true}\n'
    assert not list(dest.rglob("__pycache__"))
    assert not list(dest.rglob("tests"))
def test_install_agy_and_llm_substitute_custom_python_and_rewrite_mcp(tmp_path: Path) -> None:
    import json  # noqa: PLC0415

    custom_py = "/opt/my venv/bin/python3"
    agy_dest = tmp_path / "agy-spaced"
    assert installer.main([
        "aecb-agy", "--destination", str(agy_dest), "--no-plugin", "--python", custom_py,
    ]) == 0
    agy_hooks_raw = (agy_dest / "hooks.json").read_text(encoding="utf-8")
    assert "${AECB_PYTHON}" not in agy_hooks_raw
    agy_hooks = json.loads(agy_hooks_raw)
    agy_cmds = [
        h["command"]
        for group in agy_hooks.values()
        for entries in group.values()
        for entry in entries
        for h in entry.get("hooks", [])
    ]
    assert len(agy_cmds) == 29
    assert all(cmd.startswith(f'"{custom_py}" ') for cmd in agy_cmds)

    repo_mcp_before = (_REPO_ROOT / "aecb-llm" / ".mcp.json").read_text(encoding="utf-8")
    assert json.loads(repo_mcp_before)["mcpServers"]["aecb-llm"]["command"] == "python3"

    llm_dest = tmp_path / "llm-spaced"
    assert installer.main([
        "aecb-llm", "--destination", str(llm_dest), "--no-plugin", "--no-register-mcp", "--python", custom_py,
    ]) == 0
    llm_hooks_raw = (llm_dest / "hooks.json").read_text(encoding="utf-8")
    assert "${AECB_PYTHON}" not in llm_hooks_raw
    llm_hooks = json.loads(llm_hooks_raw)
    llm_cmds = [
        h["command"]
        for group in llm_hooks.values()
        for entries in group.values()
        for entry in entries
        for h in entry.get("hooks", [])
    ]
    assert len(llm_cmds) == 2
    assert all(cmd.startswith(f'"{custom_py}" ') for cmd in llm_cmds)

    installed_mcp = json.loads((llm_dest / ".mcp.json").read_text(encoding="utf-8"))
    assert installed_mcp["mcpServers"]["aecb-llm"]["command"] == custom_py
    # Repo tracked .mcp.json must remain untouched
    assert (_REPO_ROOT / "aecb-llm" / ".mcp.json").read_text(encoding="utf-8") == repo_mcp_before


def test_repo_manifests_use_aecb_python_placeholder_and_python3_default() -> None:
    import json  # noqa: PLC0415

    for rel, expected_count in (("aecb-agy/hooks.json", 29), ("aecb-llm/hooks.json", 2)):
        data = json.loads((_REPO_ROOT / rel).read_text(encoding="utf-8"))
        cmds = [
            h["command"]
            for group in data.values()
            for entries in group.values()
            for entry in entries
            for h in entry.get("hooks", [])
        ]
        assert len(cmds) == expected_count
        assert all(cmd.startswith("${AECB_PYTHON} ") for cmd in cmds)
    mcp = json.loads((_REPO_ROOT / "aecb-llm" / ".mcp.json").read_text(encoding="utf-8"))
    assert mcp["mcpServers"]["aecb-llm"]["command"] == "python3"

