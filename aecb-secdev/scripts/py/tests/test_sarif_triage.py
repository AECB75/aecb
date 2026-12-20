#!/usr/bin/env python3
"""Tests unitarios para sarif_triage.py y plantillas de seguridad declarativa (#255)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

_PY_DIR = Path(__file__).resolve().parent.parent
_SECDEV_ROOT = _PY_DIR.parent.parent
_REPO_ROOT = _SECDEV_ROOT.parent
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import sarif_triage as st  # noqa: E402
import secdev_core_bridge as bridge  # noqa: E402


def _sample_sarif() -> dict:
    fake_secret = "sk_live_" + "A1b2C3d4E5f6G7h8I9j0K1"
    return {
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "semgrep",
                        "rules": [
                            {
                                "id": "py.sql.injection",
                                "defaultConfiguration": {"level": "error"},
                                "properties": {
                                    "tags": ["CWE-89", "OWASP-A03:2021"],
                                    "security-severity": "9.1",
                                },
                            },
                            {
                                "id": "py.tls.verify",
                                "properties": {"tags": ["CWE-295"]},
                            },
                            {
                                "id": "py.note.info",
                                "defaultConfiguration": {"level": "note"},
                                "properties": {"tags": ["CWE-532"]},
                            },
                        ],
                    }
                },
                "results": [
                    {
                        "ruleId": "py.sql.injection",
                        "message": {"text": f"SQLi near token {fake_secret}"},
                        "locations": [
                            {
                                "physicalLocation": {
                                    "artifactLocation": {"uri": "app/db.py"},
                                    "region": {"startLine": 42},
                                }
                            }
                        ],
                        "partialFingerprints": {"primaryLocationLineHash": "abc123"},
                    },
                    {
                        "ruleId": "py.tls.verify",
                        "level": "warning",
                        "message": {"text": "verify=False detected"},
                        "locations": [
                            {
                                "physicalLocation": {
                                    "artifactLocation": {"uri": "app/client.py"},
                                    "region": {"startLine": 15},
                                }
                            }
                        ],
                        "suppressions": [{"kind": "inSource", "status": "accepted"}],
                    },
                    {
                        "ruleId": "py.note.info",
                        "message": {"text": "Verbose audit note"},
                        "locations": [
                            {
                                "physicalLocation": {
                                    "artifactLocation": {"uri": "app/log.py"},
                                    "region": {"startLine": 8},
                                }
                            }
                        ],
                    },
                ],
            }
        ],
    }


def test_triage_sarif_parses_redacts_and_handles_suppressions(tmp_path: Path) -> None:
    sarif_file = tmp_path / "results.sarif"
    sarif_file.write_text(json.dumps(_sample_sarif()), encoding="utf-8")

    report = st.triage_sarif(sarif_file, fail_on="HIGH")
    assert report.status == "FAIL"
    assert report.exit_code == 1
    assert report.schema_version == "2.1.0"
    assert report.total_count == 3
    assert report.active_count == 2
    assert report.suppressed_count == 1
    assert report.by_severity == {"CRITICAL": 1, "LOW": 1}

    first = report.findings[0]
    assert first.rule_id == "py.sql.injection"
    assert first.severity == "CRITICAL"
    assert first.cwe == "CWE-89"
    assert first.owasp_2025 == "A05"
    assert first.path == "app/db.py"
    assert first.line == 42
    assert first.fingerprint == "abc123"
    assert "sk_live_" not in first.message
    assert "[REDACTED:SECRET]" in first.message

    suppressed = next(f for f in report.findings if f.rule_id == "py.tls.verify")
    assert suppressed.suppressed is True
    assert suppressed.severity == "MEDIUM"


def test_triage_sarif_fail_on_and_min_severity_filters(tmp_path: Path) -> None:
    sarif_file = tmp_path / "results.sarif"
    data = _sample_sarif()
    data["runs"][0]["results"] = [data["runs"][0]["results"][1], data["runs"][0]["results"][2]]
    sarif_file.write_text(json.dumps(data), encoding="utf-8")

    pass_report = st.triage_sarif(sarif_file, fail_on="HIGH", min_severity="LOW")
    assert pass_report.status == "PASS"
    assert pass_report.exit_code == 0
    assert len(pass_report.findings) == 2

    fail_low = st.triage_sarif(sarif_file, fail_on="LOW", min_severity="MEDIUM")
    assert fail_low.status == "FAIL"
    assert fail_low.exit_code == 1
    assert [f.rule_id for f in fail_low.findings] == ["py.tls.verify"]


def test_triage_sarif_errors_and_cli_json(tmp_path: Path, monkeypatch, capsys) -> None:
    missing = st.triage_sarif(tmp_path / "missing.sarif")
    assert missing.status == "ERROR" and missing.exit_code == 2

    corrupt = tmp_path / "corrupt.sarif"
    corrupt.write_text("{bad", encoding="utf-8")
    assert st.triage_sarif(corrupt).exit_code == 2

    bad_schema = tmp_path / "bad.sarif"
    bad_schema.write_text(json.dumps({"version": "2.1.0"}), encoding="utf-8")
    assert st.triage_sarif(bad_schema).exit_code == 2

    degraded = bridge.CoreStatus(False, True, None, "Aviso DOC-18 ausente; modo autónomo.")
    monkeypatch.setattr(bridge, "detect_core", lambda start=None, home=None: degraded)
    sarif_file = tmp_path / "results.sarif"
    sarif_file.write_text(json.dumps(_sample_sarif()), encoding="utf-8")

    rc = st.main(["--input", str(sarif_file), "--fail-on", "CRITICAL", "--json"])
    assert rc == 1
    cap = capsys.readouterr()
    payload = json.loads(cap.out)
    assert payload["active_count"] == 2
    assert "DOC-18" in cap.err

    rc_txt = st.main(["--input", str(sarif_file), "--fail-on", "HIGH"])
    assert rc_txt == 1
    assert "[sarif-triage] FAIL" in capsys.readouterr().out


def test_declarative_security_templates_present_and_synced() -> None:
    for rel in ("security-patterns.yaml", "claude-security-guidance.md"):
        sec_tpl = _SECDEV_ROOT / "templates" / rel
        cc_tpl = _REPO_ROOT / "aecb-cc" / "project-template" / ".claude" / rel
        assert sec_tpl.is_file(), sec_tpl
        assert cc_tpl.is_file(), cc_tpl
        assert sec_tpl.read_text(encoding="utf-8") == cc_tpl.read_text(encoding="utf-8")

    patterns = (_SECDEV_ROOT / "templates" / "security-patterns.yaml").read_text(encoding="utf-8")
    assert "opt_in: true" in patterns
    assert "category: secrets" in patterns
    assert "category: multi_tenant" in patterns

    guidance = (_SECDEV_ROOT / "templates" / "claude-security-guidance.md").read_text(encoding="utf-8")
    for token in ("environment", "hard_deny", "soft_deny", "classifyAllShell", "sarif_triage.py"):
        assert token in guidance

    mcp_example = _REPO_ROOT / "aecb-cc" / "project-template" / ".claude" / "managed-mcp.example.json"
    mcp_data = json.loads(mcp_example.read_text(encoding="utf-8"))
    assert mcp_data["allowManagedPermissionRulesOnly"] is True
    assert isinstance(mcp_data["managedMcpServers"], dict)
