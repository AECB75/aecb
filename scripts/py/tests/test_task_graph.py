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


def test_token_budget_validate_status_and_legacy_compat(tmp_path: Path, capsys) -> None:
    (tmp_path / ".git").mkdir()
    legacy_path = _write_graph(
        tmp_path,
        {"version": 1, K_NODES: [{K_ID: "L1", K_CMD: [sys.executable, "-c", "print('ok')"]}]},
    )
    legacy = tg.load(legacy_path)
    assert legacy is not None and legacy.token_budget is None
    assert "token_budget" not in legacy.to_dict()
    assert tg.token_budget_status(legacy)["within_budget"] is True

    over_path = _write_graph(
        tmp_path,
        {
            "version": 1,
            "pattern": "fan-out-and-synthesize",
            "token_budget": 100,
            K_NODES: [
                {K_ID: "A", "estimated_tokens": 70},
                {K_ID: "B", "depends_on": ["A"], "estimated_tokens": 60},
            ],
        },
    )
    assert tg.main(["validate", "--repo", str(tmp_path), "--json"]) == 1
    err_out = json.loads(capsys.readouterr().out)
    assert err_out["valid"] is False
    assert "Presupuesto" in err_out["error"]

    # Invalid token_budget types (bool / negative / zero)
    for bad_budget in (0, -5, True, "100"):
        _write_graph(tmp_path, {"version": 1, "token_budget": bad_budget, K_NODES: [{K_ID: "A"}]})
        with pytest.raises(tg.TaskGraphError):
            tg.load(over_path)


def test_cli_plan_generates_and_validates_pattern_graph(tmp_path: Path, capsys) -> None:
    (tmp_path / ".git").mkdir()
    rc = tg.main([
        "plan", "--repo", str(tmp_path), "--pattern", "loop until done",
        "--feature", "F-258", "--max-iters", "2", "--token-budget", "1200",
        "--out", ".agents/task_graph.json", "--json",
    ])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["pattern"] == "loop-until-done"
    assert payload["token_budget"] == 1200
    assert payload["workflow_issues"] == []

    assert tg.main(["validate", "--repo", str(tmp_path), "--json"]) == 0
    val_out = json.loads(capsys.readouterr().out)
    assert val_out["valid"] is True
    assert val_out["token_budget"]["within_budget"] is True
    assert val_out["pattern"] == "loop-until-done"


def test_run_node_with_runner_enforces_token_budget(tmp_path: Path) -> None:
    _TESTS_DIR = Path(__file__).resolve().parent
    if str(_TESTS_DIR) not in sys.path:
        sys.path.insert(0, str(_TESTS_DIR))
    import agy_sdk_fakes as fakes  # noqa: PLC0415

    class _UsageAgent(fakes.FakeAgent):
        def __init__(self, config=None) -> None:
            super().__init__(config=config, sandbox_status={"enabled": True})
            self.conversation = fakes.FakeConversation(
                last_turn_usage=fakes.FakeUsage(prompt_tokens=30, completion_tokens=20, total_tokens=50),
                total_usage=fakes.FakeUsage(prompt_tokens=30, completion_tokens=20, total_tokens=50),
            )

        def run(self, prompt: str) -> fakes.FakeResponse:
            return fakes.FakeResponse(
                text="ok",
                usage_metadata=fakes.FakeUsage(prompt_tokens=30, completion_tokens=20, total_tokens=50),
            )

    (tmp_path / ".git").mkdir()
    sdk = fakes.build_fake_sdk("0.1.24")
    sdk.Agent = _UsageAgent

    # Pre-check blocks when estimated exceeds remaining budget
    big_node = tg.TaskNode(id="BIG", estimated_tokens=80, verify_cmd=(sys.executable, "-c", "print('ok')"))
    with pytest.raises(tg.TokenBudgetExceededError):
        tg.run_node_with_runner(big_node, tmp_path, runner_mode="agy-sdk", sdk=sdk, token_budget=50, tokens_used=0)

    # Post-check detects actual SDK last_turn_usage exceeding budget
    small_node = tg.TaskNode(id="S1", estimated_tokens=20, verify_cmd=(sys.executable, "-c", "print('ok')"))
    with pytest.raises(tg.TokenBudgetExceededError) as exc_info:
        tg.run_node_with_runner(small_node, tmp_path, runner_mode="agy-sdk", sdk=sdk, token_budget=40, tokens_used=0)
    assert exc_info.value.tokens_used == 50

    # verify_node persists failed status and tokens_used on post-run breach
    g_path = tmp_path / AGENTS_DIR / GRAPH_NAME
    tg.save(g_path, tg.TaskGraph(version=1, token_budget=40, nodes=(small_node,)))
    res = tg.verify_node(g_path, "S1", tmp_path, runner="agy-sdk", sdk=sdk)
    assert res.passed is False
    saved = tg.load(g_path)
    assert saved is not None
    assert saved.by_id()["S1"].status == tg.STATUS_FAILED
    assert saved.by_id()["S1"].tokens_used == 50

    # Within budget passes and records tokens_used
    tg.save(g_path, tg.TaskGraph(version=1, token_budget=100, nodes=(small_node,)))
    res_ok = tg.verify_node(g_path, "S1", tmp_path, runner="agy-sdk", sdk=sdk)
    assert res_ok.passed is True
    saved_ok = tg.load(g_path)
    assert saved_ok is not None
    assert saved_ok.by_id()["S1"].tokens_used == 50

