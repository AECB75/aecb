#!/usr/bin/env python3
"""Pruebas del núcleo común de los doctors (doctor_core.py) y del manifiesto de instalación."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import doctor_core as core  # noqa: E402
import install_manifest as im  # noqa: E402


def _ok(check_id: str):
    return lambda ctx: core.result(check_id, core.STATUS_PASS, "ok")


def _registry(**overrides):
    registry = {cid: _ok(cid) for cid in core.CATALOG_IDS}
    registry.update(overrides)
    return registry


# --------------------------------------------------------------------------- #
# Catálogo y registro
# --------------------------------------------------------------------------- #
def test_catalog_has_unique_sequential_ids():
    assert core.CATALOG_IDS == tuple(f"DOC-{n:02d}" for n in range(1, 21))
    assert json.loads(core.catalog_json())[0] == {"id": "DOC-01", "name": "Runtime del harness", "scope": core.SCOPE_INSTALL}


def test_validate_registry_rejects_missing_and_extra_ids():
    registry = _registry()
    del registry["DOC-07"]
    with pytest.raises(ValueError, match="DOC-07"):
        core.validate_registry(registry)
    with pytest.raises(ValueError, match="DOC-99"):
        core.validate_registry(_registry(**{"DOC-99": _ok("DOC-99")}))


def test_select_ids_keeps_catalog_order():
    assert core.select_ids(["doc-05", "DOC-01"]) == ("DOC-01", "DOC-05")
    assert "DOC-14" not in core.select_ids(skip=["DOC-14"])
    assert core.split_ids("DOC-01, ,DOC-02") == ["DOC-01", "DOC-02"]


# --------------------------------------------------------------------------- #
# Runner
# --------------------------------------------------------------------------- #
def test_run_checks_converts_exceptions_and_timeouts_into_fail():
    def boom(ctx):
        raise RuntimeError("roto")

    def slow(ctx):
        time.sleep(1)
        return core.result("DOC-02", core.STATUS_PASS, "tarde")

    results = core.run_checks(_registry(**{"DOC-01": boom, "DOC-02": slow}), None, ["DOC-01", "DOC-02", "DOC-03"], timeout_s=0.2)
    assert [r.status for r in results] == [core.STATUS_FAIL, core.STATUS_FAIL, core.STATUS_PASS]
    assert "roto" in results[0].message
    assert "Timeout" in results[1].message


def test_run_checks_rejects_results_with_wrong_id_or_status():
    bad_id = lambda ctx: core.result("DOC-09", core.STATUS_PASS, "x")  # noqa: E731
    bad_status = lambda ctx: core.CheckResult("DOC-02", "MAYBE", "x")  # noqa: E731
    results = core.run_checks(_registry(**{"DOC-01": bad_id, "DOC-02": bad_status}), None, ["DOC-01", "DOC-02"])
    assert all(r.status == core.STATUS_FAIL for r in results)


def test_exit_code_and_strict():
    warn = core.Report("t", "", "", (core.result("DOC-01", core.STATUS_WARN, "w"),))
    fail = core.Report("t", "", "", (core.result("DOC-01", core.STATUS_FAIL, "f"),))
    assert core.exit_code(warn) == core.EXIT_OK
    assert core.exit_code(warn, strict=True) == core.EXIT_FAILED
    assert core.exit_code(fail) == core.EXIT_FAILED


# --------------------------------------------------------------------------- #
# Salida
# --------------------------------------------------------------------------- #
def _sample_report() -> core.Report:
    fix = core.FixAction("Re-sincronizar", ("bash", "aecb sync.sh"))
    return core.Report(
        "aecb (Antigravity)",
        "/p",
        "4.1.0",
        (
            core.result("DOC-01", core.STATUS_PASS, "bien", "detalle oculto"),
            core.result("DOC-05", core.STATUS_FAIL, "mal", "evidencia", fix=fix),
            core.result("DOC-13", core.STATUS_SKIP, "no aplica"),
        ),
    )


def test_render_text_shows_fix_and_summary_without_color():
    text = core.render_text(_sample_report())
    assert "[FAIL] DOC-05 Reglas Tier 1: mal" in text
    assert '→ Arreglo: bash "aecb sync.sh"' in text
    assert "detalle oculto" not in text
    assert "1 PASS · 0 WARN · 1 FAIL · 1 SKIP  (3 checks)" in text
    assert "\033[" not in text
    assert "detalle oculto" in core.render_text(_sample_report(), color=True, verbose=True)


def test_render_json_matches_schema():
    data = json.loads(core.render_json(_sample_report()))
    assert set(data) == {"target", "plugin_dir", "version", "summary", "checks"}
    assert data["summary"] == {"PASS": 1, "WARN": 0, "FAIL": 1, "SKIP": 1}
    assert data["checks"][1] == {
        "id": "DOC-05", "name": "Reglas Tier 1", "scope": core.SCOPE_INSTALL, "status": "FAIL",
        "message": "mal", "evidence": ["evidencia"], "fix": 'bash "aecb sync.sh"',
    }


# --------------------------------------------------------------------------- #
# Arreglos
# --------------------------------------------------------------------------- #
def test_collect_fixes_dedupes_and_ignores_pass():
    fix = core.FixAction("A", ("x",))
    results = [
        core.result("DOC-01", core.STATUS_WARN, "w", fix=fix),
        core.result("DOC-02", core.STATUS_FAIL, "f", fix=core.FixAction("A", ("x",))),
        core.result("DOC-03", core.STATUS_PASS, "p", fix=core.FixAction("B", ("y",))),
    ]
    assert [f.description for f in core.collect_fixes(results)] == ["A"]


def test_apply_fixes_without_tty_or_yes_changes_nothing(tmp_path: Path, monkeypatch):
    target = tmp_path / "nuevo"
    monkeypatch.setattr(sys, "stdin", None)
    lines = []
    fixes = [core.FixAction("Crear", func=lambda: target.mkdir())]
    assert core.apply_fixes(fixes, assume_yes=False, out=lines.append) == 0
    assert not target.exists()
    assert any("--fix --yes" in line for line in lines)


def test_apply_fixes_with_yes_runs_func_and_argv(tmp_path: Path):
    target = tmp_path / "nuevo"
    fixes = [
        core.FixAction("Crear", func=lambda: target.mkdir()),
        core.FixAction("Python", (sys.executable, "-c", "print('ok')")),
        core.FixAction("Roto", (sys.executable, "-c", "import sys; sys.exit(3)")),
        core.FixAction("Vacío"),
    ]
    lines = []
    assert core.apply_fixes(fixes, assume_yes=True, out=lines.append) == 2
    assert target.is_dir()
    assert core.apply_fixes([], assume_yes=True, out=lines.append) == 0


def test_apply_fixes_asks_each_action(tmp_path: Path, monkeypatch):
    class FakeTty:
        def isatty(self):
            return True

    monkeypatch.setattr(sys, "stdin", FakeTty())
    created = []
    fixes = [core.FixAction("Uno", func=lambda: created.append(1)), core.FixAction("Dos", func=lambda: created.append(2))]
    answers = iter(["s", "n"])
    core.apply_fixes(fixes, assume_yes=False, ask=lambda prompt: next(answers), out=lambda line: None)
    assert created == [1]


def test_finish_routes_fix_output_to_stderr_in_json(capsys, monkeypatch):
    monkeypatch.setattr(sys, "stdin", None)
    args = core.build_parser("t").parse_args(["--json", "--fix"])
    assert core.finish(_sample_report(), args) == core.EXIT_FAILED
    captured = capsys.readouterr()
    assert json.loads(captured.out)["summary"]["FAIL"] == 1
    assert "Plan de arreglos" in captured.err


# --------------------------------------------------------------------------- #
# Utilidades
# --------------------------------------------------------------------------- #
def test_compare_trees_normalizes_crlf(tmp_path: Path):
    a, b = tmp_path / "a", tmp_path / "b"
    for base in (a, b):
        (base / "x").mkdir(parents=True)
    (a / "x" / "same.md").write_bytes(b"hola\n")
    (b / "x" / "same.md").write_bytes(b"hola\r\n")
    (a / "x" / "changed.md").write_text("1", encoding="utf-8")
    (b / "x" / "changed.md").write_text("2", encoding="utf-8")
    (a / "only-a.md").write_text("a", encoding="utf-8")
    (b / "only-b.md").write_text("b", encoding="utf-8")
    (b / core.MANIFEST_FILE).write_text("{}", encoding="utf-8")
    (b / "__pycache__").mkdir()
    (b / "__pycache__" / "m.pyc").write_bytes(b"\0")
    (a / ".agents" / "instincts").mkdir(parents=True)
    (a / ".agents" / "instincts" / "observations.jsonl").write_text("{}\n", encoding="utf-8")
    diff = core.compare_trees(core.list_tree(a), core.list_tree(b))
    assert diff.missing == ("only-a.md",)
    assert diff.changed == ("x/changed.md",)
    assert diff.extra == ("only-b.md",)
    assert not diff.clean
    assert diff.summary() == "1 faltan, 1 distintos, 1 sobrantes"
    assert diff.sample(2) == ("falta only-a.md", "distinto x/changed.md")


def test_frontmatter_and_budget_helpers(tmp_path: Path):
    skills, agents = tmp_path / "skills", tmp_path / "agents"
    (skills / "good").mkdir(parents=True)
    (skills / "good" / "SKILL.md").write_text("---\nname: good\ndescription: \"corta\"\n---\n", encoding="utf-8")
    (skills / "long").mkdir()
    (skills / "long" / "SKILL.md").write_text(f"---\ndescription: {'x' * 141}\n---\n", encoding="utf-8")
    (skills / "empty").mkdir()
    agents.mkdir()
    (agents / "README.md").write_text("# no es agente", encoding="utf-8")
    (agents / "a.md").write_text("---\nname: a\n---\n", encoding="utf-8")
    (agents / "b.md").write_text(f"---\ndescription: {'y' * 121}\n---\n", encoding="utf-8")
    problems = core.frontmatter_problems(skills, agents)
    assert len(problems) == 4
    assert core.frontmatter_value("sin frontmatter", "description") is None

    rules = tmp_path / "AGENTS.md"
    assert core.rules_budget_problems(rules) == ["'AGENTS.md' falta o está vacío."]
    rules.write_text("x" * 70_000, encoding="utf-8")
    assert len(core.rules_budget_problems(rules)) == 2
    rules.write_text("# reglas\n", encoding="utf-8")
    assert core.rules_budget_problems(rules) == []


def test_misc_helpers(tmp_path: Path):
    assert core.parse_version("Python 3.12.4") == (3, 12, 4)
    assert core.parse_version("v2.1") == (2, 1, 0)
    assert core.parse_version("nada") is None
    assert core.is_windows_store_alias(r"C:\Users\x\AppData\Local\Microsoft\WindowsApps\python.exe")
    assert not core.is_windows_store_alias("/usr/bin/python3")
    assert core.writable_dir(tmp_path / "a" / "b")
    assert core.run_capture(["/no/existe/bin"])[0] == -1
    code, out, _ = core.run_capture([sys.executable, "-c", "import sys; print(sys.stdin.read())"], stdin="eco")
    assert (code, out.strip()) == (0, "eco")
    assert core.interpreter_version(sys.executable) == tuple(sys.version_info[:3])
    ok, message = core.required_interpreter(("no-existe-python",), (3, 10, 0), "Python")
    assert not ok and "no está en el PATH" in message
    assert core.load_json(tmp_path / "nada.json") is None
    (tmp_path / "lista.json").write_text("[1]", encoding="utf-8")
    assert core.load_json_dict(tmp_path / "lista.json") is None


def test_required_interpreter_windows_store(monkeypatch):
    store_py = r"C:\Users\x\AppData\Local\Microsoft\WindowsApps\python.exe"
    monkeypatch.setattr(core, "which", lambda name: store_py if name == "python" else None)

    monkeypatch.setattr(core, "interpreter_version", lambda _path: None)
    ok_stub, msg_stub = core.required_interpreter(("python",), (3, 10, 0), "Python")
    assert not ok_stub and "no está en el PATH" in msg_stub

    monkeypatch.setattr(core, "interpreter_version", lambda _path: (3, 13, 14))
    ok_real, msg_real = core.required_interpreter(("python",), (3, 10, 0), "Python")
    assert ok_real and "3.13.14" in msg_real


def test_find_repo_root(tmp_path: Path):
    (tmp_path / "aecb-cc").mkdir()
    (tmp_path / "aecb-agy").mkdir()
    (tmp_path / "harnesses.json").write_text('{"harnesses": {}}', encoding="utf-8")
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)
    assert core.find_repo_root(nested) == tmp_path
    assert core.find_repo_root(Path("/")) is None


# --------------------------------------------------------------------------- #
# Manifiesto de instalación
# --------------------------------------------------------------------------- #
def _fake_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "aecb-cc" / ".claude-plugin").mkdir(parents=True)
    (repo / "aecb-agy").mkdir()
    (repo / "aecb-agy" / "plugin.json").write_text('{"name": "aecb-agy", "version": "4.1.0"}', encoding="utf-8")
    (repo / "aecb-cc" / ".claude-plugin" / "plugin.json").write_text('{"name": "aecb-cc", "version": "4.2.0"}', encoding="utf-8")
    return repo


def test_manifest_roundtrip(tmp_path: Path):
    repo = _fake_repo(tmp_path)
    now = datetime(2026, 11, 20, 23, 0, 0, 123, tzinfo=timezone.utc)
    manifest = im.build_manifest(repo, im.HARNESS_CLAUDE, "full", now=now)
    assert manifest.version == "4.2.0"
    assert manifest.installed_at == "2026-11-20T23:00:00+00:00"
    assert manifest.commit == ""  # no es un repo git
    im.write_manifest(tmp_path / "dest", manifest)
    assert im.read_manifest(tmp_path / "dest") == manifest
    assert im.build_manifest(repo, im.HARNESS_AGY, "generic").version == "4.1.0"


def test_read_manifest_tolerates_missing_or_corrupt(tmp_path: Path):
    assert im.read_manifest(tmp_path) is None
    (tmp_path / im.MANIFEST_FILE).write_text("{no json", encoding="utf-8")
    assert im.read_manifest(tmp_path) is None
    (tmp_path / im.MANIFEST_FILE).write_text('{"profile": "x"}', encoding="utf-8")
    assert im.read_manifest(tmp_path) is None
    (tmp_path / im.MANIFEST_FILE).write_text("[]", encoding="utf-8")
    assert im.read_manifest(tmp_path) is None
    assert im.read_version(tmp_path, im.HARNESS_AGY) == ""


def test_manifest_cli_write_show_and_never_abort(tmp_path: Path, capsys):
    repo = _fake_repo(tmp_path)
    dest = tmp_path / "plugin"
    assert im.main(["show", "--dest", str(dest)]) == 1
    assert im.main(["write", "--dest", str(dest), "--harness", "agy", "--profile", "all", "--repo-root", str(repo)]) == 0
    assert im.main(["show", "--dest", str(dest)]) == 0
    assert '"profile": "all"' in capsys.readouterr().out
    blocker = tmp_path / "fichero"
    blocker.write_text("x", encoding="utf-8")
    assert im.main(["write", "--dest", str(blocker / "sub"), "--repo-root", str(repo)]) == 0
    assert "No se pudo escribir" in capsys.readouterr().err


def test_repo_check_gets_a_longer_timeout():
    assert core.check_timeout("DOC-14", 5.0) == core.REPO_CHECK_TIMEOUT_S
    assert core.check_timeout("DOC-01", 5.0) == 5.0
    assert core.check_timeout("DOC-14", 60.0) == 60.0


def test_posix_shell_skips_wsl_launcher_on_windows(tmp_path, monkeypatch):
    """#122: en Windows, `bash` puede ser el de WSL (System32); los hooks y los tests necesitan Git Bash."""
    assert core.is_wsl_launcher(r"C:\Windows\System32\bash.exe")
    assert core.is_wsl_launcher(r"C:\Users\x\AppData\Local\Microsoft\WindowsApps\bash.exe")
    assert not core.is_wsl_launcher(r"C:\Program Files\Git\bin\bash.exe")
    git_root = tmp_path / "Git"
    (git_root / "cmd").mkdir(parents=True)
    (git_root / "bin").mkdir()
    (git_root / "bin" / "bash.exe").write_text("", encoding="utf-8")
    paths = {"bash": r"C:\Windows\System32\bash.exe", "git": str(git_root / "cmd" / "git.exe")}
    monkeypatch.setattr(core, "which", paths.get)
    monkeypatch.setattr(core.sys, "platform", "win32")
    monkeypatch.delenv("CLAUDE_CODE_GIT_BASH_PATH", raising=False)
    assert core.posix_shell("bash") == str(git_root / "bin" / "bash.exe")
    monkeypatch.setattr(core.sys, "platform", "linux")
    assert core.posix_shell("bash") == r"C:\Windows\System32\bash.exe"


