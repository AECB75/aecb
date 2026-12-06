#!/usr/bin/env python3
"""Tests TDD para secdev_report_scaffold.py (CA-11): plantillas, filtro anti-PII y rollback con contención."""

from __future__ import annotations

from pathlib import Path
import sys

_PY_DIR = Path(__file__).resolve().parent.parent
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import secdev_report_scaffold as rs  # noqa: E402


def test_scaffold_blocks_or_redacts_secrets_and_validates_rollback(tmp_path: Path) -> None:
    clean_out = rs.scaffold_template(
        kind="rollback",
        dest_dir=tmp_path,
        filename="rollback.md",
        replacements={
            "VULN_FIXED": "sí",
            "PRIOR_VULN_REOPENED": "no (mitigada)",
            "CONTAINMENT_MEASURE": "Feature flag auth_legacy desactivada y WAF rule activos",
            "REBUILD_NEEDED": "no",
        },
    )
    assert clean_out.is_file()
    assert rs.validate_rollback_markdown(clean_out.read_text(encoding="utf-8")) == []

    unsafe_md = (
        "# Ficha de Rollback\n"
        "- ¿Se reintroduce vulnerabilidad conocida?: sí\n"
        "- Contención previa obligatoria: \n"
    )
    issues = rs.validate_rollback_markdown(unsafe_md)
    assert any("contención" in i.lower() for i in issues)
    assert rs.main(["check-rollback", "--text-file", str(_write_tmp(tmp_path / "bad_rb.md", unsafe_md))]) == 1


def test_prefilter_prevents_secret_and_pii_persistence(tmp_path: Path) -> None:
    prefix = "sk_" + "live_"
    token = prefix + "1234567890ABCDEF1234567890"
    secret_text = f"Token copiado: Bearer {token} y email real alice@corp-real.org"
    redacted, hits = rs.redact_sensitive(secret_text)
    assert hits >= 1
    assert token not in redacted
    out = rs.scaffold_template(
        kind="fix",
        dest_dir=tmp_path,
        filename="fix.md",
        replacements={"NOTES": secret_text},
    )
    written = out.read_text(encoding="utf-8")
    assert prefix not in written


def _write_tmp(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_all_five_templates_exist_and_scaffold(tmp_path: Path) -> None:
    for kind, fname in rs.TEMPLATE_FILES.items():
        assert (rs.TEMPLATES_DIR / fname).is_file(), fname
        generated = rs.scaffold_template(kind=kind, dest_dir=tmp_path, filename=f"{kind}.md")
        assert generated.is_file()

