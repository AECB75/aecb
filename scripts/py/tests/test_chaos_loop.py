#!/usr/bin/env python3
"""Pruebas TDD de chaos_loop.py y autonomous_loop.py --mode chaos (Issue #257)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import List

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import autonomous_loop as al  # noqa: E402
import feature_list as fl  # noqa: E402
import runtime_probe as rp  # noqa: E402

AGENTS_DIR = ".agents"
PROGRESS_FILE = "progress.md"


def _setup_repo(tmp_path: Path, slo_budget: dict | None = None) -> tuple[Path, dict[str, str]]:
    (tmp_path / ".git").mkdir(exist_ok=True)
    fl_path = tmp_path / AGENTS_DIR / "feature_list.json"
    fl.init_list(fl_path, "epic-chaos-test")
    env: dict[str, str] = {}
    if slo_budget is not None:
        env_dir = tmp_path / "@env"
        (env_dir / "aecb").mkdir(parents=True, exist_ok=True)
        (env_dir / "aecb" / "env.json").write_text(
            json.dumps({"runtime": {"slo_budget": slo_budget}}),
            encoding="utf-8",
        )
        env["AECB_ENV_DIR"] = str(env_dir)
    return fl_path, env


def test_standard_mode_default_is_unchanged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fl_path, env = _setup_repo(tmp_path)
    fl.add_feature(fl_path, "F-STD", "Modo estandar", ["ok"], [sys.executable, "-c", "print('ok')"])
    called = False

    def _fail_probe(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("runtime_probe no debe invocarse en modo standard")

    monkeypatch.setattr(rp, "probe", _fail_probe)
    cfg = al.LoopConfig(max_iters=2, run_init_first=False)
    assert cfg.mode == "standard"
    res = al.run_loop(tmp_path, cfg, environ=env)

    assert res.stop_reason == al.STOP_ALL_PASSED
    assert res.chaos_report is None
    assert called is False


def test_chaos_happy_path_redacts_logs_and_skips_rollback(tmp_path: Path) -> None:
    import chaos_loop as cl

    fl_path, env = _setup_repo(tmp_path)
    fl.add_feature(fl_path, "F-OK", "Chaos ok", ["pasa"], [sys.executable, "-c", "print('ok')"])
    log_file = tmp_path / "app.log"
    secret = "sk-proj-1234567890abcdefghijklmnop"
    stress_py = (
        "from pathlib import Path; import sys; "
        "Path(sys.argv[1]).write_text('INFO start token=' + sys.argv[2] + ' iter=' + sys.argv[3] + '\\n', encoding='utf-8')"
    )
    rollback_marker = tmp_path / "rolled_back.txt"
    rb_py = "from pathlib import Path; import sys; Path(sys.argv[1]).write_text('rb', encoding='utf-8')"

    cfg = al.LoopConfig(
        max_iters=2,
        run_init_first=False,
        mode=cl.MODE_CHAOS,
        chaos=cl.ChaosOptions(
            chaos_cmd=(sys.executable, "-c", stress_py, str(log_file), secret, "{iter}"),
            probe_logs=(log_file,),
            rollback_cmd=(sys.executable, "-c", rb_py, str(rollback_marker)),
        ),
    )
    res = al.run_loop(tmp_path, cfg, environ=env)

    assert res.stop_reason == al.STOP_ALL_PASSED
    assert res.chaos_report is not None
    assert res.chaos_report["mode"] == "chaos"
    assert res.chaos_report["last_probe_status"] == rp.STATUS_OK
    assert res.chaos_report["rollback_recommended"] is False
    assert res.chaos_report["rollback_executed"] is False
    assert not rollback_marker.exists()
    assert len(res.chaos_report["stress_events"]) == 1
    assert secret not in json.dumps(res.to_dict(), ensure_ascii=False)
    progress = (tmp_path / AGENTS_DIR / PROGRESS_FILE).read_text(encoding="utf-8")
    assert secret not in progress


def test_chaos_slo_breach_triggers_circuit_breaker_and_safe_rollback(tmp_path: Path) -> None:
    import chaos_loop as cl

    fl_path, env = _setup_repo(tmp_path, slo_budget={"max_errors": 0})
    # Verify command itself succeeds, so only the chaos SLO breach prevents passing.
    fl.add_feature(fl_path, "F-BREACH", "SLO breach", ["no pasa"], [sys.executable, "-c", "print('ok')"])
    log_file = tmp_path / "svc.log"
    secret = "ghp_1234567890abcdefghijklmnopqrstuvwxyz1234"
    stress_py = (
        "from pathlib import Path; import sys; "
        "Path(sys.argv[1]).write_text('ERROR boom token=' + sys.argv[2] + '\\n', encoding='utf-8')"
    )
    state_file = tmp_path / "state.txt"
    state_file.write_text("dirty", encoding="utf-8")
    rb_py = "from pathlib import Path; import sys; Path(sys.argv[1]).write_text('restored', encoding='utf-8')"

    cfg = al.LoopConfig(
        max_iters=4,
        max_consecutive_failures=2,
        run_init_first=False,
        mode=cl.MODE_CHAOS,
        chaos=cl.ChaosOptions(
            chaos_cmd=(sys.executable, "-c", stress_py, str(log_file), secret),
            probe_logs=(log_file,),
            rollback_cmd=(sys.executable, "-c", rb_py, str(state_file)),
        ),
    )
    res = al.run_loop(tmp_path, cfg, environ=env)

    assert res.stop_reason == al.STOP_CIRCUIT_BREAKER
    assert res.iterations_run == 2
    assert res.passed_count == 0
    assert state_file.read_text(encoding="utf-8") == "restored"
    report = res.chaos_report
    assert report is not None
    assert report["last_probe_status"] == rp.STATUS_BREACHED
    assert report["rollback_recommended"] is True
    assert report["rollback_executed"] is True
    assert report["rollback_rc"] == 0
    assert secret not in json.dumps(report, ensure_ascii=False)
    loaded = fl.load(fl_path)
    assert loaded is not None and loaded.features[0].passes is False


def test_chaos_max_iters_without_rollback_cmd_recommends_safe_hint(tmp_path: Path) -> None:
    import chaos_loop as cl

    fl_path, env = _setup_repo(tmp_path)
    fl.add_feature(fl_path, "F-FAIL", "Falla", ["no"], [sys.executable, "-c", "import sys; sys.exit(1)"])

    cfg = al.LoopConfig(
        max_iters=1,
        max_consecutive_failures=3,
        run_init_first=False,
        mode=cl.MODE_CHAOS,
        chaos=cl.ChaosOptions(),
    )
    res = al.run_loop(tmp_path, cfg, environ=env)

    assert res.stop_reason == al.STOP_MAX_ITERS
    assert res.chaos_report is not None
    assert res.chaos_report["rollback_recommended"] is True
    assert res.chaos_report["rollback_executed"] is False
    assert res.chaos_report["rollback_cmd"] == cl.DEFAULT_ROLLBACK_HINT
    assert res.chaos_report["rollback_blocked_reason"] == ""


def test_chaos_max_minutes_blocks_dangerous_rollback_cmd(tmp_path: Path) -> None:
    import chaos_loop as cl

    fl_path, env = _setup_repo(tmp_path)
    fl.add_feature(fl_path, "F-TIME", "Timeout", ["no"], [sys.executable, "-c", "print('ok')"])
    ticks: List[float] = [0.0, 120.0]

    cfg = al.LoopConfig(
        max_iters=3,
        max_minutes=1.0,
        run_init_first=False,
        mode=cl.MODE_CHAOS,
        chaos=cl.ChaosOptions(rollback_cmd=("rm", "-rf", "/")),
    )
    res = al.run_loop(tmp_path, cfg, environ=env, clock=lambda: ticks.pop(0))

    assert res.stop_reason == al.STOP_MAX_MINUTES
    assert res.chaos_report is not None
    assert res.chaos_report["rollback_recommended"] is True
    assert res.chaos_report["rollback_executed"] is False
    assert res.chaos_report["rollback_rc"] == 126
    assert res.chaos_report["rollback_cmd"] == ""
    assert res.chaos_report["rollback_blocked_reason"] != ""


def test_chaos_security_violation_in_chaos_cmd_skips_auto_rollback(tmp_path: Path) -> None:
    import chaos_loop as cl

    fl_path, env = _setup_repo(tmp_path)
    fl.add_feature(fl_path, "F-SEC", "Chaos peligroso", ["no"], [sys.executable, "-c", "print('ok')"])
    marker = tmp_path / "should_not_run.txt"
    rb_py = "from pathlib import Path; import sys; Path(sys.argv[1]).write_text('ran', encoding='utf-8')"

    cfg = al.LoopConfig(
        max_iters=2,
        run_init_first=False,
        mode=cl.MODE_CHAOS,
        chaos=cl.ChaosOptions(
            chaos_cmd=("rm", "-rf", "/"),
            rollback_cmd=(sys.executable, "-c", rb_py, str(marker)),
        ),
    )
    res = al.run_loop(tmp_path, cfg, environ=env)

    assert res.stop_reason == al.STOP_SECURITY
    assert res.chaos_report is not None
    assert res.chaos_report["rollback_recommended"] is True
    assert res.chaos_report["rollback_executed"] is False
    assert not marker.exists()


def test_chaos_agent_remediates_probe_breach_and_passes(tmp_path: Path) -> None:
    import chaos_loop as cl

    fl_path, env = _setup_repo(tmp_path, slo_budget={"max_errors": 0})
    fl.add_feature(fl_path, "F-FIX", "Remedia fallo", ["ok"], [sys.executable, "-c", "print('ok')"])
    log_file = tmp_path / "remediate.log"
    stress_py = "from pathlib import Path; import sys; Path(sys.argv[1]).write_text('ERROR transient\\n', encoding='utf-8')"
    fix_py = "from pathlib import Path; import sys; Path(sys.argv[1]).write_text('INFO recovered\\n', encoding='utf-8')"

    cfg = al.LoopConfig(
        max_iters=2,
        run_init_first=False,
        agent_cmd=(sys.executable, "-c", fix_py, str(log_file)),
        mode=cl.MODE_CHAOS,
        chaos=cl.ChaosOptions(
            chaos_cmd=(sys.executable, "-c", stress_py, str(log_file)),
            probe_logs=(log_file,),
        ),
    )
    res = al.run_loop(tmp_path, cfg, environ=env)

    assert res.stop_reason == al.STOP_ALL_PASSED
    assert res.chaos_report is not None
    assert len(res.chaos_report["probes"]) == 2
    assert res.chaos_report["probes"][0]["status"] == rp.STATUS_BREACHED
    assert res.chaos_report["probes"][1]["status"] == rp.STATUS_OK
    assert res.chaos_report["rollback_recommended"] is False


def test_chaos_cli_json_and_health_url_probe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    fl_path, env = _setup_repo(tmp_path, slo_budget={"max_latency_ms": 500})
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    fl.add_feature(fl_path, "F-CLI", "CLI chaos", ["ok"], [sys.executable, "-c", "print('ok')"])
    monkeypatch.setattr(
        rp,
        "check_health",
        lambda url, timeout_s=rp.HTTP_TIMEOUT_S: rp.HealthCheck(url=url, ok=True, status_code=200, latency_ms=12, error=""),
    )
    log_file = tmp_path / "cli.log"
    log_file.write_text("INFO healthy\n", encoding="utf-8")

    rc = al.main([
        "run", "--repo", str(tmp_path), "--mode", "chaos",
        "--probe-url", "http://127.0.0.1:8080/health",
        "--probe-log", str(log_file),
        "--no-init", "--json",
    ])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["stop_reason"] == al.STOP_ALL_PASSED
    assert payload["chaos_report"]["last_probe_status"] == rp.STATUS_OK
    assert payload["chaos_report"]["probes"][0]["health"][0]["status_code"] == 200
