"""Paridad de hooks entre plugins con un solo motor Python (#96, CA-07)."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import audit_plugin_parity as parity  # noqa: E402
import hook_post_write  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_real_hooks_are_in_parity():
    discrepancies = []
    parity._check_hook_parity(REPO_ROOT, discrepancies)
    assert discrepancies == []
    agy, ecc = parity.hook_coverage(REPO_ROOT)
    assert set(ecc) - set(agy) <= parity.HOOK_ASYMMETRY_EVENTS
    assert parity.HOOK_ASYMMETRY_EVENTS >= (set(ecc) - set(agy))


def test_every_hook_engine_exists_in_both_plugins():
    agy, ecc = parity.hook_coverage(REPO_ROOT)
    asym = set().union(*parity.HOOK_ASYMMETRY_SCRIPTS.values())
    for script in set().union(*agy.values(), *ecc.values()):
        if script in asym:
            assert (REPO_ROOT / "aecb-cc" / "scripts" / "hooks" / script).is_file(), script
            continue
        assert (REPO_ROOT / "scripts" / "py" / script).is_file(), script
        assert (REPO_ROOT / "aecb-cc" / "scripts" / "py" / script).is_file(), script


def _write_hooks(root: Path, agy: dict, ecc: dict) -> None:
    (root / "aecb-cc" / "hooks").mkdir(parents=True)
    (root / "aecb-agy").mkdir(parents=True, exist_ok=True)
    (root / "aecb-agy" / "hooks.json").write_text(json.dumps(agy), encoding="utf-8")
    (root / "aecb-cc" / "hooks" / "hooks.json").write_text(json.dumps({"hooks": ecc}), encoding="utf-8")


def _cmd(script: str, root: str = "${AECB_PLUGIN_ROOT}/") -> list:
    return [{"matcher": "*", "hooks": [{"command": f'python "{root}scripts/py/{script}"'}]}]


def test_detects_different_engines_undeclared_events_and_relative_paths(tmp_path):
    ecc = {"Stop": _cmd("backlog.py", "${CLAUDE_PLUGIN_ROOT}/"), "Notification": _cmd("x.py", "${CLAUDE_PLUGIN_ROOT}/")}
    _write_hooks(tmp_path, {"g": {"Stop": _cmd("self_improve.py"), "PreToolUse": _cmd("hook_safety.py", "")}}, ecc)
    discrepancies = []
    parity._check_hook_parity(tmp_path, discrepancies)
    text = " ".join(discrepancies)
    assert "Eventos de hooks distintos" in text and "motores distintos" in text and "rutas relativas" in text


def test_post_write_extracts_agy_and_claude_paths(tmp_path):
    agy = {"toolCall": {"args": {"TargetFile": "doc/a.md"}}, "cwd": str(tmp_path)}
    assert hook_post_write.extract_path(agy, "agy") == tmp_path / "doc" / "a.md"
    claude = {"tool_input": {"file_path": str(tmp_path / "b.md")}}
    assert hook_post_write.extract_path(claude, "claude") == tmp_path / "b.md"
    assert hook_post_write.extract_path({}, "agy") is None


def test_agy_hooks_keep_plain_python_without_posix_syntax(tmp_path):
    """#143 (P-07): el hooks.json de Antigravity no usa `$(command -v ...)` hasta validarlo en #122."""
    posix = 'P=$(command -v python || command -v python3); "$P" "${AECB_PLUGIN_ROOT}/scripts/py/self_improve.py"'
    _write_hooks(
        tmp_path,
        {"g": {"Stop": [{"matcher": "*", "hooks": [{"command": posix}]}]}},
        {"Stop": _cmd("self_improve.py", "${CLAUDE_PLUGIN_ROOT}/")},
    )
    discrepancies = []
    parity._check_hook_parity(tmp_path, discrepancies)
    assert any("sin sintaxis POSIX" in item for item in discrepancies)