def test_check_legacy_passes_on_clean_home_and_fails_with_leftovers(tmp_path: Path, monkeypatch):
    import aecb_migrate  # el único módulo que conoce los nombres anteriores

    for key in [k for k in os.environ if k.startswith(aecb_migrate.OLD_ENV_PREFIX)]:
        monkeypatch.delenv(key)
    home = tmp_path / "home"
    home.mkdir()
    assert core.check_legacy(tmp_path / "proyecto", home).status == core.STATUS_PASS
    (home / f".{aecb_migrate.OLD}").mkdir()
    result = core.check_legacy(tmp_path / "proyecto", home)
    assert result.status == core.STATUS_FAIL and result.fix is not None
    assert result.fix.argv[1].endswith("aecb_migrate.py") and "--yes" in result.fix.argv


# --------------------------------------------------------------------------- #
# Git hooks (DOC-14): checkout principal, worktree y core.hooksPath (#210)
# --------------------------------------------------------------------------- #
def _git(cwd: Path, *args: str) -> None:
    import subprocess
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, timeout=30)


def _install_hooks(hooks_dir: Path) -> None:
    hooks_dir.mkdir(parents=True, exist_ok=True)
    for name in core.REQUIRED_GIT_HOOKS:
        (hooks_dir / name).write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")


