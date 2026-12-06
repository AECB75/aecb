#!/usr/bin/env python3
"""Pruebas TDD de session_gate.py (Bloque A: RF-03, RF-04, CA-02, CA-03)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import feature_list as fl  # noqa: E402
import session_gate as sg  # noqa: E402


def _git_repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    return root


def _seed_pending_feature(root: Path) -> Path:
    path = fl.resolve_path(root)
    fl.init_list(path, "epic-harness")
    fl.add_feature(path, "F-01", "Cerrar ciclo", ["CA-01"], [sys.executable, "-c", "print('ok')"])
    return path


def test_empty_repo_is_noop_and_creates_no_progress(tmp_path: Path) -> None:
    res = sg.evaluate(tmp_path)
    assert res.decision == sg.DECISION_ALLOW
    assert res.progress_path is None
    assert not (tmp_path / ".agents" / "progress.md").exists()


def test_pending_features_warn_in_manual_and_block_in_auto_or_epic(tmp_path: Path) -> None:
    root = _git_repo(tmp_path)
    _seed_pending_feature(root)

    # Modo manual sin épica activa -> warn + escribe progress.md
    res_warn = sg.evaluate(root, environ={})
    assert res_warn.decision == sg.DECISION_WARN
    assert res_warn.strict is False
    assert res_warn.pending_ids == ("F-01",)
    assert res_warn.progress_path is not None and res_warn.progress_path.is_file()
    progress_text = res_warn.progress_path.read_text(encoding="utf-8")
    assert "F-01" in progress_text and "0/1" in progress_text

    # Modo auto -> block estricto
    res_auto = sg.evaluate(root, environ={"AECB_WORKFLOW_MODE": "auto"})
    assert res_auto.decision == sg.DECISION_BLOCK and res_auto.strict is True
    assert "\n" not in res_auto.reason and len(res_auto.reason) <= sg.ONE_LINE_MAX

    # Épica activa en entorno -> block estricto aunque workflow.mode sea manual
    res_epic = sg.evaluate(root, environ={"AECB_EPIC_ACTIVE": "1"})
    assert res_epic.decision == sg.DECISION_BLOCK and res_epic.strict is True


def test_passes_after_verify_allows_stop(tmp_path: Path) -> None:
    root = _git_repo(tmp_path)
    path = _seed_pending_feature(root)
    assert fl.verify_feature(path, "F-01", root).passed is True
    res = sg.evaluate(root, environ={"AECB_WORKFLOW_MODE": "auto"})
    assert res.decision == sg.DECISION_ALLOW
    assert (root / ".agents" / "progress.md").is_file()


def test_hook_blocks_once_and_avoids_infinite_loop_on_stop_hook_active(tmp_path: Path, monkeypatch, capsys) -> None:
    root = _git_repo(tmp_path)
    _seed_pending_feature(root)
    monkeypatch.setenv("AECB_WORKFLOW_MODE", "auto")

    # 1. Primer Stop -> bloquea devolviendo JSON {"decision": "block", "reason": ...}
    payload1 = json.dumps({"cwd": str(root), "stop_hook_active": False})
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(payload1))
    assert sg.main(["--hook", "--format", "claude"]) == 0
    out1 = json.loads(capsys.readouterr().out)
    assert out1["decision"] == "block" and "F-01" in out1["reason"]

    # 2. Reintento con stop_hook_active=True -> no vuelve a bloquear en bucle
    payload2 = json.dumps({"cwd": str(root), "stop_hook_active": True})
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(payload2))
    assert sg.main(["--hook", "--format", "agy"]) == 0
    out2 = capsys.readouterr().out
    assert '"block"' not in out2


def test_corrupt_feature_list_and_cli_handoff(tmp_path: Path) -> None:
    root = _git_repo(tmp_path)
    fl_path = root / ".agents" / "feature_list.json"
    fl_path.parent.mkdir(parents=True)
    fl_path.write_text("{corrupt", encoding="utf-8")

    res = sg.evaluate(root, environ={"AECB_EPIC_ACTIVE": "1"})
    assert res.decision == sg.DECISION_BLOCK
    assert sg.main(["handoff", "--repo", str(root), "--note", "Bearer tok_secret_123456"]) == 0
    text = (root / ".agents" / "progress.md").read_text(encoding="utf-8")
    assert "tok_secret_123456" not in text
