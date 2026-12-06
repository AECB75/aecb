#!/usr/bin/env python3
"""Pruebas TDD de feature_list.py (Bloque A: RF-01, CA-01)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import feature_list as fl  # noqa: E402


def test_init_add_and_status_roundtrip(tmp_path: Path) -> None:
    path = fl.resolve_path(tmp_path)
    created = fl.init_list(path, "epic-1")
    assert created.epic_id == "epic-1"
    assert created.features == ()

    updated = fl.add_feature(
        path,
        "F-01",
        "Primera característica",
        ["CA-01: cumple"],
        [sys.executable, "-c", "print('ok')"],
    )
    assert len(updated.features) == 1
    assert updated.features[0].passes is False
    summary = fl.summary_dict(updated)
    assert summary["total"] == 1 and summary["passing"] == 0 and summary["pending_ids"] == ["F-01"]


def test_resolve_path_rejects_escape_outside_repo(tmp_path: Path) -> None:
    (tmp_path / ".governance").mkdir()
    (tmp_path / ".governance" / "aecb.json").write_text(
        json.dumps({"session": {"feature_list_path": "../escape.json"}}),
        encoding="utf-8",
    )
    with pytest.raises(fl.FeatureListError):
        fl.resolve_path(tmp_path)


def test_load_rejects_malformed_or_invalid_schema(tmp_path: Path) -> None:
    path = fl.resolve_path(tmp_path)
    assert fl.load(path) is None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{bad json", encoding="utf-8")
    with pytest.raises(fl.FeatureListError):
        fl.load(path)
    path.write_text('{"schema_version": 1, "features": "nope"}', encoding="utf-8")
    with pytest.raises(fl.FeatureListError):
        fl.load(path)


def test_verify_feature_transitions_passes_and_redacts_secrets(tmp_path: Path) -> None:
    path = fl.resolve_path(tmp_path)
    fl.init_list(path, "epic-1")
    fl.add_feature(
        path,
        "F-01",
        "Check output",
        ["CA-01"],
        [sys.executable, "-c", "print('Authorization: Bearer super_secret_token_12345')"],
    )
    fl.add_feature(
        path,
        "F-02",
        "Failing check",
        ["CA-02"],
        [sys.executable, "-c", "import sys; print('boom'); sys.exit(2)"],
    )

    res1 = fl.verify_feature(path, "F-01", tmp_path)
    assert res1.passed is True
    assert "super_secret_token_12345" not in res1.evidence
    assert "[REDACTED]" in res1.evidence

    res2 = fl.verify_feature(path, "F-02", tmp_path)
    assert res2.passed is False and res2.returncode == 2

    loaded = fl.load(path)
    assert loaded is not None
    assert loaded.features[0].passes is True and loaded.features[0].verified_at
    assert loaded.features[1].passes is False


def test_verify_rejects_dangerous_command(tmp_path: Path) -> None:
    path = fl.resolve_path(tmp_path)
    fl.init_list(path, "epic-1")
    fl.add_feature(path, "F-BAD", "Danger", [], ["rm", "-rf", "/"])
    with pytest.raises(fl.FeatureListError):
        fl.verify_feature(path, "F-BAD", tmp_path)


def test_detect_tampering_blocks_direct_passes_and_spec_edits() -> None:
    base = {
        "schema_version": 1,
        "epic_id": "e1",
        "features": [
            {
                "id": "F-01",
                "description": "Original",
                "acceptance_criteria": ["CA-01"],
                "verify_cmd": ["pytest"],
                "passes": False,
                "verified_at": "",
                "evidence": "",
            }
        ],
    }
    old_text = json.dumps(base)

    # 1. Crear archivo nuevo ya con passes=True
    assert fl.detect_tampering("", json.dumps({
        "schema_version": 1,
        "epic_id": "e1",
        "features": [{**base["features"][0], "passes": True}],
    }))

    # 2. Cambiar passes False -> True manualmente
    tampered_pass = json.loads(old_text)
    tampered_pass["features"][0]["passes"] = True
    assert fl.detect_tampering(old_text, json.dumps(tampered_pass))

    # 3. Cambiar verify_cmd o description
    tampered_cmd = json.loads(old_text)
    tampered_cmd["features"][0]["verify_cmd"] = ["true"]
    assert fl.detect_tampering(old_text, json.dumps(tampered_cmd))

    # 4. Borrar un criterio existente
    tampered_del = json.loads(old_text)
    tampered_del["features"] = []
    assert fl.detect_tampering(old_text, json.dumps(tampered_del))

    # 5. Añadir nueva feature con passes=False es válido
    valid_add = json.loads(old_text)
    valid_add["features"].append({
        "id": "F-02",
        "description": "Nueva",
        "acceptance_criteria": ["CA-02"],
        "verify_cmd": ["pytest"],
        "passes": False,
    })
    assert fl.detect_tampering(old_text, json.dumps(valid_add)) == []


def test_cli_workflow(tmp_path: Path, capsys) -> None:
    assert fl.main(["init", "--repo", str(tmp_path), "--epic", "ep-cli"]) == 0
    assert fl.main([
        "add", "--repo", str(tmp_path), "--id", "F-1", "--desc", "Desc",
        "--criteria", "CA-1", "--cmd", f"{sys.executable} -c \"print('ok')\"",
    ]) == 0
    assert fl.main(["check", "--repo", str(tmp_path)]) == 1
    assert fl.main(["verify", "--repo", str(tmp_path), "--all"]) == 0
    assert fl.main(["check", "--repo", str(tmp_path)]) == 0
    assert fl.main(["status", "--repo", str(tmp_path), "--json"]) == 0
    out = capsys.readouterr().out
    assert '"passing": 1' in out
