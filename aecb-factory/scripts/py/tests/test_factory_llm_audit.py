#!/usr/bin/env python3
"""Tests para factory_llm_audit.py (auditor determinista de borradores LLM)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import factory_llm_audit as llm_audit  # noqa: E402


def test_clean_draft_with_verified_refs_and_citations(tmp_path: Path) -> None:
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "ok.py").write_text("print('ok')\n", encoding="utf-8")
    draft = (
        "# Borrador UNTRUSTED\n"
        "- Script validado: `scripts/ok.py`.\n"
        "- Servicio en puerto 8080 [ref:scripts/ok.py:1].\n"
        "- Release v1.2.3 comprobada [ref:doc/release.md:4].\n"
    )
    report = llm_audit.audit_draft(draft, repo_root=tmp_path, require_citations=True)
    assert report.ok is True
    assert report.findings == ()


def test_audit_detects_secrets_autopublish_bad_refs_and_missing_citations(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft_path = tmp_path / "draft.md"
    draft_path.write_text(
        "auto-publish: true\n"
        "token ghp_1234567890abcdef123456\n"
        "Revisado `scripts/missing.py`.\n"
        "Desplegado v2.4.0 en port 9090.\n",
        encoding="utf-8",
    )
    rc = llm_audit.main([
        "--input", str(draft_path),
        "--repo", str(tmp_path),
        "--require-citations",
        "--json",
    ])
    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    rules = {item["rule"] for item in payload["findings"]}
    assert "AUTO_PUBLISH_VIOLATION" in rules
    assert "SECRET_LEAK" in rules
    assert "UNVERIFIED_FILE_REF" in rules
    assert "MISSING_CITATION" in rules
