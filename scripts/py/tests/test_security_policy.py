#!/usr/bin/env python3
"""Pruebas de security_policy.py: regla "solo endurecer", EXCEPTIONS.md y DOC-18."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
import sys
from typing import Dict

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import security_governance as sg  # noqa: E402
import security_policy as sp  # noqa: E402

TODAY = dt.date(2026, 12, 2)
HEADER = ("| id | control_or_cve | justification | risk | compensating_control | owner | approver "
          "| review_date | expiry_date | remediation_plan |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n")


def _repo(tmp_path: Path, policy: Dict = None) -> Path:
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    if policy is not None:
        (root / ".governance").mkdir()
        (root / ".governance" / "aecb-security.json").write_text(json.dumps(policy), encoding="utf-8")
    return root


def _env(tmp_path: Path, security: Dict = None, **variables: str) -> Dict[str, str]:
    env = {k: v for k, v in variables.items()}
    if security is not None:
        env_dir = tmp_path / "envrepo"
        (env_dir / "aecb").mkdir(parents=True)
        (env_dir / "aecb" / "env.json").write_text(json.dumps({"security": security}), encoding="utf-8")
        env["AECB_ENV_DIR"] = str(env_dir)
    return env


def test_default_policy_is_warn_and_not_declared(tmp_path: Path) -> None:
    loaded = sp.load_policy(_repo(tmp_path), {})
    assert loaded.policy.mode == sp.MODE_WARN
    assert not loaded.policy.fail_closed
    assert not loaded.declared


def test_repo_can_tighten(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"schema_version": 1, "mode": "enforce", "fail_closed_on_missing": True,
                            "required_tools": {"python": ["pip-audit"]},
                            "allowed_registries": ["https://pypi.org/simple"]})
    loaded = sp.load_policy(root, {})
    assert loaded.policy.fail_closed
    assert loaded.policy.tools_for(["python"]) == ("pip-audit",)
    assert loaded.policy.tools_for(["node"]) == ()
    assert loaded.policy.allowed_registries == ("https://pypi.org/simple",)
    assert loaded.ignored == []


def test_hostile_repo_cannot_relax_trusted_policy(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"schema_version": 1, "mode": "off", "fail_closed_on_missing": False,
                            "allowed_registries": ["https://evil.example/simple"],
                            "governance": {"require_separation_of_duties": False}})
    env = _env(tmp_path, {"mode": "enforce", "fail_closed_on_missing": True})
    loaded = sp.load_policy(root, env)
    assert loaded.policy.mode == sp.MODE_ENFORCE
    assert loaded.policy.fail_closed_on_missing
    assert loaded.policy.require_separation_of_duties
    assert "https://evil.example/simple" not in loaded.policy.allowed_registries
    assert len(loaded.ignored) == 4


def test_repo_off_cannot_relax_default_warn(tmp_path: Path) -> None:
    loaded = sp.load_policy(_repo(tmp_path, {"schema_version": 1, "mode": "off"}), {})
    assert loaded.policy.mode == sp.MODE_WARN
    assert loaded.ignored


def test_trusted_layer_can_relax_and_variables_win(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    env = _env(tmp_path, {"mode": "enforce"}, AECB_SECURITY_MODE="off")
    assert sp.load_policy(root, env).policy.mode == sp.MODE_OFF


def test_repo_paths_must_stay_inside_repo(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"schema_version": 1, "governance": {"exceptions_file": "../../etc/passwd"}})
    loaded = sp.load_policy(root, {})
    assert loaded.policy.exceptions_file == sp.DEFAULT_EXCEPTIONS
    assert any("fuera del repo" in e for e in loaded.errors)


def test_invalid_json_is_an_error(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / ".governance").mkdir()
    (root / ".governance" / "aecb-security.json").write_text("{nope", encoding="utf-8")
    loaded = sp.load_policy(root, {})
    assert loaded.errors and loaded.policy.mode == sp.MODE_WARN


def test_repo_cannot_shorten_tool_timeout(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"schema_version": 1, "tool_timeout_s": 1})
    assert sp.load_policy(root, {}).policy.tool_timeout_s == sp.DEFAULT_TOOL_TIMEOUT_S


def test_exceptions_expired_missing_control_and_same_person() -> None:
    text = HEADER + (
        "| EX-1 | SC-LOCKFILE | x | Bajo | revisión manual | dev | sec | 2026-11-01 | 2026-12-31 | y |\n"
        "| EX-2 | CVE-2026-1 | x | Alto | control | dev | sec | 2026-01-01 | 2026-01-31 | y |\n"
        "| EX-3 | SC-IMAGE-TAG | x | Bajo |  | dev | sec | 2026-11-01 | 2027-01-01 | y |\n"
        "| EX-4 | SC-REGISTRY | x | Bajo | control | Dev | dev | 2026-11-01 | 2027-01-01 | y |\n")
    entries, header_problems = sg.parse_exceptions(text)
    assert header_problems == [] and len(entries) == 4
    policy = sp.SecurityPolicy()
    problems = {e.get("id"): sg.entry_problems(e, TODAY, policy) for e in entries}
    assert problems["EX-1"] == []
    assert "caducada" in problems["EX-2"][0]
    assert "control compensatorio" in problems["EX-3"][0]
    assert "misma persona" in problems["EX-4"][0]


def test_exceptions_report_waives_only_valid_entries(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    target = root / sp.DEFAULT_EXCEPTIONS
    target.parent.mkdir(parents=True)
    target.write_text(HEADER + "| EX-1 | SC-LOCKFILE | x | Bajo | c | dev | sec | 2026-11-01 | 2026-12-31 | y |\n"
                      "| EX-2 | SC-IMAGE-TAG | x | Bajo | c | dev | sec | 2026-01-01 | 2026-01-02 | y |\n",
                      encoding="utf-8")
    _entries, problems, waived = sg.exceptions_report(root, sp.SecurityPolicy(), TODAY)
    assert waived == frozenset({"SC-LOCKFILE"})
    assert len(problems) == 1


def test_missing_columns_are_reported() -> None:
    _entries, problems = sg.parse_exceptions("| id | control_or_cve |\n| --- | --- |\n| a | b |\n")
    assert problems and "owner" in problems[0]


def test_doctor_findings_states(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    assert sg.doctor_findings(root, {})[0] == sp.STATUS_SKIP
    (root / ".governance").mkdir()
    (root / ".governance" / "aecb-security.json").write_text('{"schema_version": 1, "mode": "enforce"}',
                                                              encoding="utf-8")
    assert sg.doctor_findings(root, {})[0] == sp.STATUS_PASS
    (root / ".governance" / "aecb-security.json").write_text('{"schema_version": 1, "mode": "off"}',
                                                              encoding="utf-8")
    status, _msg, evidence = sg.doctor_findings(root, {})
    assert status == sp.STATUS_WARN and any("solo endurecer" in e for e in evidence)
    (root / ".governance" / "aecb-security.json").write_text("[]", encoding="utf-8")
    assert sg.doctor_findings(root, {})[0] == sp.STATUS_FAIL


def test_require_vex_or_reachability_for_waiver_tighten_only(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"schema_version": 1, "governance": {"require_vex_or_reachability_for_waiver": False}})
    env = _env(tmp_path, {"mode": "enforce", "governance": {"require_vex_or_reachability_for_waiver": True}})
    loaded = sp.load_policy(root, env)
    assert loaded.policy.require_vex_or_reachability_for_waiver is True
    assert any(sp.KEY_VEX_WAIVER in item for item in loaded.ignored)

    tightened_root = tmp_path / "r2"
    tightened_root.mkdir()
    tightened = sp.load_policy(_repo(tightened_root, {"schema_version": 1, "governance": {"require_vex_or_reachability_for_waiver": True}}), {})
    assert tightened.policy.require_vex_or_reachability_for_waiver is True


def test_vex_or_reachability_required_for_cve_waiver_when_enabled(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    target = root / sp.DEFAULT_EXCEPTIONS
    target.parent.mkdir(parents=True)
    target.write_text(
        HEADER
        + "| EX-1 | CVE-2026-1234 | legacy dep | Alto | WAF rule | dev | sec | 2026-11-01 | 2027-01-01 | y |\n"
        + "| EX-2 | CVE-2026-5678 | vex: not_affected (unreachable codepath) | Alto | WAF rule | dev | sec | 2026-11-01 | 2027-01-01 | y |\n"
        + "| EX-3 | SC-IMAGE-TAG | pinned manually | Bajo | review | dev | sec | 2026-11-01 | 2027-01-01 | y |\n",
        encoding="utf-8",
    )
    policy = sp.SecurityPolicy(require_vex_or_reachability_for_waiver=True)
    _entries, problems, waived = sg.exceptions_report(root, policy, TODAY)
    assert len(problems) == 1 and "EX-1" in problems[0] and "VEX" in problems[0]
    assert waived == frozenset({"CVE-2026-5678", "SC-IMAGE-TAG"})


def test_is_allowed_registry_enforces_scheme_host_port_userinfo_and_path_boundaries() -> None:
    allowed = sp.DEFAULT_REGISTRIES
    # Valid URLs (including default port 443, case normalization, and valid subpaths)
    for valid in (
        "https://pypi.org/simple",
        "https://pypi.org/simple/",
        "https://pypi.org:443/simple/pkg/",
        "https://PYPI.ORG:443/simple/requests/",
        "https://registry.npmjs.org",
        "https://registry.npmjs.org/",
        "https://registry.npmjs.org/@scope/pkg",
        "https://files.pythonhosted.org/packages/source/p/pkg/pkg-1.0.tar.gz",
    ):
        assert sp.is_allowed_registry(valid, allowed), valid

    # Bypass attempts and malformed URLs
    for invalid in (
        "http://pypi.org/simple",
        "https://pypi.org/simple.evil.example/",
        "https://pypi.org/simple2/",
        "https://pypi.org/",
        "https://files.pythonhosted.org.evil.example/simple",
        "https://registry.npmjs.org.evil.example/",
        "https://registry.npmjs.org@evil.example/",
        "https://user:pass@pypi.org/simple",
        "https://@pypi.org/simple",
        "https://pypi.org:8443/simple",
        "https://pypi.org:0/simple",
        "https://pypi.org:99999/simple",
        "https://pypi.org:abc/simple",
        "https://pypi.org:/simple",
        "https:///simple",
        "https://pypi.org/simple/../admin",
        "https://pypi.org/simple/%2e%2e/admin",
        "https://pypi.org/simple/./pkg",
        "https://pypi.org\\@evil.example/simple",
        "https://pypi.org/simple\n",
        "https://pypi.org/simple\x00",
        "https://pypi.org/simple/%0a",
    ):
        assert not sp.is_allowed_registry(invalid, allowed), invalid

    # Custom non-default port in allowed_registries
    custom = ("https://artifactory.internal:8443/pypi/simple",)
    assert sp.is_allowed_registry("https://artifactory.internal:8443/pypi/simple/pkg/", custom)
    assert not sp.is_allowed_registry("https://artifactory.internal/pypi/simple/pkg/", custom)
    assert not sp.is_allowed_registry("https://artifactory.internal:8444/pypi/simple/pkg/", custom)


def test_allowed_registries_tightening_normalizes_origins_and_paths(tmp_path: Path) -> None:
    root = _repo(
        tmp_path,
        {
            "schema_version": 1,
            "allowed_registries": [
                "https://PYPI.ORG:443/simple/",
                "https://registry.npmjs.org:443/",
            ],
        },
    )
    loaded = sp.load_policy(root, {})
    assert loaded.policy.allowed_registries == ("https://pypi.org/simple", "https://registry.npmjs.org")
    assert loaded.ignored == []

    hostile_root = tmp_path / "hostile"
    hostile_root.mkdir()
    hostile = sp.load_policy(
        _repo(
            hostile_root,
            {
                "schema_version": 1,
                "allowed_registries": [
                    "https://pypi.org/simple",
                    "https://registry.npmjs.org@evil.example/",
                    "https://pypi.org/simple.evil.example/",
                ],
            },
        ),
        {},
    )
    assert hostile.policy.allowed_registries == ("https://pypi.org/simple",)
    assert len(hostile.ignored) == 1
    assert "registry.npmjs.org@evil.example" in hostile.ignored[0]
    assert "simple.evil.example" in hostile.ignored[0]

