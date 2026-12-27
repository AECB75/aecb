#!/usr/bin/env python3
"""Tests para scripts/py/aecb.py (RF-02, CA-02)."""

from __future__ import annotations

import ast
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_PY_DIR = _REPO_ROOT / "scripts" / "py"
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import aecb  # noqa: E402


def test_help_lists_commands(capsys: pytest.CaptureFixture[str]) -> None:
    assert aecb.main(["help"]) == 0
    out = capsys.readouterr().out
    assert "complete-task-pr" in out
    assert "validate-branch" in out


def test_propagates_exit_codes_0_1_2() -> None:
    launcher = _PY_DIR / "aecb.py"
    ok = subprocess.run([sys.executable, str(launcher), "validate-branch", "--branch", "feat/app/x"],
                        capture_output=True, text=True, check=False)
    assert ok.returncode == 0 and "PASS" in ok.stdout

    fail = subprocess.run([sys.executable, str(launcher), "validate-branch", "--branch", "badbranch"],
                          capture_output=True, text=True, check=False)
    assert fail.returncode == 1

    unknown = subprocess.run([sys.executable, str(launcher), "no-existe"],
                             capture_output=True, text=True, check=False)
    assert unknown.returncode == 2


def test_blocks_path_traversal_and_resolves_cc_scripts(tmp_path: Path) -> None:
    assert aecb.resolve_command("../evil", tmp_path, tmp_path) is None
    assert aecb.resolve_command("a/b", tmp_path, tmp_path) is None
    assert aecb.resolve_command("doctor-claude") == _REPO_ROOT / "aecb-cc" / "scripts" / "py" / "doctor_claude.py"
    assert "doctor-claude" in aecb.list_commands()


def test_resolves_and_lists_scripts_from_synthetic_harness_registry(tmp_path: Path) -> None:
    import json  # noqa: PLC0415

    py_dir = tmp_path / "scripts" / "py"
    codex_py = tmp_path / "aecb-codex" / "scripts" / "py"
    py_dir.mkdir(parents=True)
    codex_py.mkdir(parents=True)
    (py_dir / "core_cmd.py").write_text('if __name__ == "__main__":\n    pass\n', encoding="utf-8")
    (codex_py / "codex_probe.py").write_text('if __name__ == "__main__":\n    pass\n', encoding="utf-8")
    (tmp_path / "harnesses.json").write_text(json.dumps({
        "version": 1,
        "harnesses": {
            "codex": {
                "dir": "aecb-codex",
                "manifest": "plugin.json",
                "hooks": "hooks.json",
            }
        },
    }), encoding="utf-8")

    assert aecb.resolve_command("codex-probe", py_dir, repo_root=tmp_path) == codex_py / "codex_probe.py"
    assert aecb.resolve_command("core-cmd", py_dir, repo_root=tmp_path) == py_dir / "core_cmd.py"
    assert aecb.list_commands(py_dir, repo_root=tmp_path) == ["codex-probe", "core-cmd"]
    assert aecb.resolve_command("../codex-probe", py_dir, repo_root=tmp_path) is None


