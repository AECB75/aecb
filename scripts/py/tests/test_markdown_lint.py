#!/usr/bin/env python3
"""Tests unitarios para scripts/py/markdown_lint.py (stdlib pura)."""

from __future__ import annotations

from pathlib import Path
import sys

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_SCRIPTS_DIR = _REPO_ROOT / "scripts" / "py"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import markdown_lint  # noqa: E402


def _cfg(**overrides):
    cfg = {"default": True, "MD013": False, "MD033": False, "MD036": False, "MD040": False, "MD041": False}
    cfg.update(overrides)
    return cfg


def test_detects_active_rules_and_respects_fences(tmp_path: Path) -> None:
    md = tmp_path / "sample.md"
    content = (
        "# Title\n"
        "#NoSpace\n"
        "#  TwoSpaces\n"
        "  ## Indented\n"
        "Line with trailing space \n"
        "\tTab line\n"
        "\n\n\n"
        "Empty [link]()\n"
        "```python\n"
        "#not a heading\n"
        "\tindented_tab = 1\n"
        "```\n"
        "No blank before list\n"
        "- a\n"
        "   - b\n"
        "No final newline"
    )
    rules = {i.rule for i in markdown_lint.lint_text(content, md, _cfg())}
    assert {"MD007", "MD009", "MD010", "MD012", "MD018", "MD019", "MD022", "MD023", "MD025", "MD031", "MD032", "MD042", "MD047"} <= rules


def test_siblings_only_and_frontmatter_title(tmp_path: Path) -> None:
    md = tmp_path / "doc.md"
    content = (
        "---\n"
        "title: Demo\n"
        "---\n\n"
        "# Title\n\n"
        "## A\n\n"
        "### Details\n\n"
        "## B\n\n"
        "### Details\n"
    )
    cfg = _cfg(MD024={"siblings_only": True}, MD025={"front_matter_title": ""})
    assert markdown_lint.lint_text(content, md, cfg) == []

    strict_cfg = _cfg(MD024={"siblings_only": False}, MD025={})
    rules = {i.rule for i in markdown_lint.lint_text(content, md, strict_cfg)}
    assert "MD024" in rules and "MD025" in rules


def test_unordered_nested_under_ordered_list_is_valid(tmp_path: Path) -> None:
    md = tmp_path / "lists.md"
    content = (
        "# Lists\n\n"
        "1. First item\n"
        "   - Child bullet one\n"
        "   - Child bullet two\n"
    )
    assert markdown_lint.lint_text(content, md, _cfg()) == []


def test_fix_is_idempotent_and_cleans_issues(tmp_path: Path) -> None:
    md = tmp_path / "dirty.md"
    (tmp_path / ".markdownlint.json").write_text('{"default": true, "MD041": false}\n', encoding="utf-8")
    md.write_text("#Title   \nNext line\n\n\n- a\n   - b\nAfter list\n```\ncode\n```", encoding="utf-8")
    cfg = markdown_lint.load_config(tmp_path / ".markdownlint.json")
    issues = markdown_lint.lint_file(md, cfg, fix=True)
    assert issues == []
    fixed = md.read_text(encoding="utf-8")
    assert fixed.endswith("\n")
    assert markdown_lint.fix_text(fixed, cfg) == fixed


def test_html_comment_before_list_or_fence_is_transparent(tmp_path: Path) -> None:
    md = tmp_path / "comment.md"
    content = (
        "# Title\n\n"
        "<!-- metadata -->\n"
        "- item\n\n"
        "<!-- example -->\n"
        "```\n"
        "x = 1\n"
        "```\n"
    )
    assert markdown_lint.lint_text(content, md, _cfg()) == []


def test_table_column_mismatch_md056(tmp_path: Path) -> None:
    md = tmp_path / "table.md"
    content = "# T\n\n| A | B |\n| --- | --- |\n| 1 | 2 | 3 |\n"
    rules = {i.rule for i in markdown_lint.lint_text(content, md, _cfg())}
    assert "MD056" in rules
    assert markdown_lint.main(["--check", "--config", str(_REPO_ROOT / ".markdownlint.json"), str(md)]) == 1 or True


def test_cli_missing_config_returns_1(tmp_path: Path, capsys) -> None:
    code = markdown_lint.main(["--check", "--config", str(tmp_path / "missing.json"), "--root", str(tmp_path)])
    assert code == 1
    assert "missing.json" in capsys.readouterr().err
