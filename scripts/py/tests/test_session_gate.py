#!/usr/bin/env python3
"""Pruebas TDD de session_gate.py (Bloque A: RF-03, RF-04, CA-02, CA-03)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import feature_list as fl  # noqa: E402
import session_gate as sg  # noqa: E402


def _git_repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    return root


def _seed_pending_feature(root: Path) -> Path:
    path = fl.resolve_path(root)
    fl.init_list(path, "epic-harness")
    fl.add_feature(path, "F-01", "Cerrar ciclo", ["CA-01"], [sys.executable, "-c", "print('ok')"])
    return path


def test_empty_repo_is_noop_and_creates_no_progress(tmp_path: Path) -> None:
    res = sg.evaluate(tmp_path)
    assert res.decision == sg.DECISION_ALLOW
    assert res.progress_path is None
    assert not (tmp_path / ".agents" / "progress.md").exists()


def test_pending_features_warn_in_manual_and_block_in_auto_or_epic(tmp_path: Path) -> None:
    root = _git_repo(tmp_path)
    _seed_pending_feature(root)

    # Modo manual sin épica activa -> warn + escribe progress.md
    res_warn = sg.evaluate(root, environ={})
    assert res_warn.decision == sg.DECISION_WARN
    assert res_warn.strict is False
    assert res_warn.pending_ids == ("F-01",)
    assert res_warn.progress_path is not None and res_warn.progress_path.is_file()
    progress_text = res_warn.progress_path.read_text(encoding="utf-8")
    assert "F-01" in progress_text and "0/1" in progress_text

    # Modo auto -> block estricto
    res_auto = sg.evaluate(root, environ={"AECB_WORKFLOW_MODE": "auto"})
    assert res_auto.decision == sg.DECISION_BLOCK and res_auto.strict is True
    assert "\n" not in res_auto.reason and len(res_auto.reason) <= sg.ONE_LINE_MAX

    # Épica activa en entorno -> block estricto aunque workflow.mode sea manual
    res_epic = sg.evaluate(root, environ={"AECB_EPIC_ACTIVE": "1"})
    assert res_epic.decision == sg.DECISION_BLOCK and res_epic.strict is True


def test_passes_after_verify_allows_stop(tmp_path: Path) -> None:
    root = _git_repo(tmp_path)
    path = _seed_pending_feature(root)
    assert fl.verify_feature(path, "F-01", root).passed is True
    res = sg.evaluate(root, environ={"AECB_WORKFLOW_MODE": "auto"})
    assert res.decision == sg.DECISION_ALLOW
    assert (root / ".agents" / "progress.md").is_file()


def test_hook_blocks_once_and_avoids_infinite_loop_on_stop_hook_active(tmp_path: Path, monkeypatch, capsys) -> None:
    root = _git_repo(tmp_path)
    _seed_pending_feature(root)
    monkeypatch.setenv("AECB_WORKFLOW_MODE", "auto")

    # 1. Primer Stop en formato agy -> emite JSON {"decision": "continue", "reason": ...} + exit 0
    payload1 = json.dumps({"cwd": str(root), "stop_hook_active": False})
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(payload1))
    assert sg.main(["--hook", "--format", "agy"]) == 0
    out1 = json.loads(capsys.readouterr().out)
    assert out1["decision"] == "continue" and "F-01" in out1["reason"]

    # 2. Reintento con stop_hook_active=True -> degrada a warn (stderr + exit 0, sin JSON continue/block)
    payload2 = json.dumps({"cwd": str(root), "stop_hook_active": True})
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(payload2))
    assert sg.main(["--hook", "--format", "agy"]) == 0
    captured2 = capsys.readouterr()
    assert '"continue"' not in captured2.out and '"block"' not in captured2.out
    assert "F-01" in captured2.err


def test_agy_stop_execution_num_continuation_and_root_conv_id(tmp_path: Path, monkeypatch, capsys) -> None:
    root = _git_repo(tmp_path)
    _seed_pending_feature(root)
    monkeypatch.setenv("AECB_WORKFLOW_MODE", "auto")
    monkeypatch.setenv(sg.ENV_STOP_BLOCK_CAP, "3")

    # executionNum < cap con continuationActive=True -> emite continue
    payload_cont = json.dumps({
        "cwd": str(root),
        "executionNum": 2,
        "continuationActive": True,
        "fullyIdle": True,
        "rootConversationId": "conv-abc-123",
    })
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(payload_cont))
    assert sg.main(["--hook", "--format", "agy"]) == 0
    out_cont = json.loads(capsys.readouterr().out)
    assert out_cont["decision"] == "continue" and "F-01" in out_cont["reason"]
    assert (root / sg.STOP_COUNTS_DIR_REL / "conv-abc-123").is_file()

    # executionNum == cap -> permite parar (sin continue JSON)
    payload_cap = json.dumps({
        "cwd": str(root),
        "executionNum": 3,
        "continuationActive": True,
        "fullyIdle": True,
        "rootConversationId": "conv-abc-123",
    })
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(payload_cap))
    assert sg.main(["--hook", "--format", "agy"]) == 0
    captured_cap = capsys.readouterr()
    assert captured_cap.out == "" and "F-01" in captured_cap.err

    # rootConversationId malicioso no escapa de .agents/.stop_counts/
    payload_trav = json.dumps({
        "cwd": str(root),
        "executionNum": 0,
        "rootConversationId": "../evil",
    })
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(payload_trav))
    assert sg.main(["--hook", "--format", "agy"]) == 0
    assert json.loads(capsys.readouterr().out)["decision"] == "continue"
    assert not (root / ".agents" / "evil").exists()


def test_agy_stop_allows_immediate_exit_on_terminal_reason_or_not_idle(tmp_path: Path, monkeypatch, capsys) -> None:
    root = _git_repo(tmp_path)
    _seed_pending_feature(root)
    monkeypatch.setenv("AECB_WORKFLOW_MODE", "auto")

    for reason in ("ERROR", "USER_CANCELED", "MAX_TOKEN_BUDGET_EXCEEDED"):
        payload = json.dumps({"cwd": str(root), "terminationReason": reason, "executionNum": 0})
        monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(payload))
        assert sg.main(["--hook", "--format", "agy"]) == 0
        captured = capsys.readouterr()
        assert captured.out == "" and captured.err == ""

    payload_busy = json.dumps({"cwd": str(root), "fullyIdle": False, "executionNum": 0})
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(payload_busy))
    assert sg.main(["--hook", "--format", "agy"]) == 0
    captured_busy = capsys.readouterr()
    assert captured_busy.out == "" and captured_busy.err == ""


def test_resolve_stop_block_cap_defaults_and_validation() -> None:
    assert sg.resolve_stop_block_cap({}) == 8
    assert sg.resolve_stop_block_cap({sg.ENV_STOP_BLOCK_CAP: ""}) == 8
    assert sg.resolve_stop_block_cap({sg.ENV_STOP_BLOCK_CAP: "0"}) == 8
    assert sg.resolve_stop_block_cap({sg.ENV_STOP_BLOCK_CAP: "-3"}) == 8
    assert sg.resolve_stop_block_cap({sg.ENV_STOP_BLOCK_CAP: "no-num"}) == 8
    assert sg.resolve_stop_block_cap({sg.ENV_STOP_BLOCK_CAP: "2"}) == 2
    assert sg.resolve_stop_block_cap({sg.ENV_STOP_BLOCK_CAP: "12"}) == 12


def test_claude_hook_exits_2_until_default_cap_and_resets_on_allow(tmp_path: Path, monkeypatch, capsys) -> None:
    root = _git_repo(tmp_path)
    fl_path = _seed_pending_feature(root)
    monkeypatch.setenv("AECB_WORKFLOW_MODE", "auto")
    monkeypatch.delenv(sg.ENV_STOP_BLOCK_CAP, raising=False)
    count_file = root / sg.STOP_COUNT_REL

    for attempt in range(1, sg.DEFAULT_STOP_BLOCK_CAP + 1):
        payload = json.dumps({"cwd": str(root), "stop_hook_active": attempt > 1})
        monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(payload))
        assert sg.main(["--hook", "--format", "claude"]) == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "F-01" in captured.err
        assert count_file.read_text(encoding="utf-8").strip() == str(attempt)

    # Al alcanzar el cap (8), con stop_hook_active=True degrada a warn (stderr + exit 0)
    payload_cap = json.dumps({"cwd": str(root), "stop_hook_active": True})
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(payload_cap))
    assert sg.main(["--hook", "--format", "claude"]) == 0
    captured_cap = capsys.readouterr()
    assert captured_cap.out == ""
    assert "F-01" in captured_cap.err

    # Al pasar verify -> allow y reinicia .stop_block_count a 0
    assert fl.verify_feature(fl_path, "F-01", root).passed is True
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(payload_cap))
    assert sg.main(["--hook", "--format", "claude"]) == 0
    assert count_file.read_text(encoding="utf-8").strip() == "0"


def test_claude_hook_custom_cap_2_and_invalid_cap_fallback(tmp_path: Path, monkeypatch, capsys) -> None:
    root = _git_repo(tmp_path)
    _seed_pending_feature(root)
    monkeypatch.setenv("AECB_WORKFLOW_MODE", "auto")
    monkeypatch.setenv(sg.ENV_STOP_BLOCK_CAP, "2")

    for active in (False, True):
        monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(json.dumps({"cwd": str(root), "stop_hook_active": active})))
        assert sg.main(["--hook", "--format", "claude"]) == 2
        assert "F-01" in capsys.readouterr().err

    # 3er intento con cap=2 -> exit 0 (warn)
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(json.dumps({"cwd": str(root), "stop_hook_active": True})))
    assert sg.main(["--hook", "--format", "claude"]) == 0
    assert "F-01" in capsys.readouterr().err

    # Valor inválido en ENV cae de forma segura a 8 (bloqueo #3 vuelve a salir con 2)
    monkeypatch.setenv(sg.ENV_STOP_BLOCK_CAP, "invalid")
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(json.dumps({"cwd": str(root), "stop_hook_active": True})))
    assert sg.main(["--hook", "--format", "claude"]) == 2
    assert "F-01" in capsys.readouterr().err


def test_corrupt_feature_list_and_cli_handoff(tmp_path: Path) -> None:
    root = _git_repo(tmp_path)
    fl_path = root / ".agents" / "feature_list.json"
    fl_path.parent.mkdir(parents=True)
    fl_path.write_text("{corrupt", encoding="utf-8")

    res = sg.evaluate(root, environ={"AECB_EPIC_ACTIVE": "1"})
    assert res.decision == sg.DECISION_BLOCK
    assert sg.main(["handoff", "--repo", str(root), "--note", "Bearer tok_secret_123456"]) == 0
    text = (root / ".agents" / "progress.md").read_text(encoding="utf-8")
    assert "tok_secret_123456" not in text


def test_team_events_exit_2_with_agent_teams_env_and_task_id(tmp_path: Path, monkeypatch, capsys) -> None:
    root = _git_repo(tmp_path)
    fl_path = _seed_pending_feature(root)

    # Modo manual sin Agent Teams y sin task_id coincidente -> warn (exit 0)
    monkeypatch.delenv("AECB_WORKFLOW_MODE", raising=False)
    monkeypatch.delenv(sg.ENV_AGENT_TEAMS, raising=False)
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(json.dumps({"cwd": str(root), "teammate_name": "dev-1"})))
    assert sg.main(["--hook", "--format", "claude", "--event", "teammate_idle"]) == 0
    captured = capsys.readouterr()
    assert "TEAMMATE-IDLE" in captured.err and "dev-1" in captured.err

    # Con task_id pendiente en TaskCompleted -> exit 2 incluso en modo manual
    payload_task = json.dumps({"cwd": str(root), "task_id": "F-01", "teammate_name": "dev-1"})
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(payload_task))
    assert sg.main(["--hook", "--format", "claude", "--event", "task_completed", "--json"]) == 2
    captured_task = capsys.readouterr()
    out_json = json.loads(captured_task.out)
    assert out_json["decision"] == sg.DECISION_BLOCK
    assert "TASK-COMPLETED" in captured_task.err and "task=F-01" in captured_task.err

    # Con CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1 en CLI -> exit 2
    monkeypatch.setenv(sg.ENV_AGENT_TEAMS, "1")
    assert sg.main(["--repo", str(root), "--event", "teammate_idle", "--json"]) == 2
    captured_cli = capsys.readouterr()
    assert json.loads(captured_cli.out)["decision"] == sg.DECISION_BLOCK
    assert "F-01" in captured_cli.err

    # Una vez verificado -> allow (exit 0)
    assert fl.verify_feature(fl_path, "F-01", root).passed is True
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(payload_task))
    assert sg.main(["--hook", "--format", "claude", "--event", "task_completed"]) == 0
    assert capsys.readouterr().err == ""


def test_team_events_corrupt_feature_list_exits_2(tmp_path: Path, monkeypatch, capsys) -> None:
    root = _git_repo(tmp_path)
    fl_path = root / ".agents" / "feature_list.json"
    fl_path.parent.mkdir(parents=True)
    fl_path.write_text("{corrupt", encoding="utf-8")
    monkeypatch.delenv(sg.ENV_AGENT_TEAMS, raising=False)
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(json.dumps({"cwd": str(root)})))
    assert sg.main(["--hook", "--format", "claude", "--event", "task_completed"]) == 2
    assert "TASK-COMPLETED" in capsys.readouterr().err
