#!/usr/bin/env python3
"""Tests TDD para secdev_core_bridge.py: puente opcional con DOC-18 y utilidades seguras."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

_PY_DIR = Path(__file__).resolve().parent.parent
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import secdev_core_bridge as bridge  # noqa: E402


def test_detect_core_standalone_degraded_notice(tmp_path: Path, capsys) -> None:
    isolated = tmp_path / "standalone"
    isolated.mkdir()
    status = bridge.detect_core(isolated, home=tmp_path / "empty_home")
    assert status.core_present is False
    assert status.standalone_degraded is True
    assert "DOC-18" in status.notice
    assert bridge.main(["--root", str(isolated), "--home", str(tmp_path / "empty_home"), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["standalone_degraded"] is True


def test_detect_core_finds_installed_security_governance(tmp_path: Path) -> None:
    home = tmp_path / "home"
    gov = home / ".gemini" / "config" / "plugins" / "aecb-agy" / "scripts" / "py" / "security_governance.py"
    gov.parent.mkdir(parents=True)
    gov.write_text("# mock\n", encoding="utf-8")
    status = bridge.detect_core(tmp_path, home=home)
    assert status.core_present is True
    assert status.standalone_degraded is False
    assert status.governance_script == gov.resolve()


def test_sanitize_and_safe_path(tmp_path: Path) -> None:
    raw = "hola\r\nmundo\x00\x1b[31mrojo\x1b[0m"
    clean = bridge.sanitize_text(raw)
    assert "\r" not in clean and "\n" not in clean and "\x00" not in clean and "\x1b" not in clean
    assert "holamundorojo" in clean or clean == "hola mundo rojo"
    ok = bridge.safe_path(tmp_path, "sub/file.txt")
    assert ok == (tmp_path / "sub" / "file.txt").resolve()
    with pytest.raises(ValueError):
        bridge.safe_path(tmp_path, "../escape.txt")


def test_detect_core_respects_claude_config_dir(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("AECB_PLUGIN_ROOT", raising=False)
    custom_claude = tmp_path / "custom_claude"
    gov = (
        custom_claude / "plugins" / "cache" / "aecb-mkt" / "aecb-cc" / "1.0.0"
        / "scripts" / "py" / "security_governance.py"
    )
    gov.parent.mkdir(parents=True)
    gov.write_text("# mock\n", encoding="utf-8")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(custom_claude))

    isolated = tmp_path / "isolated_repo"
    isolated.mkdir()
    status = bridge.detect_core(isolated, home=tmp_path / "empty_home")
    assert status.core_present is True
    assert status.standalone_degraded is False
    assert status.governance_script == gov.resolve()


def test_all_five_scripts_emit_degraded_notice_on_stderr_without_breaking_json(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    import secdev_http_audit as ha
    import secdev_log_schema_check as lsc
    import secdev_privacy_audit as pa
    import secdev_report_scaffold as rs
    import secdev_supply_hygiene as sh

    degraded = bridge.CoreStatus(
        False,
        True,
        None,
        "Aviso no bloqueante: núcleo DOC-18 (security_governance.py) ausente; modo autónomo.",
    )
    monkeypatch.setattr(bridge, "detect_core", lambda start=None, home=None: degraded)

    repo = tmp_path / "repo"
    repo.mkdir()

    # 1. secdev_privacy_audit (--json)
    assert pa.main(["--root", str(repo), "--json"]) == 0
    cap = capsys.readouterr()
    assert json.loads(cap.out)["findings"] == []
    assert "DOC-18" in cap.err

    # 2. secdev_supply_hygiene (--json)
    assert sh.main(["scan", "--root", str(repo), "--json"]) == 0
    cap = capsys.readouterr()
    assert json.loads(cap.out)["findings"] == []
    assert "DOC-18" in cap.err

    # 3. secdev_log_schema_check (--json)
    log_file = tmp_path / "audit.jsonl"
    log_file.write_text(
        json.dumps({
            "timestamp": "2026-12-06T12:00:00Z",
            "event_id": "evt-1",
            "correlation_id": "corr-1",
            "event_type": "AUTH_EVENT",
            "action": "LOGIN",
            "result": "SUCCESS",
        }) + "\n",
        encoding="utf-8",
    )
    assert lsc.main(["--input", str(log_file), "--json"]) == 0
    cap = capsys.readouterr()
    assert json.loads(cap.out)["valid_count"] == 1
    assert "DOC-18" in cap.err

    # 4. secdev_report_scaffold
    assert rs.main(["scaffold", "--kind", "acta", "--dest", str(tmp_path), "--out", "acta.md"]) == 0
    cap = capsys.readouterr()
    assert "Generada plantilla" in cap.out
    assert "DOC-18" in cap.err

    # 5. secdev_http_audit (--json, fail-closed blocked target)
    assert ha.main(["--url", "https://api.production.example.test/", "--json"]) == 2
    cap = capsys.readouterr()
    assert json.loads(cap.out)["exit_code"] == 2
    assert "DOC-18" in cap.err


def test_slash_commands_declare_portable_python_fallback() -> None:
    commands_dir = _PY_DIR.parent.parent / "commands"
    cmd_files = sorted(commands_dir.glob("*.md"))
    assert len(cmd_files) >= 3
    for cmd_file in cmd_files:
        text = cmd_file.read_text(encoding="utf-8")
        assert "python3" in text, f"{cmd_file.name} debe invocar python3"
        assert "`python`" in text, f"{cmd_file.name} debe documentar fallback a python"
