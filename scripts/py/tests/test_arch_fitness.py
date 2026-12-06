#!/usr/bin/env python3
"""Pruebas de arch_fitness.py (Bloque B: RF-08, CA-04)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import arch_fitness as af  # noqa: E402


def test_skips_when_unconfigured(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(af.shutil, "which", lambda _name: None)
    res = af.run_arch_fitness(tmp_path)
    assert res.status == af.STATUS_SKIP
    assert af.main(["--repo", str(tmp_path)]) == 0


def test_runs_configured_arch_cmd_ok_and_fail(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / ".governance").mkdir()
    (tmp_path / ".governance" / "aecb.json").write_text(
        json.dumps({"quality_gates": {"arch_cmd": [sys.executable, "-c", "print('layers ok')"]}}),
        encoding="utf-8",
    )
    res_ok = af.run_arch_fitness(tmp_path)
    assert res_ok.status == af.STATUS_OK and "layers ok" in res_ok.message

    (tmp_path / ".governance" / "aecb.json").write_text(
        json.dumps({"quality_gates": {"arch_cmd": [sys.executable, "-c", "import sys; print('violation'); sys.exit(1)"]}}),
        encoding="utf-8",
    )
    assert af.main(["--repo", str(tmp_path), "--json"]) == 1


def test_detects_python_importlinter_recipe(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
    (tmp_path / ".importlinter").write_text("[importlinter]\n", encoding="utf-8")
    monkeypatch.setattr(af.shutil, "which", lambda name: "/usr/bin/lint-imports" if name == "lint-imports" else None)
    prof, cmd = af.resolve_arch_command(tmp_path)
    assert prof == "python" and cmd == ("lint-imports",)
