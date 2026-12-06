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


def test_validate_rollback_rejects_unfilled_containment_placeholder(tmp_path: Path) -> None:
    unfilled_reopens = (
        "# Ficha de Rollback\n"
        "- ¿Se reintroduce vulnerabilidad conocida al revertir?: sí\n"
        "- Contención previa obligatoria (flag/WAF/desactivación de flujo): {{CONTAINMENT_MEASURE}}\n"
    )
    issues = rs.validate_rollback_markdown(unfilled_reopens)
    assert any("placeholder" in i.lower() or "contención" in i.lower() for i in issues)
    assert rs.main(["check-rollback", "--text-file", str(_write_tmp(tmp_path / "unfilled.md", unfilled_reopens))]) == 1

    raw_template = rs.scaffold_template(kind="rollback", dest_dir=tmp_path, filename="raw_rb.md")
    raw_text = raw_template.read_text(encoding="utf-8")
    assert "{{CONTAINMENT_MEASURE}}" in rs.find_pending_placeholders(raw_text)
    assert len(rs.validate_rollback_markdown(raw_text)) >= 1


def test_scaffolded_acta_passes_security_governance_release_gate_e2e(tmp_path: Path) -> None:
    core_py = _PY_DIR.parent.parent.parent / "scripts" / "py"
    if str(core_py) not in sys.path:
        sys.path.insert(0, str(core_py))
    import security_governance as sg  # noqa: E402

    head_sha = "a1b2c3d4e5f67890"
    policy_hash = sg.policy_sha256(tmp_path)
    acta_path = rs.scaffold_template(
        kind="acta",
        dest_dir=tmp_path,
        filename="doc/00-governance/security/VERIFICATION_MATRIX.md",
        replacements={
            "GIT_COMMIT": head_sha,
            "ARTIFACT": "aecb-secdev-v0.1.0",
            "POLICY_SHA256": policy_hash,
            "REVIEWERS": "qa-lead, sec-reviewer",
            "DOC18_STATUS": "activo",
            "CONDITIONS": "ninguna",
            "NOTES": "Verificación automatizada E2E.",
        },
    )
    # Sin evidencias en controles obligatorios -> esquema válido (problems == ()), decisión BLOQUEAR
    initial = sg.release_gate(tmp_path, head_of=lambda _: head_sha)
    assert initial.problems == ()
    assert initial.stale == ()
    assert initial.decision == sg.DECISION_BLOCK

    # Completando controles obligatorios con prueba positiva y negativa -> APROBAR CON CONDICIONES (exit 0)
    filled = acta_path.read_text(encoding="utf-8")
    filled = filled.replace(
        "| `VC-01` | Supply Chain + Higiene | Sí | Pendiente | | | | |",
        "| `VC-01` | Supply Chain + Higiene | Sí | Cumple | supply_chain_audit OK | lockfile alterado bloqueado | | sha256:111 |",
    ).replace(
        "| `VC-02` | SAST / Taint / HTTP Pasivo | Sí | Pendiente | | | | |",
        "| `VC-02` | SAST / Taint / HTTP Pasivo | Sí | Cumple | secdev_http_audit PASS | prod bloqueado fail-closed | | sha256:222 |",
    ).replace(
        "| `VC-03` | Exenciones VEX vigentes | Sí | Pendiente | | | | |",
        "| `VC-03` | Exenciones VEX vigentes | Sí | Cumple | 0 excepciones caducadas | SoD bloquea autoaprobación | | sha256:333 |",
    )
    acta_path.write_text(filled, encoding="utf-8")

    with_cond = sg.release_gate(tmp_path, head_of=lambda _: head_sha)
    assert with_cond.problems == ()
    assert with_cond.stale == ()
    assert with_cond.decision == sg.DECISION_CONDITIONS

    # Completando opcionales como No aplicable justificado -> APROBAR
    all_done = filled.replace(
        "| `VC-04` | Purga / Restore verificada | No | Pendiente | | | | |",
        "| `VC-04` | Purga / Restore verificada | No | No aplicable | | | Sin BD en este servicio | |",
    ).replace(
        "| `VC-05` | Audit Logs + Alertas E2E | No | Pendiente | | | | |",
        "| `VC-05` | Audit Logs + Alertas E2E | No | Cumple | secdev_log_schema_check PASS | CRLF rechazado | | sha256:555 |",
    )
    acta_path.write_text(all_done, encoding="utf-8")

    approved = sg.release_gate(tmp_path, head_of=lambda _: head_sha)
    assert approved.problems == ()
    assert approved.stale == ()
    assert approved.decision == sg.DECISION_APPROVE

