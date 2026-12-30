"""Pytest path setup so core tests resolve moved aecb-factory workflow modules (ADR-0013)."""

from __future__ import annotations

from pathlib import Path
import sys

_REPO_ROOT = Path(__file__).resolve().parents[3]
for _sub in (Path("scripts") / "py", Path("aecb-factory") / "scripts" / "py"):
    _path = str(_REPO_ROOT / _sub)
    if _path not in sys.path:
        sys.path.insert(0, _path)
