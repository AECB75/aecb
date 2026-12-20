#!/usr/bin/env python3
"""Pruebas unitarias de hook_config_change.py (Issue #254, CA-01, CA-04)."""

from __future__ import annotations

import io
import json
from pathlib import Path
import sys

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import hook_config_change as hcc  # noqa: E402
import sync_harness  # noqa: E402


def test_hook_config_change_is_mirrored_and_compact() -> None:
    assert "hook_config_change.py" in sync_harness.MIRRORED_PY_MODULES
    lines = (_SCRIPTS_DIR / "hook_config_change.py").read_text(encoding="utf-8").splitlines()
    assert len(lines) <= 220


def test_is_tracked_config_change_matches_settings_skills_and_sources() -> None:
    assert hcc.is_tracked_config_change({"file_path": ".claude/settings.json"}) is True
    assert hcc.is_tracked_config_change({"file_path": r"repo\.claude\settings.local.json"}) is True
    assert hcc.is_tracked_config_change({"file_path": "skills/my-skill/SKILL.md"}) is True
    assert hcc.is_tracked_config_change({"tool_input": {"file_path": "/tmp/x/settings.json"}}) is True
    assert hcc.is_tracked_config_change({"source": "project_settings"}) is True
    assert hcc.is_tracked_config_change({"source": "skills"}) is True
    assert hcc.is_tracked_config_change({"file_path": "src/main.py"}) is False
    assert hcc.is_tracked_config_change({}) is False


def test_record_config_change_redacts_secrets_and_skips_unrelated(tmp_path: Path) -> None:
    assert hcc.record_config_change(tmp_path, {"file_path": "README.md"}) is None
    log_path = tmp_path / hcc.LOG_REL
    assert not log_path.exists()

    gh_tok = "ghp_" + ("A" * 24)
    payload = {
        "source": "project_settings",
        "file_path": ".claude/settings.json",
        "summary": f"Authorization: Bearer tok_super_secret_123 token={gh_tok} api_key=my_secret_value_99",
    }
    rec = hcc.record_config_change(tmp_path, payload)
    assert rec is not None
    assert rec["event"] == "ConfigChange"
    assert rec["redacted_count"] >= 3
    raw = log_path.read_text(encoding="utf-8")
    assert "tok_super_secret_123" not in raw
    assert gh_tok not in raw
    assert "my_secret_value_99" not in raw
    assert "[REDACTED]" in raw
    parsed = json.loads(raw.strip())
    assert parsed["file_path"] == ".claude/settings.json"


def test_record_config_change_truncates_oversized_summary(tmp_path: Path) -> None:
    rec = hcc.record_config_change(tmp_path, {"file_path": "skills/a/SKILL.md", "summary": "x" * 900})
    assert rec is not None
    assert len(rec["summary"]) <= hcc.MAX_FIELD_LEN
    assert rec["summary"].endswith("...")


def test_format_env_export_prevents_shell_injection() -> None:
    assert hcc.format_env_export("BAD-KEY", "val") is None
    assert hcc.format_env_export("1BAD", "val") is None
    assert hcc.format_env_export("KEY;rm", "val") is None
    assert hcc.format_env_export("GOOD_KEY", "line1\nexport EVIL=1") is None
    assert hcc.format_env_export("GOOD_KEY", "a\rb") is None
    assert hcc.format_env_export("GOOD_KEY", "a\x00b") is None

    quoted = hcc.format_env_export("AECB_CWD", "/tmp/dir $(id); rm -rf /")
    assert quoted == "export AECB_CWD='/tmp/dir $(id); rm -rf /'"


def test_handle_cwd_changed_and_cli(tmp_path: Path, monkeypatch, capsys) -> None:
    env_file = tmp_path / "claude.env"
    target_dir = tmp_path / "proj with spaces"
    target_dir.mkdir()

    # Sin CLAUDE_ENV_FILE -> no-op
    assert hcc.handle_cwd_changed({"cwd": str(target_dir)}, environ={}) == 0
    assert not env_file.exists()

    # Directorio inexistente -> no-op
    assert hcc.handle_cwd_changed({"cwd": str(tmp_path / "missing")}, environ={"CLAUDE_ENV_FILE": str(env_file)}) == 0
    assert not env_file.exists()

    # Directorio con comillas simples/metacaracteres -> escape POSIX seguro
    tricky = tmp_path / "dir_$(echo_pwn)'x"
    tricky.mkdir()
    assert hcc.handle_cwd_changed({"cwd": str(tricky)}, environ={"CLAUDE_ENV_FILE": str(env_file)}) == 1
    content = env_file.read_text(encoding="utf-8")
    assert content.startswith("export AECB_CWD=")
    assert "'\"'\"'" in content  # comilla simple escapada de forma segura

    # CLI --event config_change --json
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"file_path": ".claude/settings.local.json", "cwd": str(tmp_path)})))
    assert hcc.main(["--event", "config_change", "--json"]) == 0
    out_cfg = json.loads(capsys.readouterr().out)
    assert out_cfg["recorded"] is True

    # CLI --event cwd_changed --env-file --json
    env_file2 = tmp_path / "cli.env"
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"cwd": str(target_dir)})))
    assert hcc.main(["--event", "cwd_changed", "--env-file", str(env_file2), "--json"]) == 0
    out_cwd = json.loads(capsys.readouterr().out)
    assert out_cwd["written"] == 1
    assert f"export AECB_CWD='{target_dir.resolve()}'" in env_file2.read_text(encoding="utf-8")
