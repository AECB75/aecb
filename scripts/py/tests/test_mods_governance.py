"""Tests de gobernanza y validación de mods TypeScript (CA-08, CA-09)."""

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


def test_mods_pack_structure_and_marketplace():
    required = [
        MODS_PACK / ".claude-plugin" / "plugin.json",
        MODS_PACK / "hooks" / "hooks.json",
        MODS_PACK / "hooks" / "types.d.ts",
        MODS_PACK / "hooks" / "register.ts",
        MODS_PACK / "hooks" / "register.test.ts",
        MODS_PACK / "tsconfig.json",
        MODS_PACK / "package.json",
        MODS_PACK / "README.md",
    ]
    for path in required:
        assert path.is_file(), f"Falta {path}"

    hooks = json.loads((MODS_PACK / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    assert hooks.get("modules") == ["./hooks/register.ts"]

    plugin = json.loads((MODS_PACK / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert plugin.get("name") == "aecb-mods"

    market = json.loads((REPO_ROOT / "aecb-cc" / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    sources = {p.get("source") for p in market.get("plugins", []) if isinstance(p, dict)}
    assert "./packs/mods" in sources


def test_real_mods_register_passes_static_audit():
    findings = mods_check.audit_mods(REPO_ROOT)
    assert findings == [], f"Hallazgos inesperados: {findings}"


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


def test_mods_check_clean_skip_without_tools():
    with mock.patch("mods_check.shutil.which", return_value=None):
        result = mods_check.run_mods_checks(REPO_ROOT)
    assert result["status"] == "SKIP"
    with mock.patch("mods_check.shutil.which", return_value=None):
        code = mods_check.main(["--repo", str(REPO_ROOT)])
    assert code == 0


def test_ci_local_includes_mods_step_and_skips_cleanly():
    steps = ci_local.default_steps(REPO_ROOT)
    names = [s.name for s in steps]
    assert "mods" in names
    assert ci_local._is_skip_output("[mods] SKIP: Herramientas opcionales ausentes.")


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


def test_sync_harness_preserves_mods_in_marketplace():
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
    assert "./packs/mods" in sources
    assert "./packs/python" in sources
    assert "./packs/old" not in sources
