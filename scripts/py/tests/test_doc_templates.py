"""Tests de la plantilla base y sus puntos de extensión (doc_templates.py, #92)."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import doc_templates as dt  # noqa: E402
import consumer_refs  # noqa: E402
from new_lifecycle_task import scaffold_lifecycle_task  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
TEMPLATES = REPO_ROOT / "doc" / "00-governance" / "templates"
ECC_TEMPLATES = REPO_ROOT / "aecb-cc" / "templates" / "lifecycle"
# Nombres de proyectos consumidores que no pueden aparecer en las plantillas del plugin (CA-03).
# La lista la declara el repo en consumer_refs (.governance/aecb.json); el plugin no la conoce.
FORBIDDEN = tuple(t.lower() for t in consumer_refs.declared_terms(REPO_ROOT))


def test_plugin_templates_follow_base():
    assert dt.check_dir(TEMPLATES) == {}


def test_mirrored_templates_follow_base():
    assert dt.check_dir(ECC_TEMPLATES) == {}


def test_plugin_templates_are_project_agnostic():
    for path in TEMPLATES.rglob("*.md"):
        text = path.read_text(encoding="utf-8").lower()
        assert not [w for w in FORBIDDEN if w in text], path.name


def test_check_reports_missing_and_misordered_sections():
    base = (TEMPLATES / dt.BASE_TEMPLATE).read_text(encoding="utf-8")
    assert dt.check_template(base) == []
    broken = base.replace("## 5. Preguntas abiertas", "## 5. Otra cosa")
    assert any("Preguntas abiertas" in p for p in dt.check_template(broken))
    swapped = base.replace("## 0. Estado actual", "## 0. Contexto y objetivos").replace(
        "## 1. Contexto y objetivos", "## 1. Estado actual")
    assert dt.check_template(swapped)
    assert any("marcador" in p for p in dt.check_template(base.replace(dt.EXTENSION_MARKER, "")))


def _consumer(tmp_path: Path, extensions: dict) -> Path:
    (tmp_path / ".governance").mkdir()
    (tmp_path / ".governance" / "docs-map.json").write_text(
        json.dumps({"schema_version": 2, dt.EXTENSIONS_KEY: extensions}), encoding="utf-8")
    ext = tmp_path / "ext"
    ext.mkdir()
    (ext / "impact.md").write_text("## Matriz propia\n\nfila", encoding="utf-8")
    (ext / "common.md").write_text("## Común\n\nsiempre", encoding="utf-8")
    return tmp_path


def test_apply_extensions_inserts_declared_sections(tmp_path):
    root = _consumer(tmp_path, {"REQ": ["ext/impact.md"], "*": ["ext/common.md"]})
    text = f"## 1. Contexto\n\n{dt.EXTENSION_MARKER}\n\n## 2. Criterios de aceptación\n"
    req = dt.apply_extensions(text, "REQ", root)
    assert "## Matriz propia" in req and "## Común" in req and dt.EXTENSION_MARKER not in req
    assert req.index("## Común") < req.index("## 2. Criterios")
    plan = dt.apply_extensions(text, "PLAN", root)
    assert "## Matriz propia" not in plan and "## Común" in plan


def test_apply_extensions_ignores_paths_outside_repo(tmp_path):
    (tmp_path / "repo").mkdir()
    root = _consumer(tmp_path / "repo", {"REQ": ["../secret.md"]})
    (tmp_path / "secret.md").write_text("## Fuera", encoding="utf-8")
    out = dt.apply_extensions(f"a\n{dt.EXTENSION_MARKER}\nb", "REQ", root)
    assert "Fuera" not in out


def test_apply_extensions_without_docs_map_removes_marker(tmp_path):
    assert dt.apply_extensions(f"a\n\n{dt.EXTENSION_MARKER}\n\nb", "REQ", tmp_path) == "a\n\nb"


def test_find_template_falls_back_to_plugin(tmp_path):
    found = dt.find_template("01_TOMA_REQUISITOS_E_IMPACTO.md", tmp_path / "missing")
    assert found is not None and found.is_file()
    assert dt.find_template("NO_EXISTE.md", tmp_path) is None


def test_scaffold_uses_plugin_templates_and_extensions(tmp_path):
    """CA-01 y CA-02: un repo sin plantillas propias recibe la base y su extensión."""
    root = _consumer(tmp_path, {"REQ": ["ext/impact.md"]})
    created = scaffold_lifecycle_task("feat/demo/x", root, phase="REQ")
    req = next(p for p in created if p.name.startswith("REQ_"))
    text = req.read_text(encoding="utf-8")
    titles = dt.section_titles(text)
    assert titles[0] == "Estado actual"
    assert "Matriz propia" in titles
    assert "feat/demo/x" in text and dt.EXTENSION_MARKER not in text


def test_cli_check(tmp_path, capsys):
    assert dt.main(["check", str(TEMPLATES)]) == 0
    (tmp_path / "MAL.md").write_text("# nada", encoding="utf-8")
    assert dt.main(["check", str(tmp_path)]) == 1
    assert "MAL.md" in capsys.readouterr().out


def test_dafo_templates_and_plan_section(tmp_path):
    """Las plantillas DAFO y la sección DAFO en PLAN cumplen TEMPLATE_BASE y se instancian."""
    for name in ("TEMPLATE_DAFO_PROYECTO.md", "TEMPLATE_DAFO_PLAN.md"):
        assert (TEMPLATES / name).is_file(), name
        assert (Path(__file__).resolve().parents[3] / "aecb-factory" / "templates" / "lifecycle" / name).is_file(), name
        assert dt.check_template((TEMPLATES / name).read_text(encoding="utf-8")) == []

    plan_tmpl = (TEMPLATES / "02_PLAN_ACCION_ARQUITECTURA.md").read_text(encoding="utf-8")
    assert "Análisis DAFO de la propuesta" in plan_tmpl
    assert dt.check_template(plan_tmpl) == []

    root = _consumer(tmp_path, {"DAFO": ["ext/common.md"], "DAFO_PLAN": ["ext/common.md"]})
    dafo_files = scaffold_lifecycle_task("feat/demo/x", root, phase="DAFO")
    dafo_plan_files = scaffold_lifecycle_task("feat/demo/x", root, phase="DAFO_PLAN")
    assert dafo_files and dafo_files[0].name.startswith("DAFO_")
    assert dafo_plan_files and dafo_plan_files[0].name.startswith("DAFO_PLAN_")
    assert "## Común" in dafo_files[0].read_text(encoding="utf-8")
    assert dt.EXTENSION_MARKER not in dafo_plan_files[0].read_text(encoding="utf-8")


def test_design_md_template_and_validator(tmp_path):
    tmpl_rel = Path("design") / "DESIGN.md.tmpl"
    assert (TEMPLATES / tmpl_rel).is_file()
    assert (Path(__file__).resolve().parents[3] / "aecb-factory" / "templates" / "lifecycle" / tmpl_rel).is_file()
    tmpl_text = (TEMPLATES / tmpl_rel).read_text(encoding="utf-8").lower()
    assert not [w for w in FORBIDDEN if w in tmpl_text]

    valid_es = (
        "# DESIGN.md\n\n"
        "## 1. Identidad\nSistema editorial limpio.\n\n"
        "## 2. Colores\nFondo `#ffffff`, texto `#111111`.\n\n"
        "## 3. Tipografía\nInter 1rem base.\n\n"
        "## 4. Layout y Breakpoints\nRejilla fluida xs a xl.\n\n"
        "## 5. Accesibilidad\nContraste WCAG 2.2 AA >= 4.5:1.\n\n"
        "## 6. Componentes\nBotón primario, tarjeta, estado vacío.\n"
    )
    valid_en = (
        "# Design System\n\n"
        "## Overview\nProduct visual overview.\n\n"
        "## Palette\nPrimary `#112233`.\n\n"
        "## Typography\nSans 1rem.\n\n"
        "## Spacing\n4px grid.\n\n"
        "## Accessibility\nWCAG 2.2 AA.\n\n"
        "## Components\nButtons and inputs.\n"
    )
    assert dt.check_design_md(valid_es) == []
    assert dt.check_design_md(valid_en) == []
    assert dt.check_design_md("") != []
    assert dt.check_design_md("# DESIGN.md\n\n## Identidad\nSolo uno.\n") != []
    assert dt.check_design_md(valid_es.replace("Inter 1rem base.", "")) != []
    assert dt.check_design_md(valid_es + "\nToken: lin_api_1234567890abcdef\n") != []
    assert dt.check_design_md(valid_es + "\nKey: -----BEGIN PRIVATE KEY-----\n") != []

    assert dt.check_design_system(tmp_path) == {}
    (tmp_path / "DESIGN.md").write_text("# DESIGN.md\n\n## Identidad\nIncompleto.\n", encoding="utf-8")
    assert "DESIGN.md" in dt.check_design_system(tmp_path)

    gov = tmp_path / ".governance"
    gov.mkdir()
    (gov / "docs-map.json").write_text(
        json.dumps({"schema_version": 2, "paths": {"design_system": "doc/CUSTOM_DESIGN.md"}}),
        encoding="utf-8",
    )
    custom = tmp_path / "doc" / "CUSTOM_DESIGN.md"
    custom.parent.mkdir(parents=True)
    custom.write_text(valid_es, encoding="utf-8")
    assert dt.check_design_system(tmp_path) == {}
