#!/usr/bin/env python3
"""Pruebas de security_md.py: render, reglas SM-01..SM-05, CLI y DOC-21."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
import sys
from typing import Any, Dict

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import security_md as sm  # noqa: E402

TODAY = dt.date(2026, 12, 13)
NO_ENV: Dict[str, str] = {}


def _manifest(**extra: Any) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "schema_version": 1,
        "project": "demo",
        "repo": "owner/demo",
        "reviewed": "2026-12-13",
        "channel": "issue",
        "supported": "Solo `main`.",
        "scope": {"in": ["Código del repo"], "out": ["Terceros"]},
        "components": [
            {"id": "api", "path": "services/api", "summary": "API de ejemplo.", "exposure": "/api",
             "auth": "JWT", "data": ["api_db"], "secrets": ["API_DB_PASSWORD"], "routers": ["api"], "issues": [7]},
            {"id": "lib", "exposure": "Ninguna", "auth": "No aplica", "data": "Ninguno"},
        ],
    }
    data.update(extra)
    return data


def _repo(tmp_path: Path, manifest: Dict[str, Any] = None) -> Path:
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    if manifest is not None:
        (root / ".governance").mkdir()
        (root / ".governance" / "security-surface.json").write_text(json.dumps(manifest), encoding="utf-8")
    return root


def _check(root: Path, **kwargs: Any) -> sm.Report:
    return sm.check(root, environ=kwargs.pop("environ", NO_ENV), today=kwargs.pop("today", TODAY), **kwargs)


def _rules(report: sm.Report) -> set:
    return {(f.rule, f.level) for f in report.findings}


def test_templates_found_next_to_script() -> None:
    assert sm.template_dir() is not None


def test_render_root_and_component(tmp_path: Path) -> None:
    files = sm.render(_manifest(), sm.template_dir())
    assert set(files) == {"SECURITY.md", "services/api/SECURITY.md"}
    root = files["SECURITY.md"]
    assert "# Política de seguridad de `demo`" in root
    assert "label `security`" in root
    assert "[`api`](services/api/SECURITY.md)" in root
    assert "| `lib` |" in root
    assert "`API_DB_PASSWORD`" in root
    assert "{{" not in root and "\n\n\n" not in root
    comp = files["services/api/SECURITY.md"]
    assert "[../../SECURITY.md](../../SECURITY.md)" in comp
    assert "#7" in comp


def test_pvr_channel_links_advisory() -> None:
    root = sm.render(_manifest(channel="pvr"), sm.template_dir())["SECURITY.md"]
    assert "https://github.com/owner/demo/security/advisories/new" in root


def test_missing_manifest_is_warn(tmp_path: Path) -> None:
    report = _check(_repo(tmp_path))
    assert report.status == sm.STATUS_WARN
    assert ("SM-01", sm.STATUS_WARN) in _rules(report)


def test_invalid_manifest_fails(tmp_path: Path) -> None:
    root = _repo(tmp_path, _manifest(channel="mail"))
    assert _check(root).status == sm.STATUS_FAIL


def test_duplicate_component_id_fails(tmp_path: Path) -> None:
    comps = [{"id": "a"}, {"id": "a"}]
    assert _check(_repo(tmp_path, _manifest(components=comps))).status == sm.STATUS_FAIL


def test_write_then_check_passes(tmp_path: Path) -> None:
    root = _repo(tmp_path, _manifest())
    assert _check(root).status == sm.STATUS_FAIL  # SM-01 antes de escribir
    assert sorted(sm.write(root)) == ["SECURITY.md", "services/api/SECURITY.md"]
    assert sm.write(root) == []
    report = _check(root)
    assert report.status == sm.STATUS_PASS, report.evidence()


def test_drift_is_detected(tmp_path: Path) -> None:
    root = _repo(tmp_path, _manifest())
    sm.write(root)
    path = root / "SECURITY.md"
    path.write_text(path.read_text(encoding="utf-8") + "\nañadido a mano\n", encoding="utf-8")
    assert ("SM-02", sm.STATUS_FAIL) in _rules(_check(root))


def test_crlf_is_not_drift(tmp_path: Path) -> None:
    root = _repo(tmp_path, _manifest())
    sm.write(root)
    path = root / "SECURITY.md"
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert _check(root).status == sm.STATUS_PASS


@pytest.mark.parametrize("value", [
    "ghp_" + "a" * 36,
    "AKIA" + "B" * 16,
    "-----BEGIN OPENSSH PRIVATE KEY-----",
    "master@real-domain.net",
    "8.8.8.8",
])
def test_leaks_in_manifest_fail(tmp_path: Path, value: str) -> None:
    root = _repo(tmp_path, _manifest(risks=[f"riesgo {value}"]))
    sm.write(root)
    assert ("SM-03", sm.STATUS_FAIL) in _rules(_check(root))


def test_private_ips_and_example_mail_are_fine() -> None:
    assert sm.leaks("127.0.0.1 10.0.0.1 172.18.0.1 192.168.1.1 dev@example.com 1.2.3") == []


def test_trusted_forbidden_string_is_not_echoed(tmp_path: Path) -> None:
    root = _repo(tmp_path, _manifest(risks=["publicado en mi.dominio-secreto.test"]))
    sm.write(root)
    report = _check(root, environ={sm.FORBIDDEN_VAR: "dominio-secreto"})
    assert ("SM-03", sm.STATUS_FAIL) in _rules(report)
    assert all("dominio-secreto" not in line for line in report.evidence())


def test_stale_review_warns(tmp_path: Path) -> None:
    root = _repo(tmp_path, _manifest(review_days=30))
    sm.write(root)
    report = _check(root, today=TODAY + dt.timedelta(days=31))
    assert report.status == sm.STATUS_WARN
    assert ("SM-04", sm.STATUS_WARN) in _rules(report)


def test_missing_exceptions_file_fails(tmp_path: Path) -> None:
    root = _repo(tmp_path, _manifest(exceptions_file="doc/EXCEPTIONS.md"))
    sm.write(root)
    assert ("SM-01", sm.STATUS_FAIL) in _rules(_check(root))
    (root / "doc").mkdir()
    (root / "doc" / "EXCEPTIONS.md").write_text("# Excepciones\n", encoding="utf-8")
    assert _check(root).status == sm.STATUS_PASS


def _tf(root: Path) -> None:
    tf = root / "platform" / "tofu" / "main.tf"
    tf.parent.mkdir(parents=True)
    tf.write_text('"traefik.http.routers.api.rule" = "x"\n"traefik.http.routers.nuevo.rule" = "y"\n', encoding="utf-8")


COVERAGE = {"glob": "platform/tofu/**/*.tf", "pattern": r"traefik\.http\.routers\.([A-Za-z0-9_-]+)\.rule"}


def test_coverage_warns_on_undeclared_router(tmp_path: Path) -> None:
    root = _repo(tmp_path, _manifest(coverage=[COVERAGE]))
    _tf(root)
    sm.write(root)
    report = _check(root)
    assert report.status == sm.STATUS_WARN
    assert any(f.rule == "SM-05" and "'nuevo'" in f.message for f in report.findings)


def test_coverage_fail_level_and_ignore(tmp_path: Path) -> None:
    root = _repo(tmp_path, _manifest(coverage=[dict(COVERAGE, level="fail")]))
    _tf(root)
    sm.write(root)
    assert _check(root).status == sm.STATUS_FAIL
    root2 = _repo(tmp_path / "b", _manifest(coverage=[dict(COVERAGE, level="fail")], coverage_ignore=["nuevo"]))
    _tf(root2)
    sm.write(root2)
    assert _check(root2).status == sm.STATUS_PASS


def test_missing_templates_skip(tmp_path: Path) -> None:
    root = _repo(tmp_path, _manifest())
    assert sm.check(root, environ=NO_ENV, today=TODAY, tmpl_dirs=(tmp_path / "nada",)).status == sm.STATUS_SKIP


def test_templates_from_repo_doc(tmp_path: Path) -> None:
    """Un repo que copia el script usa las plantillas de su doc/00-governance/templates/security/."""
    root = _repo(tmp_path, _manifest())
    dest = root / sm.REPO_TEMPLATE_DIR
    dest.mkdir(parents=True)
    for name in (sm.ROOT_TEMPLATE, sm.COMPONENT_TEMPLATE):
        (dest / name).write_text((sm.template_dir() / name).read_text(encoding="utf-8"), encoding="utf-8")
    nowhere = (tmp_path / "nada",)
    sm.write(root, tmpl_dirs=nowhere)
    assert sm.check(root, environ=NO_ENV, today=TODAY, tmpl_dirs=nowhere).status == sm.STATUS_PASS


def test_cli_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    root = _repo(tmp_path, _manifest())
    assert sm.main(["check", "--repo", str(root)]) == 1
    assert sm.main(["write", "--repo", str(root)]) == 0
    assert sm.main(["check", "--repo", str(root), "--json"]) == 0
    out = capsys.readouterr().out
    assert '"status": "PASS"' in out


def test_doctor_findings(tmp_path: Path) -> None:
    root = _repo(tmp_path, _manifest())
    sm.write(root)
    status, message, _evidence = sm.doctor_findings(root, environ=NO_ENV)
    assert status == sm.STATUS_PASS
    assert "demo" in message


def test_aecb_own_security_md_is_current() -> None:
    """El SECURITY.md de aecb está generado desde su manifiesto y no filtra nada."""
    repo = _SCRIPTS_DIR.parent.parent
    if not (repo / sm.MANIFEST).is_file():
        pytest.skip("solo en el repo aecb")
    report = sm.check(repo, environ=NO_ENV, today=TODAY)
    assert report.status == sm.STATUS_PASS, report.evidence()