@pytest.fixture
def git_repo(tmp_path: Path) -> Path:
    if core.which("git") is None:
        pytest.skip("necesita git")
    main = tmp_path / "aecb"
    main.mkdir()
    _git(main, "init", "-q")
    _git(main, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "init")
    return main


def test_git_hooks_missing_then_installed_in_main_checkout(git_repo: Path):
    assert not core.git_hooks_installed(git_repo)
    _install_hooks(git_repo / ".git" / "hooks")
    assert core.git_hooks_dir(git_repo) == (git_repo / ".git" / "hooks").resolve()
    assert core.git_hooks_installed(git_repo)


def test_git_hooks_resolved_from_worktree(git_repo: Path, tmp_path: Path):
    worktree = tmp_path / "aecb-claude"
    _git(git_repo, "worktree", "add", "-q", "--detach", str(worktree))
    assert (worktree / ".git").is_file()  # en un worktree .git es un fichero
    assert not core.git_hooks_installed(worktree)
    _install_hooks(git_repo / ".git" / "hooks")
    assert core.git_hooks_dir(worktree) == (git_repo / ".git" / "hooks").resolve()
    assert core.git_hooks_installed(worktree)


def test_git_hooks_honor_core_hooks_path(git_repo: Path, tmp_path: Path):
    _install_hooks(git_repo / ".git" / "hooks")
    _git(git_repo, "config", "core.hooksPath", ".githooks")
    assert not core.git_hooks_installed(git_repo)  # hooksPath manda: .git/hooks ya no se usa
    _install_hooks(git_repo / ".githooks")
    assert core.git_hooks_installed(git_repo)
    _git(git_repo, "config", "core.hooksPath", str(tmp_path / "global-hooks"))
    _install_hooks(tmp_path / "global-hooks")
    assert core.git_hooks_dir(git_repo) == (tmp_path / "global-hooks").resolve()


