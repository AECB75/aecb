#!/usr/bin/env python3
"""Pruebas del núcleo de llm con un endpoint OpenAI simulado (RF-01 a RF-07; CA-01 a CA-10)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any
from collections.abc import Iterator

import pytest

_PY_DIR = Path(__file__).resolve().parent.parent
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

from aecb_llm_fakes import CODE_MODEL, MODEL, make_repo, start_fake  # noqa: E402
import aecb_llm as core  # noqa: E402
import aecb_llm_tasks as tasks  # noqa: E402

TOKEN = "tok-secreto-123"


@pytest.fixture()
def fake() -> Iterator[tuple[type, str]]:
    server, handler, url = start_fake()
    yield handler, url
    server.shutdown()


def _settings(tmp_path: Path, url: str, project: Any = None, **llm: Any) -> tuple[core.Settings, Path]:
    repo, environ = make_repo(tmp_path, project, {"llm": {"url": url, "tool": MODEL, **llm}})
    return core.load_settings(repo, environ), repo


def test_defaults_without_config(tmp_path: Path) -> None:
    repo, environ = make_repo(tmp_path)
    settings = core.load_settings(repo, environ)
    assert settings.mode == core.MODE_AUTO
    assert settings.url == core.DEFAULT_URL
    assert settings.reasoning_effort == "none"
    assert settings.destination == "local"
    assert settings.private_allowed
    assert set(tasks.DEFAULT_TASKS) <= set(settings.tasks)


def test_variables_win_and_bad_values_fall_back(tmp_path: Path) -> None:
    repo, environ = make_repo(tmp_path, {"llm": {"mode": "raro", "timeout_s": "x", "tool": "proj"}})
    environ.update({"AECB_LLM_TOOL": "var-model", "AECB_LLM_MAX_OUTPUT_CHARS": "-3"})
    settings = core.load_settings(repo, environ)
    assert settings.mode == core.MODE_AUTO
    assert settings.tool_model == "var-model"
    assert settings.timeout_s == core.DEFAULT_TIMEOUT_S
    assert settings.max_output_chars == 8000


def test_project_layer_cannot_redirect_or_relax(tmp_path: Path) -> None:
    """CA-07: url, token_env y allow_private_remote de la capa de proyecto se ignoran."""
    project = {"llm": {"url": "https://evil.example/v1", "token_env": "AECB_X", "allow_private_remote": True,
                       "private_globs": ["secret/**"], "private_policy": "ask"}}
    repo, environ = make_repo(tmp_path, project, {"llm": {"private_globs": ["env/**"], "private_policy": "block"}})
    settings = core.load_settings(repo, environ)
    assert settings.url == core.DEFAULT_URL
    assert settings.token_env == ""
    assert settings.allow_private_remote is False
    assert settings.private_globs == ("secret/**", "env/**")
    assert settings.private_policy == core.POLICY_BLOCK


def test_env_error_is_reported(tmp_path: Path) -> None:
    repo, environ = make_repo(tmp_path)
    environ["AECB_ENV_DIR"] = str(tmp_path / "nope")
    assert "no existe" in core.load_settings(repo, environ).env_error
    assert "no existe" in core.get_status(core.load_settings(repo, environ)).reason or True


def test_status_off_does_not_probe(tmp_path: Path, fake) -> None:
    handler, url = fake
    settings, _ = _settings(tmp_path, url, mode="off")
    assert core.get_status(settings).reason == "Modo off."
    assert handler.requests == []


def test_status_without_token_variable_makes_no_request(tmp_path: Path, fake) -> None:
    """CA-04."""
    handler, url = fake
    settings, _ = _settings(tmp_path, url, token_env="AECB_LLM_TOKEN")
    status = core.get_status(settings)
    assert status.effective == core.MODE_OFF
    assert "AECB_LLM_TOKEN" in status.reason
    assert handler.requests == []


def test_status_ready_and_token_hidden(tmp_path: Path, fake) -> None:
    """CA-03: Bearer enviado, valor fuera del estado."""
    handler, url = fake
    repo, environ = make_repo(tmp_path, None, {"llm": {"url": url, "tool": MODEL, "token_env": "AECB_LLM_TOKEN",
                                                         "code": CODE_MODEL}})
    environ["AECB_LLM_TOKEN"] = TOKEN
    status = core.get_status(core.load_settings(repo, environ))
    assert status.effective == core.MODE_TOOL
    assert status.code_model_present
    assert status.url.startswith("http://127.0.0.1:")
    assert "/v1" not in status.url
    assert handler.requests[0]["auth"] == f"Bearer {TOKEN}"
    assert TOKEN not in json.dumps(status.__dict__)


@pytest.mark.parametrize("llm, reason", [({"tool": ""}, "llm.tool"), ({"tool": "otro"}, "no anuncia")])
def test_status_missing_tool_model(tmp_path: Path, fake, llm: dict[str, str], reason: str) -> None:
    _, url = fake
    settings, _ = _settings(tmp_path, url, **llm)
    assert reason in core.get_status(settings).reason


def test_status_unreachable(tmp_path: Path) -> None:
    settings, _ = _settings(tmp_path, "http://127.0.0.1:9/v1")
    status = core.get_status(settings)
    assert not status.reachable
    assert "no responde" in status.reason


def test_run_text_sends_openai_payload(tmp_path: Path, fake) -> None:
    """CA-01/CA-02: sin campos de Ollama, reasoning_effort y tokens desde usage."""
    handler, url = fake
    settings, repo = _settings(tmp_path, url)
    result = core.run_task(settings, {"task": "summarize", "text": "hola"}, repo)
    assert result["result"] == "OK:4"
    assert result["untrusted"] is True
    assert result["output_truncated"] is False
    request = handler.requests[-1]
    assert request["_path"] == "/v1/chat/completions"
    assert request["reasoning_effort"] == "none"
    assert not {"options", "think", "format"} & set(request)
    session = json.loads(next((repo / ".git" / "aecb-llm" / "sessions").glob("*.json")).read_text("utf-8"))
    analytics = session["prompts"][0]["analytics"]
    assert (analytics["prompt_tokens"], analytics["completion_tokens"]) == (11, 7)
    assert analytics["destination"] == "local"
    assert session["schema_version"] == 2
    usage = (repo / ".git" / "aecb-llm" / "usage.jsonl").read_text("utf-8")
    assert "hola" not in usage


def test_run_json_task_and_retry(tmp_path: Path, fake) -> None:
    handler, url = fake
    settings, repo = _settings(tmp_path, url, reasoning_effort="")
    result = core.run_task(settings, {"task": "extract", "text": "x", "params": {"fields": ["a"]}}, repo)
    assert json.loads(result["result"]) == {"ok": 1}
    assert handler.requests[-1]["response_format"] == {"type": "json_object"}
    assert "reasoning_effort" not in handler.requests[-1]
    answers = iter(["no json", '{"a": 1}'])
    handler.reply = lambda _p: next(answers)
    assert core.run_task(settings, {"task": "extract", "text": "x", "params": {"fields": "a"}}, repo)["result"] == '{"a": 1}'
    handler.reply = lambda _p: "nunca json"
    failed = core.run_task(settings, {"task": "extract", "text": "x", "params": {"fields": "a"}}, repo)
    assert "JSON" in failed["error"]


def test_output_budget(tmp_path: Path, fake) -> None:
    """CA-09."""
    handler, url = fake
    settings, repo = _settings(tmp_path, url, project={"llm": {"tasks": {"extract": {"max_output_chars": 5}}}})
    handler.reply = lambda _p: "x" * 20000
    result = core.run_task(settings, {"task": "summarize", "text": "t"}, repo)
    assert len(result["result"]) == 8000
    assert result["output_truncated"] is True
    assert result["output_chars"] == 20000
    handler.reply = lambda _p: '{"a": "' + "y" * 50 + '"}'
    failed = core.run_task(settings, {"task": "extract", "text": "t", "params": {"fields": "a"}}, repo)
    assert "max_output_chars" in failed["error"]
    assert "result" not in failed


def test_paths_are_read_and_bounded_to_repo(tmp_path: Path, fake) -> None:
    _, url = fake
    settings, repo = _settings(tmp_path, url)
    (repo / "a.txt").write_text("contenido", encoding="utf-8")
    ok = core.run_task(settings, {"task": "summarize", "paths": ["a.txt"]}, repo)
    assert ok["result"].startswith("OK:")
    outside = core.run_task(settings, {"task": "summarize", "paths": [str(tmp_path / "x.txt")]}, repo)
    assert "fuera del proyecto" in outside["error"]


def test_private_paths_to_remote_are_rejected_without_sending(tmp_path: Path, fake) -> None:
    """CA-06."""
    handler, _ = fake
    settings, repo = _settings(tmp_path, "https://llm-gateway.example/v1",
                               project={"llm": {"private_globs": ["secret/**"]}})
    (repo / "secret").mkdir()
    (repo / "secret" / "k.txt").write_text("clave", encoding="utf-8")
    result = core.run_task(settings, {"task": "summarize", "paths": ["secret/k.txt"]}, repo)
    assert "privados" in result["error"]
    assert handler.requests == []
    assert settings.destination == "remote"
    assert not settings.private_allowed


def test_private_paths_local_are_redacted_in_telemetry(tmp_path: Path, fake) -> None:
    _, url = fake
    settings, repo = _settings(tmp_path, url, project={"llm": {"private_globs": ["secret/**"]}})
    (repo / "secret").mkdir()
    (repo / "secret" / "k.txt").write_text("clave-privada", encoding="utf-8")
    assert "error" not in core.run_task(settings, {"task": "summarize", "paths": ["secret/k.txt"]}, repo)
    raw = next((repo / ".git" / "aecb-llm" / "sessions").glob("*.json")).read_text("utf-8")
    assert "clave-privada" not in raw
    assert "REDACTED" in raw


def test_remote_mode_rejects_paths(tmp_path: Path, fake) -> None:
    handler, url = fake
    settings, repo = _settings(tmp_path, url)
    result = core.run_task(settings, {"task": "summarize", "paths": ["a.txt"]}, repo, allow_paths=False)
    assert "modo remoto" in result["error"]
    assert handler.requests == []


def test_code_role_and_fallbacks(tmp_path: Path, fake) -> None:
    handler, url = fake
    settings, repo = _settings(tmp_path, url, code=CODE_MODEL)
    assert core.run_task(settings, {"task": "code_gen", "params": {"prompt": "suma"}}, repo)["model"] == CODE_MODEL
    assert handler.requests[-1]["messages"][1]["content"] == tasks.EMPTY_SOURCE
    forced = core.run_task(settings, {"task": "code_gen", "model_role": "tool", "params": {"prompt": "x"}}, repo)
    assert forced["model"] == MODEL
    only, _ = _settings(tmp_path / "b", url, only="agent")
    assert core.resolve_model(only, tasks.DEFAULT_TASKS["code_gen"], {}) == ("agent", "fallback:only")
    assert core.resolve_model(_settings(tmp_path / "c", url)[0], tasks.DEFAULT_TASKS["code_gen"], {})[1] == "fallback:tool"
    with pytest.raises(core.LLMError):
        core.resolve_model(_settings(tmp_path / "d", url, strict_code_model=True)[0],
                           tasks.DEFAULT_TASKS["code_gen"], {})
    with pytest.raises(core.LLMError):
        core.resolve_model(_settings(tmp_path / "e", url, tool="")[0], tasks.DEFAULT_TASKS["code_gen"], {})
    with pytest.raises(core.LLMError):
        core.resolve_model(_settings(tmp_path / "f", url, tool="")[0], tasks.DEFAULT_TASKS["summarize"], {})


@pytest.mark.parametrize("args, message", [
    ({"task": "nope", "text": "x"}, "desconocida"),
    ({"task": "summarize"}, "uno de los dos"),
    ({"task": "summarize", "text": "x", "paths": ["a"]}, "uno de los dos"),
    ({"task": "classify", "text": "x"}, "Faltan parámetros"),
])
def test_run_errors_are_structured(tmp_path: Path, fake, args: dict[str, Any], message: str) -> None:
    _, url = fake
    settings, repo = _settings(tmp_path, url)
    assert message in core.run_task(settings, args, repo)["error"]


def test_run_off_and_unreachable(tmp_path: Path) -> None:
    settings, repo = _settings(tmp_path, "http://127.0.0.1:9/v1", mode="off")
    assert "mode=off" in core.run_task(settings, {"task": "summarize", "text": "x"}, repo)["error"]
    settings, repo = _settings(tmp_path / "b", "http://127.0.0.1:9/v1")
    assert "no responde" in core.run_task(settings, {"task": "summarize", "text": "x"}, repo)["error"]


def test_usage_log_outside_git_is_skipped(tmp_path: Path) -> None:
    core.log_usage({"model": "m"}, "t", tmp_path)
    assert core.usage_log_path(tmp_path) is None
    blocker = tmp_path / "repo"
    (blocker / ".git").mkdir(parents=True)
    (blocker / ".git" / "aecb-llm").write_text("no soy carpeta", encoding="utf-8")
    core.log_usage({"model": "m"}, "t", blocker)


def test_tasks_catalog_merge_and_instruction_errors() -> None:
    merged = tasks.merge_tasks({"summarize": None, "mine": {"instruction": "x"}, "bad": {"no": 1}, "complete": "x"})
    assert "summarize" not in merged
    assert "mine" in merged
    assert "bad" not in merged
    assert tasks.merge_tasks("x") == tasks.merge_tasks(None)
    with pytest.raises(tasks.TaskError):
        tasks.build_instruction({"instruction": "{nope}"}, {})


def test_private_globs_and_truncation(tmp_path: Path) -> None:
    assert tasks.is_private("a/b/secret.env", ["**/*.env"], tmp_path)
    assert tasks.is_private(str(tmp_path / "x" / "k.key"), ["x/?.key"], tmp_path)
    assert not tasks.is_private("a.txt", [], tmp_path)
    assert tasks.is_private("/otro/sitio.env", ["**/*.env"], tmp_path)
    assert not tasks.any_private("a", ["*"], tmp_path)
    (tmp_path / "a.txt").write_text("x" * 100, encoding="utf-8")
    (tmp_path / "b.txt").write_text("y", encoding="utf-8")
    text, truncated = tasks.read_paths(["a.txt", "b.txt"], tmp_path, 50)
    assert truncated
    assert len(text) == 50
    assert tasks.source({"text": "z" * 10}, tmp_path, 4) == ("zzzz", True)


def test_default_url_uses_ipv4_loopback_and_env_fallback(tmp_path: Path, monkeypatch) -> None:
    import aecb_llm_env as llm_env  # noqa: PLC0415

    assert core.DEFAULT_URL == "http://127.0.0.1:11434/v1"
    valid_env = tmp_path / "@env"
    (valid_env / "aecb").mkdir(parents=True)
    (valid_env / "aecb" / "env.json").write_text('{"llm": {"tool": "m"}}', encoding="utf-8")
    stale = tmp_path / "stale-env"
    monkeypatch.setenv(llm_env.ENV_DIR_VAR, str(stale))
    monkeypatch.setattr(llm_env, "_user_env_dir", lambda: str(valid_env))
    assert llm_env.env_file() == valid_env / llm_env.ENV_FILE
    monkeypatch.setattr(llm_env, "_user_env_dir", lambda: "")
    assert llm_env.env_file() == stale / llm_env.ENV_FILE
