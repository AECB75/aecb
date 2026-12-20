#!/usr/bin/env python3
"""Pruebas del safety gate ampliado y del despachador único PreToolUse (#141)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import time

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import hook_pretool  # noqa: E402
import hook_safety  # noqa: E402

# Corpus explícito (CA-03): lo que se bloquea y los falsos positivos que no deben bloquearse.
DENIED = [
    "rm -rf /", "rm -fr /", "rm -r -f /", "rm -rf ~", "rm -rf $HOME", "rm -rf ~/", "sudo rm -rf /*",
    "rm --recursive --force /", "rm -rf --no-preserve-root /x", "rm -rf /etc", "ls && rm -rf /",
    "Remove-Item -Recurse -Force C:\\", "Remove-Item C:\\ -Recurse", "ri -r -fo $env:USERPROFILE",
    'psql -c "DROP TABLE users"', "mysql -e 'TRUNCATE TABLE t'", "DROP DATABASE x", "DROP SCHEMA public CASCADE",
    "iptables -F", "iptables -t nat -F", "nft flush ruleset", "ufw disable",
    "netsh advfirewall set allprofiles state off", "Set-NetFirewallProfile -Profile Domain -Enabled False",
    "Format-Volume -DriveLetter D", "mkfs.ext4 /dev/sdb", "dd if=/dev/zero of=/dev/sda", "cat x > /dev/nvme0n1",
]
ALLOWED = [
    "ls", "rm -rf ./build", "rm -rf node_modules", "rm -r /tmp/x", "rm -f /tmp/a", "rm -rf ~/.cache/pip",
    'grep -rn "DROP TABLE" migrations/', "pytest -k drop", "git config --get user.name",
    "Remove-Item .\\dist -Recurse -Force", "echo rm -rf /", "iptables -L", "sort -k2 f.txt", "cat /etc/hosts",
]


@pytest.mark.parametrize("command", DENIED)
def test_safety_denies_corpus(command: str) -> None:
    assert hook_safety.find_dangerous(command), command


@pytest.mark.parametrize("command", ALLOWED)
def test_safety_allows_false_positive_corpus(command: str) -> None:
    assert hook_safety.find_dangerous(command) is None, command


def test_safety_applies_patterns_to_raw_text_when_json_is_broken() -> None:
    assert hook_safety.command_from_raw('{"tool_input": {"command": "rm -rf /"', "claude") == "rm -rf /"
    assert hook_safety.command_from_raw('{"toolCall": {"args": {"CommandLine": "ls \\"x\\""', "agy") == 'ls "x"'
    assert hook_safety.deny_reason(hook_safety.command_from_raw('roto; rm -rf /', "claude"))


def _run(payload: object, *args: str, raw: str = "") -> dict:
    text = raw or json.dumps(payload)
    proc = subprocess.run([sys.executable, str(_SCRIPTS_DIR / "hook_pretool.py"), *args], input=text,
                          capture_output=True, text=True, timeout=20, check=False)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout) if proc.stdout.strip() else {}


def test_dispatcher_denies_in_both_formats(tmp_path: Path) -> None:
    out = _run({"tool_name": "Bash", "tool_input": {"command": "rm -fr /"}, "cwd": str(tmp_path)}, "--format", "claude")
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    out = _run({"toolCall": {"args": {"CommandLine": "rm -fr /"}}, "cwd": str(tmp_path)}, "--format", "agy")
    assert out["decision"] == "deny"
    assert _run({"toolCall": {"args": {"CommandLine": "ls"}}, "cwd": str(tmp_path)}, "--format", "agy") == {"decision": "allow"}
    assert _run({"tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": str(tmp_path)}, "--format", "claude") == {}


def test_dispatcher_denies_on_broken_json() -> None:
    out = _run({}, "--format", "claude", raw='{"tool_input": {"command": "rm -rf /"')
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_dispatcher_guard_subset() -> None:
    payload = {"toolCall": {"args": {"CommandLine": "rm -fr /"}}}
    assert _run(payload, "--format", "agy", "--guards", "private") == {"decision": "allow"}


def test_dispatcher_is_fail_open_per_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_args: object) -> None:
        raise RuntimeError("roto")

    monkeypatch.setitem(hook_pretool.GUARDS, hook_pretool.GUARD_WORKTREE, broken)
    payload = {"tool_name": "Bash", "tool_input": {"command": "rm -fr /"}}
    decision = hook_pretool.decide(payload, json.dumps(payload), "claude", "claude")
    assert decision is not None and decision[0] == hook_pretool.DENY
    assert hook_pretool.decide({"tool_name": "Bash", "tool_input": {"command": "ls"}}, "", "claude", "claude") is None


def test_deny_wins_over_ask(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(hook_pretool.GUARDS, hook_pretool.GUARD_SAFETY, lambda *_a: None)
    monkeypatch.setitem(hook_pretool.GUARDS, hook_pretool.GUARD_WORKTREE, lambda *_a: ("ask", "w"))
    monkeypatch.setitem(hook_pretool.GUARDS, hook_pretool.GUARD_PRIVATE, lambda *_a: ("deny", "p"))
    assert hook_pretool.decide({}, "", "claude", "claude") == ("deny", "p")


def test_agy_normalizes_ask_to_force_ask(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(hook_pretool.GUARDS, hook_pretool.GUARD_SUPPLY, lambda *_a: ("ask", "confirm"))
    decision = hook_pretool.decide({}, "", "agy", "agy", [hook_pretool.GUARD_SUPPLY])
    assert decision == ("force_ask", "confirm")
    assert hook_pretool.render(("ask", "confirm"), "agy") == {"decision": "force_ask", "reason": "confirm"}
    assert hook_pretool.render(("ask", "confirm"), "claude")["hookSpecificOutput"]["permissionDecision"] == "ask"


def test_agy_hooks_cover_all_antigravity_tool_matchers() -> None:
    hooks_path = _SCRIPTS_DIR.parent.parent / "aecb-agy" / "hooks.json"
    data = json.loads(hooks_path.read_text(encoding="utf-8"))
    pre = {entry["matcher"] for entry in data["aecb-pretool-guard"]["PreToolUse"]}
    post = {entry["matcher"] for entry in data["aecb-markdown-linter"]["PostToolUse"]}
    expected_pre = {
        "run_command", "write_file", "edit_file", "write_to_file", "replace_file_content",
        "multi_replace_file_content", "read_file", "view_file", "grep_search", "find_by_name", "list_dir",
        "call_mcp_tool|mcp_.*",
    }
    expected_post = {
        "write_file", "edit_file", "write_to_file", "replace_file_content", "multi_replace_file_content",
        "run_command|call_mcp_tool|mcp_.*|view_file|read_file",
    }
    assert expected_pre.issubset(pre)
    assert expected_post.issubset(post)


def test_claude_hooks_include_powershell_matcher() -> None:
    hooks_path = _SCRIPTS_DIR.parent.parent / "aecb-cc" / "hooks" / "hooks.json"
    data = json.loads(hooks_path.read_text(encoding="utf-8"))
    matchers = [entry["matcher"] for entry in data["hooks"]["PreToolUse"]]
    assert any("Bash|PowerShell" in m for m in matchers)


def test_top_level_base_exception_fail_closed(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    class FatalCrash(BaseException):
        pass

    def boom(_argv=None):
        raise FatalCrash("boom")

    monkeypatch.setattr(hook_pretool, "_run_main", boom)
    assert hook_pretool.main(["--format", "agy", "--fail-closed-guards", "all"]) == 0
    cap_agy = capsys.readouterr()
    assert json.loads(cap_agy.out)["decision"] == "deny" and "boom" in cap_agy.err

    assert hook_pretool.main(["--format", "claude", "--fail-closed-guards", "all"]) == 2
    cap_cc = capsys.readouterr()
    assert json.loads(cap_cc.out)["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "boom" in cap_cc.err

    # Sin fail-closed, error inesperado no bloquea (exit 0, sin JSON deny)
    monkeypatch.delenv(hook_pretool.ENV_FAIL_CLOSED_GUARDS, raising=False)
    assert hook_pretool.main(["--format", "claude", "--fail-closed-guards", "none"]) == 0
    assert capsys.readouterr().out == ""


def test_dispatcher_latency_budget(tmp_path: Path) -> None:
    """RNF-04: un único proceso por llamada; margen amplio para máquinas lentas de CI."""
    payload = {"tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": str(tmp_path)}
    start = time.perf_counter()
    _run(payload, "--format", "claude")
    assert time.perf_counter() - start < 2.0


@pytest.mark.parametrize("guard_name", hook_pretool.ALL_GUARDS)
def test_fail_closed_guards_all_denies_on_exception(
    guard_name: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in hook_pretool.ALL_GUARDS:
        if name == guard_name:
            monkeypatch.setitem(hook_pretool.GUARDS, name, lambda *_a: (_ for _ in ()).throw(RuntimeError("roto")))
        else:
            monkeypatch.setitem(hook_pretool.GUARDS, name, lambda *_a: None)

    decision = hook_pretool.decide({}, "", "claude", "claude", fail_closed_guards=hook_pretool.ALL_GUARDS)
    expected = f"[aecb-hook] guarda '{guard_name}' falló (fail-closed): roto"
    assert decision == (hook_pretool.DENY, expected)
    assert expected in capsys.readouterr().err

    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO('{"tool_name": "Bash", "tool_input": {"command": "ls"}}'))
    assert hook_pretool.main(["--format", "claude", "--fail-closed-guards", "all"]) == 0
    captured = capsys.readouterr()
    out_json = json.loads(captured.out)
    assert out_json["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert expected in out_json["hookSpecificOutput"]["permissionDecisionReason"]
    assert expected in captured.err

    monkeypatch.setenv(hook_pretool.ENV_FAIL_CLOSED_GUARDS, "all")
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO('{"toolCall": {"args": {"CommandLine": "ls"}}}'))
    assert hook_pretool.main(["--format", "agy"]) == 0
    captured_agy = capsys.readouterr()
    out_agy = json.loads(captured_agy.out)
    assert out_agy["decision"] == "deny" and expected in out_agy["reason"]


def test_fail_closed_none_and_subset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(hook_pretool.ENV_FAIL_CLOSED_GUARDS, "all")
    for name in hook_pretool.ALL_GUARDS:
        if name == hook_pretool.GUARD_WORKTREE:
            monkeypatch.setitem(hook_pretool.GUARDS, name, lambda *_a: (_ for _ in ()).throw(RuntimeError("wt")))
        else:
            monkeypatch.setitem(hook_pretool.GUARDS, name, lambda *_a: None)

    # --fail-closed-guards none anula AECB_FAIL_CLOSED_GUARDS=all
    assert hook_pretool.resolve_fail_closed_guards(hook_pretool.parse_fail_closed_guards("none")) == ()
    assert hook_pretool.resolve_fail_closed_guards(None, {hook_pretool.ENV_FAIL_CLOSED_GUARDS: "all"}) == hook_pretool.ALL_GUARDS
    # Subconjunto solo falla cerrado en safety, no en worktree
    assert hook_pretool.decide({}, "", "claude", "claude", fail_closed_guards=("safety",)) is None
