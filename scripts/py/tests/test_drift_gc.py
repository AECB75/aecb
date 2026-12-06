#!/usr/bin/env python3
"""Pruebas de drift_gc.py y execute_sweep.py --gc (Bloque C: RF-11, CA-06)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import drift_gc as gc  # noqa: E402
import execute_sweep as sweep  # noqa: E402


def test_gc_writes_report_without_mutating_source(tmp_path: Path) -> None:
    src = tmp_path / "src" / "app.py"
    src.parent.mkdir(parents=True)
    src.write_text("x = 1\n", encoding="utf-8")

    bak = tmp_path / "old.bak"
    bak.write_text("backup\n", encoding="utf-8")

    corrupt = tmp_path / ".agents" / "feature_list.json"
    corrupt.parent.mkdir(parents=True)
    corrupt.write_text("{corrupt", encoding="utf-8")

    assert sweep.main(["--gc", "--repo", str(tmp_path)]) == 0
    report_path = tmp_path / ".agents" / "gc-report.json"
    assert report_path.is_file()
    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["total_findings"] >= 2
    assert "old.bak" in data["hygiene"]["backups"]
    assert any("feature_list.json" in item for item in data["corrupt_agent_files"])

    # Garantía read-only: ni código ni backups se borran ni mutan
    assert src.read_text(encoding="utf-8") == "x = 1\n"
    assert bak.is_file()
    assert gc.main(["--repo", str(tmp_path), "--json"]) == 0
