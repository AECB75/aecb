"""Tests herméticos para scripts/py/agent_runner.py (Issue #273)."""

from __future__ import annotations

import builtins
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

_PY_DIR = Path(__file__).resolve().parents[1]
_TESTS_DIR = Path(__file__).resolve().parent
for _p in (str(_PY_DIR), str(_TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import agent_runner as ar  # noqa: E402
import agy_sdk_fakes as fakes  # noqa: E402
import bookmarks  # noqa: E402


class _RunnableFakeAgent(fakes.FakeAgent):
    def __init__(self, config: Any = None) -> None:
        super().__init__(config=config, sandbox_status={"available": True, "enabled": True})
        self.prompts: list[str] = []
        self.conversation = fakes.FakeConversation(
            last_turn_usage=fakes.FakeUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
            total_usage=fakes.FakeUsage(prompt_tokens=20, completion_tokens=12, total_tokens=32),
            trajectory_usages=[fakes.FakeUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15)],
            steps=[fakes.DeprecatedStep()],
        )

    def run(self, prompt: str) -> fakes.FakeResponse:
        self.prompts.append(prompt)
        return fakes.FakeResponse(
            text=f"ok:{prompt}",
            usage_metadata=fakes.FakeUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
        )


def test_agy_sdk_runner_security_usage_and_persistence(tmp_path: Path) -> None:
    sdk = fakes.build_fake_sdk("0.1.24")
    created_agents: list[_RunnableFakeAgent] = []

    def _make_agent(cfg: Any) -> _RunnableFakeAgent:
        ag = _RunnableFakeAgent(cfg)
        created_agents.append(ag)
        return ag

    sdk.Agent = _make_agent
    opts = ar.RunnerOptions(
        repo_root=tmp_path,
        model="gemma4:12b",
        persist_session=True,
        conversation_id="c" * 32,
        sdk=sdk,
    )
    runner = ar.AgySdkRunner(opts)
    res = runner.run_turn("hola mundo")

    assert res.backend == ar.BACKEND_AGY_SDK
    assert res.returncode == 0
    assert res.output == "ok:hola mundo"
    assert res.session_id == "c" * 32
    assert res.sandbox_status["enabled"] is True
    assert res.usage["last_turn_usage"]["total_tokens"] == 15
    assert res.usage["total_usage"]["total_tokens"] == 32
    cfg = created_agents[0].config
    assert cfg.policies[0].kind == "workspace_only"
    assert cfg.policies[1].kind == "deny"
    assert cfg.capabilities.run_command_config.enable_sandbox is True
    assert Path(cfg.save_dir).parts[-2:] == (".agents", "sessions")


def test_agy_sdk_runner_rejects_short_conversation_id(tmp_path: Path) -> None:
    sdk = fakes.build_fake_sdk()
    runner = ar.AgySdkRunner(ar.RunnerOptions(repo_root=tmp_path, conversation_id="short", sdk=sdk))
    with pytest.raises(ValueError, match="32"):
        runner.run_turn("test")


def test_agy_cli_runner_json_and_stream_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Any] = []

    def fake_run(cmd, cwd, input, capture_output, text, encoding, errors, timeout, check):
        calls.append((list(cmd), input))
        if "stream-json" in cmd:
            ndjson = "\n".join([
                json.dumps({"type": "init", "session_id": "sess-stream-1"}),
                json.dumps({"type": "step_update", "delta": "hola ", "usage": {"input_tokens": 3, "output_tokens": 2}}),
                json.dumps({
                    "type": "result",
                    "result": "hola mundo",
                    "stop_reason": "end_turn",
                    "usage": {"input_tokens": 4, "output_tokens": 6, "total_tokens": 10},
                    "structured_output": {"ok": True},
                }),
            ])
            return subprocess.CompletedProcess(cmd, 0, ndjson, "")
        payload = {
            "result": "respuesta json",
            "session_id": "sess-json-1",
            "usage": {"total_tokens": 21},
            "structured_output": {"score": 9},
            "sandbox_status": {"enabled": True},
        }
        return subprocess.CompletedProcess(cmd, 0, json.dumps(payload), "")

    monkeypatch.setattr(subprocess, "run", fake_run)

    opts_json = ar.RunnerOptions(
        repo_root=tmp_path,
        executable="agy",
        output_format="json",
        json_schema='{"type":"object"}',
        effort="xhigh",
        sandbox=True,
        print_timeout_s=45,
    )
    res_json = ar.AgyCliRunner(opts_json).run_turn("dime algo")
    assert res_json.output == "respuesta json"
    assert res_json.session_id == "sess-json-1"
    assert res_json.structured_output == {"score": 9}
    assert "--effort" in calls[0][0] and "xhigh" in calls[0][0]
    assert "--sandbox" in calls[0][0]
    assert "--json-schema" in calls[0][0]
    assert "--print-timeout" in calls[0][0]

    opts_stream = ar.RunnerOptions(
        repo_root=tmp_path,
        executable="agy",
        input_format="stream-json",
        output_format="stream-json",
        effort="max",
    )
    res_stream = ar.AgyCliRunner(opts_stream).run_turn("turno 1")
    assert res_stream.session_id == "sess-stream-1"
    assert res_stream.output == "hola mundo"
    assert res_stream.stop_reason == "end_turn"
    assert res_stream.usage["input_tokens"] == 7
    assert res_stream.usage["output_tokens"] == 8
    assert res_stream.usage["total_tokens"] == 10
    assert res_stream.structured_output == {"ok": True}
    assert json.loads(calls[1][1])["prompt"] == "turno 1"


