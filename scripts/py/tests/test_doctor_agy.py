#!/usr/bin/env python3
"""Pruebas de /aecb-doctor (aecb_doctor.py) con instalaciones falsas en tmp_path."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_SCRIPTS_DIR = _REPO_ROOT / "scripts" / "py"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import doctor_agy as doc  # noqa: E402
import doctor_core as core  # noqa: E402
import install_manifest as im  # noqa: E402

SKILL = "---\nname: {name}\ndescription: Skill {name}\n---\n# {name}\n"
AGENT = "---\nname: {name}\ndescription: Agent {name}\nmodel: inherit\n---\n"
HOOKS = {
    "aecb-safety-gate": {
        "PreToolUse": [{"matcher": "run_command", "hooks": [{"type": "command", "command": "python scripts/check.py"}]}]
    }
}


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    import stack_profiles as sp  # noqa: PLC0415

    monkeypatch.setattr(sp, "PROFILES", {"generic": sp.ProfileSpec(skills=("s1", "missing"), agents=("a1.md",))})
    root = tmp_path / "repo"
    _write(root / "harnesses.json", (Path(__file__).resolve().parents[3] / "harnesses.json").read_text(encoding="utf-8"))
    _write(root / "aecb-agy" / "plugin.json", '{"name": "aecb-agy", "version": "1.0.0"}')
    _write(root / "aecb-cc" / ".claude-plugin" / "plugin.json", '{"name": "aecb-cc", "version": "1.0.0"}')
    for name in ("s1", "extra"):
        _write(root / "skills" / name / "SKILL.md", SKILL.format(name=name))
    _write(root / "aecb-agy" / "skills" / "aecb-doctor" / "SKILL.md", SKILL.format(name="aecb-doctor"))
    _write(root / "agents" / "a1.md", AGENT.format(name="a1"))
    _write(root / "rules" / "AGENTS.md", "# Reglas Tier 1\n")
    _write(root / "aecb-agy" / "hooks.json", json.dumps(HOOKS))
    return root


@pytest.fixture
def plugin(tmp_path: Path, repo: Path) -> Path:
    """Instalación sana de la fase generic, con su manifiesto y el script del hook dentro del plugin."""
    dest = tmp_path / "home" / ".gemini" / "config" / "plugins" / "aecb-agy"
    shutil.copytree(repo / "skills" / "s1", dest / "skills" / "s1")
    shutil.copytree(repo / "aecb-agy" / "skills" / "aecb-doctor", dest / "skills" / "aecb-doctor")
    _write(dest / "agents" / "a1.md", (repo / "agents" / "a1.md").read_text(encoding="utf-8"))
    _write(dest / "rules" / "AGENTS.md", (repo / "rules" / "AGENTS.md").read_text(encoding="utf-8"))
    for rel in ("plugin.json", "hooks.json"):
        _write(dest / rel, (repo / "aecb-agy" / rel).read_text(encoding="utf-8"))
    _write(dest / "scripts" / "check.py", "print('ok')\n")
    (dest / ".data").mkdir()
    im.write_manifest(dest, im.InstallManifest("agy", "generic", "1.0.0", "abc1234def", "2026-11-20T00:00:00+00:00", str(repo)))
    return dest


def _ctx(tmp_path: Path, plugin_dir: Path, repo: Path = None, project: Path = None) -> doc.AgyContext:
    argv = ["--home", str(tmp_path / "home"), "--plugin-dir", str(plugin_dir), "--project", str(project or tmp_path)]
    if repo is not None:
        argv += ["--repo-root", str(repo)]
    return doc.build_context(doc.parse_args(argv))


def _run(ctx: doc.AgyContext, check_id: str) -> core.CheckResult:
    return doc.REGISTRY[check_id](ctx)


@pytest.fixture
def interpreters(monkeypatch):
    """Simula python ≥ 3.10 y pwsh 7 en el PATH."""
    monkeypatch.setattr(core, "which", lambda name: f"/usr/bin/{name}" if name in ("python", "python3", "pwsh") else None)
    monkeypatch.setattr(core, "interpreter_version", lambda binary, flag="--version": (7, 4, 0) if "pwsh" in binary else (3, 12, 1))


def test_registry_matches_catalog():
    core.validate_registry(doc.REGISTRY)
    assert tuple(doc.REGISTRY) == core.CATALOG_IDS


def test_healthy_install_has_no_fail(tmp_path: Path, repo: Path, plugin: Path, interpreters, monkeypatch):
    monkeypatch.setattr(doc, "git_hooks_installed", lambda root: True)
    monkeypatch.setattr("audit_plugin_parity.audit_parity", lambda root: type("R", (), {"discrepancies": ()})())
    ctx = _ctx(tmp_path, plugin, repo)
    results = {r.check_id: r for r in core.run_checks(doc.REGISTRY, ctx)}
    statuses = {cid: r.status for cid, r in results.items()}
    assert core.STATUS_FAIL not in statuses.values(), {cid: r.message for cid, r in results.items()}
    for cid in ("DOC-02", "DOC-03", "DOC-04", "DOC-05", "DOC-06", "DOC-07", "DOC-08", "DOC-09", "DOC-10", "DOC-12", "DOC-14"):
        assert statuses[cid] == core.STATUS_PASS, (cid, results[cid].message, results[cid].evidence)
    assert statuses["DOC-01"] == core.STATUS_SKIP  # 'antigravity' no está en el PATH simulado
    assert statuses["DOC-13"] == core.STATUS_SKIP
    assert "fase 'generic'" in results["DOC-06"].message


def test_missing_plugin_fails_and_skips_install_checks(tmp_path: Path, repo: Path):
    ctx = _ctx(tmp_path, tmp_path / "no-existe", repo)
    assert _run(ctx, "DOC-02").status == core.STATUS_FAIL
    assert _run(ctx, "DOC-02").fix is not None
    for cid in ("DOC-03", "DOC-04", "DOC-05", "DOC-06", "DOC-07", "DOC-08", "DOC-09"):
        assert _run(ctx, cid).status == core.STATUS_SKIP


def test_bad_manifest_and_missing_rules(tmp_path: Path, repo: Path, plugin: Path):
    (plugin / "plugin.json").write_text('{"name": "otro"}', encoding="utf-8")
    (plugin / "rules" / "AGENTS.md").write_text("", encoding="utf-8")
    ctx = _ctx(tmp_path, plugin, repo)
    assert _run(ctx, "DOC-03").status == core.STATUS_FAIL
    assert _run(ctx, "DOC-05").status == core.STATUS_FAIL
    (plugin / "plugin.json").write_text("{roto", encoding="utf-8")
    assert _run(ctx, "DOC-03").status == core.STATUS_FAIL


def test_rules_drift_and_version_mismatch_warn(tmp_path: Path, repo: Path, plugin: Path):
    (plugin / "rules" / "AGENTS.md").write_text("# Reglas antiguas\n", encoding="utf-8")
    (repo / "aecb-agy" / "plugin.json").write_text('{"name": "aecb-agy", "version": "2.0.0"}', encoding="utf-8")
    (plugin / im.MANIFEST_FILE).unlink()
    ctx = _ctx(tmp_path, plugin, repo)
    rules = _run(ctx, "DOC-05")
    assert rules.status == core.STATUS_WARN and rules.fix is not None
    version = _run(ctx, "DOC-04")
    assert version.status == core.STATUS_WARN
    assert any("2.0.0" in item for item in version.evidence + (version.message,))
    drift = _run(ctx, "DOC-07")
    assert drift.status == core.STATUS_WARN and "distinto rules/AGENTS.md" in drift.evidence


def test_catalog_detects_missing_phase_items_and_bad_frontmatter(tmp_path: Path, repo: Path, plugin: Path):
    shutil.rmtree(plugin / "skills" / "aecb-doctor")
    _write(plugin / "skills" / "rota" / "SKILL.md", "sin frontmatter")
    ctx = _ctx(tmp_path, plugin, repo)
    catalog = _run(ctx, "DOC-06")
    assert catalog.status == core.STATUS_WARN
    assert "aecb-doctor" in catalog.evidence[0]
    assert any("rota" in item for item in catalog.evidence)
    assert _run(ctx, "DOC-08").status == core.STATUS_WARN


def test_expected_catalog_for_all_and_unknown_phase(repo: Path):
    skills, agents = doc.expected_catalog(repo, "all")
    assert skills == ("aecb-doctor", "extra", "s1") and agents == ("a1.md",)
    assert doc.expected_catalog(repo, "app") is None
    assert doc.expected_catalog(None, "generic") is None
    assert doc.expected_catalog(repo, "generic") == (("s1", "aecb-doctor"), ("a1.md",))


def test_hooks_with_relative_scripts_warn(tmp_path: Path, repo: Path, plugin: Path, interpreters):
    hooks = {"g": {"PreToolUse": [{"hooks": [
        {"command": "python scripts/py/safety_check.py"},
        {"command": "python scripts/py/safety_check.py"},
        {"command": "nope /abs/missing.py"},
    ]}]}}
    (plugin / "hooks.json").write_text(json.dumps(hooks), encoding="utf-8")
    result = _run(_ctx(tmp_path, plugin, repo), "DOC-09")
    assert result.status == core.STATUS_WARN
    assert len(result.evidence) == 3  # relativo (sin duplicar), intérprete ausente, ruta absoluta inexistente
    assert any("es relativo" in e for e in result.evidence)


def test_hooks_json_invalid_or_absent(tmp_path: Path, repo: Path, plugin: Path):
    (plugin / "hooks.json").write_text("{roto", encoding="utf-8")
    ctx = _ctx(tmp_path, plugin, repo)
    assert _run(ctx, "DOC-09").status == core.STATUS_FAIL
    (plugin / "hooks.json").unlink()
    assert _run(ctx, "DOC-09").status == core.STATUS_WARN


def test_split_command_and_iter_hooks():
    assert doc.split_command('python "scripts/a b.py" -X') == ("python", ["scripts/a b.py"])
    assert doc.split_command("") == ("", [])
    assert doc.iter_hook_commands({"g": {"Stop": [{"hooks": [{"command": "x"}, {"type": "command"}]}]}, "bad": 1}) == ["x"]


def test_interpreters_pass_without_pwsh(tmp_path: Path, plugin: Path, monkeypatch):
    monkeypatch.setattr(core, "which", lambda name: "/usr/bin/python3" if name == "python3" else None)
    monkeypatch.setattr(core, "interpreter_version", lambda binary, flag="--version": (3, 12, 0))
    result = _run(_ctx(tmp_path, plugin), "DOC-10")
    assert result.status == core.STATUS_PASS and "Python" in result.message


def test_interpreters_reject_old_python(tmp_path: Path, plugin: Path, monkeypatch):
    monkeypatch.setattr(core, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(core, "interpreter_version", lambda binary, flag="--version": (3, 11, 9))
    result = _run(_ctx(tmp_path, plugin), "DOC-10")
    assert result.status == core.STATUS_FAIL and "3.11.9" in result.message


def test_smoke_skips_without_python_and_checks_output(tmp_path: Path, repo: Path, plugin: Path, monkeypatch):
    monkeypatch.setattr(core, "which", lambda name: None)
    assert _run(_ctx(tmp_path, plugin, repo), "DOC-11").status == core.STATUS_SKIP
    _write(repo / "scripts" / "py" / "hook_safety.py", "# fake")
    monkeypatch.setattr(core, "which", lambda name: "/usr/bin/python3")
    outputs = iter([(0, '{"decision":"deny"}', ""), (0, '{"decision":"allow"}', "")])
    monkeypatch.setattr(core, "run_capture", lambda *a, **k: next(outputs))
    assert _run(_ctx(tmp_path, plugin, repo), "DOC-11").status == core.STATUS_PASS
    outputs = iter([(0, '{"decision":"allow"}', ""), (0, '{"decision":"allow"}', "")])
    assert _run(_ctx(tmp_path, plugin, repo), "DOC-11").status == core.STATUS_FAIL


def test_data_dir_missing_offers_fix_and_legacy_is_reported(tmp_path: Path, repo: Path, plugin: Path, monkeypatch):
    monkeypatch.delenv(doc.ENV_PLUGIN_DATA, raising=False)
    shutil.rmtree(plugin / ".data")
    (plugin.parent / "everything-claude-code").mkdir()
    _write(plugin / "agents" / "viejo.md", AGENT.format(name="viejo"))
    result = _run(_ctx(tmp_path, plugin, repo), "DOC-12")
    assert result.status == core.STATUS_WARN
    assert result.fix is not None and result.fix.func is not None
    assert any("everything-claude-code" in e for e in result.evidence)
    assert any("viejo.md" in e for e in result.evidence)
    result.fix.func()
    assert (plugin / ".data").is_dir()


def test_data_dir_from_env(tmp_path: Path, plugin: Path, monkeypatch):
    monkeypatch.setenv(doc.ENV_PLUGIN_DATA, str(tmp_path / "datos"))
    assert doc.data_dir(_ctx(tmp_path, plugin)) == tmp_path / "datos"


def test_project_agents_dir(tmp_path: Path, repo: Path, plugin: Path):
    project = tmp_path / "proyecto"
    _write(project / ".agents" / "skills" / "s1" / "SKILL.md", SKILL.format(name="s1"))
    _write(project / ".agents" / "rules" / "local.md", "")
    result = _run(_ctx(tmp_path, plugin, repo, project), "DOC-13")
    assert result.status == core.STATUS_WARN
    assert any("ocultan" in e for e in result.evidence)
    assert any("vacío" in e for e in result.evidence)
    (project / ".agents" / "rules" / "local.md").write_text("# ok\n", encoding="utf-8")
    shutil.rmtree(project / ".agents" / "skills" / "s1")
    assert _run(_ctx(tmp_path, plugin, repo, project), "DOC-13").status == core.STATUS_PASS


def test_repo_check_skips_without_repo_and_reports_parity(tmp_path: Path, repo: Path, plugin: Path, monkeypatch):
    monkeypatch.setattr(doc.core, "find_repo_root", lambda start: None)
    (plugin / im.MANIFEST_FILE).unlink()
    assert _run(_ctx(tmp_path, plugin), "DOC-14").status == core.STATUS_SKIP
    assert _run(_ctx(tmp_path, plugin), "DOC-07").status == core.STATUS_SKIP
    monkeypatch.setattr(doc, "git_hooks_installed", lambda root: False)
    result = _run(_ctx(tmp_path, plugin, repo), "DOC-14")
    assert result.status == core.STATUS_WARN  # el repo falso no tiene paridad real ni git hooks


def test_repo_root_from_manifest(tmp_path: Path, repo: Path, plugin: Path):
    ctx = _ctx(tmp_path, plugin)
    assert ctx.repo_root == repo.resolve()
    assert ctx.phase == "generic"


def test_sync_fix_uses_python_aecb_sync(tmp_path: Path, repo: Path, plugin: Path, monkeypatch):
    monkeypatch.setattr(core, "which", lambda name: "/usr/bin/python3" if name == "python3" else None)
    fix = doc.sync_fix(_ctx(tmp_path, plugin, repo))
    assert fix.argv[0] == "/usr/bin/python3"
    assert fix.argv[1].endswith("aecb_sync.py")
    assert "--phase" in fix.argv and "generic" in fix.argv
    assert "--dest" in fix.argv and str(plugin) in fix.argv
    assert "--clean" not in fix.argv
    monkeypatch.setattr(core, "which", lambda name: None)
    fix_fallback = doc.sync_fix(_ctx(tmp_path, plugin, repo))
    assert fix_fallback.argv[0] == sys.executable


def test_cli_json_and_list_checks(tmp_path: Path, repo: Path, plugin: Path, capsys):
    assert doc.main(["--list-checks"]) == 0
    assert len(json.loads(capsys.readouterr().out)) == len(core.CATALOG_IDS)
    code = doc.main(["--json", "--home", str(tmp_path / "home"), "--repo-root", str(repo), "--only", "DOC-02,DOC-05"])
    data = json.loads(capsys.readouterr().out)
    assert code == 0
    assert [c["id"] for c in data["checks"]] == ["DOC-02", "DOC-05"]
    assert data["version"] == "1.0.0"


def test_read_only_without_fix(tmp_path: Path, repo: Path, plugin: Path, capsys):
    before = {p: p.stat().st_mtime_ns for p in plugin.rglob("*")}
    doc.main(["--home", str(tmp_path / "home"), "--repo-root", str(repo)])
    capsys.readouterr()
    assert before == {p: p.stat().st_mtime_ns for p in plugin.rglob("*")}


def test_real_generic_install_from_this_repo(tmp_path: Path):
    """Integración: aecb_sync.py instala la fase generic del repo real y el doctor la valida."""
    dest = tmp_path / "home" / ".gemini" / "config" / "plugins" / "aecb"
    subprocess.run(
        [sys.executable, str(_REPO_ROOT / "scripts" / "py" / "aecb_sync.py"), "--phase", "generic", "--dest", str(dest)],
        check=True, capture_output=True, timeout=120,
    )
    manifest = im.read_manifest(dest)
    assert manifest is not None and manifest.profile == "generic"
    assert Path(manifest.source_repo).resolve() == _REPO_ROOT.resolve()
    ctx = _ctx(tmp_path, dest)
    for cid in ("DOC-02", "DOC-03", "DOC-05", "DOC-06", "DOC-07", "DOC-08"):
        result = doc.REGISTRY[cid](ctx)
        assert result.status == core.STATUS_PASS, (cid, result.message, result.evidence)


def test_doc14_skips_outside_aecb_repo(tmp_path: Path, plugin: Path):
    other = tmp_path / "consumer"
    (other / ".git").mkdir(parents=True)
    result = _run(_ctx(tmp_path, plugin, repo=other), "DOC-14")
    assert result.status == core.STATUS_SKIP
    assert "no es el repo aecb" in result.message


def test_doc07_detects_scripts_and_templates_drift(tmp_path: Path, repo: Path, plugin: Path):
    _write(repo / "scripts" / "py" / "demo.py", "print('v1')\n")
    _write(repo / "doc" / "00-governance" / "templates" / "TEMPLATE_BASE.md", "# Base\n")
    ctx = _ctx(tmp_path, plugin, repo)
    missing = _run(ctx, "DOC-07")
    assert missing.status == core.STATUS_WARN
    assert any("scripts/py/demo.py" in e for e in missing.evidence)
    assert any("templates/lifecycle/TEMPLATE_BASE.md" in e for e in missing.evidence)
    _write(plugin / "scripts" / "py" / "demo.py", "print('v1')\n")
    _write(plugin / "templates" / "lifecycle" / "TEMPLATE_BASE.md", "# Base\n")
    assert _run(ctx, "DOC-07").status == core.STATUS_PASS
    _write(plugin / "templates" / "lifecycle" / "TEMPLATE_BASE.md", "# Viejo\n")
    changed = _run(ctx, "DOC-07")
    assert changed.status == core.STATUS_WARN
    assert any("distinto templates/lifecycle/TEMPLATE_BASE.md" in e for e in changed.evidence)


def test_doc15_uses_project_dir_not_repo_root(tmp_path: Path, plugin: Path, monkeypatch):
    import agent_worktree  # noqa: PLC0415

    project = tmp_path / "consumer-project"
    project.mkdir()
    seen: list[Path] = []
    monkeypatch.setattr(
        agent_worktree,
        "doctor_findings",
        lambda start: (seen.append(start) or "WARN", "Falta el worktree de agy", []),
    )
    monkeypatch.setattr(agent_worktree, "init_argv", lambda start: ("python", "agent_worktree.py", "--repo", str(start), "init"))
    ctx = _ctx(tmp_path, plugin, repo=None, project=project)
    ctx_no_repo = doc.AgyContext(ctx.home, ctx.plugin_dir, None, project, ctx.manifest)
    res = _run(ctx_no_repo, "DOC-15")
    assert res.status == core.STATUS_WARN
    assert seen == [project]
    assert res.fix is not None and str(project) in res.fix.argv


def test_doc16_respects_home_flag(tmp_path: Path, repo: Path, plugin: Path, monkeypatch):
    import aecb_llm_locate as locate  # noqa: PLC0415

    fake_home = tmp_path / "custom-home"
    addon = fake_home / ".gemini" / "config" / "plugins" / "aecb-llm"
    _write(addon / "scripts" / "py" / "aecb_llm_mcp.py", "# mcp\n")
    _write(
        fake_home / ".gemini" / "antigravity" / "mcp_config.json",
        json.dumps({"mcpServers": {"aecb-llm": {"command": "python", "args": [str(addon / "scripts" / "py" / "aecb_llm_mcp.py")]}}}),
    )
    captured: dict = {}

    def fake_run_cli(root, args, cwd=None, timeout=20.0, environ=None):
        captured["root"] = root
        captured["args"] = list(args)
        captured["environ"] = dict(environ or {})
        return {"status": "PASS", "message": "ok", "version": "1.0.0"}

    monkeypatch.setattr(locate, "find", lambda environ=None, here=None: addon if (environ or {}).get("HOME") == str(fake_home) else None)
    monkeypatch.setattr(locate, "run_cli", fake_run_cli)
    ctx = doc.build_context(doc.parse_args(["--home", str(fake_home), "--plugin-dir", str(plugin), "--repo-root", str(repo), "--project", str(tmp_path)]))
    res = _run(ctx, "DOC-16")
    assert res.status == core.STATUS_PASS
    assert captured["root"] == addon
    assert "--registered" in captured["args"] and captured["args"][captured["args"].index("--registered") + 1] == "yes"
    assert captured["environ"].get("HOME") == str(fake_home)
    assert captured["environ"].get("USERPROFILE") == str(fake_home)


def test_agy_doctor_implements_harness_doctor_and_sibling_registry_check(tmp_path: Path, repo: Path, plugin: Path):
    import doctor_checks as checks  # noqa: PLC0415

    assert isinstance(doc.DOCTOR, checks.HarnessDoctor)
    reg = json.loads((repo / "harnesses.json").read_text(encoding="utf-8"))
    reg["harnesses"]["codex"] = {
        "name": "Codex",
        "dir": "aecb-codex",
        "plugin_id": "aecb-codex",
        "manifest": "plugin.json",
        "hooks": "hooks.json",
        "plugin_root_var": "CODEX_PLUGIN_ROOT",
    }
    _write(repo / "harnesses.json", json.dumps(reg))
    _write(repo / "aecb-codex" / "plugin.json", '{"name": "aecb-codex", "version": "9.9.9"}')
    res = _run(_ctx(tmp_path, plugin, repo), "DOC-04")
    assert res.status == core.STATUS_WARN
    assert "9.9.9" in " ".join((res.message, *res.evidence))


def test_aecb_doctor_in_process_all_json_and_plugin_root_var(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    import aecb_doctor  # noqa: PLC0415

    fake_repo = tmp_path / "syn-repo"
    _write(fake_repo / "harnesses.json", json.dumps({
        "version": 1,
        "harnesses": {
            "codex": {
                "name": "Codex",
                "dir": "aecb-codex",
                "plugin_id": "aecb-codex",
                "manifest": "plugin.json",
                "hooks": "hooks.json",
                "plugin_root_var": "CODEX_PLUGIN_ROOT",
            },
            "zed": {
                "name": "Zed",
                "dir": "aecb-zed",
                "plugin_id": "aecb-zed",
                "manifest": "plugin.json",
                "hooks": "hooks.json",
                "plugin_root_var": "ZED_PLUGIN_ROOT",
            },
        },
    }))
    _write(
        fake_repo / "aecb-codex" / "scripts" / "py" / "doctor_codex.py",
        "import doctor_checks as checks\n"
        "import doctor_core as core\n"
        "class CodexDoctor(checks.HarnessDoctor):\n"
        "    harness_id = 'codex'\n"
        "    target_name = 'aecb-codex'\n"
        "    def build_context(self, args): return type('C', (), {'project_dir': args.project or '.'})()\n"
        "    def report_meta(self, ctx): return ('/codex', '1.2.3')\n"
        "    def registry(self): return {cid: (lambda ctx, c=cid: core.result(c, core.STATUS_PASS, 'ok')) for cid in core.CATALOG_IDS}\n"
        "DOCTOR = CodexDoctor()\n",
    )
    assert aecb_doctor.current_harness({"ZED_PLUGIN_ROOT": "/zed"}, repo_root=fake_repo) == "zed"
    assert aecb_doctor.current_harness({"CODEX_PLUGIN_ROOT": "/codex"}, repo_root=fake_repo) == "codex"
    assert not hasattr(aecb_doctor, "subprocess")

    rc = aecb_doctor.main(["--harness", "all", "--json", "--repo-root", str(fake_repo), "--only", "DOC-01"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["codex"]["target"] == "aecb-codex"
    assert payload["codex"]["version"] == "1.2.3"
    assert payload["codex"]["summary"]["PASS"] == 1
    assert payload["zed"]["status"] == "SKIP"
def test_python3_only_host_passes_doc07_doc09_doc10_doc11(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Instalación limpia en un host solo con python3 (sin `python` en PATH) pasa DOC-07, DOC-09, DOC-10 y DOC-11."""
    import aecb_python  # noqa: PLC0415
    import aecb_sync  # noqa: PLC0415

    dest = tmp_path / "home" / ".gemini" / "config" / "plugins" / "aecb-agy"
    resolved_py = aecb_python.normalize_python_path(sys.executable)
    assert aecb_sync.main(["--phase", "generic", "--dest", str(dest), "--aecb-root", str(_REPO_ROOT), "--python", resolved_py]) == 0

    def python3_only_which(name: str):
        if name == "python":
            return None
        if name in ("python3", resolved_py, sys.executable):
            return sys.executable
        return None

    monkeypatch.setattr(core, "which", python3_only_which)
    ctx = _ctx(tmp_path, dest)
    for cid in ("DOC-07", "DOC-09", "DOC-10", "DOC-11"):
        res = _run(ctx, cid)
        assert res.status == core.STATUS_PASS, (cid, res.message, res.evidence)


