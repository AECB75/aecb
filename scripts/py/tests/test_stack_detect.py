#!/usr/bin/env python3
"""Pruebas de stack_detect.py: detección determinista del stack de un repositorio (#173)."""

from __future__ import annotations

import io
import json
from pathlib import Path
import sys

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import stack_detect as sd  # noqa: E402


def _tree(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


@pytest.mark.parametrize(("files", "expected"), [
    ({"pom.xml": "<project/>"}, ("java-spring",)),
    ({"build.gradle.kts": ""}, ("java-spring",)),
    ({"angular.json": "{}"}, ("angular",)),
    ({"go.mod": "module x"}, ("go",)),
    ({"pyproject.toml": ""}, ("python",)),
    ({"requirements.txt": ""}, ("python",)),
    ({"Dockerfile": "FROM x"}, ("network-infra",)),
    ({"deploy/k8s/Chart.yaml": ""}, ("network-infra",)),
    ({"infra/main.tf": ""}, ("network-infra",)),
    ({"README.md": "# x"}, ()),
])
def test_markers_map_to_profiles(tmp_path: Path, files: dict[str, str], expected: tuple) -> None:
    assert sd.detect(_tree(tmp_path, files)) == expected


def test_order_is_stable_and_without_duplicates(tmp_path: Path) -> None:
    repo = _tree(tmp_path, {"go.mod": "", "pom.xml": "", "svc/pom.xml": "", "pyproject.toml": "", "Dockerfile": ""})
    assert sd.detect(repo) == ("network-infra", "java-spring", "go", "python")


def test_ignored_and_deep_folders_do_not_count(tmp_path: Path) -> None:
    repo = _tree(tmp_path, {"node_modules/x/go.mod": "", ".git/pom.xml": "", "a/b/c/d/pyproject.toml": "",
                            "vendor/angular.json": ""})
    assert sd.detect(repo) == ()


def test_declared_reads_profiles_file_leniently(tmp_path: Path) -> None:
    assert sd.declared(tmp_path) is None
    _tree(tmp_path, {sd.PROFILES_FILE: json.dumps({"profiles": ["go"]})})
    assert sd.declared(tmp_path) == ("go",)
    _tree(tmp_path, {sd.PROFILES_FILE: "{roto"})
    assert sd.declared(tmp_path) == ()


def test_hint_respects_declaration_and_installed_lock(tmp_path: Path) -> None:
    repo = _tree(tmp_path, {"go.mod": ""})
    hint = sd.session_hint(repo)
    assert "go" in hint and "--auto" in hint
    _tree(repo, {sd.LOCK_PATH: json.dumps({"profiles": ["go"]})})
    assert sd.session_hint(repo) == ""
    _tree(repo, {sd.LOCK_PATH: json.dumps({"profiles": []}), sd.PROFILES_FILE: json.dumps({"profiles": []})})
    assert sd.session_hint(repo) == ""
    assert sd.session_hint(tmp_path / "no-existe") == ""


def test_hint_is_empty_without_stack(tmp_path: Path) -> None:
    assert sd.session_hint(_tree(tmp_path, {"README.md": ""})) == ""


def test_cli_json_and_hook_formats(tmp_path: Path, capsys: pytest.CaptureFixture, monkeypatch) -> None:
    repo = _tree(tmp_path, {"go.mod": ""})
    assert sd.main(["--repo", str(repo), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data == {"detected": ["go"], "declared": None, "installed": [], "hint": sd.session_hint(repo)}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"cwd": str(repo)})))
    assert sd.main(["--hook", "--format", "claude"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert "go" in out["hookSpecificOutput"]["additionalContext"]
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"workspacePaths": [str(repo)]})))
    assert sd.main(["--hook", "--format", "agy"]) == 0
    assert "go" in capsys.readouterr().out
    monkeypatch.setattr(sys, "stdin", io.StringIO("no json"))
    assert sd.main(["--hook", "--format", "agy", "--repo", str(tmp_path / "vacio")]) == 0
    assert capsys.readouterr().out == ""


def test_detection_never_writes(tmp_path: Path) -> None:
    repo = _tree(tmp_path, {"go.mod": ""})
    before = sorted(p.relative_to(repo) for p in repo.rglob("*"))
    sd.detect(repo)
    sd.session_hint(repo)
    assert sorted(p.relative_to(repo) for p in repo.rglob("*")) == before
