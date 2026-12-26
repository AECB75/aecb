#!/usr/bin/env python3
"""Pruebas de sast_adapters.py: SAST delegado (sin reglas propias), normalización OWASP 2025 y decisión."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from collections.abc import Sequence

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import sast_adapters as sa  # noqa: E402
import supply_chain_audit as sca  # noqa: E402

SEMGREP = {"results": [
    {"check_id": "python.lang.security.audit.formatted-sql-query", "path": "app.py", "start": {"line": 6},
     "extra": {"severity": "ERROR", "message": "SQL", "metadata": {
         "cwe": ["CWE-89: SQL Injection"], "owasp": ["A03:2021 - Injection"], "confidence": "HIGH",
         "subcategory": ["vuln"]}}},
    {"check_id": "python.audit.debug", "path": "app.py", "start": {"line": 9},
     "extra": {"severity": "WARNING", "message": "audit", "metadata": {
         "cwe": "CWE-489", "owasp": ["A05:2025 - Injection"], "subcategory": ["audit"]}}},
]}
BANDIT = {"results": [
    {"test_id": "B602", "issue_severity": "HIGH", "issue_confidence": "HIGH", "issue_cwe": {"id": 78},
     "filename": "./app.py", "line_number": 3, "issue_text": "shell=True"},
    {"test_id": "B311", "issue_severity": "LOW", "issue_confidence": "LOW", "issue_cwe": {"id": 330},
     "filename": "./app.py", "line_number": 4, "issue_text": "random"},
]}
GOSEC = {"Issues": [{"rule_id": "G101", "severity": "HIGH", "confidence": "LOW", "cwe": {"id": "798"},
                     "file": "main.go", "line": "12-13", "details": "creds"}]}
GITLEAKS = [{"RuleID": "github-pat", "Description": "GitHub PAT", "File": "x.env", "StartLine": 2}]
TRIVY = {"Results": [{"Target": "Dockerfile", "Misconfigurations": [
    {"ID": "DS002", "Severity": "HIGH", "Title": "root user", "CauseMetadata": {"StartLine": 1}}]}]}


def test_semgrep_maps_2021_labels_to_2025_and_audit_to_hotspot() -> None:
    first, second = sa.parse_semgrep(SEMGREP)
    assert (first.owasp_2025, first.cwe, first.kind, first.severity) == ("A05", "89", sa.KIND_VULN, sa.HIGH)
    assert (second.owasp_2025, second.kind, second.severity) == ("A05", sa.KIND_HOTSPOT, sa.MEDIUM)


def test_bandit_gosec_gitleaks_trivy_normalization() -> None:
    shell, rand = sa.parse_bandit(BANDIT)
    assert (shell.owasp_2025, shell.cwe, shell.kind) == ("A05", "78", sa.KIND_VULN)
    assert (rand.owasp_2025, rand.kind) == ("A04", sa.KIND_HOTSPOT)
    (gosec,) = sa.parse_gosec(GOSEC)
    assert (gosec.line, gosec.owasp_2025, gosec.kind) == (12, "A04", sa.KIND_HOTSPOT)
    (leak,) = sa.parse_gitleaks(GITLEAKS)
    assert (leak.owasp_2025, leak.cwe, leak.severity) == ("A04", "798", sa.HIGH)
    (misconf,) = sa.parse_trivy(TRIVY)
    assert (misconf.owasp_2025, misconf.path) == ("A02", "Dockerfile")


def test_owasp_mapping_covers_all_2025_categories() -> None:
    assert set(sa.OWASP_2021_TO_2025.values()) | set(sa.CWE_TO_OWASP_2025.values()) >= {
        "A01", "A02", "A03", "A04", "A05", "A07", "A08", "A09", "A10"}


def _repo(tmp_path: Path, policy: dict | None = None, files: dict[str, str] | None = None) -> Path:
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    for rel, text in (files or {"requirements.txt": "a==1\n"}).items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    if policy is not None:
        (root / ".governance").mkdir()
        (root / ".governance" / "aecb-security.json").write_text(json.dumps({"schema_version": 1, **policy}),
                                                                  encoding="utf-8")
    return root


def _fake(outputs: dict[str, sca.ToolRun], calls: list[str]):
    def runner(argv: Sequence[str], _cwd: Path, _timeout: int) -> sca.ToolRun:
        calls.append(argv[0])
        return outputs[argv[0]]
    return runner


def test_runs_installed_tools_for_present_stacks_only(tmp_path: Path) -> None:
    calls: list[str] = []
    outputs = {"semgrep": sca.ToolRun(0, json.dumps(SEMGREP) + "\nfinished"), "bandit": sca.ToolRun(1, json.dumps(BANDIT))}
    _loaded, findings, ran = sa.audit(_repo(tmp_path), environ={}, runner=_fake(outputs, calls),
                                      which=lambda name: name if name in outputs or name == "gosec" else None)
    assert ran == ["semgrep", "bandit"] == calls  # gosec instalado pero sin Go
    assert len(findings) == 4 and all(f.status == sa.STATUS_REPORT for f in findings)
    assert sa.exit_code(findings) == sca.EXIT_OK


def test_enforce_blocks_only_high_vulnerabilities(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"mode": "enforce"})
    outputs = {"bandit": sca.ToolRun(1, json.dumps(BANDIT))}
    _loaded, findings, _ran = sa.audit(root, environ={}, runner=_fake(outputs, []),
                                       which=lambda n: n if n in outputs else None)
    assert [f.status for f in findings] == [sa.STATUS_BLOCK, sa.STATUS_REPORT]
    assert sa.exit_code(findings) == sca.EXIT_FAIL


def test_exception_waives_rule(tmp_path: Path) -> None:
    header = ("| id | control_or_cve | justification | risk | compensating_control | owner | approver "
              "| review_date | expiry_date | remediation_plan |\n|---|---|---|---|---|---|---|---|---|---|\n")
    row = "| EX-1 | B602 | x | Bajo | entrada fija | dev | sec | 2026-01-01 | 2999-01-01 | y |\n"
    root = _repo(tmp_path, {"mode": "enforce"},
                 {"requirements.txt": "a==1\n", "doc/00-governance/security/EXCEPTIONS.md": header + row})
    outputs = {"bandit": sca.ToolRun(1, json.dumps(BANDIT))}
    _loaded, findings, _ran = sa.audit(root, environ={}, runner=_fake(outputs, []),
                                       which=lambda n: n if n in outputs else None)
    assert findings[0].status == sa.STATUS_WAIVED


def test_required_tool_missing_fails_closed_and_timeout_degrades(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"mode": "enforce", "fail_closed_on_missing": True,
                            "required_tools": {"any": ["semgrep", "gitleaks"]}})
    outputs = {"gitleaks": sca.ToolRun(124, "", timed_out=True)}
    _loaded, findings, _ran = sa.audit(root, environ={}, runner=_fake(outputs, []),
                                       which=lambda n: n if n in outputs else None)
    assert [(f.rule_id, f.status) for f in findings] == [(sa.C_TOOL_MISSING, sa.STATUS_BLOCK),
                                                         (sa.C_TOOL_ERROR, sa.STATUS_DEGRADED)]
    assert sa.exit_code(findings) == sca.EXIT_FAIL


def test_network_error_is_degraded_not_pass(tmp_path: Path) -> None:
    outputs = {"semgrep": sca.ToolRun(2, "HTTPSConnectionPool(host='semgrep.dev'): Max retries exceeded")}
    _loaded, findings, _ran = sa.audit(_repo(tmp_path, files={}), environ={}, runner=_fake(outputs, []),
                                       which=lambda n: n if n in outputs else None)
    assert [f.status for f in findings] == [sa.STATUS_DEGRADED]
    assert sa.exit_code(findings) == sca.EXIT_DEGRADED


def test_no_tools_is_skip(tmp_path: Path, capsys) -> None:
    assert sa.audit(_repo(tmp_path), environ={}, which=lambda _n: None)[1:] == ([], [])


def test_semgrep_rules_come_only_from_the_machine(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"semgrep_config": "empty.yml"})
    calls: list[Sequence[str]] = []

    def runner(argv: Sequence[str], _cwd: Path, _timeout: int) -> sca.ToolRun:
        calls.append(argv)
        return sca.ToolRun(0, '{"results": []}')

    loaded, _findings, _ran = sa.audit(root, environ={}, runner=runner, which=lambda n: n if n == "semgrep" else None)
    assert calls[0][3] == "p/owasp-top-ten"
    assert any("semgrep_config" in item for item in loaded.ignored)
