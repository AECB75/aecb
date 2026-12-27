"""Tests TDD para contratos REVIEW.md por módulo (CA-01: doc_templates.py y workspace_audit.py)."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = REPO_ROOT / "scripts" / "py"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import consumer_refs  # noqa: E402
import doc_templates as dt  # noqa: E402
import prompt_audit  # noqa: E402
import workspace_audit as wa  # noqa: E402


VALID_REVIEW_MD = """# Guía de revisión (`REVIEW.md`)

## 1. Bloqueantes

- Fallos lógicos, regresiones o vulnerabilidades de seguridad.

## 2. Nits ignorables

- Formato ya cubierto por linters; máximo 5 nits por revisión.

## 3. Evidencia exigida

- Pruebas unitarias en verde (`pytest`) y `ci_local.py run` sin errores.
"""


def test_project_template_review_md_exists_and_valid() -> None:
    tpl = REPO_ROOT / "aecb-cc" / "project-template" / "REVIEW.md"
    assert tpl.is_file(), "Falta aecb-cc/project-template/REVIEW.md"
    text = tpl.read_text(encoding="utf-8")
    assert dt.check_review_md(text) == []
    assert "5" in text or "nits" in text.lower()

    forbidden = tuple(t.lower() for t in consumer_refs.declared_terms(REPO_ROOT))
    lowered = text.lower()
    assert not [w for w in forbidden if w in lowered]
    assert prompt_audit.audit_repo(REPO_ROOT, tpl) == []


def test_check_review_md_validates_key_sections_and_non_empty_bodies() -> None:
    assert dt.check_review_md(VALID_REVIEW_MD) == []
    no_nums = VALID_REVIEW_MD.replace("## 1. ", "## ").replace("## 2. ", "## ").replace("## 3. ", "## ")
    assert dt.check_review_md(no_nums) == []

    missing_nits = VALID_REVIEW_MD.replace("## 2. Nits ignorables", "## 2. Otros")
    problems = dt.check_review_md(missing_nits)
    assert any("Nits ignorables" in p for p in problems)

    empty_evidence = (
        "## Bloqueantes\n\n- Bug grave.\n\n"
        "## Nits ignorables\n\n- Estilo.\n\n"
        "## Evidencia exigida\n\n"
    )
    problems_empty = dt.check_review_md(empty_evidence)
    assert any("Evidencia exigida" in p for p in problems_empty)
    assert dt.check_review_md("") != []


def test_find_and_check_reviews_per_module(tmp_path: Path) -> None:
    (tmp_path / "REVIEW.md").write_text(VALID_REVIEW_MD, encoding="utf-8")
    mod = tmp_path / "services" / "auth"
    mod.mkdir(parents=True)
    (mod / "REVIEW.md").write_text("# Solo título\n", encoding="utf-8")

    # Ignora ficheros de fase 4 REVIEW_*.md y directorios ocultos/.git
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "REVIEW.md").write_text("# ignored", encoding="utf-8")
    plans = tmp_path / "doc" / "06-backlog" / "plans"
    plans.mkdir(parents=True)
    (plans / "REVIEW_algo.md").write_text("# Fase 4", encoding="utf-8")

    found = [p.relative_to(tmp_path).as_posix() for p in dt.find_review_files(tmp_path)]
    assert found == ["REVIEW.md", "services/auth/REVIEW.md"]

    report = dt.check_reviews(tmp_path)
    assert list(report.keys()) == ["services/auth/REVIEW.md"]
    assert dt.main(["check", "--repo", str(tmp_path)]) == 1

    (mod / "REVIEW.md").write_text(VALID_REVIEW_MD, encoding="utf-8")
    assert dt.check_reviews(tmp_path) == {}
    assert dt.main(["check", "--repo", str(tmp_path)]) == 0


def test_check_reviews_detects_missing_template_in_aecb_layout(tmp_path: Path) -> None:
    (tmp_path / "aecb-cc" / "project-template").mkdir(parents=True)
    report = dt.check_reviews(tmp_path)
    assert "aecb-cc/project-template/REVIEW.md" in report


def test_workspace_audit_detects_invalid_module_review_md(tmp_path: Path) -> None:
    mod = tmp_path / "pkg"
    mod.mkdir()
    (mod / "REVIEW.md").write_text("## Bloqueantes\n\nSolo uno.\n", encoding="utf-8")
    issues = wa.audit_review_docs(tmp_path)
    assert any("pkg/REVIEW.md" in item for item in issues)
    assert wa.main(["--root", str(tmp_path), "--skip-sonar", "--skip-security"]) == 1

    (mod / "REVIEW.md").write_text(VALID_REVIEW_MD, encoding="utf-8")
    assert wa.audit_review_docs(tmp_path) == []
    assert wa.main(["--root", str(tmp_path), "--skip-sonar", "--skip-security"]) == 0


def test_doc_templates_check_dir_skips_readme_and_checks_github(tmp_path: Path) -> None:
    tpl_dir = tmp_path / "tpl"
    tpl_dir.mkdir()
    (tpl_dir / "README.md").write_text("# Ignorado\n", encoding="utf-8")
    assert dt.check_dir(tpl_dir) == {}
    gh = tmp_path / ".github" / "ISSUE_TEMPLATE"
    gh.mkdir(parents=True)
    (gh / "bug.md").write_text("## Motivación\nx\n", encoding="utf-8")
    assert ".github/ISSUE_TEMPLATE/bug.md" in dt.check_github(tmp_path)


def test_install_py_copies_and_preserves_review_md(tmp_path: Path) -> None:
    fake_repo = tmp_path / "aecb"
    (fake_repo / "scripts" / "py").mkdir(parents=True)
    for mod in ("sync_harness.py", "install_manifest.py"):
        (fake_repo / "scripts" / "py" / mod).write_text("import sys; sys.exit(0)\n", encoding="utf-8")
    shutil.copytree(REPO_ROOT / "aecb-cc" / "project-template", fake_repo / "aecb-cc" / "project-template")
    shutil.copy2(REPO_ROOT / "install.py", fake_repo / "install.py")
    shutil.copy2(REPO_ROOT / "harnesses.json", fake_repo / "harnesses.json")
    for mod in ("harness_registry.py", "aecb_python.py"):
        shutil.copy2(REPO_ROOT / "scripts" / "py" / mod, fake_repo / "scripts" / "py" / mod)

    dest = tmp_path / "proj"
    env = dict(os.environ, AECB_NO_PLUGIN="1")
    proc = subprocess.run([sys.executable, str(fake_repo / "install.py"), "aecb-cc", str(dest)], env=env, check=False)
    assert proc.returncode == 0
    assert (dest / "REVIEW.md").is_file()

    (dest / "REVIEW.md").write_text(VALID_REVIEW_MD + "\n<!-- custom -->\n", encoding="utf-8")
    proc2 = subprocess.run([sys.executable, str(fake_repo / "install.py"), "aecb-cc", str(dest)], env=env, check=False)
    assert proc2.returncode == 0
    assert "<!-- custom -->" in (dest / "REVIEW.md").read_text(encoding="utf-8")
