#!/usr/bin/env python3
"""Pruebas de CLI, modo only, herramientas MCP del núcleo y telemetría de llm (RF-05 a RF-13)."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sys
import threading
from typing import Any
from collections.abc import Iterator

import pytest

_PY_DIR = Path(__file__).resolve().parent.parent
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

from aecb_llm_fakes import MODEL, make_repo, start_fake  # noqa: E402
import aecb_llm as core  # noqa: E402
import aecb_llm_mcp as mcp  # noqa: E402
import aecb_llm_only as only  # noqa: E402
import aecb_llm_ops as ops  # noqa: E402
import aecb_llm_telemetry as telemetry  # noqa: E402
import aecb_llm_tools as tools  # noqa: E402


@pytest.fixture()
def fake() -> Iterator[tuple[type, str]]:
    server, handler, url = start_fake()
    yield handler, url
    server.shutdown()


def _settings(tmp_path: Path, url: str, **llm: Any) -> tuple[core.Settings, Path, dict[str, str]]:
    repo, environ = make_repo(tmp_path, None, {"llm": {"url": url, "tool": MODEL, **llm}})
    return core.load_settings(repo, environ), repo, environ


# --------------------------------------------------------------------------- ops

def test_set_mode_is_idempotent_and_validated(tmp_path: Path) -> None:
    settings, repo, _ = _settings(tmp_path, "http://127.0.0.1:9/v1")
    path = ops.set_mode(core.MODE_TOOL, settings, repo)
    assert json.loads(path.read_text(encoding="utf-8"))["llm"]["mode"] == core.MODE_TOOL
    mtime = path.stat().st_mtime_ns
    ops.set_mode(core.MODE_TOOL, settings, repo)
    assert path.stat().st_mtime_ns == mtime
    with pytest.raises(core.LLMError):
        ops.set_mode("bogus", settings, repo)


def test_register_agy_and_env_settings(tmp_path: Path) -> None:
    config = tmp_path / "agy" / "mcp_config.json"
    assert ops.register_agy(config, "python3") is True
    assert ops.register_agy(config, "python3") is False
    entry = json.loads(config.read_text(encoding="utf-8"))["mcpServers"][core.SERVER_NAME]
    assert entry["args"][0].endswith(ops.SERVER_SCRIPT)
    env_path = tmp_path / "env" / "aecb" / "env.json"
    env_path.parent.mkdir(parents=True)
    env_path.write_text(json.dumps({"other": 1}), encoding="utf-8")
    assert ops.write_env_settings(env_path, {"url": "http://x/v1", "tool": "", "code": None}) is True
    assert ops.write_env_settings(env_path, {"url": "http://x/v1"}) is False
    data = json.loads(env_path.read_text(encoding="utf-8"))
    assert data == {"other": 1, "llm": {"url": "http://x/v1"}}


def test_pull_hint_depends_on_destination(tmp_path: Path) -> None:
    local, _, _ = _settings(tmp_path / "a", "http://127.0.0.1:11434/v1")
    remote, _, _ = _settings(tmp_path / "b", "https://gateway.example/v1")
    assert "ollama pull m" in ops.pull_hint(local, "m")
    assert "ollama" not in ops.pull_hint(remote, "m")
    assert ops.missing_models(local, [MODEL]) == []
    assert ops.missing_models(local, []) == [MODEL]


def test_doctor_findings_states(tmp_path: Path, fake) -> None:
    _, url = fake
    repo, environ = make_repo(tmp_path / "off", None, {"llm": {"mode": "off", "url": url}})
    assert ops.doctor_findings(repo, environ=environ)[0] == ops.STATUS_SKIP
    repo, environ = make_repo(tmp_path / "dead", None, {"llm": {"mode": "tool", "url": "http://127.0.0.1:9/v1"}})
    assert ops.doctor_findings(repo, environ=environ)[0] == ops.STATUS_FAIL
    repo, environ = make_repo(tmp_path / "auto", None, {"llm": {"url": "http://127.0.0.1:9/v1"}})
    assert ops.doctor_findings(repo, environ=environ)[0] == ops.STATUS_SKIP
    repo, environ = make_repo(tmp_path / "tok", None, {"llm": {"url": url, "token_env": "HOME"}})
    assert ops.doctor_findings(repo, environ=environ)[0] == ops.STATUS_FAIL
    repo, environ = make_repo(tmp_path / "warn", None, {"llm": {"url": url, "tool": MODEL}})
    status, message, _, missing = ops.doctor_findings(repo, registered=False, environ=environ)
    assert status == ops.STATUS_WARN
    assert "registrado" in message
    assert missing == []
    settings = core.load_settings(repo, environ)
    ops.save_bench([{"model": MODEL, "accuracy": 1.0, "tokens_per_s": 5}], ops.bench_path(settings, repo))
    assert ops.doctor_findings(repo, registered=True, environ=environ)[0] == ops.STATUS_PASS


def test_bench_measures_model(tmp_path: Path, fake) -> None:
    handler, url = fake
    settings, repo, _ = _settings(tmp_path, url)
    (repo / "a.py").write_text("print(1)\n", encoding="utf-8")
    handler.reply = staticmethod(lambda _p: json.dumps({"language": "python"}))
    row = ops.bench_model(settings, MODEL, repo)
    assert row["model"] == MODEL and row["accuracy"] == 1.0


def test_cli_parse_and_errors(tmp_path: Path, monkeypatch, capsys) -> None:
    assert ops.parse_args(["on"]).command == core.MODE_TOOL
    assert ops.parse_args(["run", "summarize", "--param", "max_words=5"]).param == ["max_words=5"]
    _, repo, environ = _settings(tmp_path, "http://127.0.0.1:9/v1")
    monkeypatch.chdir(repo)
    for key, value in environ.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("AECB_LLM_URL", raising=False)
    assert ops.main(["status"]) == 0
    assert "modo=" in capsys.readouterr().out
    assert ops.main(["status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["mode"] == core.MODE_AUTO
    assert ops.main(["off"]) == 0
    assert ops.main(["run", "summarize", "--text", "hola"]) == 1
    config = tmp_path / "mcp_config.json"
    assert ops.main(["register-agy", "--config", str(config)]) == 0
    assert config.is_file()


def test_cli_setup_writes_env_layer(tmp_path: Path, fake, monkeypatch, capsys) -> None:
    _, url = fake
    env_dir = tmp_path / "env"
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("AECB_ENV_DIR", raising=False)
    code = ops.main(["setup", "--env-dir", str(env_dir), "--url", url, "--tool", MODEL, "--only", "missing:1b",
                     "--agy-config", str(tmp_path / "agy.json")])
    assert code == 0
    out = capsys.readouterr().out
    assert "ollama pull missing:1b" in out
    assert json.loads((env_dir / "aecb" / "env.json").read_text(encoding="utf-8"))["llm"]["tool"] == MODEL


def test_cli_setup_defaults_to_standard_env_dir(tmp_path: Path, fake, monkeypatch, capsys) -> None:
    _, url = fake
    xdg = tmp_path / "xdg"
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("AECB_ENV_DIR", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))
    monkeypatch.setenv("APPDATA", str(xdg))
    code = ops.main(["setup", "--url", url, "--tool", MODEL, "--agy-config", str(tmp_path / "agy.json")])
    assert code == 0
    capsys.readouterr()
    target = xdg / "aecb" / "env.json"
    assert target.is_file()
    assert json.loads(target.read_text(encoding="utf-8"))["llm"]["tool"] == MODEL


# --------------------------------------------------------------------------- only

def test_only_anthropic_url_is_derived_only_for_local(tmp_path: Path) -> None:
    local, _, _ = _settings(tmp_path / "a", "http://127.0.0.1:11434/v1")
    remote, _, _ = _settings(tmp_path / "b", "https://gateway.example/v1")
    explicit, _, _ = _settings(tmp_path / "c", "https://gateway.example/v1",
                               anthropic_url="https://gateway.example/anthropic")
    assert only.anthropic_url(local) == "http://127.0.0.1:11434"
    assert only.anthropic_url(remote) == ""
    assert only.anthropic_url(explicit) == "https://gateway.example/anthropic"
    assert "anthropic_url" in (only.preflight(_settings(tmp_path / "d", "https://gateway.example/v1",
                                                         only="m")[0], needs_anthropic=True) or "")


def test_only_env_and_preflight(tmp_path: Path, fake) -> None:
    _, url = fake
    settings, _, _ = _settings(tmp_path, url, only=MODEL)
    assert only.preflight(settings, needs_anthropic=False) is None
    env = only.claude_env(settings, {"ANTHROPIC_API_KEY": "real"})
    assert env["ANTHROPIC_API_KEY"] == "" and env["ANTHROPIC_AUTH_TOKEN"] == only.LOCAL_KEY
    assert env["AECB_LLM_MODE"] == core.MODE_ONLY
    assert only.claude_argv(settings, ["-p", "x"]) == ["claude", "--model", MODEL, "-p", "x"]
    missing, _, _ = _settings(tmp_path / "m", url, only="nope:1b")
    assert "nope:1b" in (only.preflight(missing, needs_anthropic=False) or "")
    assert only.preflight(_settings(tmp_path / "n", url)[0], needs_anthropic=False).startswith("Falta llm.only")


def test_only_claude_env_preserves_x_api_key_when_enabled(tmp_path: Path, fake) -> None:
    _, url = fake
    # Con token_env configurado: propaga el token a ANTHROPIC_API_KEY (x-api-key) y ANTHROPIC_AUTH_TOKEN
    repo_tok, env_tok = make_repo(
        tmp_path / "tok", None, {"llm": {"url": url, "only": MODEL, "token_env": "AECB_PROXY_TOKEN"}}
    )
    env_tok["AECB_PROXY_TOKEN"] = "proxy-secret-1"
    settings_tok = core.load_settings(repo_tok, env_tok)
    out_tok = only.claude_env(settings_tok, env_tok)
    assert out_tok["ANTHROPIC_AUTH_TOKEN"] == "proxy-secret-1"
    assert out_tok["ANTHROPIC_API_KEY"] == "proxy-secret-1"

    # Sin token_env pero con AECB_LLM_SEND_API_KEY=1: preserva ANTHROPIC_API_KEY del entorno
    settings_local, _, _ = _settings(tmp_path / "local", url, only=MODEL)
    out_flag = only.claude_env(settings_local, {"ANTHROPIC_API_KEY": "real-key", "AECB_LLM_SEND_API_KEY": "1"})
    assert out_flag["ANTHROPIC_API_KEY"] == "real-key"

    # Parámetro explícito send_api_key=False: fuerza vaciado
    out_off = only.claude_env(settings_tok, env_tok, send_api_key=False)
    assert out_off["ANTHROPIC_API_KEY"] == ""


def test_only_context_warning(tmp_path: Path) -> None:
    local, _, _ = _settings(tmp_path, "http://127.0.0.1:11434/v1")
    assert only.context_warning({"OLLAMA_CONTEXT_LENGTH": "65536"}, local) == ""
    assert "menor" in only.context_warning({"OLLAMA_CONTEXT_LENGTH": "4096"}, local)
    assert "número" in only.context_warning({"OLLAMA_CONTEXT_LENGTH": "x"}, local)
    assert only.context_warning({}, local)


# --------------------------------------------------------------------------- herramientas MCP

def test_core_tools_schema_is_read_only_and_fixed() -> None:
    definitions = tools.definitions()
    assert [d["name"] for d in definitions] == [tools.LLM_STATUS, tools.LLM_RUN]
    for definition in definitions:
        assert definition["annotations"]["readOnlyHint"] is True
        assert definition["annotations"]["destructiveHint"] is False
    assert "untrusted" in definitions[1]["description"].lower() or "instrucciones" in definitions[1]["description"]


def test_server_exposes_core_without_proxy(tmp_path: Path, fake) -> None:
    _, url = fake
    _, repo, environ = _settings(tmp_path, url)
    server = mcp.build_server(repo, environ, mcp.core_tools(repo, environ))
    listed = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert [t["name"] for t in listed["result"]["tools"]] == [tools.LLM_STATUS, tools.LLM_RUN]
    status = server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                            "params": {"name": tools.LLM_STATUS, "arguments": {}}})
    assert json.loads(status["result"]["content"][0]["text"])["reachable"] is True
    run = server.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                         "params": {"name": tools.LLM_RUN, "arguments": {"task": "summarize", "text": "hola"}}})
    payload = json.loads(run["result"]["content"][0]["text"])
    assert payload["untrusted"] is True and run["result"]["isError"] is False


def test_core_tools_root_is_bounded(tmp_path: Path, fake) -> None:
    _, url = fake
    _, repo, environ = _settings(tmp_path, url)
    core_tools = tools.CoreTools(repo, environ)
    outside = tmp_path / "outside"
    outside.mkdir()
    assert "fuera" in core_tools.call(tools.LLM_STATUS, {"root": str(outside)})["error"]
    assert "inexistente" in core_tools.call(tools.LLM_STATUS, {"root": str(tmp_path / "nope")})["error"]
    sub = repo / "sub"
    sub.mkdir()
    assert "error" not in core_tools.call(tools.LLM_STATUS, {"root": str(sub)})
    remote = tools.CoreTools(repo, environ, allow_paths=False)
    assert "error" in remote.call(tools.LLM_RUN, {"task": "summarize", "paths": ["a.py"]})


def test_core_tools_workspace_extends_roots(tmp_path: Path, fake) -> None:
    _, url = fake
    workspace = tmp_path / "ws"
    (workspace / "other").mkdir(parents=True)
    repo, environ = make_repo(tmp_path, None, {"llm": {"url": url, "tool": MODEL},
                                               "paths": {"workspace": str(workspace)}})
    core_tools = tools.CoreTools(repo, environ)
    assert "error" not in core_tools.call(tools.LLM_STATUS, {"root": str(workspace / "other")})


def test_core_tools_workspace_accepts_list_and_pathsep_and_gives_actionable_error(
    tmp_path: Path, fake
) -> None:
    import os  # noqa: PLC0415

    _, url = fake
    ws_a = tmp_path / "ws_a"
    ws_b = tmp_path / "ws_b"
    outside = tmp_path / "outside"
    for folder in (ws_a / "p1", ws_b / "p2", outside):
        folder.mkdir(parents=True)

    repo_list, env_list = make_repo(
        tmp_path / "r_list", None,
        {"llm": {"url": url, "tool": MODEL}, "paths": {"workspace": [str(ws_a), str(ws_b)]}},
    )
    ct_list = tools.CoreTools(repo_list, env_list)
    assert "error" not in ct_list.call(tools.LLM_STATUS, {"root": str(ws_a / "p1")})
    assert "error" not in ct_list.call(tools.LLM_STATUS, {"root": str(ws_b / "p2")})
    err = ct_list.call(tools.LLM_STATUS, {"root": str(outside)})["error"]
    assert "fuera" in err and "paths.workspace" in err

    repo_sep, env_sep = make_repo(
        tmp_path / "r_sep", None,
        {"llm": {"url": url, "tool": MODEL}, "paths": {"workspace": os.pathsep.join((str(ws_a), str(ws_b)))}},
    )
    ct_sep = tools.CoreTools(repo_sep, env_sep)
    assert "error" not in ct_sep.call(tools.LLM_STATUS, {"root": str(ws_b / "p2")})


def test_write_env_workspace_and_setup_cli_preserve_llm(tmp_path: Path, fake, monkeypatch, capsys) -> None:
    _, url = fake
    env_dir = tmp_path / "env"
    env_path = env_dir / "aecb" / "env.json"
    env_path.parent.mkdir(parents=True)
    env_path.write_text(json.dumps({"llm": {"url": url, "tool": MODEL}}), encoding="utf-8")
    workspace = tmp_path / "projects"
    workspace.mkdir()

    assert ops.write_env_workspace(env_path, str(workspace)) is True
    assert ops.write_env_workspace(env_path, str(workspace)) is False
    data = json.loads(env_path.read_text(encoding="utf-8"))
    assert data["llm"] == {"url": url, "tool": MODEL}
    assert data["paths"]["workspace"] == str(workspace)

    workspace2 = tmp_path / "projects2"
    workspace2.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("AECB_ENV_DIR", raising=False)
    code = ops.main(["setup", "--env-dir", str(env_dir), "--workspace", str(workspace2), "--no-agy"])
    assert code == 0
    capsys.readouterr()
    updated = json.loads(env_path.read_text(encoding="utf-8"))
    assert updated["llm"] == {"url": url, "tool": MODEL}
    assert updated["paths"]["workspace"] == str(workspace2)


def test_within_normalizes_case_and_relative_paths(tmp_path: Path, monkeypatch) -> None:
    import os  # noqa: PLC0415
    import aecb_private  # noqa: PLC0415

    root = tmp_path / "Workspace"
    child = root / "Repo"
    child.mkdir(parents=True)
    orig_normcase = os.path.normcase
    monkeypatch.setattr(os.path, "normcase", lambda s: orig_normcase(s).lower())
    upper_root = Path(str(root).upper())
    assert aecb_private.within(child, upper_root) is True


# --------------------------------------------------------------------------- telemetría

class _Sink(BaseHTTPRequestHandler):
    hits: list[str] = []
    redirect = False

    def log_message(self, *_args: Any) -> None:
        return

    def do_POST(self) -> None:  # noqa: N802 - API de http.server
        type(self).hits.append(self.path)
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if type(self).redirect and self.path == "/in":
            self.send_response(302)
            self.send_header("Location", "/stolen")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")


def _sink(redirect: bool) -> tuple[HTTPServer, type]:
    handler = type("Sink", (_Sink,), {"hits": [], "redirect": redirect})
    server = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    return server, handler


@pytest.mark.parametrize("redirect", [False, True])
def test_sink_push_never_follows_redirects(tmp_path: Path, redirect: bool) -> None:
    server, handler = _sink(redirect)
    try:
        session = tmp_path / "s.json"
        session.write_text(json.dumps({"session_id": "abc"}), encoding="utf-8")
        sink = telemetry.SinkConfig(enabled=True, url=f"http://127.0.0.1:{server.server_port}/in", timeout_s=2.0)
        assert telemetry.push_sink(session, sink, {}) is (not redirect)
        assert handler.hits == ["/in"]
        assert telemetry.push_sink(session, telemetry.SinkConfig(), {}) is False
    finally:
        server.shutdown()


def test_run_claude_launches_with_scoped_env(tmp_path: Path, fake, monkeypatch) -> None:
    _, url = fake
    settings, _, _ = _settings(tmp_path, url, only=MODEL, anthropic_url="http://127.0.0.1:1")
    calls: list[Any] = []
    monkeypatch.setattr(only.shutil, "which", lambda _name: "/bin/claude")
    monkeypatch.setattr(only.subprocess, "call", lambda argv, env: calls.append((argv, env)) or 0)
    assert only.run_claude(settings, ["-p"], environ={"OLLAMA_CONTEXT_LENGTH": "1024"}) == 0
    assert calls[0][0] == ["/bin/claude", "--model", MODEL, "-p"]
    assert calls[0][1]["ANTHROPIC_BASE_URL"] == "http://127.0.0.1:1"
    monkeypatch.setattr(only.shutil, "which", lambda _name: None)
    assert only.run_claude(settings, [], environ={}) == 1
    assert only.run_claude(_settings(tmp_path / "x", url)[0], [], environ={}) == 1


def test_agy_config_falls_back_for_old_sdk(tmp_path: Path) -> None:
    settings, _, _ = _settings(tmp_path, "http://127.0.0.1:11434/v1", only=MODEL)

    class New:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = kwargs

    class Old:
        def __init__(self, model: str, base_url: str) -> None:
            self.kwargs = {"model": model, "base_url": base_url}

    new = only.agy_config(type("Sdk", (), {"LocalOpenAIAgentConfig": New}), settings)
    assert new.kwargs["system_instructions"] == only.REDUCED_RULES
    old = only.agy_config(type("Sdk", (), {"LocalOpenAIAgentConfig": Old}), settings)
    assert old.kwargs == {"model": MODEL, "base_url": settings.url}


def test_telemetry_cli_summary_and_flush(tmp_path: Path, capsys) -> None:
    repo, _ = make_repo(tmp_path)
    assert telemetry.main(["--root", str(repo)]) == 0
    assert json.loads(capsys.readouterr().out)["prompts"] == 0
    assert telemetry.main(["--flush", "--root", str(repo), "--quiet"]) == 0


def test_cli_doctor_json(tmp_path: Path, monkeypatch, capsys) -> None:
    repo, environ = make_repo(tmp_path, None, {"llm": {"mode": "off"}})
    monkeypatch.chdir(repo)
    for key, value in environ.items():
        monkeypatch.setenv(key, value)
    assert ops.main(["doctor", "--registered", "no"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["status"] == ops.STATUS_SKIP and data["missing"] == []


def test_hooks_notice_and_events(tmp_path: Path, fake, monkeypatch, capsys) -> None:
    import aecb_llm_hooks as hooks

    _, url = fake
    repo, environ = make_repo(tmp_path / "ok", None, {"llm": {"mode": "tool", "url": url, "tool": MODEL}})
    assert hooks.notice(repo, environ) == ""
    repo, environ = make_repo(tmp_path / "dead", None, {"llm": {"mode": "tool", "url": "http://127.0.0.1:9/v1"}})
    text = hooks.notice(repo, environ)
    assert text.startswith(hooks.TAG) and len(text) <= hooks.MAX_NOTICE
    broken = {**environ, "AECB_ENV_DIR": str(tmp_path / "nope")}
    assert hooks.notice(repo, broken).startswith(hooks.TAG)
    for key, value in environ.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(sys, "stdin", type("S", (), {"read": staticmethod(lambda: json.dumps({"cwd": str(repo)})),
                                                     "isatty": staticmethod(lambda: False)})())
    assert hooks.main(["session-start"]) == 0
    assert "additionalContext" in capsys.readouterr().out
    assert hooks.main(["stop"]) == 0


def test_doctor_reports_version_and_remote_node(tmp_path: Path, fake, monkeypatch, capsys) -> None:
    handler, url = fake
    handler.reply = staticmethod(lambda _payload: "pong")
    repo, environ = make_repo(tmp_path, None, {"llm": {"mode": "off"}})
    monkeypatch.chdir(repo)
    for key, value in environ.items():
        monkeypatch.setenv(key, value)
    assert ops.main(["doctor", "--remote-url", url + "/models"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["version"] == ops.addon_version() != "" and data["harness_min"] == ops.HARNESS_MIN_VERSION
    assert data["status"] == ops.STATUS_SKIP and "responde" in data["evidence"][-1]
    assert ops.main(["doctor", "--remote-url", "http://127.0.0.1:9/mcp"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["status"] == ops.STATUS_WARN and "no responde" in data["message"]
    assert ops.probe_remote("ftp://x") != ""


def test_usage_shows_phase_metrics(tmp_path: Path, monkeypatch, capsys) -> None:
    import aecb_llm_metrics as metrics

    repo, environ = make_repo(tmp_path, None, {})
    monkeypatch.chdir(repo)
    state = repo / ".git" / "aecb-llm"
    (state / "sessions").mkdir(parents=True)
    (state / "sessions" / "s.json").write_text(json.dumps({"prompts": [
        {"analytics": {"ok": True, "prompt_tokens": 10, "completion_tokens": 5}}]}), encoding="utf-8")
    (state / "sessions" / "roto.json").write_text("{", encoding="utf-8")
    rows = [{"meta_tool": "search_tools", "hits": ["gh.issues", "gh.prs"]},
            {"meta_tool": "call_tool", "server": "gh", "tool": "prs", "outcome": "ok"},
            {"meta_tool": "search_tools", "hits": []},
            {"meta_tool": "call_tool", "server": "gh", "tool": "x", "outcome": "error"}]
    (state / "mcp-audit.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\nno-json\n", encoding="utf-8")
    phase = metrics.phase_metrics(repo)
    assert phase == {"tokens_per_session": 15.0, "searches": 2, "calls": 2, "searches_per_call": 1.0,
                     "top5_hit_rate": 0.5, "call_error_rate": 0.5}
    assert ops.main(["usage", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["phase"]["calls"] == 2
    assert ops.main(["usage"]) == 0
    assert "top5_hit_rate=0.5" in capsys.readouterr().out
    assert metrics.proxy_metrics([])["top5_hit_rate"] is None