@pytest.mark.parametrize(
    "raw_python,expected_interp",
    [
        ("/opt/my env/bin/python3", "/opt/my env/bin/python3"),
        (r"C:\Program Files\Python312\python.exe", "C:/Program Files/Python312/python.exe"),
    ],
)
def test_hooks_with_spaced_python_path_split_and_doc07_doc09_pass(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    raw_python: str,
    expected_interp: str,
):
    """Rutas de Python con espacios (POSIX y Windows) generan JSON válido, parseable y pasan DOC-07 y DOC-09."""
    import aecb_sync  # noqa: PLC0415

    dest = tmp_path / "home" / ".gemini" / "config" / "plugins" / "aecb-agy"
    assert aecb_sync.main(["--phase", "generic", "--dest", str(dest), "--aecb-root", str(_REPO_ROOT), "--python", raw_python]) == 0

    data = json.loads((dest / "hooks.json").read_text(encoding="utf-8"))
    commands = doc.iter_hook_commands(data)
    assert len(commands) == 29
    for cmd in commands:
        interp, scripts = doc.split_command(cmd)
        assert interp == expected_interp
        assert len(scripts) == 1 and Path(scripts[0]).is_file()

    monkeypatch.setattr(core, "which", lambda name: expected_interp if name == expected_interp else None)
    ctx = _ctx(tmp_path, dest)
    assert _run(ctx, "DOC-07").status == core.STATUS_PASS
    assert _run(ctx, "DOC-09").status == core.STATUS_PASS


def test_doc09_missing_interpreter_warns_with_sync_fix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Si el binario Python desaparece tras instalar, DOC-09 avisa y propone sync_fix."""
    import aecb_sync  # noqa: PLC0415

    dest = tmp_path / "home" / ".gemini" / "config" / "plugins" / "aecb-agy"
    gone_py = "/opt/deleted-venv/bin/python3"
    assert aecb_sync.main(["--phase", "generic", "--dest", str(dest), "--aecb-root", str(_REPO_ROOT), "--python", gone_py]) == 0

    monkeypatch.setattr(core, "which", lambda name: "/usr/bin/python3" if name == "python3" else None)
    ctx = _ctx(tmp_path, dest)
    res = _run(ctx, "DOC-09")
    assert res.status == core.STATUS_WARN
    assert any(gone_py in item for item in res.evidence)
    assert res.fix is not None and any("aecb_sync.py" in arg for arg in res.fix.argv)