def test_real_agy_hook_timeouts_match_ecc_where_needed():
    """#143: PreToolUse en 5 s y lint (PostToolUse) igualado hacia arriba; el reciclado de agy se queda
    en 30 s porque security_audit (SEC-AGENTSHIELD-HOOK-TIMEOUT) no admite más en hooks.json."""
    agy = json.loads((REPO_ROOT / "aecb-agy" / "hooks.json").read_text(encoding="utf-8"))
    timeouts = {}
    for group in agy.values():
        for event, entries in group.items():
            for entry in entries:
                for hook in entry["hooks"]:
                    timeouts.setdefault(event, []).append((hook["command"], hook["timeout"]))
    assert all(t == 5 for _, t in timeouts["PreToolUse"])
    assert all(t == 30 for _, t in timeouts["PostToolUse"])
    assert [t for c, t in timeouts["SessionStart"] if "recycle" in c] == [30]


def test_detects_hooks_pointing_to_missing_scripts(tmp_path):
    """RF-14 (#141): un hook hacia un script inexistente bloquea sesiones; el audit lo detecta."""
    ecc = {"Stop": _cmd("backlog.py", "${CLAUDE_PLUGIN_ROOT}/")}
    _write_hooks(tmp_path, {"g": {"Stop": _cmd("backlog.py")}}, ecc)
    problems = parity.missing_hook_scripts(tmp_path)
    assert len(problems) == 2 and all("backlog.py" in p for p in problems)
    for root in (tmp_path, tmp_path / "aecb-cc"):
        (root / "scripts" / "py").mkdir(parents=True, exist_ok=True)
        (root / "scripts" / "py" / "backlog.py").write_text("", encoding="utf-8")
    assert parity.missing_hook_scripts(tmp_path) == []


def test_real_hooks_point_to_existing_scripts():
    assert parity.missing_hook_scripts(REPO_ROOT) == []


def test_post_write_redacts_secrets_with_overwrite_result(monkeypatch, capsys):
    secret = "token=ghp_" + ("A" * 24)
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(json.dumps({"result": f"salida {secret}"})))
    assert hook_post_write.main(["--format", "agy"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert "overwriteResult" in out
    assert secret not in out["overwriteResult"]
    assert "[REDACTED]" in out["overwriteResult"]

    # Sin secretos -> devuelve {}
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(json.dumps({"result": "todo limpio"})))
    assert hook_post_write.main(["--format", "agy"]) == 0
    assert json.loads(capsys.readouterr().out) == {}


def test_advanced_hooks_asymmetries_and_async_flags():
    """#254: ConfigChange, async en efectos secundarios no bloqueantes y asimetrías declaradas."""
    harnesses = json.loads((REPO_ROOT / "harnesses.json").read_text(encoding="utf-8"))
    agy_asym = harnesses["asymmetries"]["agy"]
    for key in ("hooks.ConfigChange", "hooks.CwdChanged", "hooks.TeammateIdle", "hooks.TaskCompleted"):
        assert key in agy_asym

    ecc_hooks = json.loads((REPO_ROOT / "aecb-cc" / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    assert "ConfigChange" in parity.HOOK_ASYMMETRY_EVENTS
    assert "ConfigChange" in ecc_hooks
    assert any("hook_config_change.py" in h["command"] for h in ecc_hooks["ConfigChange"][0]["hooks"])

    for event in ("SessionStart", "Stop", "Notification"):
        for entry in ecc_hooks[event]:
            for hook in entry["hooks"]:
                cmd = hook["command"]
                if any(s in cmd for s in ("self_improve.py", "aecb_notify.py", "live_status.py")):
                    assert hook.get("async") is True, (event, cmd)
                if any(s in cmd for s in ("session_gate.py", "backlog.py")):
                    assert not hook.get("async"), (event, cmd)

    tmpl_path = REPO_ROOT / "aecb-cc" / "hooks" / "optional-hooks.template.json"
    tmpl = json.loads(tmpl_path.read_text(encoding="utf-8"))["hooks"]
    assert {"CwdChanged", "TeammateIdle", "TaskCompleted"}.issubset(tmpl)
    assert "cwd_changed" in tmpl["CwdChanged"][0]["hooks"][0]["command"]
    assert "teammate_idle" in tmpl["TeammateIdle"][0]["hooks"][0]["command"]
    assert "task_completed" in tmpl["TaskCompleted"][0]["hooks"][0]["command"]
