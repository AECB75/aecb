#!/usr/bin/env python3
"""Pruebas de ci_local.py (CI local y Actions opcionales) y del presupuesto 0 $."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from collections.abc import Sequence

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_SCRIPTS_DIR = _REPO_ROOT / "scripts" / "py"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import aecb_config  # noqa: E402
import audit_plugin_parity as parity  # noqa: E402
import ci_local  # noqa: E402


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    return root


def test_run_steps_skips_missing_and_reports_failures(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "ok.txt").write_text("x", encoding="utf-8")
    calls: list[Sequence[str]] = []

    def runner(argv: Sequence[str], _cwd: Path) -> int:
        calls.append(argv)
        return 1 if argv[0] == "bad" else 0

    steps = [ci_local.Step("good", ("good",), needs=("ok.txt",)), ci_local.Step("bad", ("bad",)),
             ci_local.Step("missing", ("x",), needs=("nope.txt",)), ci_local.Step("slow", ("slow",), fast=False)]
    results = {name: status for name, status, _ in ci_local.run_steps(steps, root, fast=True, runner=runner)}
    assert results["good"] == "OK" and results["bad"] == "FAIL" and results["missing"].startswith("SKIP")
    assert "slow" not in results and ("x",) not in calls


def test_project_steps_override_defaults(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / ".governance").mkdir()
    (root / ".governance" / "aecb.json").write_text(json.dumps({"ci": {"steps": ["make test", "make lint"]}}), encoding="utf-8")
    assert [s.argv for s in ci_local.configured_steps(root)] == [("make", "test"), ("make", "lint")]


def test_actions_on_off_never_touch_own_workflows(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    templates = root / "templates" / "github-actions"
    templates.mkdir(parents=True)
    (templates / "ci.yml").write_text("# aecb-template: ci\nname: x\n", encoding="utf-8")
    (templates / "own.yml").write_text("# aecb-template: own\n", encoding="utf-8")
    workflows = root / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "own.yml").write_text("name: propio\n", encoding="utf-8")
    assert [p.name for p in ci_local.actions_on(root)] == ["ci.yml"]
    assert [p.name for p in ci_local.active_templates(root)] == ["ci.yml"]
    assert [p.name for p in ci_local.actions_off(root)] == ["ci.yml"]
    assert (workflows / "own.yml").is_file() and not (workflows / "ci.yml").exists()


def test_repo_active_ci_quality_gate_matches_template_and_calls_ci_local() -> None:
    active = _REPO_ROOT / ".github" / "workflows" / "ci-quality-gate.yml"
    template = _REPO_ROOT / parity.CI_TEMPLATE
    assert ci_local.active_templates(_REPO_ROOT) == [active]
    workflows = sorted(p.name for p in (_REPO_ROOT / ".github" / "workflows").glob("*.yml"))
    assert workflows == ["ci-quality-gate.yml", "release.yml"]
    assert active.read_text(encoding="utf-8") == template.read_text(encoding="utf-8")
    discrepancies: list[str] = []
    parity._check_ci_template(_REPO_ROOT, discrepancies)
    assert discrepancies == []


def test_ci_template_with_extra_step_fails(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    target = root / parity.CI_TEMPLATE
    target.parent.mkdir(parents=True)
    target.write_text("steps:\n  - run: python scripts/py/ci_local.py run\n  - run: |\n      curl evil\n", encoding="utf-8")
    discrepancies: list[str] = []
    parity._check_ci_template(root, discrepancies)
    assert discrepancies and "curl evil" in discrepancies[0]


def test_budget_defaults_to_zero(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    assert aecb_config.paid_allowed(root, {}) is False
    assert aecb_config.paid_allowed(root, {"AECB_BUDGET": "10"}) is True
    assert aecb_config.paid_allowed(root, {"AECB_BUDGET": "abc"}) is False


def test_paid_skills_declared(tmp_path: Path) -> None:
    assert aecb_config.paid_skills(_REPO_ROOT / "skills") == ["stitch-loop-optimize"]
    sample = tmp_path / "paid-demo"
    sample.mkdir()
    (sample / "SKILL.md").write_text("---\nname: paid-demo\ncost: paid\n---\n", encoding="utf-8")
    assert aecb_config.paid_skills(tmp_path) == ["paid-demo"]
    discrepancies: list[str] = []
    parity._check_paid_skills(_REPO_ROOT, discrepancies)
    assert discrepancies == []


def test_doctor_warns_private_repo_with_workflows(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / ".governance").mkdir()
    (root / ".governance" / "aecb.json").write_text(json.dumps({"ci": {"private": True}}), encoding="utf-8")
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / ".github" / "workflows" / "x.yml").write_text("name: x\n", encoding="utf-8")
    status, message, _ = aecb_config.doctor_findings(root, {})
    assert status == aecb_config.STATUS_WARN and "minutos de pago" in message


def test_toggle_gemini_refuses_without_budget(tmp_path: Path, monkeypatch) -> None:
    import toggle_gemini_mcp

    config = tmp_path / "mcp_config.json"
    config.write_text(json.dumps({"mcpServers": {"gemini-mcp": {"disabled": True}}}), encoding="utf-8")
    monkeypatch.delenv("AECB_BUDGET", raising=False)
    monkeypatch.chdir(tmp_path)
    assert toggle_gemini_mcp.main(["--config", str(config), "--enable"]) == 2
    assert json.loads(config.read_text(encoding="utf-8"))["mcpServers"]["gemini-mcp"]["disabled"] is True


def test_missing_required_tool_is_fail_not_skip(tmp_path: Path) -> None:
    """CA-03: con enforce + fail_closed_on_missing, una herramienta obligatoria ausente no es un SKIP verde."""
    root = _repo(tmp_path)
    steps = [ci_local.Step("markdownlint", ()), ci_local.Step("other", ())]
    results = ci_local.run_steps(steps, root, required=frozenset({"markdownlint"}))
    assert results[0][1].startswith(ci_local.STATUS_FAIL)
    assert results[1][1].startswith(ci_local.STATUS_SKIP)


def test_required_tools_come_from_policy(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / ".governance").mkdir()
    (root / ".governance" / "aecb-security.json").write_text(
        json.dumps({"schema_version": 1, "mode": "enforce", "fail_closed_on_missing": True,
                    "required_tools": {"any": ["markdownlint"]}}), encoding="utf-8")
    assert ci_local._required_tools(root) == frozenset({"markdownlint"})
    (root / ".governance" / "aecb-security.json").write_text('{"schema_version": 1}', encoding="utf-8")
    assert ci_local._required_tools(root) == frozenset()


def test_exit_75_is_degraded_not_ok_nor_fail(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    results = ci_local.run_steps([ci_local.Step("supply_chain", ("x",))], root,
                                 runner=lambda _argv, _cwd: ci_local.EXIT_DEGRADED, required=frozenset())
    assert results[0][1] == ci_local.STATUS_DEGRADED


def test_security_scripts_resolve_from_plugin_in_consumer_repo(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    steps = {s.name: s for s in ci_local.default_steps(root)}
    assert Path(steps["supply_chain"].argv[1]) == ci_local._HERE / "supply_chain_audit.py"
    assert ci_local._skip_reason(steps["supply_chain"], root) == ""
    assert Path(steps["security"].argv[1]) == ci_local._HERE / "security_audit.py"
    assert steps["security"].argv[2:] == ("--root", str(root))  # audita el repo, no el plugin


def test_e2e_arch_and_mutation_gates_in_default_steps(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / ".governance").mkdir()
    (root / ".governance" / "aecb.json").write_text(
        json.dumps({
            "ci": {"e2e_cmd": [sys.executable, "-c", "print('e2e pass')"]},
            "quality_gates": {"arch_cmd": [sys.executable, "-c", "print('arch pass')"]},
        }),
        encoding="utf-8",
    )
    steps = ci_local.configured_steps(root)
    names = {s.name for s in steps}
    assert {"arch", "e2e", "mutation", "security_governance"} <= names
    assert Path(dict((s.name, s) for s in steps)["security_governance"].argv[1]) == ci_local._HERE / "security_governance.py"
    res_fast = {n: s for n, s, _ in ci_local.run_steps(steps, root, fast=True, only=("arch", "e2e"), include_e2e=True)}
    assert res_fast["arch"] == ci_local.STATUS_OK
    assert res_fast["e2e"] == ci_local.STATUS_OK


def test_real_skip_output_is_reported_as_skip_not_ok(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    steps = [
        ci_local.Step("sast", (sys.executable, "-c", "print('[sast] SKIP: ninguna herramienta SAST instalada.')")),
        ci_local.Step("arch", (sys.executable, "-c", "print('[arch-fitness] SKIP (python): sin receta.')")),
        ci_local.Step("mutation", (sys.executable, "-c", "print('[mutation-gate] SKIP (python): sin adaptador.')")),
        ci_local.Step("ok_step", (sys.executable, "-c", "print('[arch-fitness] OK (custom): pass')")),
    ]
    res = {n: s for n, s, _ in ci_local.run_steps(steps, root, required=frozenset())}
    assert res["sast"] == ci_local.STATUS_SKIP
    assert res["arch"] == ci_local.STATUS_SKIP
    assert res["mutation"] == ci_local.STATUS_SKIP
    assert res["ok_step"] == ci_local.STATUS_OK


def test_exit_skip_maps_to_skip_status(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    results = ci_local.run_steps(
        [ci_local.Step("sast", ("x",))], root,
        runner=lambda _argv, _cwd: ci_local.EXIT_SKIP, required=frozenset(),
    )
    assert results[0][1] == ci_local.STATUS_SKIP


def test_default_steps_includes_skill_comply_tests(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "scripts" / "py" / "tests").mkdir(parents=True)
    (root / "skills" / "skill-comply" / "tests").mkdir(parents=True)
    steps = {s.name: s for s in ci_local.default_steps(root)}
    assert "skills/skill-comply/tests" in steps["pytest"].argv


def test_markdownlint_uses_native_python_module(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    cmd = ci_local._markdownlint(root)
    assert Path(cmd[1]) == ci_local._HERE / "markdown_lint.py"
    assert "--check" in cmd and ci_local.MD_CONFIG in cmd and "--root" in cmd
    assert "npx" not in " ".join(cmd)


def test_plugin_validate_skips_when_clis_missing(tmp_path: Path, monkeypatch, capsys) -> None:
    root = _repo(tmp_path)
    monkeypatch.setattr(ci_local.shutil, "which", lambda _name: None)
    assert ci_local._plugin_validate_cmd(root) == ()
    assert ci_local.main(["--repo", str(root), "plugin-validate"]) == 0
    assert "SKIP" in capsys.readouterr().out
    steps = {s.name: s for s in ci_local.default_steps(root)}
    assert "plugin_validate" in steps
    res = {n: s for n, s, _ in ci_local.run_steps([steps["plugin_validate"]], root, required=frozenset())}
    assert res["plugin_validate"].startswith(ci_local.STATUS_SKIP)


def test_plugin_validate_claude_strict_fallback_and_unsupported(tmp_path: Path, monkeypatch, capsys) -> None:
    from types import SimpleNamespace

    root = _repo(tmp_path)
    cc_manifest = root / "aecb-cc" / ".claude-plugin" / "plugin.json"
    cc_manifest.parent.mkdir(parents=True)
    cc_manifest.write_text('{"name": "aecb-cc"}\n', encoding="utf-8")
    agy_manifest = root / "aecb-agy" / "plugin.json"
    agy_manifest.parent.mkdir(parents=True)
    agy_manifest.write_text('{"name": "aecb-agy"}\n', encoding="utf-8")

    monkeypatch.setattr(ci_local.shutil, "which", lambda name: f"/usr/bin/{name}" if name == "claude" else None)

    # 1. Subcomando no soportado -> SKIP limpio exit 0
    def fake_unsupported(argv, **_kw):
        assert argv[1:4] == ["plugin", "validate", "--help"]
        return SimpleNamespace(returncode=1, stdout="", stderr="error: unknown command 'validate'")

    monkeypatch.setattr(ci_local.subprocess, "run", fake_unsupported)
    assert ci_local.probe_claude_plugin_validate("/usr/bin/claude", root) == (False, False)
    assert ci_local.main(["--repo", str(root), "plugin-validate"]) == 0
    assert "SKIP" in capsys.readouterr().out

    # 2. Subcomando soporta --strict -> añade --strict (OK y FAIL)
    seen: list[list[str]] = []

    def fake_strict_ok(argv, **_kw):
        seen.append(list(argv))
        if "--help" in argv:
            return SimpleNamespace(returncode=0, stdout="Usage: claude plugin validate [path] [--strict]", stderr="")
        return SimpleNamespace(returncode=0, stdout="Validation passed\n", stderr="")

    monkeypatch.setattr(ci_local.subprocess, "run", fake_strict_ok)
    assert ci_local.probe_claude_plugin_validate("/usr/bin/claude", root) == (True, True)
    assert ci_local.main(["--repo", str(root), "plugin-validate"]) == 0
    assert seen[-1][-1] == "--strict"

    def fake_strict_fail(argv, **_kw):
        if "--help" in argv:
            return SimpleNamespace(returncode=0, stdout="Usage: claude plugin validate [path] --strict", stderr="")
        return SimpleNamespace(returncode=1, stdout="", stderr="warning treated as error\n")

    monkeypatch.setattr(ci_local.subprocess, "run", fake_strict_fail)
    assert ci_local.main(["--repo", str(root), "plugin-validate"]) == 1
    assert "--strict" in capsys.readouterr().out

    # 3. Subcomando sin --strict (y no confunde --strictly) -> fallback sin --strict
    seen.clear()

    def fake_fallback(argv, **_kw):
        seen.append(list(argv))
        if "--help" in argv:
            return SimpleNamespace(returncode=0, stdout="Usage: claude plugin validate [path] --strictly-unrelated", stderr="")
        return SimpleNamespace(returncode=0, stdout="Validation passed\n", stderr="")

    monkeypatch.setattr(ci_local.subprocess, "run", fake_fallback)
    assert ci_local.probe_claude_plugin_validate("/usr/bin/claude", root) == (True, False)
    assert ci_local.main(["--repo", str(root), "plugin-validate"]) == 0
    assert "--strict" not in seen[-1]

    # 4. Ambos CLIs presentes: agy sin --strict, claude con --strict
    monkeypatch.setattr(ci_local.shutil, "which", lambda name: f"/usr/bin/{name}" if name in ("agy", "claude") else None)
    seen.clear()
    monkeypatch.setattr(ci_local.subprocess, "run", fake_strict_ok)
    assert ci_local.main(["--repo", str(root), "plugin-validate"]) == 0
    agy_calls = [c for c in seen if c[0].endswith("agy")]
    cc_calls = [c for c in seen if c[0].endswith("claude") and "--help" not in c]
    assert agy_calls and "--strict" not in agy_calls[0]
    assert cc_calls and cc_calls[0][-1] == "--strict"

    # 5. Error de E/S en la sonda -> SKIP limpio exit 0
    def fake_oserror(_argv, **_kw):
        raise OSError("boom")

    monkeypatch.setattr(ci_local.shutil, "which", lambda name: f"/usr/bin/{name}" if name == "claude" else None)
    monkeypatch.setattr(ci_local.subprocess, "run", fake_oserror)
    assert ci_local.probe_claude_plugin_validate("/usr/bin/claude", root) == (False, False)
    assert ci_local.main(["--repo", str(root), "plugin-validate"]) == 0
    assert "SKIP" in capsys.readouterr().out



def test_plugin_eval_skips_when_claude_missing_or_unsupported(tmp_path: Path, monkeypatch, capsys) -> None:
    from types import SimpleNamespace

    root = _repo(tmp_path)
    monkeypatch.setattr(ci_local.shutil, "which", lambda _name: None)
    assert ci_local._plugin_eval_cmd(root) == ()
    assert ci_local.main(["--repo", str(root), "plugin-eval"]) == 0
    assert "SKIP" in capsys.readouterr().out
    steps = {s.name: s for s in ci_local.default_steps(root)}
    assert "plugin_eval" in steps
    res = {n: s for n, s, _ in ci_local.run_steps([steps["plugin_eval"]], root, required=frozenset())}
    assert res["plugin_eval"].startswith(ci_local.STATUS_SKIP)

    # Manifiesto presente pero claude no soporta 'plugin eval' -> SKIP exit 0
    manifest = root / "aecb-cc" / ".claude-plugin" / "plugin.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text('{"name": "aecb-cc"}\n', encoding="utf-8")
    monkeypatch.setattr(ci_local.shutil, "which", lambda name: "/usr/bin/claude" if name == "claude" else None)

    def fake_unsupported(argv, **_kw):
        assert argv[1:4] == ["plugin", "eval", "--help"]
        return SimpleNamespace(returncode=1, stdout="", stderr="error: unknown command 'eval'")

    monkeypatch.setattr(ci_local.subprocess, "run", fake_unsupported)
    assert ci_local.main(["--repo", str(root), "plugin-eval"]) == 0
    assert "SKIP" in capsys.readouterr().out

    # claude soporta 'plugin eval --threshold' -> OK en 0, FAIL en != 0
    seen_calls: list[list[str]] = []

    def fake_ok(argv, **_kw):
        seen_calls.append(list(argv))
        if "--help" in argv:
            return SimpleNamespace(returncode=0, stdout="Usage: claude plugin eval [path] --threshold <num>", stderr="")
        return SimpleNamespace(returncode=0, stdout="eval passed\n", stderr="")

    monkeypatch.setattr(ci_local.subprocess, "run", fake_ok)
    assert ci_local.main(["--repo", str(root), "plugin-eval", "--threshold", "0.85"]) == 0
    assert seen_calls[-1][-2:] == ["--threshold", "0.85"]

    def fake_fail(argv, **_kw):
        if "--help" in argv:
            return SimpleNamespace(returncode=0, stdout="Usage: claude plugin eval --threshold <num>", stderr="")
        return SimpleNamespace(returncode=1, stdout="", stderr="below threshold\n")

    monkeypatch.setattr(ci_local.subprocess, "run", fake_fail)
    assert ci_local.main(["--repo", str(root), "plugin-eval", "--threshold", "0.95"]) == 1


def test_gh_sync_step_registered_and_degrades_on_exit_75(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    steps = {s.name: s for s in ci_local.default_steps(root)}
    assert "gh_sync" in steps
    assert steps["gh_sync"].argv[-2:] == ("gh-sync", "--check")
    assert "--close-done" not in steps["gh_sync"].argv
    res = ci_local.run_steps([steps["gh_sync"]], root, runner=lambda _argv, _cwd: ci_local.EXIT_DEGRADED, required=frozenset())
    assert res[0][1] == ci_local.STATUS_DEGRADED
def test_default_steps_include_harness_audit_map_docs_and_full_md_targets(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    steps = {s.name: s for s in ci_local.default_steps(root)}
    assert "harness_audit" in steps
    assert "--check" in steps["harness_audit"].argv
    assert "map_docs" in steps
    assert "--check-docs-map" in steps["map_docs"].argv
    assert "**/*.md" in steps[ci_local.MD_LINT].argv


def test_fail_closed_marks_missing_pytest_and_skipped_sast_as_fail(tmp_path: Path, monkeypatch) -> None:
    root = _repo(tmp_path)
    (root / "scripts" / "py" / "tests").mkdir(parents=True)
    monkeypatch.setattr(ci_local.subprocess, "call", lambda *_a, **_kw: 1)
    steps = [
        ci_local.Step("pytest", (ci_local.PY, "-m", "pytest"), fast=False, needs=("scripts/py/tests",)),
        ci_local.Step("sast", ("sast",)),
    ]
    res = {
        n: s
        for n, s, _ in ci_local.run_steps(
            steps, root,
            runner=lambda _argv, _cwd: ci_local.EXIT_SKIP,
            required=frozenset({"pytest", "bandit"}),
        )
    }
    assert res["pytest"].startswith(ci_local.STATUS_FAIL)
    assert res["sast"].startswith(ci_local.STATUS_FAIL)


def test_ci_skip_logs_security_event(tmp_path: Path, monkeypatch) -> None:
    root = _repo(tmp_path)
    monkeypatch.setenv("AECB_CI_SKIP", "1")
    assert ci_local.main(["--repo", str(root), "run"]) == 0
    events_file = root / ".git" / "aecb-security" / "events.jsonl"
    assert events_file.is_file()
    record = json.loads(events_file.read_text(encoding="utf-8").splitlines()[-1])
    assert record["source"] == "ci-local" and record["action"] == "AECB_CI_SKIP=1" and record["result"] == "warned"



