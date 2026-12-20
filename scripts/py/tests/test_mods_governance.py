"""Tests de gobernanza admin de mods (DOC-18) tras retirada de aecb-cc/packs/mods/ (P-01)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from unittest import mock

_PY_DIR = Path(__file__).resolve().parents[1]
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import ci_local  # noqa: E402
import harness_audit  # noqa: E402
import mods_check  # noqa: E402
import sync_harness  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]
MODS_PACK = REPO_ROOT / "aecb-cc" / "packs" / "mods"


def test_mods_pack_retired_from_repo_and_marketplace():
    assert not MODS_PACK.exists(), "aecb-cc/packs/mods debe estar retirado (P-01)."
    market = json.loads((REPO_ROOT / "aecb-cc" / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    sources = {p.get("source") for p in market.get("plugins", []) if isinstance(p, dict)}
    assert "./packs/mods" not in sources


def test_real_repo_has_no_mod_findings():
    assert mods_check.audit_mods(REPO_ROOT) == []


def test_static_audit_catches_violations(tmp_path: Path):
    hooks_dir = tmp_path / "pack" / "hooks"
    hooks_dir.mkdir(parents=True)
    bad = hooks_dir / "register.ts"
    bad.write_text(
        'import fs from "node:fs";\n'
        'const on = () => {};\n'
        'const tok = process.env.GITHUB_TOKEN;\n'
        'const x = import("./dyn");\n'
        'on(evName, async () => {});\n'
        'on("tool.call", { tool: "Bash" }, async (e, $, next) => { return next(e); });\n',
        encoding="utf-8",
    )
    checks = {f.check for f in mods_check.audit_mods(tmp_path)}
    assert "mod_direct_effect_import" in checks
    assert "mod_shadowed_on" in checks
    assert "mod_secret_env_read" in checks
    assert "mod_dynamic_import" in checks
    assert "mod_dynamic_event" in checks
    assert "mod_missing_fail_closed_catch" in checks


def test_harness_audit_integrates_mods_check(tmp_path: Path):
    hooks_dir = tmp_path / "aecb-cc" / "packs" / "mods" / "hooks"
    hooks_dir.mkdir(parents=True)
    (hooks_dir / "register.ts").write_text(
        'on("tool.call", { tool: "Bash" }, async (e, $, next) => next(e));\n',
        encoding="utf-8",
    )
    report = harness_audit.audit_harness(tmp_path)
    assert report["high"] >= 1
    assert any(item["check"] == "mod_missing_fail_closed_catch" for item in report["findings"])


def test_mods_check_clean_skip_without_pack():
    with mock.patch("mods_check.shutil.which", return_value=None):
        result = mods_check.run_mods_checks(REPO_ROOT)
    assert result["status"] == "SKIP"
    assert mods_check.main(["--repo", str(REPO_ROOT)]) == 0


def test_ci_local_replaces_mods_with_language_purity():
    names = [s.name for s in ci_local.default_steps(REPO_ROOT)]
    assert "mods" not in names
    assert "language_purity" in names


def test_doctor_mods_notes_warns_without_allow_managed(tmp_path: Path):
    plugins_dir = tmp_path / "plugins"
    plugins_dir.mkdir()
    (plugins_dir / "installed_plugins.json").write_text(
        json.dumps({"plugins": {"aecb-mods@aecb": []}}),
        encoding="utf-8",
    )
    (tmp_path / "settings.json").write_text("{}", encoding="utf-8")
    warnings, infos = mods_check.doctor_mods_notes(tmp_path)
    assert any("allowManagedModsOnly" in w for w in warnings)
    assert any("cc-plugin-sec-default" in i for i in infos)

    (tmp_path / "settings.json").write_text(json.dumps({"allowManagedModsOnly": True}), encoding="utf-8")
    warnings_ok, _ = mods_check.doctor_mods_notes(tmp_path)
    assert warnings_ok == []


def test_sync_harness_drops_retired_mods_from_marketplace():
    market = {
        "name": "aecb",
        "plugins": [
            {"name": "aecb-cc", "source": "./", "version": "6.0.0"},
            {"name": "aecb-mods", "source": "./packs/mods", "version": "6.0.0"},
            {"name": "aecb-old", "source": "./packs/old", "version": "6.0.0"},
        ],
    }
    core = {"name": "aecb-cc", "version": "6.0.0", "description": "core"}
    out = sync_harness.marketplace_with_packs(market, core, ["python"], "aecb-")
    sources = [p["source"] for p in out["plugins"]]
    assert "./" in sources
    assert "./packs/python" in sources
    assert "./packs/mods" not in sources
    assert "./packs/old" not in sources


def test_admin_policy_schema_has_six_keys():
    expected = (
        "allowManagedModsOnly",
        "allowManagedHooksOnly",
        "disableSideloadFlags",
        "disableCommandPluginSources",
        "pluginRedirects",
        "prependPlugins",
    )
    assert mods_check.ADMIN_POLICY_KEYS == expected


def test_validate_admin_settings_types_and_missing(tmp_path: Path, capsys):
    valid = {
        "allowManagedModsOnly": True,
        "allowManagedHooksOnly": True,
        "disableSideloadFlags": False,
        "disableCommandPluginSources": True,
        "pluginRedirects": {"old@m": "new@m"},
        "prependPlugins": ["org/sec-default", {"name": "audit"}],
    }
    warnings, missing = mods_check.validate_admin_settings(valid)
    assert warnings == [] and missing == []

    bad = {
        "allowManagedModsOnly": "true",
        "allowManagedHooksOnly": 1,
        "disableSideloadFlags": [],
        "disableCommandPluginSources": {},
        "pluginRedirects": {"old@m": 123},
        "prependPlugins": [123],
    }
    bad_warnings, bad_missing = mods_check.validate_admin_settings(bad)
    assert bad_missing == []
    assert len(bad_warnings) == 6
    for key in mods_check.ADMIN_POLICY_KEYS:
        assert any(key in w for w in bad_warnings), key

    settings_file = tmp_path / "settings.json"
    settings_file.write_text("{}", encoding="utf-8")
    assert mods_check.main(["--settings", str(settings_file), "--json"]) == 0
    empty_out = json.loads(capsys.readouterr().out)
    assert empty_out["status"] == "OK"
    assert empty_out["warnings"] == []
    assert set(empty_out["missing_keys"]) == set(mods_check.ADMIN_POLICY_KEYS)

    settings_file.write_text(json.dumps(bad), encoding="utf-8")
    assert mods_check.main(["--settings", str(settings_file), "--check", "--json"]) == 1
    bad_out = json.loads(capsys.readouterr().out)
    assert bad_out["status"] == "FAIL"
    assert len(bad_out["warnings"]) == 6

    assert mods_check.main(["--settings", str(tmp_path / "missing.json"), "--json"]) == 0
    skip_out = json.loads(capsys.readouterr().out)
    assert skip_out["status"] == "SKIP"


def test_doctor_mods_notes_checks_project_and_user_settings(tmp_path: Path):
    user_home = tmp_path / "claude"
    user_home.mkdir()
    (user_home / "settings.json").write_text(json.dumps({"prependPlugins": "bad"}), encoding="utf-8")
    proj_settings = tmp_path / "proj-settings.json"
    proj_settings.write_text(json.dumps({"disableSideloadFlags": "nope"}), encoding="utf-8")
    warnings, infos = mods_check.doctor_mods_notes(user_home, project_settings=proj_settings)
    assert any("prependPlugins" in w for w in warnings)
    assert any("disableSideloadFlags" in w for w in warnings)
    assert any("allowManagedHooksOnly" in i for i in infos)


def test_validate_declarative_security_settings(tmp_path: Path, capsys):
    valid_dict = {
        "allowManagedPermissionRulesOnly": True,
        "managedMcpServers": {"sec": {"command": "python3"}},
    }
    assert mods_check.validate_declarative_security_settings(valid_dict) == ([], [])

    valid_list = {
        "allowManagedPermissionRulesOnly": False,
        "managedMcpServers": ["sec-a", {"name": "sec-b"}],
    }
    assert mods_check.validate_declarative_security_settings(valid_list) == ([], [])

    bad = {
        "allowManagedPermissionRulesOnly": "yes",
        "managedMcpServers": {"": {"command": "python3"}},
    }
    warns, missing = mods_check.validate_declarative_security_settings(bad)
    assert missing == []
    assert any("allowManagedPermissionRulesOnly" in w for w in warns)
    assert any("managedMcpServers" in w for w in warns)

    settings_file = tmp_path / "settings.json"
    settings_file.write_text(json.dumps({"managedMcpServers": "bad"}), encoding="utf-8")
    assert mods_check.main(["--settings", str(settings_file), "--check", "--json"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "FAIL"
    assert any("managedMcpServers" in w for w in out["warnings"])
    assert set(out["missing_keys"]) == set(mods_check.ADMIN_POLICY_KEYS)


def test_mods_check_uses_validate_strict_and_fallback(tmp_path: Path):
    pack = tmp_path / "aecb-cc" / "packs" / "mods"
    pack.mkdir(parents=True)
    fake_tools = {"claude": "/usr/bin/claude", "claude_version": "2.1.353", "claude_supported": True, "node": None, "tsc": None}

    # 1. --strict soportado
    calls_strict = []
    with (
        mock.patch.object(mods_check, "detect_tools", return_value=fake_tools),
        mock.patch.object(ci_local, "probe_claude_plugin_validate", return_value=(True, True)),
        mock.patch.object(mods_check, "_run_tool", side_effect=lambda argv, _cwd: (calls_strict.append(list(argv)) or (True, "ok"))),
    ):
        res_strict = mods_check.run_mods_checks(tmp_path, pack_dir=pack)
    assert res_strict["status"] == "OK"
    assert calls_strict[0][-1] == "--strict"
    assert res_strict["steps"][0]["step"] == "claude plugin validate --strict"

    # 2. Solo validate sin --strict
    calls_plain = []
    with (
        mock.patch.object(mods_check, "detect_tools", return_value=fake_tools),
        mock.patch.object(ci_local, "probe_claude_plugin_validate", return_value=(True, False)),
        mock.patch.object(mods_check, "_run_tool", side_effect=lambda argv, _cwd: (calls_plain.append(list(argv)) or (True, "ok"))),
    ):
        res_plain = mods_check.run_mods_checks(tmp_path, pack_dir=pack)
    assert res_plain["status"] == "OK"
    assert "--strict" not in calls_plain[0]
    assert res_plain["steps"][0]["step"] == "claude plugin validate"

    # 3. Subcomando validate no soportado -> no ejecuta validate
    calls_skip = []
    with (
        mock.patch.object(mods_check, "detect_tools", return_value=fake_tools),
        mock.patch.object(ci_local, "probe_claude_plugin_validate", return_value=(False, False)),
        mock.patch.object(mods_check, "_run_tool", side_effect=lambda argv, _cwd: (calls_skip.append(list(argv)) or (True, "ok"))),
    ):
        res_skip = mods_check.run_mods_checks(tmp_path, pack_dir=pack)
    assert res_skip["status"] == "OK"
    assert all("validate" not in step["step"] for step in res_skip["steps"])
    assert all("validate" not in argv for argv in calls_skip)


def test_issue_261_asymmetry_declared():
    harnesses = json.loads((REPO_ROOT / "harnesses.json").read_text(encoding="utf-8"))
    agy_asym = harnesses["asymmetries"]["agy"]
    assert "loop_and_plugin_validate_strict" in agy_asym
    note = agy_asym["loop_and_plugin_validate_strict"]
    assert "/loop" in note and "--strict" in note and "CLAUDE_CONFIG_DIR" in note


