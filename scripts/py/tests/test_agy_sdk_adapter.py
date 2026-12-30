"""Tests herméticos para scripts/py/agy_sdk_adapter.py (Issue #272)."""

from __future__ import annotations

import builtins
import json
from pathlib import Path
import sys

import pytest

_PY_DIR = Path(__file__).resolve().parents[1]
_TESTS_DIR = Path(__file__).resolve().parent
for _p in (str(_PY_DIR), str(_TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import agy_sdk_adapter as adapter  # noqa: E402
import agy_sdk_fakes as fakes  # noqa: E402
import doctor_agy  # noqa: E402
import doctor_core  # noqa: E402


def _make_mini_repo(tmp_path: Path) -> Path:
    (tmp_path / "rules").mkdir(parents=True)
    (tmp_path / "rules" / "AGENTS.md").write_text("# Reglas canónicas AECB\n", encoding="utf-8")
    (tmp_path / ".governance").mkdir(parents=True)
    (tmp_path / ".governance" / "aecb-profiles.json").write_text(
        json.dumps({"profiles": ["python"]}), encoding="utf-8"
    )
    for skill in ("security-review", "python-patterns"):
        sdir = tmp_path / "skills" / skill
        sdir.mkdir(parents=True)
        (sdir / "SKILL.md").write_text(f"---\nname: {skill}\ndescription: test\n---\n", encoding="utf-8")
    return tmp_path


def test_soft_dependency_without_sdk_installed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name.startswith("google.antigravity"):
            raise ImportError("No module named 'google.antigravity'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    monkeypatch.delitem(sys.modules, "google.antigravity", raising=False)
    status = adapter.sdk_status(start=tmp_path, environ={})
    assert status.available is False
    assert status.python_ok is True
    assert status.min_python == "3.12"
    assert "openai" in status.supported_backends
    assert "litert" in status.supported_backends
    assert "local" not in status.supported_backends
    assert status.reason

    with pytest.raises(adapter.SDKUnavailableError):
        adapter.load_sdk()


def test_sdk_status_with_fake_and_paid_budget() -> None:
    sdk = fakes.build_fake_sdk("0.1.24")
    st_free = adapter.sdk_status(sdk=sdk, environ={"AECB_BUDGET": "0"})
    assert st_free.available is True
    assert st_free.version == "0.1.24"
    assert st_free.supported_backends == ("openai", "litert")

    st_paid = adapter.sdk_status(sdk=sdk, environ={"AECB_BUDGET": "10"})
    assert st_paid.available is True
    assert "local" in st_paid.supported_backends
    assert st_paid.to_dict()["version"] == "0.1.24"


def test_openai_and_litert_configs_load_rules_skills_and_security(tmp_path: Path) -> None:
    repo = _make_mini_repo(tmp_path)
    sdk = fakes.build_fake_sdk()
    opts = adapter.AgentOptions(
        workspaces=(repo,),
        repo_root=repo,
        timeout_seconds=90.0,
        save_dir=repo / ".agents" / "sessions",
        conversation_id="a" * 32,
    )

    cfg_oa = adapter.build_openai_config(
        "gemma4:12b",
        "http://127.0.0.1:11434/v1",
        sdk=sdk,
        options=opts,
    )
    assert isinstance(cfg_oa, fakes.LocalOpenAIAgentConfig)
    assert cfg_oa.model == "gemma4:12b"
    assert "Reglas canónicas AECB" in cfg_oa.system_instructions
    assert any(p.endswith("security-review") for p in cfg_oa.skills_paths)
    assert any(p.endswith("python-patterns") for p in cfg_oa.skills_paths)
    assert len(cfg_oa.policies) == 3
    assert cfg_oa.policies[0].kind == "workspace_only"
    assert cfg_oa.policies[1].kind == "deny"
    assert cfg_oa.policies[1].target == fakes.BuiltinTools.RUN_COMMAND.value
    assert cfg_oa.policies[1].when({"BypassSandbox": True}) is True
    assert cfg_oa.policies[1].when({"BypassSandbox": False}) is False
    assert cfg_oa.policies[2].kind == "allow_all"
    assert cfg_oa.capabilities.run_command_config.enable_sandbox is True
    assert cfg_oa.capabilities.run_command_config.enable_daemons is False
    assert cfg_oa.capabilities.run_command_config.timeout_seconds == 90.0

    cfg_rt = adapter.build_litert_config("/models/gemma.task", sdk=sdk, options=opts)
    assert isinstance(cfg_rt, fakes.LiteRTAgentConfig)
    assert cfg_rt.model_path == "/models/gemma.task"
    assert cfg_rt.policies[0].kind == "workspace_only"


def test_build_security_policies_requires_workspace() -> None:
    sdk = fakes.build_fake_sdk()
    with pytest.raises(ValueError, match="workspace"):
        adapter.build_security_policies(sdk, [])


def test_local_agent_config_blocked_without_budget(tmp_path: Path) -> None:
    sdk = fakes.build_fake_sdk()
    opts = adapter.AgentOptions(workspaces=(tmp_path,))

    with pytest.raises(adapter.BudgetBlockedError):
        adapter.build_local_agent_config("gemini-pro", sdk=sdk, options=opts, start=tmp_path, environ={})

    with pytest.raises(adapter.BudgetBlockedError):
        adapter.build_local_agent_config(
            "gemini-pro", sdk=sdk, options=opts, start=tmp_path, environ={"AECB_BUDGET": "0"}
        )

    cfg = adapter.build_local_agent_config(
        "gemini-pro", sdk=sdk, options=opts, start=tmp_path, environ={"AECB_BUDGET": "5"}
    )
    assert isinstance(cfg, fakes.LocalAgentConfig)
    assert cfg.model == "gemini-pro"
    assert cfg.policies[0].kind == "workspace_only"


def test_conversation_id_min_length_enforced(tmp_path: Path) -> None:
    sdk = fakes.build_fake_sdk()
    opts = adapter.AgentOptions(workspaces=(tmp_path,), conversation_id="short-id")
    with pytest.raises(ValueError, match="32"):
        adapter.build_openai_config("gemma4:12b", "http://127.0.0.1:11434/v1", sdk=sdk, options=opts)


def test_read_sandbox_status_and_extract_usage_without_deprecated_step() -> None:
    agent = fakes.FakeAgent(sandbox_status={"enabled": True, "backend": "bwrap"})
    status = adapter.read_sandbox_status(agent)
    assert status["enabled"] is True
    assert status["backend"] == "bwrap"
    assert adapter.read_sandbox_status(object()) == {"available": False}

    resp = fakes.FakeResponse(usage_metadata=fakes.FakeUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15))
    conv = fakes.FakeConversation(
        last_turn_usage=fakes.FakeUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
        total_usage=fakes.FakeUsage(prompt_tokens=100, completion_tokens=40, total_tokens=140),
        trajectory_usages=[fakes.FakeUsage(prompt_tokens=90, completion_tokens=35, total_tokens=125)],
        steps=[fakes.DeprecatedStep()],  # si se leyera Step.usage_metadata lanzaría AssertionError
    )
    usage = adapter.extract_usage(response=resp, conversation=conv)
    assert usage["response_usage"]["total_tokens"] == 15
    assert usage["last_turn_usage"]["total_tokens"] == 15
    assert usage["total_usage"]["total_tokens"] == 140
    assert len(usage["trajectory_usages"]) == 1
    assert usage["trajectory_usages"][0]["total_tokens"] == 125


def test_quarantine_subagent_config_only_view_file_and_untrusted() -> None:
    sdk = fakes.build_fake_sdk()
    for name in ("quarantine-reader", "secdev-quarantine-reader"):
        cfg = adapter.build_quarantine_subagent_config(sdk, name=name)
        assert cfg.name == name
        assert cfg.capabilities.enabled_tools == [fakes.BuiltinTools.VIEW_FILE]
        assert "untrusted" in cfg.system_instructions.lower()

    wrapped = adapter.tag_untrusted_output("texto externo", source="quarantine-reader")
    assert wrapped == {"untrusted": True, "source": "quarantine-reader", "data": "texto externo"}

    with pytest.raises(ValueError, match="quarantine"):
        adapter.build_quarantine_subagent_config(sdk, name="arbitrary-writer")


def test_doctor_agy_doc01_includes_sdk_probe_evidence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(doctor_core, "which", lambda name: None)
    monkeypatch.setattr(
        adapter,
        "sdk_status",
        lambda **_kw: adapter.SDKStatus(False, "", True, "3.12", ("openai", "litert"), "no instalado"),
    )
    ctx = doctor_agy.AgyContext(tmp_path, tmp_path / "plugin", tmp_path, tmp_path, None)
    res = doctor_agy.check_runtime(ctx)
    assert res.status == doctor_core.STATUS_SKIP
    assert any("google-antigravity" in e for e in res.evidence)
    assert any("SKIP" in e for e in res.evidence)
