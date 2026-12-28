#!/usr/bin/env python3
"""Tests para factory_promote.py (promoción fast-forward atómica)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import factory_promote as promote  # noqa: E402


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _init_repo(tmp_path: Path) -> tuple[Path, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.test")
    (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "initial")
    base_sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "branch", "sandbox", base_sha)
    return repo, base_sha


def test_is_docs_only_classification() -> None:
    assert promote.is_docs_only(["README.md", "doc/STATUS.md", "docs/guide.txt", "LICENSE", "CHANGELOG.md"])
    assert not promote.is_docs_only(["README.md", "src/app.py"])
    assert not promote.is_docs_only([])


def test_promote_up_to_date_and_fast_forward_apply(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, _base = _init_repo(tmp_path)
    res_same = promote.check_promotion(repo, "main", "sandbox")
    assert res_same.status == promote.STATUS_UP_TO_DATE
    assert res_same.ok is True

    (repo / "app.py").write_text("x = 2\n", encoding="utf-8")
    _git(repo, "add", "app.py")
    _git(repo, "commit", "-m", "feat: bump x")
    new_sha = _git(repo, "rev-parse", "HEAD")

    res_dry = promote.apply_promotion(repo, "main", "sandbox", commit=new_sha, dry_run=True)
    assert res_dry.status == promote.STATUS_READY
    assert _git(repo, "rev-parse", "sandbox") != new_sha

    res_apply = promote.apply_promotion(repo, "main", "sandbox", commit=new_sha, dry_run=False)
    assert res_apply.status == promote.STATUS_PROMOTED
    assert _git(repo, "rev-parse", "sandbox") == new_sha

    assert promote.main(["check", "--repo", str(repo), "--source", "main", "--target", "sandbox", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == promote.STATUS_UP_TO_DATE


def test_promote_skip_docs_only(tmp_path: Path) -> None:
    repo, base_sha = _init_repo(tmp_path)
    (repo / "doc").mkdir()
    (repo / "doc" / "notes.md").write_text("# notes\n", encoding="utf-8")
    _git(repo, "add", "doc/notes.md")
    _git(repo, "commit", "-m", "docs: update notes")

    res = promote.apply_promotion(repo, "main", "sandbox", skip_docs_only=True, dry_run=False)
    assert res.status == promote.STATUS_SKIP_DOCS_ONLY
    assert res.ok is True
    assert _git(repo, "rev-parse", "sandbox") == base_sha


def test_promote_blocks_diverged_branches(tmp_path: Path) -> None:
    repo, _base = _init_repo(tmp_path)
    (repo / "app.py").write_text("x = 2\n", encoding="utf-8")
    _git(repo, "add", "app.py")
    _git(repo, "commit", "-m", "main change")

    _git(repo, "checkout", "sandbox")
    (repo / "hotfix.py").write_text("y = 9\n", encoding="utf-8")
    _git(repo, "add", "hotfix.py")
    _git(repo, "commit", "-m", "divergent sandbox commit")
    _git(repo, "checkout", "main")

    res = promote.apply_promotion(repo, "main", "sandbox", dry_run=False)
    assert res.status == promote.STATUS_DIVERGED
    assert res.ok is False
    assert promote.main(["promote", "--repo", str(repo), "--source", "main", "--target", "sandbox", "--apply"]) == 1
