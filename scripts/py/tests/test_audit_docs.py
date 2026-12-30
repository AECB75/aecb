"""audit-docs.py (#143): nombres de rama no son rutas y se ignoran los worktrees de agentes."""

import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
_SCRIPTS = REPO_ROOT / "aecb-factory" / "skills" / "docs-governance" / "scripts"
sys.path.insert(0, str(_SCRIPTS))  # audit-docs.py importa markdown_links.py de su carpeta
_SPEC = importlib.util.spec_from_file_location("audit_docs", _SCRIPTS / "audit-docs.py")
audit_docs = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(audit_docs)


def test_branch_names_are_not_code_paths():
    assert not audit_docs.plausible_code_path("fix/claude/branch-naming")
    assert not audit_docs.plausible_code_path("chore/aecb/manifests-audit-docs")
    assert audit_docs.plausible_code_path("scripts/py/validate_branch.py")
    assert audit_docs.plausible_code_path("docs/adr/README.md")


def test_agent_worktrees_are_ignored():
    assert audit_docs.is_ignored_markdown(Path(".claude/worktrees/agent-1/README.md"))
    assert audit_docs.is_ignored_markdown(Path("node_modules/pkg/README.md"))
    assert not audit_docs.is_ignored_markdown(Path(".claude/rules/guide.md"))
    assert not audit_docs.is_ignored_markdown(Path("doc/worktrees/.claude/notes.md"))


def test_markdown_files_skips_claude_worktrees(tmp_path):
    (tmp_path / "doc").mkdir()
    (tmp_path / "doc" / "a.md").write_text("# a\n", encoding="utf-8")
    worktree = tmp_path / ".claude" / "worktrees" / "wt1"
    worktree.mkdir(parents=True)
    (worktree / "b.md").write_text("[roto](no-existe.md)\n", encoding="utf-8")
    files = audit_docs.markdown_files(tmp_path, audit_docs.Report())
    assert [p.name for p in files] == ["a.md"]
