"""Tests unitarios para scripts/py/next_steps.py (Issue #253, CA-02)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

_PY_DIR = Path(__file__).resolve().parents[1]
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import aecb  # noqa: E402
import next_steps  # noqa: E402
import sync_harness  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]


def _init_git_repo(root: Path) -> None:
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.name", "Test"], check=True)
    (root / "app.py").write_text("print('hi')\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "app.py"], check=True)
    subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", "init"], check=True)


def test_next_steps_line_cap_purity_and_mirror():
    import ast  # noqa: PLC0415

    src = _PY_DIR / "next_steps.py"
    text = src.read_text(encoding="utf-8")
    assert len(text.splitlines()) <= 200
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            assert not any(kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value for kw in node.keywords)
            if isinstance(node.func, ast.Attribute):
                assert node.func.attr != "system"
    assert "next_steps.py" in sync_harness.MIRRORED_PY_MODULES
    assert aecb.resolve_command("next-steps") == src


def test_collect_diff_summary_clean_modified_and_bad_ref(tmp_path: Path):
    _init_git_repo(tmp_path)
    clean = next_steps.collect_diff_summary(tmp_path)
    assert clean["file_count"] == 0
    assert clean["risk"] == "bajo"

    (tmp_path / "app.py").write_text("print('hi')\nprint('two')\n", encoding="utf-8")
    dirty = next_steps.collect_diff_summary(tmp_path)
    assert dirty["files"] == ["app.py"]
    assert dirty["file_count"] == 1
    assert dirty["insertions"] == 1

    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "hooks.json").write_text("{}\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "hooks/hooks.json"], check=True)
    high = next_steps.collect_diff_summary(tmp_path)
    assert high["risk"] == "alto"

    with pytest.raises(ValueError, match="Referencia git inválida"):
        next_steps.collect_diff_summary(tmp_path, base="--exec=evil")


def test_suggest_next_steps_and_cli_outputs(tmp_path: Path, capsys):
    _init_git_repo(tmp_path)
    gov_dir = tmp_path / ".governance"
    gov_dir.mkdir(parents=True)
    (gov_dir / "docs-map.json").write_text('{"schema_version": 2}\n', encoding="utf-8")
    todo_dir = tmp_path / "doc" / "06-backlog"
    todo_dir.mkdir(parents=True)
    (todo_dir / "TODO.md").write_text(
        "# Backlog\n\n## 1. Backlog Activo\n\n"
        "- [ ] **[feat]-[aecb]: Implementar tests python**\n"
        "  <!-- aecb-task: id=feat-py-tests issue=99 -->\n",
        encoding="utf-8",
    )
    skill_dir = tmp_path / "skills" / "python-testing"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: python-testing\ndescription: Pytest unit tests for python modules\n---\n",
        encoding="utf-8",
    )
    (tmp_path / "app.py").write_text("print('updated')\n", encoding="utf-8")

    payload = next_steps.suggest_next_steps(tmp_path, top_n=2)
    assert payload["task"]["issue"] == 99
    assert "python-testing" in payload["skills"]
    assert payload["diff"]["file_count"] == 1
    assert len(payload["suggestions"]) >= 2

    assert next_steps.main(["--repo", str(tmp_path), "--oneline"]) == 0
    oneline = capsys.readouterr().out.strip()
    assert oneline.startswith("next: #99 |") and "risk=" in oneline

    assert next_steps.main(["diff", "--repo", str(tmp_path), "--json"]) == 0
    diff_json = json.loads(capsys.readouterr().out)
    assert diff_json["files"] == ["app.py"]

    assert next_steps.main(["diff", "--repo", str(tmp_path), "--base=-bad"]) == 2
    _ = capsys.readouterr()

    assert next_steps.main(["--repo", str(REPO_ROOT), "--oneline"]) == 0
    _ = capsys.readouterr()
