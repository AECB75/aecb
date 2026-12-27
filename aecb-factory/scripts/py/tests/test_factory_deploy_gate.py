#!/usr/bin/env python3
"""Tests para factory_deploy_gate.py (gate sin promedios, 100 % offline)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import factory_deploy_gate as gate  # noqa: E402


def _write_manifest(tmp_path: Path, data: dict) -> Path:
    path = tmp_path / "deploy-cards.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_validate_card_url_and_timeout_bounds() -> None:
    assert gate.validate_url("https://app.example.test/health") == "https://app.example.test/health"
    assert gate.validate_url("http://127.0.0.1:8080/ready") == "http://127.0.0.1:8080/ready"
    with pytest.raises(ValueError):
        gate.validate_url("ftp://app.example.test/file")
    with pytest.raises(ValueError):
        gate.validate_url("https://user:pass@app.example.test/health")
    with pytest.raises(ValueError):
        gate.validate_url("https:///no-host")


def test_deploy_gate_no_averaging_and_optional_card(tmp_path: Path) -> None:
    manifest = {
        "environment": "sandbox",
        "timeout_s": 5,
        "cards": [
            {"id": "health", "url": "https://app.example.test/health", "expected_status": 200, "contains": "ok", "required": True},
            {"id": "metrics", "url": "https://app.example.test/metrics", "expected_status": 200, "required": True},
            {"id": "tips", "url": "https://app.example.test/tips", "expected_status": 200, "required": False},
        ],
    }
    responses = {
        "https://app.example.test/health": (200, '{"status":"ok"}'),
        "https://app.example.test/metrics": (200, "up 1"),
        "https://app.example.test/tips": (503, "down"),
    }
    report_ok = gate.run_gate(manifest, transport=lambda url, _m, _t: responses[url])
    assert report_ok.ok is True
    assert report_ok.failed_required == 0

    responses["https://app.example.test/metrics"] = (500, "boom")
    report_fail = gate.run_gate(manifest, transport=lambda url, _m, _t: responses[url])
    assert report_fail.ok is False
    assert report_fail.failed_required == 1


def test_deploy_gate_dry_run_and_timeout_rejection(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest = _write_manifest(
        tmp_path,
        {
            "environment": "sandbox",
            "timeout_s": 5,
            "cards": [{"id": "ui", "url": "https://app.example.test/", "expected_status": 200}],
        },
    )
    assert gate.main(["--manifest", str(manifest), "--dry-run", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["mode"] == "dry-run"

    bad = _write_manifest(
        tmp_path,
        {
            "environment": "sandbox",
            "timeout_s": 30,
            "cards": [{"id": "ui", "url": "https://app.example.test/"}],
        },
    )
    assert gate.main(["--manifest", str(bad), "--dry-run"]) == 1
