#!/usr/bin/env python3
"""Pruebas de supply_chain_audit.py: lockfiles, registros, Actions, imágenes, MCP, SCA y excepciones."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from collections.abc import Sequence

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import supply_chain_audit as sca  # noqa: E402

SHA = "0123456789abcdef0123456789abcdef01234567"


def _repo(tmp_path: Path, files: dict[str, str], policy: dict | None = None) -> Path:
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    for rel, text in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    if policy is not None:
        (root / ".governance").mkdir(exist_ok=True)
        (root / ".governance" / "aecb-security.json").write_text(json.dumps({"schema_version": 1, **policy}),
                                                                  encoding="utf-8")
    return root


def _controls(findings: list[sca.Finding]) -> list[str]:
    return sorted(f.control for f in findings)


def _no_tools(_name: str) -> str | None:
    return None


def _audit(root: Path, **kwargs):
    kwargs.setdefault("which", _no_tools)
    return sca.audit(root, environ={}, **kwargs)


def test_clean_repo_has_no_findings(tmp_path: Path) -> None:
    root = _repo(tmp_path, {
        "package.json": '{"dependencies": {"a": "1.0.0"}}', "package-lock.json": "{}",
        "requirements.txt": "requests==2.32.3\n",
        ".github/workflows/ci.yml": f"permissions:\n  contents: read\njobs:\n  a:\n    steps:\n"
                                    f"      - uses: actions/checkout@{SHA} # v4\n      - uses: ./local\n",
        "Dockerfile": "FROM python:3.13-slim AS build\nFROM build\n",
    })
    _loaded, findings = _audit(root)
    assert findings == []
    assert sca.exit_code(findings) == sca.EXIT_OK


def test_detects_each_supply_chain_risk(tmp_path: Path) -> None:
    root = _repo(tmp_path, {
        "package.json": '{"dependencies": {"a": "^1"}}',
        "requirements.txt": "--extra-index-url http://mirror.local/simple\nflask\n",
        ".npmrc": "registry=https://npm.evil.example/\n",
        ".github/workflows/ci.yml": "permissions: write-all\njobs:\n  a:\n    steps:\n      - uses: actions/checkout@v4\n"
                                    "      - run: |\n          echo \"${{ github.event.pull_request.title }}\"\n",
        "docker-compose.yml": "services:\n  db:\n    image: postgres:latest\n  web:\n    image: nginx\n",
        ".mcp.json": '{"mcpServers": {"x": {"command": "npx", "args": ["-y", "some-mcp"]}}}',
    })
    _loaded, findings = _audit(root)
    assert _controls(findings) == sorted([
        sca.C_LOCKFILE, sca.C_REGISTRY, sca.C_UNPINNED, sca.C_REGISTRY, sca.C_ACTIONS_PERMS,
        sca.C_ACTIONS_PIN, sca.C_ACTIONS_INJECTION, sca.C_IMAGE, sca.C_IMAGE, sca.C_MCP_PIN,
    ])
    assert sca.exit_code(findings) == sca.EXIT_OK  # modo warn por defecto: avisa, no bloquea


def test_enforce_blocks_high_findings(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"Dockerfile": "FROM node:latest\n"}, {"mode": "enforce"})
    _loaded, findings = _audit(root)
    assert [f.status for f in findings] == [sca.STATUS_FAIL]
    assert sca.exit_code(findings) == sca.EXIT_FAIL


def test_missing_required_tool_fails_closed_in_enforce(tmp_path: Path) -> None:
    """CA-03: enforce + fail_closed_on_missing + herramienta obligatoria ausente => exit != 0."""
    root = _repo(tmp_path, {"requirements.txt": "a==1\n"},
                 {"mode": "enforce", "fail_closed_on_missing": True, "required_tools": {"python": ["pip-audit"]}})
    _loaded, findings = _audit(root)
    assert [(f.control, f.status) for f in findings] == [(sca.C_TOOL_MISSING, sca.STATUS_FAIL)]
    assert sca.exit_code(findings) == sca.EXIT_FAIL


def test_missing_required_tool_only_warns_without_fail_closed(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"requirements.txt": "a==1\n"}, {"required_tools": {"python": ["pip-audit"]}})
    _loaded, findings = _audit(root)
    assert [f.status for f in findings] == [sca.STATUS_WARN]


def test_sca_timeout_and_network_errors_are_degraded(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"requirements.txt": "a==1\n", "package.json": "{}"},
                 {"required_tools": {"python": ["pip-audit"], "node": ["npm"]}})
    runs = {"pip-audit": sca.ToolRun(124, "", timed_out=True), "npm": sca.ToolRun(1, "getaddrinfo ENOTFOUND registry")}

    def runner(argv: Sequence[str], _cwd: Path, timeout_s: int) -> sca.ToolRun:
        assert timeout_s == 120
        return runs[argv[0]]

    _loaded, findings = _audit(root, runner=runner, which=lambda name: name)
    assert [f.status for f in findings] == [sca.STATUS_DEGRADED, sca.STATUS_DEGRADED]
    assert sca.exit_code(findings) == sca.EXIT_DEGRADED


def test_sca_vulnerabilities_block_in_enforce(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"requirements.txt": "a==1\n"},
                 {"mode": "enforce", "required_tools": {"python": ["pip-audit"]}})
    _loaded, findings = _audit(root, runner=lambda *_: sca.ToolRun(1, "Found 2 known vulnerabilities"),
                               which=lambda name: name)
    assert [(f.control, f.status) for f in findings] == [(sca.C_SCA, sca.STATUS_FAIL)]


def test_optional_sca_only_with_flag(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"requirements.txt": "a==1\n"})
    called: list[str] = []

    def runner(argv: Sequence[str], _cwd: Path, _timeout: int) -> sca.ToolRun:
        called.append(argv[0])
        return sca.ToolRun(0, "")

    _audit(root, runner=runner, which=lambda name: name)
    assert called == []
    _audit(root, sca=True, runner=runner, which=lambda name: name)
    assert called == ["pip-audit", "trivy"]


def test_exceptions_waive_and_invalid_exceptions_fail_in_enforce(tmp_path: Path) -> None:
    """CA-04: excepción caducada, sin control compensatorio o con owner == approver => FAIL en enforce."""
    header = ("| id | control_or_cve | justification | risk | compensating_control | owner | approver "
              "| review_date | expiry_date | remediation_plan |\n|---|---|---|---|---|---|---|---|---|---|\n")
    rows = ("| EX-1 | SC-IMAGE-TAG | x | Bajo | escaneo de imagen | dev | sec | 2026-01-01 | 2999-01-01 | y |\n"
            "| EX-2 | CVE-1 | x | Bajo | c | dev | sec | 2020-01-01 | 2020-01-02 | y |\n"
            "| EX-3 | CVE-2 | x | Bajo |  | dev | sec | 2020-01-01 | 2999-01-02 | y |\n"
            "| EX-4 | CVE-3 | x | Bajo | c | sec | sec | 2020-01-01 | 2999-01-02 | y |\n")
    root = _repo(tmp_path, {"Dockerfile": "FROM node:latest\n",
                            "doc/00-governance/security/EXCEPTIONS.md": header + rows}, {"mode": "enforce"})
    _loaded, findings = _audit(root)
    statuses = [(f.control, f.status) for f in findings]
    assert (sca.C_IMAGE, sca.STATUS_WAIVED) in statuses
    assert statuses.count((sca.C_EXCEPTIONS, sca.STATUS_FAIL)) == 3
    assert sca.exit_code(findings) == sca.EXIT_FAIL


def test_mode_off_from_trusted_layer_skips(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"Dockerfile": "FROM node:latest\n"})
    _loaded, findings = sca.audit(root, environ={"AECB_SECURITY_MODE": "off"}, which=_no_tools)
    assert findings == []


def test_cli_json(tmp_path: Path, capsys) -> None:
    root = _repo(tmp_path, {"Dockerfile": "FROM node:latest\n"}, {"mode": "enforce"})
    code = sca.main(["--repo", str(root), "--json"])
    out = json.loads(capsys.readouterr().out)
    assert code == sca.EXIT_FAIL and out["exit"] == 1 and out["findings"][0]["control"] == sca.C_IMAGE


def test_cve_waiver_without_vex_fails_when_policy_requires_vex(tmp_path: Path) -> None:
    header = ("| id | control_or_cve | justification | risk | compensating_control | owner | approver "
              "| review_date | expiry_date | remediation_plan |\n|---|---|---|---|---|---|---|---|---|---|\n")
    row = "| EX-9 | CVE-2026-9999 | waiting upstream | Alto | network acl | dev | sec | 2026-11-01 | 2999-01-01 | upgrade |\n"
    root = _repo(
        tmp_path,
        {"doc/00-governance/security/EXCEPTIONS.md": header + row},
        {"mode": "enforce", "governance": {"require_vex_or_reachability_for_waiver": True}},
    )
    _loaded, findings = _audit(root)
    assert any(f.control == sca.C_EXCEPTIONS and f.status == sca.STATUS_FAIL and "VEX" in f.message for f in findings)
    assert sca.exit_code(findings) == sca.EXIT_FAIL


def test_registry_text_findings_and_manifest_guard_flag_url_bypasses() -> None:
    import hook_manifest_guard as mg  # noqa: PLC0415
    import security_policy as sp  # noqa: PLC0415

    policy = sp.SecurityPolicy(mode=sp.MODE_ENFORCE)
    bypass_cases = [
        ("requirements.txt", "--index-url https://pypi.org/simple.evil.example/\n"),
        ("requirements.txt", "--extra-index-url https://files.pythonhosted.org.evil.example/simple\n"),
        (".npmrc", "registry=https://registry.npmjs.org.evil.example/\n"),
        (".npmrc", "registry=https://registry.npmjs.org@evil.example/\n"),
        ("pip.conf", "index-url = https://pypi.org:8443/simple\n"),
        ("requirements.txt", "--index-url https://pypi.org/simple/../evil\n"),
        ("requirements.txt", "--index-url https://pypi.org/simple/%2e%2e/evil\n"),
    ]
    for path, text in bypass_cases:
        audit_findings = sca.registry_text_findings(path, text, policy.allowed_registries)
        assert len(audit_findings) == 1 and audit_findings[0].control == sca.C_REGISTRY, (path, text)
        manifest_findings = mg.findings_for(path, text, policy)
        assert len(manifest_findings) == 1 and manifest_findings[0].control == sca.C_REGISTRY, (path, text)

    valid_cases = [
        ("requirements.txt", "--index-url https://pypi.org/simple\n"),
        ("requirements.txt", "--index-url https://pypi.org/simple/\n"),
        ("requirements.txt", "--index-url https://pypi.org:443/simple/pkg/\n"),
        (".npmrc", "registry=https://registry.npmjs.org/\n"),
    ]
    for path, text in valid_cases:
        assert sca.registry_text_findings(path, text, policy.allowed_registries) == [], (path, text)
        assert mg.findings_for(path, text, policy) == [], (path, text)
def test_non_sca_required_tools_do_not_fail_supply_chain(tmp_path: Path) -> None:
    root = _repo(
        tmp_path,
        {"requirements.txt": "requests==2.32.3\n"},
        {"mode": "enforce", "fail_closed_on_missing": True, "required_tools": {"any": ["gitleaks", "semgrep"], "python": ["pytest", "bandit"]}},
    )
    _loaded, findings = _audit(root)
    assert findings == []
    assert sca.exit_code(findings) == sca.EXIT_OK

