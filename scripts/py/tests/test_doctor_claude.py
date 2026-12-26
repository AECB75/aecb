#!/usr/bin/env python3
"""Pruebas de /aecb-doctor (aecb-cc/scripts/py/doctor_claude.py) con un ~/.claude falso en tmp_path."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_SCRIPTS_DIR = _REPO_ROOT / "scripts" / "py"
_ECC = _REPO_ROOT / "aecb-cc"
for _p in (_SCRIPTS_DIR, _ECC / "scripts" / "py"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import doctor_claude as doc  # noqa: E402
import doctor_agy  # noqa: E402
import doctor_core as core  # noqa: E402
import install_manifest as im  # noqa: E402

REAL_DATA_DIR = doc.data_dir
SKILL = "---\nname: s1\ndescription: Skill s1\n---\n"
AGENT = "---\nname: a1\ndescription: Agent a1\nmodel: inherit\n---\n"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_plugin(root: Path, version: str = "1.0.0") -> Path:
    """Plugin aecb-cc mínimo con los hooks y el comando reales del repo."""
    _write(root / ".claude-plugin" / "plugin.json", json.dumps({"name": "aecb-cc", "version": version}))
    _write(root / ".claude-plugin" / "marketplace.json", json.dumps({"plugins": [{"name": "aecb-cc", "version": version}]}))
    _write(root / "rules" / "AGENTS.md", "# Reglas Tier 1\n")
    _write(root / "skills" / "s1" / "SKILL.md", SKILL)
    _write(root / "agents" / "a1.md", AGENT)
    shutil.copytree(_ECC / "hooks", root / "hooks")
    shutil.copytree(_ECC / "scripts" / "hooks", root / "scripts" / "hooks", ignore=shutil.ignore_patterns("__pycache__"))
    _write(root / "commands" / "aecb-doctor.md", (_ECC / "commands" / "aecb-doctor.md").read_text(encoding="utf-8"))
    _write(root / "commands" / "plan.md", "---\ndescription: Plan\n---\n")
    _write(root / "project-template" / "CLAUDE.md", "# Plantilla\n")
    _write(root / "scripts" / "py" / "self_improve.py", "print('stop')\n")
    _write(root / "scripts" / "py" / "backlog.py", "print('backlog')\n")
    _write(root / "scripts" / "py" / "agent_worktree.py", "print('worktree')\n")
    _write(root / "scripts" / "py" / "aecb_llm_private_guard.py", "print('{}')\n")
    _write(root / "scripts" / "py" / "aecb_ui.py", "print('ui')\n")
    _write(root / "scripts" / "py" / "aecb_notify.py", "print('notify')\n")
    _write(root / "scripts" / "py" / "live_status.py", "print('live')\n")
    _write(root / "scripts" / "py" / "stack_detect.py", "print()\n")
    _write(root / "scripts" / "py" / "session_init.py", "print()\n")
    _write(root / "scripts" / "py" / "session_gate.py", "print()\n")
    _write(root / "scripts" / "py" / "feature_list.py", "print()\n")
    _write(root / "scripts" / "py" / "skill_router.py", "print()\n")
    _write(root / "scripts" / "py" / "hook_config_change.py", "print()\n")
    for engine in ("hook_pretool.py", "hook_safety.py", "hook_post_write.py", "markdown_lint.py", "validate_branch.py"):
        shutil.copy2(_ECC / "scripts" / "py" / engine, root / "scripts" / "py" / engine)
    return root


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    _write(root / "harnesses.json", (Path(__file__).resolve().parents[3] / "harnesses.json").read_text(encoding="utf-8"))
    _write(root / "aecb-agy" / "plugin.json", '{"name": "aecb-agy", "version": "1.0.0"}')
    _write(root / "rules" / "AGENTS.md", "# Reglas Tier 1\n")
    _make_plugin(root / "aecb-cc")
    return root


@pytest.fixture
def claude_home(tmp_path: Path, repo: Path) -> Path:
    """~/.claude con aecb-cc instalado (formato v2 de installed_plugins.json) y copia en caché."""
    home = tmp_path / "home" / ".claude"
    install = home / "plugins" / "cache" / "aecb" / "aecb-cc" / "1.0.0"
    shutil.copytree(repo / "aecb-cc", install)
    im.write_manifest(install, im.InstallManifest("claude", "full", "1.0.0", "abc1234", "2026-11-20T00:00:00+00:00", str(repo)))
    _write(home / "plugins" / "installed_plugins.json", json.dumps({
        "version": 2,
        "plugins": {"aecb-cc@aecb": [{"scope": "user", "installPath": str(install), "version": "1.0.0"}]},
    }))
    _write(home / "plugins" / "known_marketplaces.json", json.dumps({"aecb": {"source": {"source": "directory"}}}))
    _write(home / "settings.json", json.dumps({"enabledPlugins": {"aecb-cc@aecb": True}}))
    return home


def _install(claude_home: Path) -> Path:
    return claude_home / "plugins" / "cache" / "aecb" / "aecb-cc" / "1.0.0"


def _ctx(tmp_path: Path, claude_home: Path, repo: Path = None, project: Path = None, plugin_dir: Path = None) -> doc.EccContext:
    argv = ["--home", str(tmp_path / "home"), "--claude-home", str(claude_home), "--project", str(project or tmp_path)]
    if repo is not None:
        argv += ["--repo-root", str(repo)]
    if plugin_dir is not None:
        argv += ["--plugin-dir", str(plugin_dir)]
    return doc.build_context(doc.parse_args(argv))


def _run(ctx: doc.EccContext, check_id: str) -> core.CheckResult:
    return doc.REGISTRY[check_id](ctx)


@pytest.fixture(autouse=True)
def data_dir(tmp_path: Path, monkeypatch):
    target = tmp_path / "datos"
    target.mkdir()
    monkeypatch.setattr(doc, "data_dir", lambda: target)
    return target


def test_registry_matches_catalog_and_sibling_doctor():
    core.validate_registry(doc.REGISTRY)
    assert tuple(doc.REGISTRY) == tuple(doctor_agy.REGISTRY) == core.CATALOG_IDS


def test_plugin_entries_supports_v1_and_v2():
    v1 = {"plugins": {"a@m": {"installPath": "/x"}}}
    v2 = {"plugins": {"a@m": [{"installPath": "/x"}, "basura"]}}
    assert doc.plugin_entries(v1) == doc.plugin_entries(v2) == {"a@m": [{"installPath": "/x"}]}
    assert doc.plugin_entries(None) == {}
    assert doc.plugin_entries({"plugins": []}) == {}


def test_healthy_install_has_no_fail(tmp_path: Path, repo: Path, claude_home: Path, monkeypatch):
    monkeypatch.setattr(doc, "check_repo", lambda ctx: core.result("DOC-14", core.STATUS_PASS, "ok"))
    registry = dict(doc.REGISTRY, **{"DOC-14": doc.check_repo})
    ctx = _ctx(tmp_path, claude_home, repo)
    assert ctx.install_path == _install(claude_home)
    results = {r.check_id: r for r in core.run_checks(registry, ctx)}
    for cid in ("DOC-02", "DOC-03", "DOC-04", "DOC-05", "DOC-06", "DOC-07", "DOC-08", "DOC-09", "DOC-11", "DOC-12"):
        assert results[cid].status == core.STATUS_PASS, (cid, results[cid].message, results[cid].evidence)
    assert results["DOC-13"].status == core.STATUS_SKIP


def test_not_installed(tmp_path: Path, repo: Path, monkeypatch):
    monkeypatch.setattr(doc, "find_install_path", lambda home, entries: None)
    ctx = _ctx(tmp_path, tmp_path / "vacio", repo)
    assert _run(ctx, "DOC-02").status == core.STATUS_FAIL
    for cid in ("DOC-03", "DOC-04", "DOC-05", "DOC-06", "DOC-07", "DOC-08", "DOC-09", "DOC-11"):
        assert _run(ctx, cid).status == core.STATUS_SKIP, cid


def test_unknown_state_with_copy_only_warns(tmp_path: Path, repo: Path):
    ctx = _ctx(tmp_path, tmp_path / "vacio", repo, plugin_dir=repo / "aecb-cc")
    assert _run(ctx, "DOC-02").status == core.STATUS_WARN
    assert _run(ctx, "DOC-07").message.startswith("Claude Code usa directamente")


def test_disabled_or_unregistered_plugin_fails(tmp_path: Path, repo: Path, claude_home: Path, monkeypatch):
    (claude_home / "settings.json").write_text(json.dumps({"enabledPlugins": {"aecb-cc@aecb": False}}), encoding="utf-8")
    (claude_home / "plugins" / "known_marketplaces.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(core, "which", lambda name: "/usr/bin/claude" if name == "claude" else None)
    result = _run(_ctx(tmp_path, claude_home, repo), "DOC-02")
    assert result.status == core.STATUS_FAIL
    assert any("deshabilitado" in e for e in result.evidence)
    assert "marketplace add" in result.fix.description


def test_find_install_path_fallbacks(tmp_path: Path, claude_home: Path):
    assert doc.find_install_path(claude_home, [{"installPath": "/no/existe"}]) == _install(claude_home)
    assert doc.find_install_path(tmp_path / "nada", []) == _ECC  # la propia carpeta del script es un plugin claude


def test_manifest_problems(tmp_path: Path, repo: Path, claude_home: Path):
    meta = _install(claude_home) / ".claude-plugin"
    (meta / "marketplace.json").write_text(json.dumps({"plugins": [{"name": "aecb-cc", "version": "0.9"}]}), encoding="utf-8")
    ctx = _ctx(tmp_path, claude_home, repo)
    assert _run(ctx, "DOC-03").status == core.STATUS_WARN
    (meta / "marketplace.json").write_text(json.dumps({"plugins": [{"name": "otro"}]}), encoding="utf-8")
    assert _run(ctx, "DOC-03").status == core.STATUS_FAIL
    (meta / "marketplace.json").write_text("{roto", encoding="utf-8")
    assert _run(ctx, "DOC-03").status == core.STATUS_WARN
    (meta / "plugin.json").write_text('{"name": "otro"}', encoding="utf-8")
    assert _run(ctx, "DOC-03").status == core.STATUS_FAIL


def test_stale_install_is_detected(tmp_path: Path, repo: Path, claude_home: Path):
    (repo / "aecb-cc" / ".claude-plugin" / "plugin.json").write_text('{"name": "aecb-cc", "version": "1.1.0"}', encoding="utf-8")
    _write(repo / "aecb-cc" / "skills" / "s2" / "SKILL.md", SKILL.replace("s1", "s2"))
    (repo / "rules" / "AGENTS.md").write_text("# Reglas nuevas\n", encoding="utf-8")
    (_install(claude_home) / im.MANIFEST_FILE).unlink()
    ctx = _ctx(tmp_path, claude_home, repo)
    assert _run(ctx, "DOC-04").status == core.STATUS_WARN
    assert _run(ctx, "DOC-05").status == core.STATUS_WARN
    assert _run(ctx, "DOC-06").status == core.STATUS_WARN
    drift = _run(ctx, "DOC-07")
    assert drift.status == core.STATUS_WARN and "falta skills/s2/SKILL.md" in drift.evidence


def test_rules_missing_fails(tmp_path: Path, repo: Path, claude_home: Path):
    (_install(claude_home) / "rules" / "AGENTS.md").unlink()
    assert _run(_ctx(tmp_path, claude_home, repo), "DOC-05").status == core.STATUS_FAIL


def test_commands_checks(tmp_path: Path, repo: Path, claude_home: Path):
    install = _install(claude_home)
    (install / "commands" / "aecb-doctor.md").unlink()
    _write(install / "commands" / "sin-desc.md", "# nada\n")
    other = tmp_path / "otro-plugin"
    _write(other / "commands" / "plan.md", "---\ndescription: x\n---\n")
    data = json.loads((claude_home / "plugins" / "installed_plugins.json").read_text(encoding="utf-8"))
    data["plugins"]["otro@m"] = [{"installPath": str(other)}]
    (claude_home / "plugins" / "installed_plugins.json").write_text(json.dumps(data), encoding="utf-8")
    result = _run(_ctx(tmp_path, claude_home, repo), "DOC-08")
    assert result.status == core.STATUS_WARN
    text = " ".join(result.evidence)
    assert "/aecb-doctor" in text and "sin-desc" in text and "otro@m" in text


def test_hook_targets(tmp_path: Path, repo: Path, claude_home: Path):
    install = _install(claude_home)
    (install / "scripts" / "py" / "hook_pretool.py").unlink()
    result = _run(_ctx(tmp_path, claude_home, repo), "DOC-09")
    assert result.status == core.STATUS_FAIL and "scripts/py/hook_pretool.py" in result.evidence
    (install / "hooks" / "hooks.json").write_text("{roto", encoding="utf-8")
    assert _run(_ctx(tmp_path, claude_home, repo), "DOC-09").status == core.STATUS_FAIL


def test_smoke_test_detects_broken_hook(tmp_path: Path, repo: Path, claude_home: Path):
    (_install(claude_home) / "scripts" / "py" / "hook_safety.py").write_text("print('{}')\n", encoding="utf-8")
    result = _run(_ctx(tmp_path, claude_home, repo), "DOC-11")
    assert result.status == core.STATUS_FAIL and "hook_safety.py" in result.message


def test_interpreters(tmp_path: Path, claude_home: Path, monkeypatch):
    ctx = _ctx(tmp_path, claude_home)
    monkeypatch.setattr(core, "which", lambda name: None)
    assert "bash" in _run(ctx, "DOC-10").message
    store = r"C:\Users\x\AppData\Local\Microsoft\WindowsApps\python.exe"
    monkeypatch.setattr(core, "which", lambda name: store if name == "python" else "/bin/bash")
    assert _run(ctx, "DOC-10").status == core.STATUS_FAIL
    assert _run(ctx, "DOC-11").status == core.STATUS_SKIP
    monkeypatch.setattr(core, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(core, "interpreter_version", lambda binary, flag="--version": (3, 11, 9))
    assert _run(ctx, "DOC-10").status == core.STATUS_FAIL
    monkeypatch.setattr(core, "interpreter_version", lambda binary, flag="--version": (3, 12, 0))
    assert _run(ctx, "DOC-10").status == core.STATUS_PASS


def test_runtime(tmp_path: Path, claude_home: Path, monkeypatch):
    ctx = _ctx(tmp_path, claude_home)
    monkeypatch.setattr(core, "which", lambda name: None)
    assert _run(ctx, "DOC-01").status == core.STATUS_FAIL
    monkeypatch.setattr(core, "which", lambda name: "/usr/bin/claude")
    monkeypatch.setattr(core, "run_capture", lambda *a, **k: (0, "2.1.30 (Claude Code)", ""))
    assert "2.1.30" in _run(ctx, "DOC-01").message


def test_data_dir_and_legacy(tmp_path: Path, repo: Path, claude_home: Path, data_dir: Path, monkeypatch):
    data = json.loads((claude_home / "plugins" / "installed_plugins.json").read_text(encoding="utf-8"))
    data["plugins"]["everything-claude-code@ecc"] = [{"installPath": "/x"}]
    (claude_home / "plugins" / "installed_plugins.json").write_text(json.dumps(data), encoding="utf-8")
    missing = tmp_path / "datos-nuevos"
    monkeypatch.setattr(doc, "data_dir", lambda: missing)
    result = _run(_ctx(tmp_path, claude_home, repo), "DOC-12")
    assert result.status == core.STATUS_WARN
    assert any("everything-claude-code@ecc" in e for e in result.evidence)
    result.fix.func()
    assert missing.is_dir()


def test_real_data_dir_resolution(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("AGY_PLUGIN_DATA", str(tmp_path / "pd"))
    assert REAL_DATA_DIR() == (tmp_path / "pd").resolve()


def test_project_template(tmp_path: Path, repo: Path, claude_home: Path):
    project = tmp_path / "proyecto"
    project.mkdir()
    ctx = _ctx(tmp_path, claude_home, repo, project)
    assert _run(ctx, "DOC-13").status == core.STATUS_SKIP
    _write(project / "CLAUDE.md", "# Plantilla\n")
    assert _run(ctx, "DOC-13").status == core.STATUS_PASS
    _write(project / "CLAUDE.md", "# Plantilla vieja\n")
    assert _run(ctx, "DOC-13").status == core.STATUS_WARN


def test_repo_check_with_real_repo(tmp_path: Path, claude_home: Path, monkeypatch):
    monkeypatch.setattr(doc.core, "find_repo_root", lambda start: None)
    monkeypatch.setattr(doc, "git_hooks_installed", lambda root: True)  # el checkout de CI puede no tenerlos
    (_install(claude_home) / im.MANIFEST_FILE).unlink()
    assert _run(_ctx(tmp_path, claude_home), "DOC-14").status == core.STATUS_SKIP
    result = _run(_ctx(tmp_path, claude_home, _REPO_ROOT), "DOC-14")
    assert result.status == core.STATUS_PASS, (result.message, result.evidence)
    monkeypatch.setattr(doc, "git_hooks_installed", lambda root: False)
    result = _run(_ctx(tmp_path, claude_home, _REPO_ROOT), "DOC-14")
    assert result.status == core.STATUS_WARN and result.message == core.MSG_NO_GIT_HOOKS


def test_repo_check_reports_drift(tmp_path: Path, claude_home: Path):
    fake = tmp_path / "repo-con-deriva"
    _write(fake / "harnesses.json", (Path(__file__).resolve().parents[3] / "harnesses.json").read_text(encoding="utf-8"))
    _write(fake / "aecb-agy" / "plugin.json", '{"name": "aecb-agy", "version": "1.0.0"}')
    _write(fake / "skills" / "nueva" / "SKILL.md", SKILL)
    (fake / "aecb-cc").mkdir()
    result = _run(_ctx(tmp_path, claude_home, fake), "DOC-14")
    assert result.status == core.STATUS_WARN and result.fix is not None
    assert result.fix.argv[1].endswith("sync_harness.py")


def test_cli(tmp_path: Path, repo: Path, claude_home: Path, capsys):
    assert doc.main(["--list-checks"]) == 0
    assert [c["id"] for c in json.loads(capsys.readouterr().out)] == list(core.CATALOG_IDS)
    code = doc.main(["--json", "--home", str(tmp_path / "home"), "--claude-home", str(claude_home),
                     "--repo-root", str(repo), "--only", "DOC-02,DOC-09"])
    data = json.loads(capsys.readouterr().out)
    assert code == 0 and data["summary"]["PASS"] == 2 and data["version"] == "1.0.0"


def test_doc14_skips_outside_aecb_repo(tmp_path: Path, claude_home: Path):
    other = tmp_path / "consumer"
    (other / ".git").mkdir(parents=True)
    result = doc.check_repo(_ctx(tmp_path, claude_home, repo=other))
    assert result.status == core.STATUS_SKIP
    assert "no es el repo aecb" in result.message


def test_doc04_cross_checks_aecb_agy_version(tmp_path: Path, repo: Path, claude_home: Path):
    (repo / "aecb-agy" / "plugin.json").write_text('{"name": "aecb-agy", "version": "2.0.0"}', encoding="utf-8")
    res = _run(_ctx(tmp_path, claude_home, repo), "DOC-04")
    assert res.status == core.STATUS_WARN
    assert "1.0.0" in res.message and "2.0.0" in res.message


def test_doc15_uses_project_dir_not_repo_root(tmp_path: Path, claude_home: Path, monkeypatch):
    import agent_worktree  # noqa: PLC0415

    project = tmp_path / "consumer-project"
    project.mkdir()
    seen: list[Path] = []
    monkeypatch.setattr(
        agent_worktree,
        "doctor_findings",
        lambda start: (seen.append(start) or "WARN", "Falta el worktree de claude", []),
    )
    monkeypatch.setattr(agent_worktree, "init_argv", lambda start: ("python", "agent_worktree.py", "--repo", str(start), "init"))
    ctx = _ctx(tmp_path, claude_home, project=project)
    ctx_no_repo = doc.EccContext(ctx.home, ctx.claude_home, ctx.install_path, None, project, ctx.manifest, ctx.installed_entry)
    res = _run(ctx_no_repo, "DOC-15")
    assert res.status == core.STATUS_WARN
    assert seen == [project]
    assert res.fix is not None and str(project) in res.fix.argv


def test_doc16_passes_ctx_home(tmp_path: Path, repo: Path, claude_home: Path, monkeypatch):
    captured: dict = {}

    def fake_check_llm(project_dir, registered, harness_version="", check_id="DOC-16", home=None):
        captured["project_dir"] = project_dir
        captured["home"] = home
        return core.result(check_id, core.STATUS_SKIP, "ok")

    monkeypatch.setattr(core, "check_llm", fake_check_llm)
    ctx = _ctx(tmp_path, claude_home, repo)
    assert _run(ctx, "DOC-16").status == core.STATUS_SKIP
    assert captured["home"] == ctx.home


def test_doc13_dec2026_config_sandbox_and_admin_checks(tmp_path: Path, repo: Path, claude_home: Path, monkeypatch):
    project = tmp_path / "proj-dec2026"
    _write(
        project / ".claude" / "settings.json",
        json.dumps({
            "permissions": {"deny": ["Read(./.env)", "Read(./secrets/**)"]},
            "sandbox": {"shell": "powershell.exe", "allowedDir": "C:\\work"},
            "allowManagedHooksOnly": "yes",
        }),
    )
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "~/.claude-custom")
    warns, notes = doc._settings_warnings(
        project / ".claude" / "settings.json",
        claude_home / "settings.json",
        platform="linux",
    )
    joined_warns = " ".join(warns)
    assert "sin expandir" in joined_warns
    assert "sandbox de Windows" in joined_warns
    assert "allowManagedHooksOnly" in joined_warns
    assert any("disableCommandPluginSources" in n and "pluginRedirects" in n for n in notes)

    # En Windows no debe advertir sobre rutas sandbox de Windows
    assert doc._windows_sandbox_warnings({"sandbox": {"allowedDir": "C:\\work"}}, "s", platform="win32") == []


def test_doc13_and_doc18_cover_six_admin_keys(tmp_path: Path, repo: Path, claude_home: Path):
    expected = (
        "allowManagedModsOnly",
        "allowManagedHooksOnly",
        "disableSideloadFlags",
        "disableCommandPluginSources",
        "pluginRedirects",
        "prependPlugins",
    )
    assert doc.ADMIN_RECOMMENDED_KEYS == expected
    assert len((_ECC / "scripts" / "py" / "doctor_claude.py").read_text(encoding="utf-8").splitlines()) <= 800

    project = tmp_path / "proj-admin6"
    _write(
        project / ".claude" / "settings.json",
        json.dumps({
            "permissions": {"deny": ["Read(./.env)", "Read(./secrets/**)"]},
            "allowManagedModsOnly": True,
            "allowManagedHooksOnly": True,
            "disableSideloadFlags": True,
            "disableCommandPluginSources": True,
            "pluginRedirects": {"a@m": "b@m"},
            "prependPlugins": ["org/sec"],
        }),
    )
    warns, notes = doc._settings_warnings(project / ".claude" / "settings.json", claude_home / "settings.json")
    assert warns == [] and notes == []

    _write(
        project / ".claude" / "settings.json",
        json.dumps({
            "permissions": {"deny": ["Read(./.env)", "Read(./secrets/**)"]},
            "allowManagedModsOnly": "bad",
            "disableSideloadFlags": 42,
            "pluginRedirects": {"a@m": 1},
            "prependPlugins": [99],
        }),
    )
    bad_warns, bad_notes = doc._settings_warnings(project / ".claude" / "settings.json", claude_home / "settings.json")
    joined = " ".join(bad_warns)
    for key in ("allowManagedModsOnly", "disableSideloadFlags", "pluginRedirects", "prependPlugins"):
        assert key in joined
    assert any("allowManagedHooksOnly" in n and "disableCommandPluginSources" in n for n in bad_notes)

    (claude_home / "settings.json").write_text(json.dumps({"disableSideloadFlags": "bad"}), encoding="utf-8")
    res18 = _run(_ctx(tmp_path, claude_home, _REPO_ROOT, project), "DOC-18")
    assert res18.status == core.STATUS_WARN
    assert "disableSideloadFlags" in " ".join((res18.message, *res18.evidence))

    harnesses = json.loads((_REPO_ROOT / "harnesses.json").read_text(encoding="utf-8"))
    assert "admin_plugin_governance" in harnesses["asymmetries"]["agy"]


def test_doc18_validates_declarative_security_keys(tmp_path: Path, claude_home: Path):
    project = tmp_path / "proj-decl-sec"
    _write(
        project / ".claude" / "settings.json",
        json.dumps({
            "permissions": {"deny": ["Read(./.env)", "Read(./secrets/**)"]},
            "allowManagedPermissionRulesOnly": "invalid",
            "managedMcpServers": [123],
        }),
    )
    res18 = _run(_ctx(tmp_path, claude_home, _REPO_ROOT, project), "DOC-18")
    assert res18.status == core.STATUS_WARN
    joined = " ".join((res18.message, *res18.evidence))
    assert "allowManagedPermissionRulesOnly" in joined
    assert "managedMcpServers" in joined

    _write(
        project / ".claude" / "settings.json",
        json.dumps({
            "permissions": {"deny": ["Read(./.env)", "Read(./secrets/**)"]},
            "allowManagedPermissionRulesOnly": True,
            "managedMcpServers": {"internal-mcp": {"command": "python3"}},
        }),
    )
    res_ok = _run(_ctx(tmp_path, claude_home, _REPO_ROOT, project), "DOC-18")
    assert res_ok.status in (core.STATUS_PASS, core.STATUS_SKIP)
    assert "debería ser" not in " ".join((res_ok.message, *res_ok.evidence))
    assert "debe " not in " ".join((res_ok.message, *res_ok.evidence))
    assert len((_ECC / "scripts" / "py" / "doctor_claude.py").read_text(encoding="utf-8").splitlines()) <= 800

    harnesses = json.loads((_REPO_ROOT / "harnesses.json").read_text(encoding="utf-8"))
    assert "declarative_security_settings" in harnesses["asymmetries"]["agy"]


def test_claude_doctor_implements_harness_doctor_and_sibling_registry(tmp_path: Path, repo: Path, claude_home: Path):
    import doctor_checks as checks  # noqa: PLC0415

    assert isinstance(doc.DOCTOR, checks.HarnessDoctor)
    reg = json.loads((repo / "harnesses.json").read_text(encoding="utf-8"))
    reg["harnesses"]["codex"] = {
        "name": "Codex",
        "dir": "aecb-codex",
        "plugin_id": "aecb-codex",
        "manifest": "plugin.json",
        "hooks": "hooks.json",
    }
    _write(repo / "harnesses.json", json.dumps(reg))
    _write(repo / "aecb-codex" / "plugin.json", '{"name": "aecb-codex", "version": "3.0.0"}')
    res = _run(_ctx(tmp_path, claude_home, repo), "DOC-04")
    assert res.status == core.STATUS_WARN
    assert "3.0.0" in " ".join((res.message, *res.evidence))


