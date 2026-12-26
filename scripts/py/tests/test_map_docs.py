import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from map_docs import (
    DocLink,
    extract_links_from_markdown,
    validate_links,
    generate_report
)

def test_extract_links_from_markdown():
    sample = """# Documentation Index
Check out [Architecture Overview](./architecture.md) and [Guide](../guide.md#section).
Also external link [Google](https://google.com) and mailto [Email](mailto:dev@example.com).
"""
    file_path = Path("/tmp/doc/index.md")
    links = extract_links_from_markdown(file_path, sample)
    targets = [l.target_path for l in links]
    assert "./architecture.md" in targets
    assert "../guide.md#section" in targets
    # External and mailto should be excluded from relative link validation
    assert "https://google.com" not in targets
    assert "mailto:dev@example.com" not in targets

def test_validate_links_detects_broken_and_valid():
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        doc_dir = root / "doc"
        doc_dir.mkdir()

        index_md = doc_dir / "index.md"
        valid_md = doc_dir / "valid.md"
        valid_md.write_text("# Valid target", encoding="utf-8")

        index_md.write_text("""# Index
Link to [Valid](valid.md) and [Broken](broken.md).
""", encoding="utf-8")

        links = validate_links(doc_dir)
        assert len(links) == 2
        valid_link = next(l for l in links if "valid.md" in l.target_path)
        broken_link = next(l for l in links if "broken.md" in l.target_path)

        assert valid_link.is_valid is True
        assert broken_link.is_valid is False

def test_generate_report_formats_cleanly():
    links = [
        DocLink(source_file=Path("doc/index.md"), line_no=5, link_text="Broken", target_path="missing.md", is_valid=False),
        DocLink(source_file=Path("doc/index.md"), line_no=2, link_text="Valid", target_path="ok.md", is_valid=True)
    ]
    broken_count, report_text = generate_report(links)
    assert broken_count == 1
    assert "missing.md" in report_text
    assert "doc/index.md:5" in report_text


def test_backtick_wrapped_link_labels_are_extracted_while_code_examples_ignored():
    """Detecta enlaces reales [`STATUS.md`](STATUS.md) e ignora `[fake](missing.md)` dentro de code spans."""
    sample = """# Índice
- [`STATUS.md`](STATUS.md)
- `[example](missing.md)`
- Placeholder template [REQ](REQ_<id_tarea>.md)
"""
    links = extract_links_from_markdown(Path("doc/INDEX.md"), sample)
    targets = [lnk.target_path for lnk in links]
    assert "STATUS.md" in targets
    assert "missing.md" not in targets
    assert "REQ_<id_tarea>.md" not in targets


def test_cli_check_docs_map_v2_valid_and_missing(tmp_path: Path):
    """Verifica `--check-docs-map` contra repositorios con esquema v2 válido y roto."""
    script_path = Path(__file__).resolve().parent.parent / "map_docs.py"
    gov_dir = tmp_path / ".governance"
    gov_dir.mkdir(parents=True)
    doc_dir = tmp_path / "doc"
    doc_dir.mkdir()
    index_md = doc_dir / "INDEX.md"
    status_md = doc_dir / "STATUS.md"
    status_md.write_text("# Status", encoding="utf-8")
    index_md.write_text("- [`STATUS.md`](STATUS.md)\n", encoding="utf-8")

    (gov_dir / "docs-map.json").write_text(
        json.dumps({"schema_version": 2, "paths": {"doc_root": "doc", "map": "doc/INDEX.md", "status": "doc/STATUS.md"}}),
        encoding="utf-8",
    )

    res_ok = subprocess.run(
        [sys.executable, str(script_path), "--repo-root", str(tmp_path), "--check-docs-map"],
        capture_output=True,
        text=True,
    )
    assert res_ok.returncode == 0

    # Target inexistente en docs-map.json debe fallar
    (gov_dir / "docs-map.json").write_text(
        json.dumps({"schema_version": 2, "paths": {"doc_root": "doc", "status": "doc/MISSING.md"}}),
        encoding="utf-8",
    )
    res_fail = subprocess.run(
        [sys.executable, str(script_path), "--repo-root", str(tmp_path), "--check-docs-map"],
        capture_output=True,
        text=True,
    )
    assert res_fail.returncode == 1
    assert "MISSING.md" in res_fail.stdout


