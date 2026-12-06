#!/usr/bin/env python3
"""Pruebas de codemod_gate.py (Bloque C: RF-09)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import codemod_gate as cg  # noqa: E402


def test_detect_lsp_servers_reports_installed_and_missing(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
    (tmp_path / "go.mod").write_text("module x\n", encoding="utf-8")
    monkeypatch.setattr(cg.shutil, "which", lambda name: "/usr/bin/ruff" if name == "ruff" else None)

    items = {item.stack: item for item in cg.detect_lsp_servers(tmp_path)}
    assert items["python"].installed is True and items["python"].server == "ruff"
    assert items["go"].installed is False and items["go"].server == "gopls"
    assert cg.main(["lsp", "--repo", str(tmp_path), "--json"]) == 0


def test_run_codemod_skip_pass_fail_and_safety(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(cg.shutil, "which", lambda _name: None)
    assert cg.run_codemod(tmp_path).status == cg.STATUS_SKIP

    (tmp_path / ".governance").mkdir()
    (tmp_path / ".governance" / "aecb.json").write_text(
        json.dumps({"ci": {"codemod_cmd": [sys.executable, "-c", "print('clean')"]}}),
        encoding="utf-8",
    )
    res_ok = cg.run_codemod(tmp_path)
    assert res_ok.status == cg.STATUS_OK and "clean" in res_ok.message

    (tmp_path / ".governance" / "aecb.json").write_text(
        json.dumps({"ci": {"codemod_cmd": ["rm", "-rf", "/"]}}),
        encoding="utf-8",
    )
    assert cg.run_codemod(tmp_path).status == cg.STATUS_FAIL
    assert cg.main(["check", "--repo", str(tmp_path)]) == 1