def test_llm_command_forwards_to_located_script(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_llm = tmp_path / "aecb-llm"
    cli = fake_llm / "scripts" / "py" / "aecb_llm.py"
    cli.parent.mkdir(parents=True)
    cli.write_text("import sys; print('ARGS:' + ' '.join(sys.argv[1:])); sys.exit(0)\n", encoding="utf-8")
    (fake_llm / "scripts" / "py" / "aecb_llm_mcp.py").write_text("# mcp\n", encoding="utf-8")

    captured: list[list[str]] = []
    real_run = subprocess.run

    def fake_run(argv: list[str], check: bool = False) -> object:
        captured.append(list(argv))
        return real_run(argv, capture_output=True, text=True, check=False)

    monkeypatch.setattr(aecb.aecb_llm_locate, "find", lambda environ=None, here=None: fake_llm)
    monkeypatch.setattr(aecb.subprocess, "run", fake_run)
    assert aecb.main(["llm", "status"]) == 0
    assert captured == [[sys.executable, str(cli), "status"]]


def test_llm_command_exits_cleanly_with_hint_when_missing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(aecb.aecb_llm_locate, "find", lambda environ=None, here=None: None)
    assert aecb.main(["llm", "status"]) == 1
    err = capsys.readouterr().err
    assert "aecb-llm" in err
    assert "install.py aecb-llm" in err


def test_help_groups_commands_with_descriptions_and_hides_hooks(capsys: pytest.CaptureFixture[str]) -> None:
    assert aecb.main(["help"]) == 0
    out = capsys.readouterr().out
    for header in ("Diagnostics:", "Lifecycle:", "Quality:", "Security:", "Sync:", "Harness:"):
        assert header in out
    assert "doctor-claude" in out
    assert "Diagnose Claude Code" in out
    for hook in (
        "hook-config-change",
        "hook-manifest-guard",
        "hook-post-write",
        "hook-pretool",
        "hook-safety",
    ):
        assert hook not in out
    assert "help --all" in out


def test_help_all_reveals_hooks_and_internal_plumbing(capsys: pytest.CaptureFixture[str]) -> None:
    assert aecb.main(["help", "--all"]) == 0
    out = capsys.readouterr().out
    assert "Internal:" in out
    assert "hook-safety" in out
    assert "hook-pretool" in out
    assert "stack-profiles" in out
    assert "doctor-claude" in out


def test_list_commands_includes_doctor_claude_and_addons() -> None:
    all_cmds = aecb.list_commands()
    assert "doctor-claude" in all_cmds
    assert "aecb-llm" in all_cmds
    assert "sarif-triage" in all_cmds
    visible_cmds = aecb.list_commands(include_hidden=False)
    assert "doctor-claude" in visible_cmds
    assert "hook-safety" not in visible_cmds


def test_addons_section_and_docstring_fallback(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    py_dir = tmp_path / "scripts" / "py"
    cc_dir = tmp_path / "aecb-cc" / "scripts" / "py"
    addon_dir = tmp_path / "aecb-llm" / "scripts" / "py"
    for directory in (py_dir, cc_dir, addon_dir):
        directory.mkdir(parents=True)

    (py_dir / "custom_tool.py").write_text(
        '"""First line summary for custom tool.\n\nMore details.\n"""\nif __name__ == "__main__":\n    pass\n',
        encoding="utf-8",
    )
    (py_dir / "hook_custom.py").write_text(
        '"""Custom internal hook."""\nif __name__ == "__main__":\n    pass\n',
        encoding="utf-8",
    )
    (addon_dir / "sample_addon.py").write_text(
        '"""Sample addon CLI summary."""\nif __name__ == "__main__":\n    pass\n',
        encoding="utf-8",
    )

    assert aecb.print_help(py_dir, cc_dir, (addon_dir,), show_all=False) == 0
    out = capsys.readouterr().out
    assert "Other:" in out
    assert "custom-tool" in out
    assert "First line summary for custom tool." in out
    assert "Addons:" in out
    assert "sample-addon" in out
    assert "Sample addon CLI summary." in out
    assert "hook-custom" not in out
    assert aecb.resolve_command("sample-addon", py_dir, cc_dir, (addon_dir,)) == addon_dir / "sample_addon.py"


def test_typo_suggestions_on_stderr_with_exit_2() -> None:
    launcher = _PY_DIR / "aecb.py"
    proc = subprocess.run(
        [sys.executable, str(launcher), "doctor-claud"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 2
    assert "doctor-claude" in proc.stderr
    suggestions = aecb.suggest_commands("doctor-claud")
    assert "doctor-claude" in suggestions
    assert len(suggestions) <= 3


def test_pyproject_packages_all_scripts_and_isolated_site_packages(tmp_path: Path) -> None:
    pyproject = tomllib.loads((_REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    py_modules = set(pyproject["tool"]["setuptools"]["py-modules"])
    expected_modules = {p.stem for p in _PY_DIR.glob("*.py")}
    missing = expected_modules - py_modules
    assert not missing, f"Modules missing from pyproject.toml: {sorted(missing)}"
    assert "aecb_cc.doctor_claude" in py_modules
    assert not any("test_" in mod or "tests" in mod for mod in py_modules)

    # Simulate an isolated site-packages layout containing the packaged modules.
    site_pkg = tmp_path / "site-packages"
    cc_pkg = site_pkg / "aecb_cc"
    cc_pkg.mkdir(parents=True)
    for mod in expected_modules:
        shutil.copy2(_PY_DIR / f"{mod}.py", site_pkg / f"{mod}.py")
    shutil.copy2(_REPO_ROOT / "aecb-cc" / "scripts" / "py" / "doctor_claude.py", cc_pkg / "doctor_claude.py")

    for args in (["help"], ["aecb-doctor", "--help"], ["aecb-sync", "--help"], ["doctor-claude", "--help"]):
        proc = subprocess.run(
            [sys.executable, str(site_pkg / "aecb.py"), *args],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"Isolated aecb {args} failed: {proc.stderr}"



def _local_imports(path: Path, local_modules: set[str]) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in local_modules:
                    found.add(top)
        elif isinstance(node, ast.ImportFrom) and node.module:
            top = node.module.split(".")[0]
            if top in local_modules:
                found.add(top)
    return found


def test_pyproject_py_modules_cover_local_import_closure() -> None:
    pyproject = tomllib.loads((_REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    setuptools_cfg = pyproject["tool"]["setuptools"]
    package_dir = _REPO_ROOT / setuptools_cfg["package-dir"][""]
    packaged = set(setuptools_cfg["py-modules"])
    expected_core = {
        "aecb",
        "stack_profiles",
        "aecb_sync",
        "aecb_config",
        "install_manifest",
        "repo_profiles",
        "stack_detect",
    }
    assert expected_core <= packaged

    local_modules = {p.stem for p in package_dir.glob("*.py")}
    missing: dict[str, list[str]] = {}
    for mod in sorted(m for m in packaged if "." not in m):
        mod_path = package_dir / f"{mod}.py"
        assert mod_path.is_file(), f"Módulo declarado en pyproject.toml no existe: {mod_path}"
        deps = _local_imports(mod_path, local_modules) - packaged
        if deps:
            missing[mod] = sorted(deps)
    assert missing == {}, f"Faltan módulos locales en pyproject.toml py-modules: {missing}"
