"""Ensure skills/skill-comply is importable as ``scripts`` when pytest runs from repo root."""

from __future__ import annotations

from pathlib import Path
import sys

_SKILL_ROOT = str(Path(__file__).resolve().parent.parent)
if _SKILL_ROOT not in sys.path:
    sys.path.insert(0, _SKILL_ROOT)
_existing = sys.modules.get("scripts")
if _existing is not None and getattr(_existing, "__file__", None) is None:
    del sys.modules["scripts"]
