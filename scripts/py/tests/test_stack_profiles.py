#!/usr/bin/env python3
"""Tests para scripts/py/stack_profiles.py (RF-01, CA-01)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_PY_DIR = _REPO_ROOT / "scripts" / "py"
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import stack_profiles as sp  # noqa: E402

EXPECTED_PROFILES = ("generic", "network-infra", "java-spring", "angular", "go", "python")


def test_profiles_match_canonical_names_and_validate_against_repo() -> None:
    assert sp.ALL_PROFILE_NAMES == EXPECTED_PROFILES
    assert sp.STACK_PROFILES == EXPECTED_PROFILES[1:]
    assert sp.validate_profiles(_REPO_ROOT) == ()


def test_expected_catalog_all_generic_and_unknown() -> None:
    generic_skills, generic_agents = sp.expected_catalog(_REPO_ROOT, "generic") or ((), ())
    assert "security-review" in generic_skills
    assert "quarantine-reader.md" in generic_agents
    for extra in sp.adapter_skills(_REPO_ROOT):
        assert extra in generic_skills

    all_skills, all_agents = sp.expected_catalog(_REPO_ROOT, "all") or ((), ())
    assert len(all_skills) >= len(generic_skills)
    assert len(all_agents) >= len(generic_agents)

    assert sp.expected_catalog(_REPO_ROOT, "does-not-exist") is None
    assert sp.expected_catalog(None, "generic") is None


def test_cli_list_show_validate(capsys: pytest.CaptureFixture[str]) -> None:
    assert sp.main(["list"]) == 0
    assert capsys.readouterr().out.strip().splitlines() == list(EXPECTED_PROFILES)

    assert sp.main(["show", "python"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["profile"] == "python"
    assert "python-patterns" in payload["skills"]
    assert "python-reviewer.md" in payload["agents"]

    assert sp.main(["show", "unknown"]) == 2
    assert sp.main(["validate", "--repo-root", str(_REPO_ROOT)]) == 0


def test_validate_profiles_reports_missing_entries(tmp_path: Path) -> None:
    fake = {"generic": sp.ProfileSpec(skills=("missing-skill",), agents=("missing.md",))}
    errors = sp.validate_profiles(tmp_path, profiles=fake)
    assert len(errors) == 2
    assert "missing-skill" in errors[0]
    assert "missing.md" in errors[1]


def test_pack_relevance_covers_five_stacks_and_aligns_with_stack_detect() -> None:
    import re  # noqa: PLC0415
    import stack_detect as sd  # noqa: PLC0415

    assert set(sp.PACK_RELEVANCE) == set(sp.STACK_PROFILES)
    assert sp.pack_relevance("generic") is None
    assert sp.pack_relevance("extras") is None
    assert sp.pack_relevance("shared") is None
    assert sp.validate_relevance() == ()

    markers = dict(sd.MARKERS)
    for profile in sp.STACK_PROFILES:
        rel = sp.pack_relevance(profile)
        assert rel is not None
        signals = rel["signals"]
        assert isinstance(signals, dict)
        files_read = signals["filesRead"]
        for marker in markers[profile]:
            assert f"**/{marker}" in files_read, (profile, marker)
        for dep in signals["manifestDeps"]:
            assert re.compile(dep["file"]) and re.compile(dep["pattern"])

    # Mutation safety: returned dict must be a copy
    go_rel = sp.pack_relevance("go")
    assert go_rel is not None
    go_rel["topic"] = "mutated"
    assert sp.pack_relevance("go")["topic"] == "Go"


def test_validate_relevance_flags_bad_entries() -> None:
    bad = {
        "go": {
            "topic": "x" * 65,
            "signals": {
                "filesRead": [],
                "manifestDeps": [{"file": "[unclosed", "pattern": "ok"}],
            },
        }
    }
    errors = sp.validate_relevance(bad)
    assert any("topic" in e for e in errors)
    assert any("filesRead" in e for e in errors)
    assert any("regex inválida" in e for e in errors)
