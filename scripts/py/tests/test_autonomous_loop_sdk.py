"""Tests herméticos de integración SDK/auto en autonomous_loop.py y task_graph.py (Issue #273)."""

from __future__ import annotations

import builtins
import json
from pathlib import Path
import sys
from typing import Any, List

import pytest

_PY_DIR = Path(__file__).resolve().parents[1]
_TESTS_DIR = Path(__file__).resolve().parent
for _p in (str(_PY_DIR), str(_TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import agy_sdk_fakes as fakes  # noqa: E402
import autonomous_loop as al  # noqa: E402
import feature_list as fl  # noqa: E402
import task_graph as tg  # noqa: E402


class _LoopFakeAgent(fakes.FakeAgent):
    prompts: List[str] = []

    def __init__(self, config: Any = None) -> None:
        super().__init__(config=config, sandbox_status={"enabled": True})
        self.conversation = fakes.FakeConversation(
            last_turn_usage=fakes.FakeUsage(prompt_tokens=12, completion_tokens=8, total_tokens=20),
            total_usage=fakes.FakeUsage(prompt_tokens=24, completion_tokens=16, total_tokens=40),
            steps=[fakes.DeprecatedStep()],
        )

    def run(self, prompt: str) -> fakes.FakeResponse:
        type(self).prompts.append(prompt)
        return fakes.FakeResponse(
            text="feature ok",
            usage_metadata=fakes.FakeUsage(prompt_tokens=12, completion_tokens=8, total_tokens=20),
        )


def _setup_repo(tmp_path: Path) -> Path:
    (tmp_path / ".git").mkdir()
    fl_path = tmp_path / ".agents" / "feature_list.json"
    fl.init_list(fl_path, "epic-sdk-loop")
    fl.add_feature(fl_path, "F-1", "Feature SDK", ["pasa"], [sys.executable, "-c", "print('ok')"])
    return fl_path


def test_autonomous_loop_runner_agy_sdk_writes_usage_to_progress(tmp_path: Path) -> None:
    _setup_repo(tmp_path)
    _LoopFakeAgent.prompts = []
    sdk = fakes.build_fake_sdk("0.1.24")
    sdk.Agent = _LoopFakeAgent

    cfg = al.LoopConfig(max_iters=2, run_init_first=False, runner="agy-sdk", sdk=sdk)
    res = al.run_loop(tmp_path, cfg, environ={"AECB_BUDGET": "0"})

    assert res.stop_reason == al.STOP_ALL_PASSED
    assert res.runner_used == "agy-sdk"
    assert res.last_turn_usage is not None and res.last_turn_usage["total_tokens"] == 20
    assert res.total_usage is not None and res.total_usage["total_tokens"] == 40
    assert _LoopFakeAgent.prompts and "elapsed_s=" in _LoopFakeAgent.prompts[0]
    progress = (tmp_path / ".agents" / "progress.md").read_text(encoding="utf-8")
    assert "total_usage=" in progress
    assert "last_turn_usage=" in progress


def test_autonomous_loop_runner_auto_degrades_without_sdk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _setup_repo(tmp_path)
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name.startswith("google.antigravity"):
            raise ImportError("no sdk installed")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    monkeypatch.delitem(sys.modules, "google.antigravity", raising=False)

    res = al.run_loop(tmp_path, al.LoopConfig(max_iters=2, run_init_first=False, runner="auto"))
    assert res.stop_reason == al.STOP_ALL_PASSED
    assert res.runner_used == "cli"


def test_autonomous_loop_reads_runner_from_config(tmp_path: Path) -> None:
    _setup_repo(tmp_path)
    (tmp_path / ".governance").mkdir()
    (tmp_path / ".governance" / "aecb.json").write_text(
        json.dumps({"autonomous_loop": {"runner": "auto"}}), encoding="utf-8",
    )
    sdk = fakes.build_fake_sdk("0.1.24")
    sdk.Agent = _LoopFakeAgent
    res = al.run_loop(tmp_path, al.LoopConfig(max_iters=2, run_init_first=False, sdk=sdk))
    assert res.runner_used == "agy-sdk"


def test_task_graph_verify_supports_runner_agy_sdk(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    sdk = fakes.build_fake_sdk("0.1.24")
    sdk.Agent = _LoopFakeAgent
    g_path = tmp_path / ".agents" / "task_graph.json"
    tg.save(
        g_path,
        tg.TaskGraph(
            version=1,
            nodes=(tg.TaskNode(id="N1", verify_cmd=(sys.executable, "-c", "print('ok')")),),
        ),
    )
    res = tg.verify_node(g_path, "N1", tmp_path, runner="agy-sdk", sdk=sdk)
    assert res.passed is True
    assert tg.main(["verify", "--repo", str(tmp_path), "--id", "N1", "--runner", "cli"]) == 0
