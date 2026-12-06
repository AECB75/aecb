#!/usr/bin/env python3
"""Tests TDD para secdev_privacy_audit.py (CA-06): dumps, PII extendida, ORM y tokens."""

from __future__ import annotations

import json
from pathlib import Path
import sys

_PY_DIR = Path(__file__).resolve().parent.parent
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import secdev_privacy_audit as pa  # noqa: E402


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_clean_and_synthetic_repo_passes(tmp_path: Path, capsys) -> None:
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    assert pa.main(["--root", str(empty_dir)]) == 0
    capsys.readouterr()

    clean = tmp_path / "clean"
    _write(clean / "app.py", "def handle(user_dto):\n    logger.info('ok id=%s', user_dto.id)\n    ttl = {'expires_at': 300}\n")
    _write(clean / "fixtures" / "users.json", '{"email": "alice@example.com", "marker": "synthetic"}\n')
    assert pa.main(["--root", str(clean), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["findings"] == []


def test_flags_payload_dumps_jwt_orm_expiry_and_real_pii(tmp_path: Path, capsys) -> None:
    _write(
        tmp_path / "api.py",
        "def login(request, db):\n"
        "    logger.debug(request.body)\n"
        "    logger.info('hdr=%s dict=%s', req.headers, user.__dict__)\n"
        "    sql = 'SELECT * FROM users'\n"
        "    return {'token': create_reset_token(user_id=1)}\n",
    )
    _write(
        tmp_path / "fixtures" / "real.csv",
        "email,iban,doc\nreal.person@acme-corp.org,ES9121000418450200051332,12345678Z\n",
    )
    jwt_fake = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
    _write(tmp_path / "logs.txt", f"Authorization: Bearer {jwt_fake}\n")

    code = pa.main(["--root", str(tmp_path), "--json"])
    assert code == 1
    out = json.loads(capsys.readouterr().out)
    rules = {f["rule_id"] for f in out["findings"]}
    assert {"PRV-PAYLOAD-DUMP", "PRV-SELECT-STAR", "PRV-JWT-LEAK", "PRV-PII-EXPOSURE"} <= rules
    assert jwt_fake not in json.dumps(out)


def test_header_keywords_do_not_disable_email_detection_in_file(tmp_path: Path) -> None:
    target = _write(
        tmp_path / "service.py",
        "from unittest import mock  # sample placeholder header\n"
        "def notify():\n"
        "    return 'real.customer@acme-corp.org'\n",
    )
    findings = pa.scan_file(tmp_path, target)
    assert any(f.rule_id == "PRV-PII-EXPOSURE" and f.line == 3 for f in findings)

    same_line_ok = _write(
        tmp_path / "fixture.py",
        "EMAIL = 'alice@acme-corp.org'  # synthetic\n",
    )
    assert pa.scan_file(tmp_path, same_line_ok) == []
