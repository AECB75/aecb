#!/usr/bin/env python3
"""Pruebas de la guarda de privados, el motor aecb_private y la localización del addon llm (CA-15)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any, Dict

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_SCRIPTS_DIR = _REPO_ROOT / "scripts" / "py"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import aecb_config  # noqa: E402
import aecb_llm_locate as locate  # noqa: E402
import aecb_llm_private_guard as guard  # noqa: E402
import aecb_private as private  # noqa: E402
import aecb_statusline as statusline  # noqa: E402
import doctor_core as core  # noqa: E402

NO_ADDON = "no-addon"


@pytest.fixture()
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv(aecb_config.ENV_DIR_VAR, str(tmp_path / "envdir"))
    monkeypatch.setattr(locate, "find", lambda *_a, **_k: None)
    return root


def _govern(repo: Path, llm: Dict[str, Any]) -> None:
    gov = repo / ".governance"
    gov.mkdir(exist_ok=True)
    (gov / "aecb.json").write_text(json.dumps({"llm": llm}), encoding="utf-8")


def _claude(path: str, cwd: Path, tool: str = "Read") -> Dict[str, Any]:
    return {"tool_name": tool, "tool_input": {"file_path": path}, "cwd": str(cwd)}


def _decision(out: Dict[str, Any]) -> str:
    return out["hookSpecificOutput"]["permissionDecision"]


# --------------------------------------------------------------------------- aecb_private

def test_private_engine_globs_and_destination(tmp_path: Path) -> None:
    assert private.is_private("a/b/c.pem", ["**/*.pem"], tmp_path)
    assert private.is_private("secrets/x", ["secrets/**"], tmp_path)
    assert not private.is_private("src/x.py", ["secrets/**"], tmp_path)
    assert not private.is_private("x", [], tmp_path)
    assert private.destination("http://127.0.0.1:1/v1") == private.DEST_LOCAL
    assert private.destination("http://localhost/v1") == private.DEST_LOCAL
    assert private.destination("https://gw.example/v1") == private.DEST_REMOTE
    assert private.private_allowed(private.DEST_REMOTE, True)
    assert not private.private_allowed(private.DEST_REMOTE, False)
    assert private.flag("sí") and private.flag(True) and not private.flag("0")


def test_private_globs_merge_layers_and_policy_is_strictest(repo: Path, tmp_path: Path) -> None:
    _govern(repo, {"private_globs": ["a/**"], "private_policy": "ask"})
    env = tmp_path / "envdir" / "aecb"
    env.mkdir(parents=True)
    (env / "env.json").write_text(json.dumps({"llm": {"private_globs": ["b/**"], "private_policy": "block"}}),
                                  encoding="utf-8")
    cfg = aecb_config.load(repo)
    assert private.merged_globs(cfg) == ("a/**", "b/**")
    assert private.strictest_policy(cfg) == private.POLICY_BLOCK


# --------------------------------------------------------------------------- guarda

def test_guard_works_without_addon(repo: Path) -> None:
    _govern(repo, {"private_globs": ["secrets/**"]})
    out = guard.handle(_claude("secrets/a.txt", repo), guard.FMT_CLAUDE)
    assert _decision(out) == "ask"
    assert "addon llm" in out["hookSpecificOutput"]["permissionDecisionReason"]
    assert guard.handle(_claude("src/a.py", repo), guard.FMT_CLAUDE) == {}


def test_guard_noop_without_globs(repo: Path) -> None:
    assert guard.handle(_claude("secrets/a.txt", repo), guard.FMT_CLAUDE) == {}


@pytest.mark.parametrize("env_llm,expected", [
    ({}, "no salga del equipo"),
    ({"url": "https://gw.example/v1"}, "tampoco se puede delegar"),
    ({"url": "https://gw.example/v1", "allow_private_remote": True}, "no pase por el contexto"),
])
def test_guard_advice_depends_on_addon_destination(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                    env_llm: Dict[str, Any], expected: str) -> None:
    monkeypatch.setattr(locate, "find", lambda *_a, **_k: tmp_path)
    env = tmp_path / "envdir" / "aecb"
    env.mkdir(parents=True)
    (env / "env.json").write_text(json.dumps({"llm": env_llm}), encoding="utf-8")
    _govern(repo, {"private_globs": ["secrets/**"]})
    reason = guard.handle(_claude("secrets/a.txt", repo), guard.FMT_CLAUDE)["hookSpecificOutput"]
    assert expected in reason["permissionDecisionReason"]


def test_guard_agy_formats_and_block_policy(repo: Path) -> None:
    _govern(repo, {"private_globs": ["secrets/**"]})
    agy_read = {"toolCall": {"args": {"Path": str(repo / "secrets" / "a.txt")}}, "cwd": str(repo)}
    assert guard.handle(agy_read, guard.FMT_AGY)["decision"] == "force_ask"
    agy_read["toolCall"]["args"]["Path"] = str(repo / "README.md")
    assert guard.handle(agy_read, guard.FMT_AGY) == {"decision": "allow"}
    nb = {"tool_name": "NotebookEdit", "tool_input": {"notebook_path": "secrets/nb.ipynb"}, "cwd": str(repo)}
    assert _decision(guard.handle(nb, guard.FMT_CLAUDE)) == "ask"
    _govern(repo, {"private_globs": ["secrets/**"], "private_policy": "block"})
    agy_read["toolCall"]["args"]["Path"] = str(repo / "secrets" / "a.txt")
    assert guard.handle(agy_read, guard.FMT_AGY)["decision"] == "deny"
    assert _decision(guard.handle(nb, guard.FMT_CLAUDE)) == "deny"


def test_guard_covers_grep_and_shell_reads_141(repo: Path) -> None:
    _govern(repo, {"private_globs": ["secrets/**"]})
    (repo / "secrets").mkdir()
    (repo / "secrets" / "a.txt").write_text("clave", encoding="utf-8")
    (repo / "src").mkdir()
    grep = {"tool_name": "Grep", "tool_input": {"pattern": "clave", "path": str(repo)}, "cwd": str(repo)}
    assert _decision(guard.handle(grep, guard.FMT_CLAUDE)) == "ask"
    grep["tool_input"]["path"] = str(repo / "src")
    assert guard.handle(grep, guard.FMT_CLAUDE) == {}
    bash = {"tool_name": "Bash", "tool_input": {"command": "cat secrets/a.txt | head -1"}, "cwd": str(repo)}
    assert _decision(guard.handle(bash, guard.FMT_CLAUDE)) == "ask"
    bash["tool_input"]["command"] = "rg clave ."
    assert _decision(guard.handle(bash, guard.FMT_CLAUDE)) == "ask"
    bash["tool_input"]["command"] = "ls src && cat README.md"
    assert guard.handle(bash, guard.FMT_CLAUDE) == {}
    agy = {"toolCall": {"args": {"CommandLine": "type secrets\\a.txt"}}, "cwd": str(repo)}
    assert guard.handle(agy, guard.FMT_AGY)["decision"] == "force_ask"
    agy = {"toolCall": {"args": {"SearchPath": str(repo)}}, "cwd": str(repo)}
    assert guard.handle(agy, guard.FMT_AGY)["decision"] == "force_ask"


def test_guard_glob_without_prefix_walks_folder(repo: Path) -> None:
    _govern(repo, {"private_globs": ["**/*.pem"]})
    (repo / "keys").mkdir()
    (repo / "keys" / "k.pem").write_text("x", encoding="utf-8")
    (repo / "src").mkdir()
    grep = {"tool_name": "Grep", "tool_input": {"pattern": "x"}, "cwd": str(repo)}
    assert _decision(guard.handle(grep, guard.FMT_CLAUDE)) == "ask"
    grep["tool_input"]["path"] = str(repo / "src")
    assert guard.handle(grep, guard.FMT_CLAUDE) == {}


def test_guard_main_fails_open(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    monkeypatch.setattr(sys, "stdin", type("S", (), {"read": staticmethod(lambda: "{no json")})())
    assert guard.main(["--format", "agy"]) == 0
    assert json.loads(capsys.readouterr().out) == {"decision": "allow"}


# --------------------------------------------------------------------------- localización

def _addon(folder: Path) -> Path:
    script = folder / "scripts" / "py"
    script.mkdir(parents=True)
    (script / "aecb_llm_mcp.py").write_text("", encoding="utf-8")
    (script / "aecb_llm.py").write_text("import json, sys\nprint(json.dumps({'argv': sys.argv[1:]}))\n",
                                        encoding="utf-8")
    return folder


def test_locate_order_and_sources(tmp_path: Path) -> None:
    home = tmp_path / "home"
    here = tmp_path / "repo" / "scripts" / "py"
    here.mkdir(parents=True)
    env = {"HOME": str(home)}
    assert locate.find(env, here) is None
    cached = _addon(home / ".claude" / "plugins" / "cache" / "aecb-llm" / "aecb-llm" / "0.1.0")
    assert locate.find(env, here) == cached.resolve()
    agy = _addon(home / ".gemini" / "config" / "plugins" / "aecb-llm")
    assert locate.find(env, here) == agy.resolve()
    registered = _addon(tmp_path / "elsewhere")
    config = home / ".gemini" / "antigravity" / "mcp_config.json"
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps({"mcpServers": {"aecb-llm": {
        "args": [str(registered / "scripts" / "py" / "aecb_llm_mcp.py")]}}}), encoding="utf-8")
    assert locate.registered_agy_path(env) == registered
    assert locate.find(env, here) == registered.resolve()
    sibling = _addon(tmp_path / "repo" / "aecb-llm")
    assert locate.find(env, here) == sibling.resolve()
    explicit = _addon(tmp_path / "explicit")
    assert locate.find({**env, locate.ROOT_VAR: str(explicit)}, here) == explicit.resolve()


def test_locate_registered_handles_bad_config(tmp_path: Path) -> None:
    config = tmp_path / ".gemini" / "antigravity" / "mcp_config.json"
    config.parent.mkdir(parents=True)
    config.write_text("{roto", encoding="utf-8")
    assert locate.registered_agy_path({"HOME": str(tmp_path)}) is None
    config.write_text(json.dumps({"mcpServers": {"aecb-llm": {"args": []}}}), encoding="utf-8")
    assert locate.registered_agy_path({"HOME": str(tmp_path)}) is None


def test_run_cli_returns_json_or_none(tmp_path: Path) -> None:
    addon = _addon(tmp_path / "addon")
    assert locate.run_cli(addon, ["doctor"]) == {"argv": ["doctor"]}
    (addon / "scripts" / "py" / "aecb_llm.py").write_text("print('no json')\n", encoding="utf-8")
    assert locate.run_cli(addon, []) is None


# --------------------------------------------------------------------------- doctor y barra de estado

def test_check_llm_skips_without_addon(repo: Path) -> None:
    assert core.check_llm(repo, lambda _a: "no").status == core.STATUS_SKIP


def test_check_llm_maps_cli_result(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(locate, "find", lambda *_a, **_k: tmp_path)
    seen = []
    replies = iter([{"status": "PASS", "message": "ok", "evidence": ["e1"]}, {"status": "raro"}, None])

    def fake(_root, args, cwd=None, **_kw):
        seen.append(args)
        return next(replies)

    monkeypatch.setattr(locate, "run_cli", fake)
    first = core.check_llm(repo, lambda _a: "yes")
    assert first.status == core.STATUS_PASS and first.evidence == ("e1", "llm ?")
    assert seen[0] == ["doctor", "--registered", "yes"]
    assert core.check_llm(repo, lambda _a: "no").status == core.STATUS_WARN
    assert core.check_llm(repo, lambda _a: "no").status == core.STATUS_WARN


def test_statusline_llm_segment_only_with_addon(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert statusline.llm_mode(repo) is None
    monkeypatch.setattr(locate, "find", lambda *_a, **_k: tmp_path)
    assert statusline.llm_mode(repo) == "auto"
    _govern(repo, {"mode": "tool"})
    assert statusline.llm_mode(repo) == "tool"


def test_check_llm_version_remote_and_absent(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = tmp_path / "home" / ".claude.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(json.dumps({"mcpServers": {"aecb-llm": {"type": "http", "url": "https://n.example/mcp"}}}),
                      encoding="utf-8")
    absent = core.check_llm(repo, lambda _a: "no")
    assert absent.status == core.STATUS_SKIP and "https://n.example/mcp" in absent.message
    monkeypatch.setattr(locate, "find", lambda *_a, **_k: tmp_path)
    seen = []
    reply = {"status": "PASS", "message": "ok", "version": "0.1.0", "harness_min": "6.0.0"}
    monkeypatch.setattr(locate, "run_cli", lambda _r, args, cwd=None, **_k: seen.append(args) or reply)
    old = core.check_llm(repo, lambda _a: "no", harness_version="5.2.0")
    assert old.status == core.STATUS_WARN and ">= 6.0.0" in old.message
    assert seen[0] == ["doctor", "--registered", "yes", "--remote-url", "https://n.example/mcp"]
    assert core.check_llm(repo, lambda _a: "no", harness_version="6.0.0").status == core.STATUS_PASS


def test_locate_remote_url_prefers_agy_server_url(tmp_path: Path) -> None:
    home = tmp_path
    agy = home / ".gemini" / "antigravity" / "mcp_config.json"
    agy.parent.mkdir(parents=True)
    agy.write_text(json.dumps({"mcpServers": {"aecb-llm": {"serverUrl": "https://a/mcp"}}}), encoding="utf-8")
    assert locate.remote_url({"HOME": str(home)}) == "https://a/mcp"
    assert locate.registered_agy_path({"HOME": str(home)}) is None
    assert locate.remote_url({"HOME": str(tmp_path / "nadie")}) == ""
