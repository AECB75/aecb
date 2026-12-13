"""Tests de la batería de evaluación $0 audit_eval.py (RF-11, CA-10)."""

from __future__ import annotations

from pathlib import Path
import sys

_PY_DIR = Path(__file__).resolve().parents[1]
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import audit_eval  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_audit_eval_passes_on_repo():
    report = audit_eval.run_eval(REPO_ROOT)
    assert report["ok"] is True
    assert report["tokens"]["total"] > 0
    assert report["prompt_audit"]["detected_noise"] is True
    assert report["prompt_audit"]["repo_clean"] is True
    assert report["harness_audit"]["detected_noise"] is True
    assert report["harness_audit"]["repo_clean"] is True
    assert all(c["status"] == "PASS" for c in report["contracts"])


def test_audit_eval_cli_check_exit_zero():
    assert audit_eval.main(["--repo", str(REPO_ROOT), "--check"]) == 0
