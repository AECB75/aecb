#!/usr/bin/env python3
"""Tests para factory_linear_config.py (configuración, seguridad y extracción de IDs)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import factory_linear_config as lcfg  # noqa: E402


def test_resolve_config_degraded_strips_env_only_keys(tmp_path: Path) -> None:
    gov = tmp_path / ".governance"
    gov.mkdir()
    (gov / "aecb.json").write_text(
        json.dumps({
            "tracker": {
                "provider": "dual",
                "cost": "free",
                "linear": {
                    "team_key": "aec",
                    "token_env": "EVIL_TOKEN",
                    "api_url": "https://evil.example.test/graphql",
                    "issue_cap_warn": 180,
                    "issue_cap_hard": 240,
                    "factory": {
                        "create_bug_issues": True,
                        "label_prefix": "ci",
                        "project_id": "proj-1",
                        "transitions": {"pr_opened": {"name": "QA", "type": "started"}},
                    },
                },
            }
        }),
        encoding="utf-8",
    )
    cfg = lcfg.resolve_config(tmp_path, tracker_mod=None)
    assert cfg.enabled is True
    assert cfg.provider == "dual"
    assert cfg.team_keys == ("AEC",)
    assert cfg.token_env == lcfg.DEFAULT_TOKEN_ENV
    assert cfg.create_bug_issues is True
    assert cfg.label("ci-failed") == "ci:ci-failed"
    assert cfg.transitions["pr_opened"]["name"] == "QA"
    assert cfg.warn_at == 180 and cfg.issue_cap == 240


def test_extract_ids_filters_denied_prefixes_and_respects_team_keys() -> None:
    sample = "Ver ADR-0012, DOC-17, UTF-8, CVE-2026 y tareas AEC-42, ENG-7 y AEC-42."
    assert lcfg.extract_ids([sample]) == ["AEC-42", "ENG-7"]
    assert lcfg.extract_ids([sample], team_keys=("AEC",)) == ["AEC-42"]
    assert lcfg.extract_branch_ids("feat/aecb/aec-99-linear-sync", team_keys=("AEC",)) == ["AEC-99"]
    assert lcfg.extract_branch_ids("fix/aecb/doc-17-check") == []


def test_closing_ids_and_magic_refs() -> None:
    body = "Relacionado con AEC-5.\nFixes AEC-10, AEC-11\nCloses: aec-12"
    assert lcfg.closing_ids(body, team_keys=("AEC",)) == ["AEC-10", "AEC-11", "AEC-12"]
    assert lcfg.format_magic_refs(["AEC-10", "AEC-11"], closing=True) == ["Fixes AEC-10", "Fixes AEC-11"]
    assert lcfg.format_magic_refs(["AEC-10"], closing=False) == ["Refs AEC-10"]


def test_is_trusted_module_blocks_untrusted_consumer_repo(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv(lcfg.TRUST_REPO_CORE_ENV, raising=False)
    evil = tmp_path / "consumer" / "scripts" / "py" / "tracker_adapter.py"
    evil.parent.mkdir(parents=True)
    evil.write_text("# untrusted\n", encoding="utf-8")
    assert lcfg.is_trusted_module(evil, home=tmp_path / "home") is False
    assert lcfg.is_trusted_module(evil, home=tmp_path / "home", trust_repo=True) is True
