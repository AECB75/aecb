#!/usr/bin/env python3
"""Pruebas unitarias de workflow_patterns.py (Issue #258: CA-01)."""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import agent_runner as ar  # noqa: E402
import sync_harness as sh  # noqa: E402
import task_graph as tg  # noqa: E402
import workflow_patterns as wp  # noqa: E402

EXPECTED_PATTERNS = (
    "classify-and-act",
    "fan-out-and-synthesize",
    "adversarial-verification",
    "generate-and-filter",
    "tournament",
    "loop-until-done",
)


def test_mirrored_and_all_six_patterns_registered() -> None:
    assert (Path(__file__).resolve().parents[3] / "aecb-factory" / "scripts" / "py" / "workflow_patterns.py").is_file()
    assert wp.VALID_PATTERNS == EXPECTED_PATTERNS
    assert tuple(spec.name for spec in wp.list_patterns()) == EXPECTED_PATTERNS


def test_normalize_pattern_aliases_and_invalid() -> None:
    assert wp.normalize_pattern_name("adversarial verification") == "adversarial-verification"
    assert wp.normalize_pattern_name("loop until done") == "loop-until-done"
    assert wp.normalize_pattern_name("FAN_OUT_AND_SYNTHESIZE") == "fan-out-and-synthesize"
    with pytest.raises(ValueError, match="desconocido"):
        wp.normalize_pattern_name("nonexistent-pattern")


@pytest.mark.parametrize("pattern", EXPECTED_PATTERNS)
def test_build_and_validate_every_pattern_dag_and_source(pattern: str, tmp_path: Path) -> None:
    raw = wp.build_pattern_graph(
        pattern,
        feature_id="FEAT-258",
        count=4,
        max_iters=3,
        token_budget=6000,
        verify_cmd=(sys.executable, "-c", "print('ok')"),
    )
    source = wp.build_workflow_source(pattern, feature_id="FEAT-258")
    assert ar.validate_workflow_source(source) == []
    assert wp.validate_pattern_workflow(pattern, raw, source=source) == []

    g_path = tmp_path / ".agents" / "task_graph.json"
    g_path.parent.mkdir(parents=True, exist_ok=True)
    import json

    g_path.write_text(json.dumps(raw), encoding="utf-8")
    loaded = tg.load(g_path)
    assert loaded is not None
    assert loaded.pattern == pattern
    assert loaded.token_budget == 6000
    order = tg.topological_order(loaded)
    assert len(order) == len(loaded.nodes)
    assert sum(n.estimated_tokens for n in loaded.nodes) <= 6000


def test_validate_pattern_workflow_catches_cycles_budget_and_bad_source() -> None:
    bad_graph = {
        "version": 1,
        "pattern": "tournament",
        "token_budget": 100,
        "nodes": [
            {"id": "a", "depends_on": ["b"], "estimated_tokens": 80},
            {"id": "b", "depends_on": ["a"], "estimated_tokens": 80},
        ],
    }
    bad_source = "@workflows.define\ndef wf(x):\n    print(x)\n"
    issues = wp.validate_pattern_workflow("tournament", bad_graph, source=bad_source)
    assert any("ciclo" in msg.lower() or "Ciclo" in msg for msg in issues)
    assert any("token_budget" in msg for msg in issues)
    assert any("print" in msg for msg in issues)


def test_tournament_and_loop_shapes_and_insufficient_budget() -> None:
    tourn = wp.build_pattern_graph("tournament", count=3, token_budget=500)
    ids = [n["id"] for n in tourn["nodes"]]
    assert "candidate-1" in ids and "candidate-3" in ids and "champion" in ids
    assert any(nid.startswith("match-") for nid in ids)

    loop = wp.build_pattern_graph("loop-until-done", max_iters=2, token_budget=400)
    loop_ids = [n["id"] for n in loop["nodes"]]
    assert loop_ids == ["iter-1", "check-1", "iter-2", "check-2", "done-gate"]

    with pytest.raises(ValueError, match="token_budget"):
        wp.build_pattern_graph("fan-out-and-synthesize", count=4, token_budget=2)


def test_skill_docs_and_references_cover_all_six_patterns() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    skill_md = (repo_root / "skills" / "dynamic-workflow-mode" / "SKILL.md").read_text(encoding="utf-8")
    refs_md = (repo_root / "skills" / "dynamic-workflow-mode" / "references" / "patterns.md").read_text(encoding="utf-8")
    assert len(skill_md.splitlines()) <= 250
    for pattern in EXPECTED_PATTERNS:
        assert pattern in skill_md
        assert pattern in refs_md
    assert "## Gotchas" in skill_md
