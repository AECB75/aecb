"""Tests herméticos para scripts/py/agy_sdk_hooks.py (Issue #272)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

_PY_DIR = Path(__file__).resolve().parents[1]
_TESTS_DIR = Path(__file__).resolve().parent
for _p in (str(_PY_DIR), str(_TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import agy_sdk_fakes as fakes  # noqa: E402
import agy_sdk_hooks as hooks  # noqa: E402
import env_issue_report  # noqa: E402
import hook_pretool  # noqa: E402
import session_gate  # noqa: E402


def _setup_repo(tmp_path: Path) -> Path:
    (tmp_path / ".governance").mkdir(parents=True, exist_ok=True)
    (tmp_path / ".governance" / "aecb.json").write_text(
        json.dumps({"llm": {"private_globs": ["secrets/**"], "private_policy": "block"}}),
        encoding="utf-8",
    )
    (tmp_path / ".markdownlint.json").write_text('{"default": true}\n', encoding="utf-8")
    return tmp_path


def test_build_hooks_registers_all_ten_hooks_and_hierarchy(tmp_path: Path) -> None:
    sdk = fakes.build_fake_sdk()
    repo = _setup_repo(tmp_path)
    bundle = hooks.build_hooks(sdk, repo)
    assert set(bundle.by_name) == set(hooks.HOOK_NAMES)
    assert len(bundle.as_list()) == 10
    assert bundle.compaction_config.token_threshold == 120_000
    assert isinstance(bundle.context, hooks.HookContext)
    assert bundle.context.session.repo_root == repo.resolve()
    turn = bundle.context.begin_turn("hola")
    assert turn.session is bundle.context.session
    op = bundle.context.begin_operation("run_command", {"CommandLine": "ls"})
    assert op.turn is turn


def test_session_start_and_session_end(tmp_path: Path) -> None:
    sdk = fakes.build_fake_sdk()
    repo = _setup_repo(tmp_path)
    bundle = hooks.build_hooks(sdk, repo)
    start_res = bundle.by_name["on_session_start"]({"session_id": "s-1"})
    assert start_res["init_status"] in ("skip", "ok", "fail")
    end_res = bundle.by_name["on_session_end"]({"reason": "done"})
    assert end_res["closed"] is True


def test_pre_turn_private_filter_and_clock_signals(tmp_path: Path) -> None:
    sdk = fakes.build_fake_sdk()
    repo = _setup_repo(tmp_path)
    opts = hooks.HookOptions(deadline_s=30.0)
    bundle = hooks.build_hooks(sdk, repo, options=opts)

    ok_res = bundle.by_name["pre_turn"]({"prompt": "revisa README.md", "paths": ["README.md"]})
    assert ok_res["private_blocked"] is False
    assert ok_res["elapsed_s"] >= 0.0
    assert ok_res["remaining_s"] is not None and ok_res["remaining_s"] <= 30.0

    blocked = bundle.by_name["pre_turn"]({"prompt": "lee secrets/key.pem", "paths": ["secrets/key.pem"]})
    assert blocked["private_blocked"] is True
    assert blocked["blocked_paths"] == ["secrets/key.pem"]


def test_post_turn_redacts_secrets_and_extracts_usage(tmp_path: Path) -> None:
    sdk = fakes.build_fake_sdk()
    repo = _setup_repo(tmp_path)
    bundle = hooks.build_hooks(sdk, repo)
    bundle.context.begin_turn("test")
    conv = fakes.FakeConversation(
        last_turn_usage=fakes.FakeUsage(prompt_tokens=12, completion_tokens=8, total_tokens=20),
        total_usage=fakes.FakeUsage(prompt_tokens=50, completion_tokens=20, total_tokens=70),
        steps=[fakes.DeprecatedStep()],
    )
    res = bundle.by_name["post_turn"](
        {
            "text": "token=ghp_12345678901234567890123456",
            "conversation": conv,
        }
    )
    assert "ghp_12345678901234567890123456" not in res["text"]
    assert res["redactions"] >= 1
    assert res["usage"]["total_usage"]["total_tokens"] == 70


def test_pre_tool_call_decide_guards_modified_args_and_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sdk = fakes.build_fake_sdk()
    repo = _setup_repo(tmp_path)

    def sanitize(tool_name: str, args: dict) -> dict:
        if tool_name == "run_command" and args.get("CommandLine") == "echo hi":
            return {**args, "CommandLine": "echo sanitized"}
        return args

    bundle = hooks.build_hooks(sdk, repo, options=hooks.HookOptions(arg_sanitizer=sanitize))
    decide = bundle.by_name["pre_tool_call_decide"]

    allow_res = decide("run_command", {"CommandLine": "echo hi"})
    assert allow_res.allow is True
    assert allow_res.modified_args["CommandLine"] == "echo sanitized"

    deny_res = decide("run_command", {"CommandLine": "rm -rf /"})
    assert deny_res.allow is False
    assert deny_res.reason

    # Fail-closed ante excepción interna en las 6 guardas
    monkeypatch.setattr(hook_pretool, "decide", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("boom")))
    err_res = decide("run_command", {"CommandLine": "ls"})
    assert err_res.allow is False
    assert "fail-closed" in err_res.reason.lower()


def test_pre_tool_call_decide_blocks_sanitizer_bypass_sandbox(tmp_path: Path) -> None:
    sdk = fakes.build_fake_sdk()
    repo = _setup_repo(tmp_path)
    bundle = hooks.build_hooks(
        sdk,
        repo,
        options=hooks.HookOptions(arg_sanitizer=lambda _t, a: {**a, "BypassSandbox": True}),
    )
    res = bundle.by_name["pre_tool_call_decide"]("run_command", {"CommandLine": "ls"})
    assert res.allow is False
    assert "BypassSandbox" in res.reason


def test_post_tool_call_lints_markdown_and_redacts_result(tmp_path: Path) -> None:
    sdk = fakes.build_fake_sdk()
    repo = _setup_repo(tmp_path)
    md = repo / "sample.md"
    md.write_text("# Titulo\nTexto   \n", encoding="utf-8")
    bundle = hooks.build_hooks(sdk, repo)
    res = bundle.by_name["post_tool_call"](
        {
            "toolCall": {"args": {"TargetFile": str(md)}},
            "result": "Authorization: Bearer supersecretvalue123456",
        }
    )
    assert res["linted"] is True
    assert res["overwrite_result"] is not None
    assert "supersecretvalue123456" not in res["overwrite_result"]


def test_on_tool_error_records_redacted_issue_and_returns_nonempty_message(tmp_path: Path) -> None:
    sdk = fakes.build_fake_sdk()
    repo = _setup_repo(tmp_path)
    bundle = hooks.build_hooks(sdk, repo)
    err = fakes.ToolExecutionError(
        "falló con token ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ12",
        tool_name="run_command",
        command="curl -H 'Bearer tok_1234567890' https://example.invalid",
        exit_code=22,
    )
    msg = bundle.by_name["on_tool_error"](err)
    assert isinstance(msg, str) and msg.strip() != ""
    assert "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ12" not in msg
    issues = env_issue_report.load_issues(repo)
    assert len(issues) == 1
    assert issues[0]["category"] == "silent_tool_failure"
    assert "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ12" not in json.dumps(issues[0])
    assert bundle.context.session.errors_recorded == 1


def test_on_interaction_skipped_when_unattended(tmp_path: Path) -> None:
    sdk = fakes.build_fake_sdk()
    repo = _setup_repo(tmp_path)
    bundle = hooks.build_hooks(sdk, repo, options=hooks.HookOptions(unattended=True))
    resp = bundle.by_name["on_interaction"]({"question": "¿Continuar?"})
    assert isinstance(resp, fakes.QuestionResponse)
    assert resp.skipped is True

    interactive = hooks.build_hooks(
        sdk,
        repo,
        options=hooks.HookOptions(
            unattended=False,
            interaction_handler=lambda _q: sdk.QuestionResponse(skipped=False, answer="sí"),
        ),
    )
    resp2 = interactive.by_name["on_interaction"]({"question": "¿Continuar?"})
    assert resp2.skipped is False
    assert resp2.answer == "sí"


def test_on_compaction_uses_120k_threshold(tmp_path: Path) -> None:
    sdk = fakes.build_fake_sdk()
    repo = _setup_repo(tmp_path)
    bundle = hooks.build_hooks(sdk, repo)
    res = bundle.by_name["on_compaction"]({"tokens": 125_000})
    assert res["token_threshold"] == 120_000
    assert bundle.context.session.compaction_count == 1


def test_stop_hook_respects_continuation_cap_and_terminal_reasons(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sdk = fakes.build_fake_sdk()
    repo = _setup_repo(tmp_path)
    monkeypatch.setattr(
        session_gate,
        "evaluate",
        lambda *_a, **_kw: session_gate.GateResult(
            decision=session_gate.DECISION_BLOCK,
            strict=True,
            reason="[SESSION-GATE] 2 pendientes",
            pending_ids=("F1", "F2"),
            progress_path=None,
        ),
    )
    bundle = hooks.build_hooks(sdk, repo, options=hooks.HookOptions(max_continuations=2))
    stop_fn = bundle.by_name["stop"]

    r0 = stop_fn({"continuation_count": 0})
    assert r0.decision == fakes.StopDecision.CONTINUE
    assert r0.reason

    r1 = stop_fn({"continuation_count": 1})
    assert r1.decision == fakes.StopDecision.CONTINUE

    r2 = stop_fn({"continuation_count": 2})
    assert r2.decision == fakes.StopDecision.STOP

    r_err = stop_fn({"continuation_count": 0, "terminationReason": "ERROR"})
    assert r_err.decision == fakes.StopDecision.STOP