def test_claude_cli_runner_parses_earlier_results(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(cmd, cwd, input, capture_output, text, encoding, errors, timeout, check):
        assert cmd[0] == "claude"
        assert "--output-format" in cmd and "json" in cmd
        payload = {
            "result": "final ok",
            "session_id": "cc-123",
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 11, "output_tokens": 7},
            "earlier_results": [{"turn": 1, "summary": "done"}],
        }
        return subprocess.CompletedProcess(cmd, 0, json.dumps(payload), "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    runner = ar.ClaudeCliRunner(ar.RunnerOptions(repo_root=tmp_path, executable="claude", effort="medium"))
    res = runner.run_turn("evalua")
    assert res.backend == ar.BACKEND_CLAUDE_CLI
    assert res.output == "final ok"
    assert res.earlier_results == ({"turn": 1, "summary": "done"},)
    assert res.session_id == "cc-123"


def test_select_runner_auto_degrades_and_respects_budget(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sdk = fakes.build_fake_sdk()
    r_ok = ar.select_runner("auto", ar.RunnerOptions(repo_root=tmp_path, sdk=sdk, environ={"AECB_BUDGET": "0"}))
    assert isinstance(r_ok, ar.AgySdkRunner)

    # Local cloud backend con AECB_BUDGET=0 degrada a CLI
    r_budget = ar.select_runner(
        "auto",
        ar.RunnerOptions(repo_root=tmp_path, sdk=sdk, sdk_backend="local", cli_backend="claude-cli", environ={"AECB_BUDGET": "0"}),
    )
    assert isinstance(r_budget, ar.ClaudeCliRunner)

    # Sin google-antigravity instalado degrada limpiamente a CLI
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name.startswith("google.antigravity"):
            raise ImportError("missing sdk")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    monkeypatch.delitem(sys.modules, "google.antigravity", raising=False)
    r_no_sdk = ar.select_runner("auto", ar.RunnerOptions(repo_root=tmp_path, cli_backend="agy-cli"))
    assert isinstance(r_no_sdk, ar.AgyCliRunner)


def test_validate_workflow_source_rules() -> None:
    valid_src = (
        "@workflows.define\n"
        "def my_flow():\n"
        "    return workflows.phase('run')\n"
    )
    assert ar.validate_workflow_source(valid_src) == []

    bad_src = (
        "@workflows.define\n"
        "def bad_flow(arg1):\n"
        "    print('nope')\n"
        "    yield arg1\n"
        "return 123\n"
    )
    issues = ar.validate_workflow_source(bad_src)
    assert any("parámetros" in msg for msg in issues)
    assert any("print()" in msg for msg in issues)
    assert any("yield" in msg for msg in issues)
    assert any("nivel superior" in msg for msg in issues)

    syn_issues = ar.validate_workflow_source("def broken(:\n")
    assert syn_issues and syn_issues[0].startswith("SyntaxError")


def test_run_periodic_trigger_uses_bookmarks_cursor(tmp_path: Path) -> None:
    hits: list[int] = []

    first = ar.run_periodic_trigger("watch-docs", 60.0, tmp_path, lambda: hits.append(1) or "ran-1", now=1000.0)
    assert first["ran"] is True
    assert first["result"] == "ran-1"
    assert bookmarks.get_bookmark(tmp_path, "trigger:watch-docs") is not None

    second = ar.run_periodic_trigger("watch-docs", 60.0, tmp_path, lambda: hits.append(2) or "ran-2", now=1030.0)
    assert second["ran"] is False
    assert second["next_in_s"] == 30.0
    assert len(hits) == 1

    third = ar.run_periodic_trigger("watch-docs", 60.0, tmp_path, lambda: hits.append(3) or "ran-3", now=1065.0)
    assert third["ran"] is True
    assert len(hits) == 2
