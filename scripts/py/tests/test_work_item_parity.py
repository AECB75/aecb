"""Issues, PR y TODO con las mismas secciones y check de paridad issues ↔ TODO (#93)."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import backlog  # noqa: E402
import doc_templates as dt  # noqa: E402
from new_lifecycle_task import scaffold_lifecycle_task  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]

TODO = """# Backlog

## 1. Backlog Activo

## Épica: Algo grande (#10)

- [ ] **Tarea abierta**
  <!-- aecb-task: id=abierta issue=11 -->

- [ ] **Tarea con issue cerrada**
  <!-- aecb-task: id=cerrada issue=12 -->

- [x] **Tarea hecha**
  <!-- aecb-task: id=hecha issue=13 -->

- [ ] **Sin issue**
  <!-- aecb-task: id=sin-issue -->
"""


def _issues(**states):
    return [{"number": int(k[1:]), "state": v} for k, v in states.items()]


def test_parity_diff_reports_every_mismatch():
    epic_text = "## Épica: Algo grande (#10)"
    issues = _issues(n10="OPEN", n11="OPEN", n12="CLOSED", n13="OPEN", n14="OPEN")
    diff = backlog.parity_diff(backlog.parse_backlog(TODO), issues, epic_text)
    assert diff == {
        "issue_without_task": ["#14"],
        "task_on_closed_issue": ["cerrada (#12)"],
        "done_task_open_issue": ["hecha (#13)"],
    }


def test_parity_diff_clean_when_aligned():
    issues = _issues(n10="OPEN", n11="OPEN", n12="OPEN", n13="CLOSED")
    diff = backlog.parity_diff(backlog.parse_backlog(TODO), issues, "(#10)")
    assert not any(diff.values())


class FakeGitHubGateway:
    """Doble de ``gh``; ``issues=None`` simula falta de red o de sesión."""

    def __init__(self, issues):
        self._issues = issues

    def run(self, _cwd: Path, *_args: str):
        return ""

    def fetch_issues(self, _cwd: Path):
        return self._issues


def test_gh_sync_check_exit_codes(tmp_path, capsys):
    (tmp_path / ".git").mkdir()
    todo = backlog.locate_repo(tmp_path).todo_path
    todo.parent.mkdir(parents=True, exist_ok=True)
    todo.write_text(TODO, encoding="utf-8")
    aligned = FakeGitHubGateway(_issues(n10="OPEN", n11="OPEN", n12="OPEN", n13="CLOSED"))
    assert backlog.main(["--repo", str(tmp_path), "gh-sync", "--check"], gh=aligned) == 0
    drifted = FakeGitHubGateway(_issues(n11="OPEN", n12="CLOSED", n15="OPEN"))
    assert backlog.main(["--repo", str(tmp_path), "gh-sync", "--check"], gh=drifted) == 1
    err = capsys.readouterr().err
    assert "#15" in err and "cerrada (#12)" in err


def test_parity_diff_recognizes_blockquote_epics(tmp_path):
    todo_with_blockquotes = """# Backlog

## 53. Arquitectura Hexagonal

> Épica #742 (sub-issues `#744`–`#750`).

- [ ] **Tarea 80.6**
  <!-- aecb-task: id=tarea-80-6 issue=749 -->

## 54. Software Factory

> Épica #755 (sub-issues `#756`–`#760`).

- [ ] **Tarea 81.4**
  <!-- aecb-task: id=tarea-81-4 issue=759 -->
"""
    (tmp_path / ".git").mkdir()
    todo = backlog.locate_repo(tmp_path).todo_path
    todo.parent.mkdir(parents=True, exist_ok=True)
    todo.write_text(todo_with_blockquotes, encoding="utf-8")
    issues = _issues(n742="OPEN", n749="OPEN", n755="OPEN", n759="OPEN")
    assert backlog.main(["--repo", str(tmp_path), "gh-sync", "--check"], gh=FakeGitHubGateway(issues)) == 0
    # Unlisted sub-issue (#744) must still be reported even if mentioned in blockquote range.
    issues_with_missing = _issues(n742="OPEN", n744="OPEN", n749="OPEN", n755="OPEN", n759="OPEN")
    diff = backlog.parity_diff(backlog.parse_backlog(todo_with_blockquotes), issues_with_missing, "> Épica #742 (sub-issues `#744`–`#750`).\n> Épica #755 (sub-issues `#756`–`#760`).")
    assert diff["issue_without_task"] == ["#744"]


def test_gh_sync_check_returns_exit_75_when_offline_or_unauthenticated(tmp_path, capsys):
    (tmp_path / ".git").mkdir()
    todo = backlog.locate_repo(tmp_path).todo_path
    todo.parent.mkdir(parents=True, exist_ok=True)
    todo.write_text(TODO, encoding="utf-8")
    assert backlog.main(["--repo", str(tmp_path), "gh-sync", "--check"], gh=FakeGitHubGateway(None)) == backlog.EXIT_DEGRADED
    err = capsys.readouterr().err
    assert "[WARN]" in err


def test_github_templates_share_work_item_sections():
    assert dt.check_github(REPO_ROOT) == {}


def test_check_work_item_detects_missing_and_order():
    assert dt.check_work_item("## 1. Motivación\n## 2. Criterios de aceptación\n## 3. Paridad\n## 4. Artefactos") == []
    assert dt.check_work_item("## Motivación\n## Paridad") != []
    assert dt.check_work_item("## Artefactos\n## Motivación\n## Criterios de aceptación\n## Paridad") != []


def test_issue_body_and_quick_note_share_sections(tmp_path):
    task = backlog.parse_backlog(TODO).tasks[0]
    assert dt.check_work_item(backlog.issue_body_for(task, "TODO.md")) == []
    created = scaffold_lifecycle_task("feat/demo/rapida", tmp_path, phase="TODO")
    quick = next(p for p in created if p.name.startswith("QUICK_"))
    assert dt.check_work_item(quick.read_text(encoding="utf-8")) == []
