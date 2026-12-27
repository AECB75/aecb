"""Tests del validador ligero de metadatos de PR (pr_metadata_check.py)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import ci_local  # noqa: E402
import pr_metadata_check as pmc  # noqa: E402


def test_accepts_valid_typed_title_and_closing_issue() -> None:
    title = "[feat]-[home-lab]: add live-editor sync"
    body = "## 1. Motivación\n\n- Cambio verificado.\n\n## 2. Issues\n\n- Closes #123\n- Refs #100\n"
    assert pmc.validate_pr_metadata(title, body) == []


def test_rejects_plain_prose_title_like_homelab_805() -> None:
    errors = pmc.validate_pr_metadata(
        "Update live editor configuration and docs",
        "## 2. Issues\n\n- Closes #805\n",
    )
    assert any("Título de PR no cumple" in e for e in errors)


def test_rejects_bare_closes_placeholder_like_homelab_798() -> None:
    errors = pmc.validate_pr_metadata(
        "[fix]-[home-lab]: corregir ruta",
        "## 2. Issues\n\n- Closes #\n",
    )
    assert any("placeholder vacío" in e for e in errors)
    assert any("Closes #N" in e for e in errors)


def test_rejects_html_comment_only_issue_ref_like_aecb_309() -> None:
    body = (
        "## 1. Motivación\n\nCambio sin enlace real.\n\n"
        "<!--\n- Closes #93\n-->\n"
    )
    errors = pmc.validate_pr_metadata("[chore]-[aecb]: limpieza", body)
    assert any("fuera de comentarios HTML" in e for e in errors)


def test_cli_skips_cleanly_without_pr_context(monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    for var in (pmc.ENV_PR_TITLE, pmc.ENV_PR_BODY, pmc.ENV_GITHUB_EVENT_PATH):
        monkeypatch.delenv(var, raising=False)
    assert pmc.main([]) == 0
    assert "[pr-metadata] SKIP" in capsys.readouterr().out


def test_cli_validates_from_env_and_github_event(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(pmc.ENV_PR_TITLE, "[fix]-[aecb]: validar PR")
    monkeypatch.setenv(pmc.ENV_PR_BODY, "Closes #42")
    monkeypatch.delenv(pmc.ENV_GITHUB_EVENT_PATH, raising=False)
    assert pmc.main([]) == 0

    monkeypatch.setenv(pmc.ENV_PR_BODY, "<!-- Closes #42 -->")
    assert pmc.main([]) == 1

    monkeypatch.delenv(pmc.ENV_PR_TITLE, raising=False)
    monkeypatch.delenv(pmc.ENV_PR_BODY, raising=False)
    event_file = tmp_path / "event.json"
    event_file.write_text(
        json.dumps({"pull_request": {"title": "[feat]-[fractal]: backlog", "body": "Fixes #12"}}),
        encoding="utf-8",
    )
    monkeypatch.setenv(pmc.ENV_GITHUB_EVENT_PATH, str(event_file))
    assert pmc.main([]) == 0


@pytest.mark.parametrize(("login", "expected"), [("dependabot[bot]", 0), ("dependabot", 1), ("octocat", 1)])
def test_only_dependabot_prs_skip_the_check(
    login: str, expected: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    title = "Bump pytest from 9.0.2 to 9.0.3 in the pip group across 1 directory"
    event_file = tmp_path / "event.json"
    event_file.write_text(
        json.dumps({"pull_request": {"title": title, "body": "Bumps pytest.", "user": {"login": login}}}),
        encoding="utf-8",
    )
    monkeypatch.setenv(pmc.ENV_PR_TITLE, title)
    monkeypatch.setenv(pmc.ENV_PR_BODY, "Bumps pytest.")
    monkeypatch.setenv(pmc.ENV_GITHUB_EVENT_PATH, str(event_file))
    assert pmc.main([]) == expected


def test_ci_local_includes_pr_metadata_step() -> None:
    repo_root = _SCRIPTS_DIR.parent.parent
    names = [s.name for s in ci_local.default_steps(repo_root)]
    assert "pr_metadata" in names
