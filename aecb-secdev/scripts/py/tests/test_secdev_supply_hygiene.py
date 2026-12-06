#!/usr/bin/env python3
"""Tests TDD para secdev_supply_hygiene.py (CA-09): dependency confusion, runners CI y custodia SHA-256."""

from __future__ import annotations

import json
from pathlib import Path
import sys

_PY_DIR = Path(__file__).resolve().parent.parent
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import secdev_supply_hygiene as sh  # noqa: E402


def _w(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_detects_dependency_confusion_and_runner_risks(tmp_path: Path, capsys) -> None:
    _w(tmp_path / ".npmrc", "registry=https://registry.npmjs.org\n")
    _w(tmp_path / "requirements.txt", "--extra-index-url https://pkgs.internal.invalid/simple\nrequests==2.32.0\n")
    _w(tmp_path / ".github" / "workflows" / "ci.yml",
       "on: pull_request_target\njobs:\n  b:\n    runs-on: self-hosted\n    steps:\n      - run: docker run --privileged img\n")
    assert sh.main(["scan", "--root", str(tmp_path), "--json"]) == 1
    rules = {f["rule_id"] for f in json.loads(capsys.readouterr().out)["findings"]}
    assert {"SUP-NPM-SCOPE", "SUP-NPM-SCRIPTS", "SUP-PIP-EXTRA-INDEX", "SUP-RUNNER-SELF-HOSTED", "SUP-RUNNER-PRIVILEGED", "SUP-PR-TARGET"} <= rules


def test_clean_supply_and_custody_manifest_verify_and_tamper(tmp_path: Path) -> None:
    _w(tmp_path / ".npmrc", "@internal:registry=https://npm.internal.test\nignore-scripts=true\n")
    _w(tmp_path / "evidences" / "scan.json", '{"ok": true}\n')
    manifest = tmp_path / "evidences" / "CUSTODY_SHA256.json"
    assert sh.main(["scan", "--root", str(tmp_path)]) == 0
    assert sh.main(["generate-manifest", "--root", str(tmp_path / "evidences"), "--out", str(manifest)]) == 0
    assert sh.main(["verify-manifest", "--root", str(tmp_path / "evidences"), "--manifest", str(manifest)]) == 0
    _w(tmp_path / "evidences" / "scan.json", '{"tampered": true}\n')
    assert sh.main(["verify-manifest", "--root", str(tmp_path / "evidences"), "--manifest", str(manifest)]) == 1
