#!/usr/bin/env python3
"""Tests para factory_pipeline_scaffold.py (init + validate Woodpecker)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import factory_pipeline_scaffold as scaffold  # noqa: E402


def test_init_copies_and_preserves_existing_templates(tmp_path: Path) -> None:
    dest = tmp_path / "proj"
    assert scaffold.main(["init", "--dest", str(dest), "--template", "all"]) == 0
    pr_file = dest / ".woodpecker" / "pr.yaml"
    assert pr_file.is_file()
    assert (dest / ".woodpecker" / "promote.yaml").is_file()
    assert (dest / "deploy-cards.json").is_file()
    assert (dest / "TEMPLATE_FACTORY_LLM_AUDIT.md").is_file()

    pr_file.write_text("# custom\n", encoding="utf-8")
    assert scaffold.main(["init", "--dest", str(dest), "--template", "woodpecker-pr"]) == 0
    assert pr_file.read_text(encoding="utf-8") == "# custom\n"

    assert scaffold.main(["init", "--dest", str(dest), "--template", "woodpecker-pr", "--force"]) == 0
    assert "ci_local.py" in pr_file.read_text(encoding="utf-8")


def test_validate_rejects_unsafe_woodpecker_and_reports_integration(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    wp_dir = tmp_path / ".woodpecker"
    wp_dir.mkdir()
    (wp_dir / "pr.yaml").write_text(
        "steps:\n"
        "  - name: bad\n"
        "    volumes:\n"
        "      - /var/run/docker.sock:/var/run/docker.sock\n"
        "    environment:\n"
        "      GITHUB_TOKEN: ghp_1234567890abcdef123456\n"
        "      DEPLOY_KEY:\n"
        "        from_secret: promote_deploy_key\n"
        "    commands:\n"
        "      - git push --force origin main\n",
        encoding="utf-8",
    )
    gov = tmp_path / ".governance"
    gov.mkdir()
    (gov / "aecb.json").write_text(
        json.dumps({"tracker": {"provider": "dual"}, "design": {"design_md": "DESIGN.md"}}),
        encoding="utf-8",
    )

    rc = scaffold.main(["validate", "--repo", str(tmp_path), "--json"])
    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    rules = {item["rule"] for item in payload["issues"]}
    assert "DOCKER_SOCK_IN_PR" in rules
    assert "DEPLOY_SECRET_IN_PR" in rules
    assert "LITERAL_SECRET" in rules
    assert "FORCE_PUSH" in rules
    assert payload["integration"]["tracker_provider"] == "dual"
    assert payload["integration"]["design_md"] == "DESIGN.md"


def test_validate_passes_clean_scaffolded_repo(tmp_path: Path) -> None:
    assert scaffold.main(["init", "--dest", str(tmp_path), "--template", "all"]) == 0
    assert scaffold.main(["validate", "--repo", str(tmp_path)]) == 0
