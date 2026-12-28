#!/usr/bin/env python3
"""Tests para factory_core_bridge.py (RED/GREEN, 100 % offline)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import factory_core_bridge as bridge  # noqa: E402


def test_sanitize_and_redact_sensitive_values() -> None:
    raw = "\x1b[31mBearer supersecrettoken123\x1b[0m\nline2"
    cleaned = bridge.sanitize_text(raw)
    assert "\n" not in cleaned and "\x1b" not in cleaned

    sample = (
        "token=ghp_1234567890abcdef123456 "
        "lin=lin_api_abcdef123456 "
        "mail=alice@realcorp.org "
        "ok=qa@example.test"
    )
    redacted, hits = bridge.redact_sensitive(sample)
    assert hits == 3
    assert "ghp_1234567890abcdef123456" not in redacted
    assert "lin_api_abcdef123456" not in redacted
    assert "alice@realcorp.org" not in redacted
    assert "qa@example.test" in redacted


def test_safe_path_blocks_traversal(tmp_path: Path) -> None:
    inside = bridge.safe_path(tmp_path, "sub/file.txt")
    assert inside == (tmp_path / "sub" / "file.txt").resolve()
    with pytest.raises(ValueError):
        bridge.safe_path(tmp_path, "../escape.txt")


def test_detect_core_degraded_and_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("AECB_PLUGIN_ROOT", raising=False)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    empty_home = tmp_path / "home"
    empty_repo = tmp_path / "repo"
    empty_home.mkdir()
    empty_repo.mkdir()

    st_missing = bridge.detect_core(start=empty_repo, home=empty_home)
    assert st_missing.core_present is False
    assert st_missing.standalone_degraded is True
    assert st_missing.detected_count == 0
    bridge.emit_degraded_notice(start=empty_repo, home=empty_home)
    assert "modo autónomo degradado" in capsys.readouterr().err

    core_dir = empty_home / ".gemini" / "config" / "plugins" / "aecb-agy" / "scripts" / "py"
    core_dir.mkdir(parents=True)
    for mod in ("ci_local.py", "ci_status.py", "tracker_adapter.py"):
        (core_dir / mod).write_text("# stub\n", encoding="utf-8")

    st_present = bridge.detect_core(start=empty_repo, home=empty_home)
    assert st_present.core_present is True
    assert st_present.standalone_degraded is False
    assert st_present.modules.ci_local is not None
    assert st_present.modules.ci_status is not None
    assert st_present.modules.tracker_adapter is not None
    assert st_present.modules.pr_steward is None

    assert bridge.main(["--root", str(empty_repo), "--home", str(empty_home), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["core_present"] is True
    assert payload["detected_count"] == 3
