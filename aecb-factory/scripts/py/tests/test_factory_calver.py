#!/usr/bin/env python3
"""Tests para factory_calver.py (CalVer forward-only vYYYY.MM.DD.N)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
import sys

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import factory_calver as calver  # noqa: E402


def test_parse_calver_valid_and_invalid() -> None:
    assert calver.parse_calver("v2026.12.27.1") == (2026, 12, 27, 1)
    assert calver.parse_calver("v2026.12.27.12") == (2026, 12, 27, 12)
    with pytest.raises(ValueError):
        calver.parse_calver("2026.12.27.1")
    with pytest.raises(ValueError):
        calver.parse_calver("v2026.02.30.1")
    with pytest.raises(ValueError):
        calver.parse_calver("v1.2.3")


def test_next_tag_monotonic_and_forward_only() -> None:
    today = dt.date(2026, 12, 27)
    assert calver.next_tag([], target_date=today) == "v2026.12.27.1"
    assert calver.next_tag(["v2026.12.26.3", "v2026.12.27.1", "v2026.12.27.2"], target_date=today) == "v2026.12.27.3"
    assert calver.next_tag(["v2026.12.20.9", "non-calver"], target_date=today, start=1) == "v2026.12.27.1"
    with pytest.raises(ValueError):
        calver.next_tag(["v2026.12.28.1"], target_date=today)


def test_validate_tag_cli_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert calver.validate_tag("v2026.12.27.2", ["v2026.12.27.1"]).ok is True
    assert calver.validate_tag("v2026.12.27.1", ["v2026.12.27.1"]).ok is False
    assert calver.validate_tag("v2026.12.26.9", ["v2026.12.27.1"]).ok is False

    rc_next = calver.main(["next", "--date", "2026-12-27", "--existing", "v2026.12.27.1", "--json"])
    assert rc_next == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["tag"] == "v2026.12.27.2"

    rc_bad = calver.main(["validate", "--tag", "v2026.12.27.1", "--existing", "v2026.12.27.2"])
    assert rc_bad == 1
