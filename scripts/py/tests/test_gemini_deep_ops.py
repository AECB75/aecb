"""
Tests unitarios de gemini_deep_ops: heurística y modelo local, sin API de pago.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Añadir ruta para importar scripts/py
SCRIPTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))

import gemini_deep_ops


def test_gemini_deep_ops_cli_status():
    status = gemini_deep_ops.get_ops_status()
    assert set(status) == {"local_llm"}
    assert isinstance(status["local_llm"], bool)
    assert gemini_deep_ops.main(["status"]) == 0


def test_gemini_deep_ops_analyze_log_mock(tmp_path):
    sample_log = tmp_path / "sample.log"
    sample_log.write_text(
        "2026-11-20 18:00:00 [ERROR] OutOfMemoryError in Cluster Service: Heap exhausted at 99.8%\n"
        "2026-11-20 18:00:01 [FATAL] Process terminated with exit code 137 (OOMKilled)",
        encoding="utf-8",
    )

    report = gemini_deep_ops.analyze_log(
        log_path=sample_log,
        mock=True,
    )
    assert report.is_success is True
    assert "OutOfMemoryError" in report.summary
    assert report.severity == "CRITICAL"
    assert len(report.recommendations) > 0


def test_skill_gemini_deep_ops_frontmatter():
    repo_root = SCRIPTS_DIR.parent.parent
    skill_file = repo_root / "skills" / "gemini-deep-ops" / "SKILL.md"
    assert skill_file.is_file()

    content = skill_file.read_text(encoding="utf-8")
    assert content.startswith("---")
    # Buscar descripción
    import re
    match = re.search(r'^description:\s*(.+)$', content, re.MULTILINE)
    assert match is not None
    desc = match.group(1).strip().strip('"\'')
    assert len(desc) <= 140