def test_cli_default_run_detects_broken_link_in_root_readme(tmp_path: Path):
    """En ejecución por defecto detecta enlaces rotos en README.md raíz."""
    script_path = Path(__file__).resolve().parent.parent / "map_docs.py"
    doc_dir = tmp_path / "doc"
    doc_dir.mkdir()
    (doc_dir / "INDEX.md").write_text("# Index\n", encoding="utf-8")
    (tmp_path / "README.md").write_text(
        "# Root\nSee [Broken](doc/nonexistent.md)\n",
        encoding="utf-8",
    )

    res = subprocess.run(
        [sys.executable, str(script_path), "--repo-root", str(tmp_path)],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 1
    assert "README.md:2" in res.stdout
    assert "doc/nonexistent.md" in res.stdout


def test_cli_default_run_detects_broken_links_in_plugin_readmes(tmp_path: Path):
    """En ejecución por defecto detecta enlaces rotos en aecb-*/README.md y aecb-*/hooks/README.md."""
    script_path = Path(__file__).resolve().parent.parent / "map_docs.py"
    doc_dir = tmp_path / "doc"
    doc_dir.mkdir()
    (doc_dir / "INDEX.md").write_text("# Index\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# Root\n- [Index](doc/INDEX.md)\n", encoding="utf-8")

    plugin_dir = tmp_path / "aecb-cc"
    hooks_dir = plugin_dir / "hooks"
    hooks_dir.mkdir(parents=True)
    (plugin_dir / "README.md").write_text(
        "# Plugin\n- [Missing Plugin Guide](missing-plugin.md)\n",
        encoding="utf-8",
    )
    (hooks_dir / "README.md").write_text(
        "# Hooks\n- [Missing Hook](missing-hook.md)\n",
        encoding="utf-8",
    )

    res_fail = subprocess.run(
        [sys.executable, str(script_path), "--repo-root", str(tmp_path)],
        capture_output=True,
        text=True,
    )
    assert res_fail.returncode == 1
    assert "aecb-cc/README.md:2" in res_fail.stdout
    assert "missing-plugin.md" in res_fail.stdout
    assert "aecb-cc/hooks/README.md:2" in res_fail.stdout
    assert "missing-hook.md" in res_fail.stdout

    # Al corregir ambos enlaces debe pasar en verde
    (plugin_dir / "README.md").write_text("# Plugin\n- [Index](../doc/INDEX.md)\n", encoding="utf-8")
    (hooks_dir / "README.md").write_text("# Hooks\n- [Plugin](../README.md)\n", encoding="utf-8")
    res_ok = subprocess.run(
        [sys.executable, str(script_path), "--repo-root", str(tmp_path)],
        capture_output=True,
        text=True,
    )
    assert res_ok.returncode == 0


def test_cli_explicit_doc_root_preserves_isolated_scan(tmp_path: Path):
    """Pasar --doc-root explícitamente mantiene el escaneo aislado sin incluir README.md raíz."""
    script_path = Path(__file__).resolve().parent.parent / "map_docs.py"
    doc_dir = tmp_path / "doc"
    doc_dir.mkdir()
    (doc_dir / "INDEX.md").write_text("# Index\n", encoding="utf-8")
    (tmp_path / "README.md").write_text(
        "# Root\nSee [Broken](doc/nonexistent.md)\n",
        encoding="utf-8",
    )

    res = subprocess.run(
        [sys.executable, str(script_path), "--repo-root", str(tmp_path), "--doc-root", str(doc_dir)],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0


