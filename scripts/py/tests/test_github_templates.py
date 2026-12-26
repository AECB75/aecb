#!/usr/bin/env python3
"""Pruebas de plantillas de GitHub Issues y Pull Request (.github/) — GH #59."""

from __future__ import annotations

from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[3]
_SCRIPTS_DIR = REPO_ROOT / "scripts" / "py"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import supply_chain_audit  # noqa: E402

GITHUB_DIR = REPO_ROOT / ".github"
ISSUE_TEMPLATE_DIR = GITHUB_DIR / "ISSUE_TEMPLATE"
PR_TEMPLATE = GITHUB_DIR / "pull_request_template.md"
RELEASE_WORKFLOW = GITHUB_DIR / "workflows" / "release.yml"


def test_issue_templates_exist_and_have_frontmatter() -> None:
    expected = ("feature_request.md", "bug_report.md", "chore_refactor.md")
    for name in expected:
        path = ISSUE_TEMPLATE_DIR / name
        assert path.is_file(), f"Falta plantilla de issue: {path}"
        text = path.read_text(encoding="utf-8")
        assert text.startswith("---\n"), f"{name} debe iniciar con YAML frontmatter"
        assert "name:" in text and "about:" in text and "labels:" in text
        assert "harness:both" in text
        assert "claude" in text


def test_pull_request_template_has_development_and_parity_checklist() -> None:
    assert PR_TEMPLATE.is_file(), "Falta .github/pull_request_template.md"
    text = PR_TEMPLATE.read_text(encoding="utf-8")
    assert "## 2. Issues" in text
    assert "Closes #" in text
    assert "antigravity ↔ claude" in text
    assert "sync_harness.py --check" in text
    assert "audit_plugin_parity.py" in text
    assert "ci_local.py run" in text


def test_project_auto_sync_workflow_exists_and_handles_projects_and_labels() -> None:
    """Verifica la plantilla opcional de Actions project-auto-sync.yml (GH #62; apagada por defecto, #105)."""
    wf_path = GITHUB_DIR.parent / "templates" / "github-actions" / "project-auto-sync.yml"
    assert wf_path.is_file(), f"Falta workflow de sincronización: {wf_path}"
    text = wf_path.read_text(encoding="utf-8")

    # 1. Eventos soportados: issues y pull_request
    assert "issues:" in text
    assert "pull_request:" in text

    # 2. Sincronización con los Projects v2 configurados (vars.GH_PROJECTS), sin números ni nombres
    #    de tableros fijos en el plugin (#149: el plugin no conoce los proyectos del consumidor).
    assert "vars.GH_PROJECTS" in text
    assert 'gh project item-add "$pnum"' in text
    assert "Team Planning" not in text
    assert "gh project item-add 1" not in text

    # 3. Auto-etiquetado por prefijo [type]-[projects]
    assert "harness:both" in text
    assert "area:scripts" in text
    assert "area:infra" in text
    assert 'LABELS+=("type:${BASH_REMATCH[1]}")' in text
    assert "enhancement" not in text

    # 4. El estado de los tableros (Review/Done) lo lleva gh_projects_sync.py en local ($0, #149):
    #    la plantilla lo indica y no lo duplica (tests en test_gh_projects_sync.py).
    assert "gh_projects_sync.py" in text

    # 5. Endurecimiento: mínimos privilegios a nivel de workflow, sin enmascarar errores y parseo seguro.
    before_jobs = text.split("\njobs:\n", 1)[0]
    assert "permissions:\n  contents: read\n" in before_jobs
    assert "issues: write" not in before_jobs
    assert "pull-requests: write" not in before_jobs
    assert "    permissions:\n      contents: read\n      pull-requests: write\n" in text
    assert "REPO: ${{ github.repository }}" in text
    assert '--repo "$REPO"' in text
    assert "|| true" not in text
    assert "2>/dev/null ||" not in text
    assert "${PROJECTS//,/ }" not in text
    assert "IFS=',' read -r -a PROJECT_IDS <<< \"$PROJECTS\"" in text
    assert "^[0-9]+$" in text
    assert supply_chain_audit.workflow_findings("templates/github-actions/project-auto-sync.yml", text) == []


def test_release_workflow_passes_supply_chain_audit_and_is_not_template() -> None:
    """Verifica .github/workflows/release.yml: SHA pins, permisos mínimos, sin marcador aecb-template."""
    assert RELEASE_WORKFLOW.is_file(), f"Falta workflow de release: {RELEASE_WORKFLOW}"
    text = RELEASE_WORKFLOW.read_text(encoding="utf-8")

    assert "# aecb-template:" not in text
    assert "tags:\n      - 'v*'" in text
    assert "permissions:\n  contents: read\n" in text.split("\njobs:\n", 1)[0]
    assert "python -m build" in text
    assert "SHA256SUMS.txt" in text
    assert "actions/attest-build-provenance@" in text
    assert "gh release create" in text
    assert "id-token: write" in text
    assert "attestations: write" in text
    assert supply_chain_audit.workflow_findings(".github/workflows/release.yml", text) == []

