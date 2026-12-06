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
