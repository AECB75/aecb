#!/usr/bin/env python3
"""Pruebas TDD de task_graph.py (Bloque D: RF-13, CA-08)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import task_graph as tg  # noqa: E402

AGENTS_DIR = ".agents"
GRAPH_NAME = "task_graph.json"
K_NODES = "nodes"
K_ID = "id"
K_DEPS = "depends_on"
K_CMD = "verify_cmd"


def _write_graph(root: Path, payload: dict) -> Path:
    path = root / AGENTS_DIR / GRAPH_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_cycle_detected_fails_validate_ca08(tmp_path: Path, capsys) -> None:
    (tmp_path / ".git").mkdir()
    path = _write_graph(
        tmp_path,
        {
            "version": 1,
            K_NODES: [
                {K_ID: "A", K_DEPS: ["B"]},
                {K_ID: "B", K_DEPS: ["A"]},
            ],
        },
    )
    loaded = tg.load(path)
    assert loaded is not None
    with pytest.raises(tg.TaskGraphError):
        tg.topological_order(loaded)

    rc = tg.main(["validate", "--repo", str(tmp_path), "--json"])
    assert rc == 1
    out = json.loads(capsys.readouterr().out)
    assert out["valid"] is False
    assert "Ciclo" in out["error"]


def test_malformed_json_unknown_dep_and_path_traversal(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    bad_path = tmp_path / AGENTS_DIR / GRAPH_NAME
    bad_path.parent.mkdir(parents=True, exist_ok=True)
    bad_path.write_text("{corrupt json", encoding="utf-8")
    assert tg.main(["validate", "--repo", str(tmp_path)]) == 1

    unknown_path = _write_graph(
        tmp_path,
        {"version": 1, K_NODES: [{K_ID: "A", K_DEPS: ["MISSING"]}]},
    )
    loaded = tg.load(unknown_path)
    assert loaded is not None
    with pytest.raises(tg.TaskGraphError):
        tg.topological_order(loaded)

    with pytest.raises(tg.TaskGraphError):
        tg.resolve_path(tmp_path, Path("../outside.json"))


def test_diamond_dag_order_ready_verify_and_fan_in(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    pass_cmd = [sys.executable, "-c", "print('ok')"]
    graph = tg.TaskGraph(
        version=1,
        nodes=(
            tg.TaskNode(id="D", depends_on=("B", "C"), verify_cmd=tuple(pass_cmd)),
            tg.TaskNode(id="B", depends_on=("A",), verify_cmd=tuple(pass_cmd)),
            tg.TaskNode(id="C", depends_on=("A",), verify_cmd=tuple(pass_cmd)),
            tg.TaskNode(id="A", verify_cmd=tuple(pass_cmd)),
        ),
    )
    g_path = tmp_path / AGENTS_DIR / GRAPH_NAME
    tg.save(g_path, graph)

    assert tg.topological_order(graph) == ("A", "B", "C", "D")
    assert [n.id for n in tg.ready_nodes(graph)] == ["A"]

    assert tg.verify_node(g_path, "A", tmp_path).passed is True
    after_a = tg.load(g_path)
    assert after_a is not None
    assert [n.id for n in tg.ready_nodes(after_a)] == ["B", "C"]

    assert tg.verify_node(g_path, "B", tmp_path).passed is True
    assert tg.verify_node(g_path, "C", tmp_path).passed is True
    after_bc = tg.load(g_path)
    assert after_bc is not None
    assert [n.id for n in tg.ready_nodes(after_bc)] == ["D"]

    assert tg.verify_node(g_path, "D", tmp_path).passed is True
    summary = tg.fan_in_summary(tg.load(g_path))  # type: ignore[arg-type]
    assert summary["all_done"] is True
    assert summary["done"] == 4
    assert summary["blocked"] == []


def test_resolve_worktree_map_and_exec_cwd(tmp_path: Path) -> None:
    repo = tmp_path / "myrepo"
    (repo / ".git").mkdir(parents=True)
    agy_wt = tmp_path / "myrepo-antigravity"
    agy_wt.mkdir()
    custom_wt = repo / "subwt"
    custom_wt.mkdir()

    cwd_probe = "import pathlib; print(pathlib.Path.cwd().name)"
    graph = tg.TaskGraph(
        version=1,
        nodes=(
            tg.TaskNode(id="n-agy", agent="agy", verify_cmd=(sys.executable, "-c", cwd_probe)),
            tg.TaskNode(id="n-claude", agent="claude"),
            tg.TaskNode(id="n-explicit", worktree="subwt"),
            tg.TaskNode(id="n-root"),
        ),
    )
    wt_map = tg.resolve_worktree_map(graph, repo, use_git=False)
    assert wt_map["n-agy"] == agy_wt.resolve()
    assert wt_map["n-claude"] == (tmp_path / "myrepo-claude").resolve()
    assert wt_map["n-explicit"] == custom_wt.resolve()
    assert wt_map["n-root"] == repo.resolve()

    g_path = repo / AGENTS_DIR / GRAPH_NAME
    tg.save(g_path, graph)
    res = tg.verify_node(g_path, "n-agy", repo, use_git=False)
    assert res.passed is True
    assert res.evidence == "myrepo-antigravity"


def test_incomplete_deps_secret_redaction_and_security_block(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    secret_cmd = [sys.executable, "-c", "import sys; print('ghp_' + 'a1b2c3d4e5' * 4); sys.exit(1)"]
    graph = tg.TaskGraph(
        version=1,
        nodes=(
            tg.TaskNode(id="A", verify_cmd=tuple(secret_cmd)),
            tg.TaskNode(id="B", depends_on=("A",), verify_cmd=(sys.executable, "-c", "print('b')")),
            tg.TaskNode(id="BAD", verify_cmd=("rm", "-rf", "/")),
        ),
    )
    g_path = tmp_path / AGENTS_DIR / GRAPH_NAME
    tg.save(g_path, graph)

    with pytest.raises(tg.TaskGraphError):
        tg.verify_node(g_path, "B", tmp_path)

    res_fail = tg.verify_node(g_path, "A", tmp_path)
    assert res_fail.passed is False
    assert "ghp_" not in res_fail.evidence

    summary = tg.fan_in_summary(tg.load(g_path))  # type: ignore[arg-type]
    assert summary["failed"] == 1
    assert summary["blocked"] == ["B"]

    with pytest.raises(tg.TaskGraphError):
        tg.verify_node(g_path, "BAD", tmp_path)


def test_cli_order_ready_verify_status(tmp_path: Path, capsys) -> None:
    (tmp_path / ".git").mkdir()
    g_path = tmp_path / AGENTS_DIR / GRAPH_NAME
    tg.save(
        g_path,
        tg.TaskGraph(
            version=1,
            nodes=(
                tg.TaskNode(id="T1", verify_cmd=(sys.executable, "-c", "print('t1')")),
                tg.TaskNode(id="T2", depends_on=("T1",), verify_cmd=(sys.executable, "-c", "print('t2')")),
            ),
        ),
    )
    assert tg.main(["order", "--repo", str(tmp_path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["order"] == ["T1", "T2"]

    assert tg.main(["ready", "--repo", str(tmp_path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ready"][0]["id"] == "T1"

    assert tg.main(["verify", "--repo", str(tmp_path), "--id", "T1", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["passed"] is True

    assert tg.main(["status", "--repo", str(tmp_path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ready"] == ["T2"]
