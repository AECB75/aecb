#!/usr/bin/env python3
"""Tests TDD para secdev_log_schema_check.py (CA-07): esquema canónico y reconciliación."""

from __future__ import annotations

import json
from pathlib import Path
import sys

_PY_DIR = Path(__file__).resolve().parent.parent
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import secdev_log_schema_check as lsc  # noqa: E402


def _ev(**overrides):
    row = {
        "timestamp": "2026-12-06T12:00:00Z",
        "event_id": "evt-001",
        "correlation_id": "corr-9f8e7d6c",
        "event_type": "AUTH_EVENT",
        "action": "LOGIN",
        "result": "SUCCESS",
        "actor_id": "usr-42",
    }
    row.update(overrides)
    return row


def test_valid_logs_and_reconciliation_pass(tmp_path: Path, capsys) -> None:
    log = tmp_path / "audit.jsonl"
    log.write_text("\n".join(json.dumps(_ev(event_id=f"evt-{i}")) for i in (1, 2)) + "\n", encoding="utf-8")
    expected = tmp_path / "expected.txt"
    expected.write_text("evt-1\nevt-2\n", encoding="utf-8")
    assert lsc.main(["--input", str(log), "--expected-ids", str(expected), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["valid_count"] == 2 and report["errors"] == []


def test_detects_bad_ts_token_correlation_crlf_duplicates_and_missing(tmp_path: Path) -> None:
    jwt_like = "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abcDEF123"
    rows = [
        _ev(event_id="evt-1", timestamp="2026-12-06 12:00:00", correlation_id=jwt_like),
        _ev(event_id="evt-1", event_type="UNKNOWN_CAT", action="BAD", detail="ok\r\nforged"),
    ]
    log = tmp_path / "bad.jsonl"
    log.write_text("\n".join(json.dumps(r) for r in rows) + "\n{malformed\n", encoding="utf-8")
    expected = tmp_path / "expected.txt"
    expected.write_text("evt-1\nevt-2\n", encoding="utf-8")
    res = lsc.check_logs(log, expected_ids_path=expected)
    assert res.exit_code == 1
    codes = {issue.code for issue in res.issues}
    assert {"LOG-TIMESTAMP-UTC", "LOG-CORRELATION-SECRET", "LOG-VOCAB", "LOG-CRLF-INJECTION", "LOG-DUPLICATE-ID", "LOG-RECONCILE-MISSING", "LOG-JSON-INVALID"} <= codes
