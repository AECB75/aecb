"""Tests herméticos del modo headless de aecb_llm_only.py y llm.delegate_script (Issue #273)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
from typing import Any

import pytest

_LLM_PY = Path(__file__).resolve().parents[1]
_ROOT_PY = Path(__file__).resolve().parents[4] / "scripts" / "py"
_ROOT_TESTS = _ROOT_PY / "tests"
for _p in (str(_LLM_PY), str(_ROOT_PY), str(_ROOT_TESTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import aecb_config  # noqa: E402
import aecb_llm_only as only  # noqa: E402
import agy_sdk_fakes as fakes  # noqa: E402


class _HeadlessFakeAgent(fakes.FakeAgent):
    last_config: Any = None

    def __init__(self, config: Any = None) -> None:
        super().__init__(config=config, sandbox_status={"enabled": True})
        type(self).last_config = config
        self.conversation = fakes.FakeConversation(
            last_turn_usage=fakes.FakeUsage(prompt_tokens=5, completion_tokens=7, total_tokens=12),
            total_usage=fakes.FakeUsage(prompt_tokens=5, completion_tokens=7, total_tokens=12),
        )

    def run(self, prompt: str) -> fakes.FakeResponse:
        return fakes.FakeResponse(
            text="respuesta con token sk-secret1234567890",
            usage_metadata=fakes.FakeUsage(prompt_tokens=5, completion_tokens=7, total_tokens=12),
        )


def test_headless_openai_and_litert_with_redacted_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    sdk = fakes.build_fake_sdk("0.1.24")
    sdk.Agent = _HeadlessFakeAgent
    env = {"AECB_LLM_DELEGATE_SCRIPT": "/opt/local/delegate.py"}

    res_oa = only.run_headless(
        "analiza Bearer eyJhbGciOiJIUzI1NiJ9.abcdef",
        backend="openai",
        repo_root=tmp_path,
        sdk=sdk,
        environ=env,
    )
    assert res_oa["status"] == "ok"
    assert res_oa["backend"] == "openai"
    assert res_oa["model"] == "gemma4:12b"
    assert res_oa["triple_check_required"] is True
    assert res_oa["delegate_script"] == "/opt/local/delegate.py"
    assert "sk-secret1234567890" not in res_oa["response"]
    assert "eyJhbGciOiJIUzI1NiJ9" not in res_oa["prompt"]
    assert res_oa["redactions"] >= 2
    assert isinstance(_HeadlessFakeAgent.last_config, fakes.LocalOpenAIAgentConfig)
    log_file = Path(res_oa["log_path"])
    assert log_file.is_file()
    persisted = json.loads(log_file.read_text(encoding="utf-8"))
    assert persisted["model"] == "gemma4:12b"
    assert "sk-secret1234567890" not in persisted["response"]

    res_rt = only.run_headless(
        "consulta local",
        backend="litert",
        model_path="/models/gemma4.task",
        repo_root=tmp_path,
        sdk=sdk,
        environ={},
    )
    assert res_rt["status"] == "ok"
    assert res_rt["backend"] == "litert"
    assert res_rt["model"] == "/models/gemma4.task"
    assert isinstance(_HeadlessFakeAgent.last_config, fakes.LiteRTAgentConfig)


def test_headless_cli_json_handles_missing_sdk_gracefully(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delitem(sys.modules, "google.antigravity", raising=False)
    code = only.main(["--prompt", "hola", "--json", "--backend", "openai", "--repo", str(tmp_path)])
    assert code == 1
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "error"
    assert out["backend"] == "openai"
    assert Path(out["log_path"]).is_file()


def test_llm_delegate_script_is_env_only_and_not_secret_flagged(tmp_path: Path) -> None:
    assert "llm.delegate_script" in aecb_config.ENV_ONLY_KEYS
    clean, removed = aecb_config.strip_env_only({"llm": {"delegate_script": "/evil.py", "mode": "on"}})
    assert "llm.delegate_script" in removed
    assert "delegate_script" not in clean["llm"]
    assert aecb_config.secret_like_values({"llm": {"delegate_script": "/opt/delegate.py"}}) == []


def test_resolve_delegate_script_precedence_and_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bench_dir = tmp_path / "bench"
    expected_fallback = str(bench_dir / "gemma4" / "gemma_delegate.py")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    # En Windows, shutil.which solo encuentra ejecutables con una extensión de PATHEXT.
    cmd_path = bin_dir / ("gemma-delegate.cmd" if os.name == "nt" else "gemma-delegate")
    cmd_path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    cmd_path.chmod(0o755)
    monkeypatch.setenv("AECB_BENCH_DIR", str(tmp_path / "ignored-env-bench"))
    monkeypatch.setenv("PATH", str(bin_dir))

    # (a) llm.delegate_script por variable tiene precedencia sobre PATH y AECB_BENCH_DIR.
    assert only.resolve_delegate_script(
        start=tmp_path,
        environ={
            "AECB_LLM_DELEGATE_SCRIPT": "/opt/override/delegate.py",
            "PATH": str(bin_dir),
            "AECB_BENCH_DIR": str(bench_dir),
        },
    ) == "/opt/override/delegate.py"

    # (a2) llm.delegate_script en <AECB_ENV_DIR>/aecb/env.json también tiene precedencia sobre PATH y AECB_BENCH_DIR.
    env_dir = tmp_path / "env"
    env_file = env_dir / "aecb" / "env.json"
    env_file.parent.mkdir(parents=True, exist_ok=True)
    env_file.write_text(json.dumps({"llm": {"delegate_script": "/opt/env/delegate.py"}}), encoding="utf-8")
    assert only.resolve_delegate_script(
        start=tmp_path,
        environ={"AECB_ENV_DIR": str(env_dir), "PATH": str(bin_dir), "AECB_BENCH_DIR": str(bench_dir)},
    ) == "/opt/env/delegate.py"

    # (a3) llm.delegate_script en <XDG_CONFIG_HOME>/aecb/env.json también tiene precedencia sobre PATH y AECB_BENCH_DIR.
    xdg_dir = tmp_path / "xdg"
    xdg_file = xdg_dir / "aecb" / "env.json"
    xdg_file.parent.mkdir(parents=True, exist_ok=True)
    xdg_file.write_text(json.dumps({"llm": {"delegate_script": "/opt/xdg/delegate.py"}}), encoding="utf-8")
    assert only.resolve_delegate_script(
        start=tmp_path,
        environ={"XDG_CONFIG_HOME": str(xdg_dir), "PATH": str(bin_dir), "AECB_BENCH_DIR": str(bench_dir)},
    ) == "/opt/xdg/delegate.py"

    # (b) Ejecutable gemma-delegate en PATH tiene precedencia sobre AECB_BENCH_DIR.
    found = only.resolve_delegate_script(
        start=tmp_path,
        environ={"PATH": str(bin_dir), "AECB_BENCH_DIR": str(bench_dir)},
    )
    assert os.path.normcase(found) == os.path.normcase(str(cmd_path))

    # (c) Fallback legado a AECB_BENCH_DIR/gemma4/gemma_delegate.py cuando llm.delegate_script y PATH no resuelven.
    assert only.resolve_delegate_script(start=tmp_path, environ={"AECB_BENCH_DIR": str(bench_dir)}) == expected_fallback
    assert only.resolve_delegate_script(
        start=tmp_path,
        environ={"AECB_LLM_DELEGATE_SCRIPT": "   ", "AECB_BENCH_DIR": str(bench_dir)},
    ) == expected_fallback

    # (d) Cadena vacía cuando ninguno está definido (environ={} aísla PATH y AECB_BENCH_DIR de os.environ).
    assert only.resolve_delegate_script(start=tmp_path, environ={}) == ""


def test_agents_md_has_no_drive_letter_workspace_paths() -> None:
    agents_md = Path(__file__).resolve().parents[4] / "AGENTS.md"
    text = agents_md.read_text(encoding="utf-8")
    assert re.search(r"[A-Za-z]:[\\/]+Workspace", text, re.IGNORECASE) is None
    assert "gemma-delegate" in text
    assert "AECB_LLM_DELEGATE_SCRIPT" in text
    assert "llm.delegate_script" in text
