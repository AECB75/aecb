#!/usr/bin/env python3
"""Tests for scripts/py/language_purity.py (RF-07, CA-07)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = REPO_ROOT / "scripts" / "py"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import ci_local  # noqa: E402
import language_purity as lp  # noqa: E402


def test_real_repo_is_pure_python() -> None:
    assert lp.check_language_purity(REPO_ROOT) == []
    assert lp.main(["--repo", str(REPO_ROOT)]) == 0


@pytest.mark.parametrize("ext", lp.FORBIDDEN_EXTENSIONS)
def test_detects_every_forbidden_extension(tmp_path: Path, ext: str) -> None:
    bad = tmp_path / f"sample{ext}"
    bad.write_text("x\n", encoding="utf-8")
    findings = lp.check_language_purity(tmp_path)
    assert len(findings) == 1
    assert findings[0].rule == lp.RULE_FORBIDDEN_EXT
    assert findings[0].path == f"sample{ext}"
    assert lp.main(["--repo", str(tmp_path)]) == 1


def test_ignores_excluded_directories(tmp_path: Path) -> None:
    for excluded in lp.EXCLUDED_DIRS:
        target = tmp_path / excluded / "ignored.sh"
        target.parent.mkdir(parents=True)
        target.write_text("#!/bin/sh\n", encoding="utf-8")
    assert lp.check_language_purity(tmp_path) == []


def test_detects_non_python_hook_and_allows_python_hook(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    hooks = tmp_path / "scripts" / "py" / "hooks"
    hooks.mkdir(parents=True)
    (hooks / "pre-commit").write_text("#!/bin/sh\necho nope\n", encoding="utf-8")
    (hooks / "commit-msg").write_text("#!/usr/bin/env python3\nprint('ok')\n", encoding="utf-8")
    assert lp.main(["--repo", str(tmp_path), "--json"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "FAIL"
    assert payload["count"] == 1
    assert payload["findings"][0]["rule"] == lp.RULE_NON_PYTHON_HOOK
    assert payload["findings"][0]["path"] == "scripts/py/hooks/pre-commit"


def test_ci_local_includes_language_purity_step() -> None:
    names = [s.name for s in ci_local.default_steps(REPO_ROOT)]
    assert "language_purity" in names
    assert "mods" not in names