def test_git_hooks_outside_git(tmp_path: Path):
    assert core.git_hooks_dir(tmp_path) is None
    assert not core.git_hooks_installed(tmp_path)


def test_check_addons_skip_pass_warn_and_fail(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()
    assert core.check_addons(None, harness_id="agy", home=home).status == core.STATUS_SKIP

    secdev = home / ".gemini" / "config" / "plugins" / "aecb-secdev"
    (secdev / "skills" / "s1").mkdir(parents=True)
    (secdev / "plugin.json").write_text(json.dumps({"name": "aecb-secdev", "version": "1.0.0"}), encoding="utf-8")
    warn = core.check_addons(None, harness_id="agy", home=home)
    assert warn.status == core.STATUS_WARN and "README.md" in warn.evidence[-2]

    (secdev / "README.md").write_text("# aecb-secdev\n", encoding="utf-8")
    (secdev / ".claude-plugin").mkdir()
    (secdev / ".claude-plugin" / "icon.png").write_bytes(b"png")
    passed = core.check_addons(None, harness_id="agy", home=home)
    assert passed.status == core.STATUS_PASS and "aecb-secdev" in passed.message

    (secdev / "plugin.json").write_text(json.dumps({"name": "wrong", "version": "1.0.0"}), encoding="utf-8")
    failed = core.check_addons(None, harness_id="agy", home=home)
    assert failed.status == core.STATUS_FAIL and "name='wrong'" in failed.message
