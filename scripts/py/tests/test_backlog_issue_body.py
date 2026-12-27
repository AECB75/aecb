#!/usr/bin/env python3
"""Tests TDD para backlog_issue_body.py e integración con backlog.py y new_lifecycle_task.py."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

SCRIPTS_PY = Path(__file__).resolve().parents[1]
if str(SCRIPTS_PY) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_PY))

import backlog  # noqa: E402
import backlog_issue_body as bib  # noqa: E402
import doc_templates as dt  # noqa: E402
import new_lifecycle_task as nlt  # noqa: E402


def _init_git_repo(tmp_path: Path, remote_url: str = "https://github.com/AECB75/aecb.git") -> Path:
    subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True, capture_output=True)
    if remote_url:
        subprocess.run(["git", "remote", "add", "origin", remote_url], cwd=tmp_path, check=True, capture_output=True)
    return tmp_path


def test_sanitize_github_remote_supports_https_ssh_and_strips_credentials():
    assert bib.sanitize_github_remote("https://github.com/AECB75/aecb.git") == "https://github.com/AECB75/aecb"
    assert bib.sanitize_github_remote("https://ghp_secret123@github.com/AECB75/aecb.git") == "https://github.com/AECB75/aecb"
    assert bib.sanitize_github_remote("https://user:pass@github.com/AECB75/aecb/") == "https://github.com/AECB75/aecb"
    assert bib.sanitize_github_remote("git@github.com:AECB75/aecb.git") == "https://github.com/AECB75/aecb"
    assert bib.sanitize_github_remote("ssh://git@github.com/AECB75/aecb.git") == "https://github.com/AECB75/aecb"
    assert bib.sanitize_github_remote("") is None
    assert bib.sanitize_github_remote("/local/path/repo") is None
    assert bib.sanitize_github_remote("http://github.com/AECB75/aecb.git") is None
    assert bib.sanitize_github_remote("https://github.com/owner)/repo(.git") is None


def test_format_repo_path_links_tracked_and_keeps_future_or_unsafe_as_code(tmp_path: Path):
    ctx = bib.RepoLinkContext(
        root=tmp_path,
        base_url="https://github.com/AECB75/aecb",
        branch="main",
        tracked_files=frozenset(
            {
                "doc/00-governance/LLM_GOVERNANCE.md",
                "doc/06-backlog/TODO.md",
                "claude/scripts/py/backlog.py",
                "doc/guia rapida.md",
            }
        ),
    )

    assert (
        bib.format_repo_path("doc/00-governance/LLM_GOVERNANCE.md", ctx)
        == "[doc/00-governance/LLM_GOVERNANCE.md](https://github.com/AECB75/aecb/blob/main/doc/00-governance/LLM_GOVERNANCE.md)"
    )
    assert (
        bib.format_repo_path("doc/guia rapida.md", ctx)
        == "[doc/guia rapida.md](https://github.com/AECB75/aecb/blob/main/doc/guia%20rapida.md)"
    )
    assert (
        bib.format_repo_path("doc/06-backlog/TODO.md", ctx, line_no=99)
        == "[doc/06-backlog/TODO.md#L99](https://github.com/AECB75/aecb/blob/main/doc/06-backlog/TODO.md#L99)"
    )
    assert (
        bib.format_repo_path("claude/", ctx)
        == "[claude/](https://github.com/AECB75/aecb/tree/main/claude)"
    )
    assert bib.format_repo_path("scripts/py/mcp_pool.py", ctx) == "`scripts/py/mcp_pool.py`"
    assert bib.format_repo_path("scripts/py/{a,b}.py", ctx) == "`scripts/py/{a,b}.py`"
    assert bib.format_repo_path("../secret.txt", ctx) == "`../secret.txt`"

    no_remote = bib.RepoLinkContext(root=tmp_path, base_url=None, branch="main", tracked_files=ctx.tracked_files)
    assert (
        bib.format_repo_path("doc/00-governance/LLM_GOVERNANCE.md", no_remote)
        == "`doc/00-governance/LLM_GOVERNANCE.md`"
    )


def test_build_issue_body_extracts_four_sections_epic_docs_and_links(tmp_path: Path):
    todo_text = (
        "# Backlog\n\n"
        "## Épica: Conector LLM genérico\n\n"
        "> Evolución KISS. Requisitos: `doc/06-backlog/plans/REQ_generic.md`\n\n"
        "- [ ] **Implementar `mcp_pool.py` de conexiones perezosas**\n"
        "  <!-- aecb-task: id=mcp-lazy-pool-transport epic=conector-llm-generico issue=178 -->\n"
        "  - **Motivación**: Evitar mantener procesos abiertos desde el arranque.\n"
        "  - **Criterios de aceptación**: Clientes JSON-RPC 2.0 stdlib y cobertura >=80%.\n"
        "  - **Paridad**: Mismo motor `mcp_pool.py` en raíz y `claude`.\n"
        "  - **Artefactos**: `doc/00-governance/LLM_GOVERNANCE.md`, `scripts/py/mcp_pool.py`, `claude/`.\n"
    )
    parsed = backlog.parse_backlog(todo_text)
    task = parsed.find("mcp-lazy-pool-transport")

    ctx = bib.RepoLinkContext(
        root=tmp_path,
        base_url="https://github.com/AECB75/aecb",
        branch="main",
        tracked_files=frozenset(
            {
                "doc/06-backlog/TODO.md",
                "doc/06-backlog/plans/REQ_generic.md",
                "doc/00-governance/LLM_GOVERNANCE.md",
                "claude/scripts/py/backlog.py",
            }
        ),
    )

    body = bib.build_issue_body(task.task_id, "doc/06-backlog/TODO.md", todo_text, task.line_no, ctx)

    assert dt.check_work_item(body) == []
    assert "Evitar mantener procesos abiertos desde el arranque." in body
    assert "Clientes JSON-RPC 2.0 stdlib y cobertura >=80%." in body
    assert "Mismo motor `mcp_pool.py` en raíz y `claude`." in body
    assert "[doc/06-backlog/TODO.md#L7](https://github.com/AECB75/aecb/blob/main/doc/06-backlog/TODO.md#L7)" in body
    assert "[doc/06-backlog/plans/REQ_generic.md](https://github.com/AECB75/aecb/blob/main/doc/06-backlog/plans/REQ_generic.md)" in body
    assert "[doc/00-governance/LLM_GOVERNANCE.md](https://github.com/AECB75/aecb/blob/main/doc/00-governance/LLM_GOVERNANCE.md)" in body
    assert "[claude/](https://github.com/AECB75/aecb/tree/main/claude)" in body
    assert "- `scripts/py/mcp_pool.py`" in body
    assert "<rutas>" not in body


def test_build_issue_body_minimal_task_falls_back_cleanly(tmp_path: Path):
    todo_text = "# Backlog\n\n- [ ] **Tarea mínima**\n  <!-- aecb-task: id=tarea-minima -->\n"
    task = backlog.parse_backlog(todo_text).find("tarea-minima")
    body = bib.build_issue_body(task.task_id, "doc/06-backlog/TODO.md", todo_text, task.line_no, None)

    assert dt.check_work_item(body) == []
    assert "Tarea `tarea-minima` de `TODO.md`." in body
    assert "`python scripts/py/ci_local.py run`" in body
    assert "`doc/06-backlog/TODO.md`" in body
    assert "<rutas>" not in body


def test_has_placeholder_artifacts_detects_stub_only():
    stub = "## 1. Motivación\n\nx\n## 4. Artefactos\n\n- `<rutas>`\n"
    stub_plain = "## 4. Artefactos\n\n- <rutas>\n"
    prose_mention = "## 1. Motivación\n\nEvitar el placeholder `<rutas>` en issues.\n\n## 4. Artefactos\n\n- `README.md`\n"
    edited = "## 1. Motivación\n\nx\n## 4. Artefactos\n\n- [TODO.md](https://github.com/AECB75/aecb/blob/main/doc/06-backlog/TODO.md)\n"
    assert bib.has_placeholder_artifacts(stub) is True
    assert bib.has_placeholder_artifacts(stub_plain) is True
    assert bib.has_placeholder_artifacts(prose_mention) is False
    assert bib.has_placeholder_artifacts(edited) is False


def test_epic_docs_boundaries_multi_task_and_harness_prefixes(tmp_path: Path):
    todo_text = (
        "# Backlog\n\n"
        "## Épica: Alineación harnesses\n\n"
        "> Spec en `aecb-agy/plugin.json` y `aecb-llm/plugin.json`.\n\n"
        "- [ ] **Primera tarea**\n"
        "  <!-- aecb-task: id=primera -->\n"
        "  - **Artefactos**: `scripts/py/otra.py`\n\n"
        "- [ ] **Segunda tarea**\n"
        "  <!-- aecb-task: id=segunda -->\n"
        "  - **Criterios de aceptación**: - [x] Ya con checkbox y `ci_local.py`.\n\n"
        "## 2. Otras tareas\n\n"
        "- [ ] **Fuera de épica**\n"
        "  <!-- aecb-task: id=fuera -->\n"
    )
    parsed = backlog.parse_backlog(todo_text)
    ctx = bib.RepoLinkContext(
        root=tmp_path,
        base_url="https://github.com/AECB75/aecb",
        branch="main",
        tracked_files=frozenset({"doc/06-backlog/TODO.md", "aecb-agy/plugin.json", "aecb-llm/plugin.json"}),
    )

    body_second = bib.build_issue_body("segunda", "doc/06-backlog/TODO.md", todo_text, parsed.find("segunda").line_no, ctx)
    assert "[aecb-agy/plugin.json](https://github.com/AECB75/aecb/blob/main/aecb-agy/plugin.json)" in body_second
    assert "[aecb-llm/plugin.json](https://github.com/AECB75/aecb/blob/main/aecb-llm/plugin.json)" in body_second
    assert "scripts/py/otra.py" not in body_second
    assert "- [x] Ya con checkbox y `ci_local.py`." in body_second
    assert "- [ ] - [x]" not in body_second

    body_outside = bib.build_issue_body("fuera", "doc/06-backlog/TODO.md", todo_text, parsed.find("fuera").line_no, ctx)
    assert "aecb-agy/plugin.json" not in body_outside


def test_gh_sync_creates_rich_issue_and_updates_only_placeholder_bodies(tmp_path: Path):
    _init_git_repo(tmp_path)
    repo_info = backlog.locate_repo(tmp_path)
    backlog.op_init(backlog.Context(repo=repo_info, cwd=tmp_path))
    todo_path = repo_info.todo_path
    gov_path = tmp_path / "doc" / "00-governance" / "LLM_GOVERNANCE.md"
    gov_path.parent.mkdir(parents=True, exist_ok=True)
    gov_path.write_text("# Gov\n", encoding="utf-8")
    todo_path.write_text(
        "# Backlog\n\n"
        "- [ ] **Issue con placeholder**\n"
        "  <!-- aecb-task: id=with-placeholder issue=10 -->\n"
        "  - **Motivación**: Motivo real 10.\n"
        "  - **Criterios de aceptación**: CA real 10.\n"
        "  - **Paridad**: Igual en ambos.\n"
        "  - **Artefactos**: `doc/00-governance/LLM_GOVERNANCE.md`, `scripts/py/futuro.py`.\n\n"
        "- [ ] **Issue ya editada**\n"
        "  <!-- aecb-task: id=already-edited issue=11 -->\n"
        "  - **Motivación**: Motivo 11.\n\n"
        "- [ ] **Tarea nueva sin issue**\n"
        "  <!-- aecb-task: id=new-task -->\n"
        "  - **Motivación**: Motivo nuevo.\n"
        "  - **Artefactos**: `doc/00-governance/LLM_GOVERNANCE.md`.\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)

    gh_calls: list[tuple[str, ...]] = []

    class FakeGitHubGateway:
        def run(self, _cwd: Path, *args: str):
            gh_calls.append(args)
            if args[:2] == ("issue", "create"):
                return "https://github.com/AECB75/aecb/issues/12"
            if args[:2] == ("issue", "edit"):
                return ""
            return None

        def fetch_issues(self, _cwd: Path):
            gh_calls.append(("issue", "list"))
            return [
                {
                    "number": 10,
                    "title": "Issue con placeholder",
                    "state": "OPEN",
                    "url": "https://github.com/AECB75/aecb/issues/10",
                    "body": "## 1. Motivación\n\nTarea `with-placeholder`.\n\n## 4. Artefactos\n\n- `<rutas>`\n",
                },
                {
                    "number": 11,
                    "title": "Issue ya editada",
                    "state": "OPEN",
                    "url": "https://github.com/AECB75/aecb/issues/11",
                    "body": "## 1. Motivación\n\nEditada a mano.\n\n## 4. Artefactos\n\n- `README.md`\n",
                },
            ]

    ctx = backlog.Context(repo=repo_info, cwd=tmp_path, gh=FakeGitHubGateway())

    res = backlog.op_gh_sync(ctx, create_missing=True, close_done=False, import_open=False)

    assert res["created"] == [12]
    assert res["updated"] == [10]

    edit_calls = [c for c in gh_calls if c[:2] == ("issue", "edit")]
    assert len(edit_calls) == 1
    assert edit_calls[0][2] == "10"
    edited_body = edit_calls[0][edit_calls[0].index("--body") + 1]
    assert "Motivo real 10." in edited_body
    assert "https://github.com/AECB75/aecb/blob/main/doc/00-governance/LLM_GOVERNANCE.md" in edited_body
    assert "- `scripts/py/futuro.py`" in edited_body

    create_calls = [c for c in gh_calls if c[:2] == ("issue", "create")]
    assert len(create_calls) == 1
    created_body = create_calls[0][create_calls[0].index("--body") + 1]
    assert "Motivo nuevo." in created_body
    assert "https://github.com/AECB75/aecb/blob/main/doc/00-governance/LLM_GOVERNANCE.md" in created_body

    gh_calls.clear()
    res_no_sync = backlog.op_gh_sync(ctx, create_missing=False, close_done=False, import_open=False, sync_bodies=False)
    assert res_no_sync["updated"] == []
    assert not any(c[:2] == ("issue", "edit") for c in gh_calls)


def test_new_lifecycle_task_comment_links_tracked_and_keeps_untracked_as_code(tmp_path: Path):
    _init_git_repo(tmp_path)
    plans_dir = tmp_path / "doc" / "06-backlog" / "plans"
    plans_dir.mkdir(parents=True, exist_ok=True)
    req_tracked = plans_dir / "REQ_demo.md"
    plan_draft = plans_dir / "PLAN_demo.md"
    req_tracked.write_text("# REQ\n\n- [ ] CA-01\n", encoding="utf-8")
    subprocess.run(["git", "add", "doc/06-backlog/plans/REQ_demo.md"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "add req"], cwd=tmp_path, check=True, capture_output=True)
    plan_draft.write_text("# PLAN borrador\n", encoding="utf-8")

    comment = nlt.format_lifecycle_artifacts_comment(
        task_id="feat/aecb/demo",
        artifacts=[req_tracked, plan_draft],
        repo_root=tmp_path,
    )
    assert "[doc/06-backlog/plans/REQ_demo.md](https://github.com/AECB75/aecb/blob/main/doc/06-backlog/plans/REQ_demo.md)" in comment
    assert "- `doc/06-backlog/plans/PLAN_demo.md`" in comment
