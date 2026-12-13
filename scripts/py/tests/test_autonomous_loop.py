#!/usr/bin/env python3
"""Pruebas TDD de autonomous_loop.py (Bloque D: RF-12, CA-07)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import List

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import autonomous_loop as al  # noqa: E402
import feature_list as fl  # noqa: E402

AGENTS_DIR = ".agents"
PROGRESS_NAME = "progress.md"
GOV_DIR = ".governance"
AECB_FILE = "aecb.json"


def _setup_repo(tmp_path: Path) -> Path:
    (tmp_path / ".git").mkdir()
    fl_path = tmp_path / AGENTS_DIR / "feature_list.json"
    fl.init_list(fl_path, "epic-loop-test")
    return fl_path


def test_happy_path_with_agent_cmd_and_progress(tmp_path: Path) -> None:
    fl_path = _setup_repo(tmp_path)
    marker = tmp_path / "ran.txt"
    agent_py = "from pathlib import Path; import sys; Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')"
    fl.add_feature(fl_path, "F-1", "Feature uno", ["pasa"], [sys.executable, "-c", "print('ok-1')"])
    fl.add_feature(fl_path, "F-2", "Feature dos", ["pasa"], [sys.executable, "-c", "print('ok-2')"])

    cfg = al.LoopConfig(
        max_iters=4,
        agent_cmd=(sys.executable, "-c", agent_py, str(marker), "{feature_id}"),
        run_init_first=False,
    )
    res = al.run_loop(tmp_path, cfg)

    assert res.stop_reason == al.STOP_ALL_PASSED
    assert res.iterations_run == 2
    assert res.passed_count == 2
    assert res.total_count == 2
    assert marker.read_text(encoding="utf-8") == "F-2"
    assert res.progress_path is not None and Path(res.progress_path).is_file()


def test_circuit_breaker_on_repeated_failure_ca07(tmp_path: Path, capsys) -> None:
    fl_path = _setup_repo(tmp_path)
    fl.add_feature(fl_path, "F-FAIL", "Criterio roto", ["no pasa"], [sys.executable, "-c", "import sys; sys.exit(1)"])

    rc = al.main(["run", "--repo", str(tmp_path), "--max-iters", "4", "--max-failures", "2", "--no-init", "--json"])
    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["stop_reason"] == al.STOP_CIRCUIT_BREAKER
    assert payload["iterations_run"] == 2
    progress = (tmp_path / AGENTS_DIR / PROGRESS_NAME).read_text(encoding="utf-8")
    assert "Circuit breaker" in progress
    assert "F-FAIL" in progress


def test_max_minutes_and_max_iters_limits(tmp_path: Path) -> None:
    fl_path = _setup_repo(tmp_path)
    fl.add_feature(fl_path, "F-ERR", "Falla", ["fail"], [sys.executable, "-c", "import sys; sys.exit(1)"])

    ticks: List[float] = [0.0, 120.0]
    res_time = al.run_loop(
        tmp_path,
        al.LoopConfig(max_iters=3, max_minutes=1.0, run_init_first=False),
        clock=lambda: ticks.pop(0),
    )
    assert res_time.stop_reason == al.STOP_MAX_MINUTES
    assert res_time.iterations_run == 0

    res_iters = al.run_loop(
        tmp_path,
        al.LoopConfig(max_iters=1, max_consecutive_failures=3, run_init_first=False),
    )
    assert res_iters.stop_reason == al.STOP_MAX_ITERS
    assert res_iters.iterations_run == 1


def test_init_failure_stops_before_iterations(tmp_path: Path) -> None:
    fl_path = _setup_repo(tmp_path)
    fl.add_feature(fl_path, "F-1", "Feature", ["ok"], [sys.executable, "-c", "print('ok')"])
    (tmp_path / GOV_DIR).mkdir()
    (tmp_path / GOV_DIR / AECB_FILE).write_text(
        json.dumps({"session": {"init_cmd": [sys.executable, "-c", "import sys; sys.exit(2)"]}}),
        encoding="utf-8",
    )

    res = al.run_loop(tmp_path, al.LoopConfig(max_iters=2, run_init_first=True))
    assert res.stop_reason == al.STOP_INIT_FAILED
    assert res.iterations_run == 0
    assert (tmp_path / AGENTS_DIR / PROGRESS_NAME).is_file()


def test_security_blocks_agent_cmd_and_verify_cmd(tmp_path: Path) -> None:
    fl_path = _setup_repo(tmp_path)
    fl.add_feature(fl_path, "F-SEC", "Feature", ["ok"], [sys.executable, "-c", "print('ok')"])
    res_agent = al.run_loop(
        tmp_path,
        al.LoopConfig(max_iters=2, agent_cmd=("rm", "-rf", "/"), run_init_first=False),
    )
    assert res_agent.stop_reason == al.STOP_SECURITY

    fl_bad = tmp_path / AGENTS_DIR / "bad_fl.json"
    fl.init_list(fl_bad, "epic-sec")
    fl.add_feature(fl_bad, "F-BAD", "Cmd bloqueado", ["no"], ["rm", "-rf", "/"])
    res_verify = al.run_loop(
        tmp_path,
        al.LoopConfig(max_iters=2, run_init_first=False, feature_list_override=fl_bad),
    )
    assert res_verify.stop_reason == al.STOP_SECURITY


def test_no_manifest_creates_no_progress(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    res = al.run_loop(tmp_path)
    assert res.stop_reason == al.STOP_NO_MANIFEST
    assert res.progress_path is None
    assert not (tmp_path / AGENTS_DIR / PROGRESS_NAME).exists()


def test_timing_signals_placeholders_env_and_aecb_config_defaults(tmp_path: Path) -> None:
    fl_path = _setup_repo(tmp_path)
    gov = tmp_path / ".governance"
    gov.mkdir(parents=True)
    (gov / "aecb.json").write_text(
        json.dumps({"autonomous_loop": {"max_iters": 2, "step_timeout_s": 17.5}}),
        encoding="utf-8",
    )
    out_file = tmp_path / "loop_probe.json"
    probe_py = tmp_path / "probe.py"
    probe_py.write_text(
        "import json, os, sys\n"
        "from pathlib import Path\n"
        f"Path({str(out_file)!r}).write_text(json.dumps({{\n"
        "    'args': sys.argv[1:],\n"
        "    'elapsed': os.environ.get('AECB_LOOP_ELAPSED_S'),\n"
        "    'remaining': os.environ.get('AECB_LOOP_REMAINING_S'),\n"
        "    'iter': os.environ.get('AECB_LOOP_ITER'),\n"
        "    'max_iters': os.environ.get('AECB_LOOP_MAX_ITERS'),\n"
        "}), encoding='utf-8')\n",
        encoding="utf-8",
    )
    fl.add_feature(fl_path, "F-T1", "Signal test", ["ok"], [sys.executable, "-c", "print('ok')"])
    ticks = iter([100.0, 112.5])
    cfg = al.LoopConfig(
        max_minutes=10.0,
        agent_cmd=(
            sys.executable,
            str(probe_py),
            "{elapsed_s}",
            "{remaining_s}",
            "{remaining_min}",
            "{iter}",
            "{max_iters}",
        ),
        run_init_first=False,
    )
    res = al.run_loop(tmp_path, cfg, environ={}, clock=lambda: next(ticks))
    assert res.stop_reason == al.STOP_ALL_PASSED
    assert res.history[0].agent_rc == 0
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert data["args"] == ["12.5", "587.5", "9.8", "1", "2"]
    assert data["elapsed"] == "12.5"
    assert data["remaining"] == "587.5"
    assert data["iter"] == "1"
    assert data["max_iters"] == "2"

    # Also verify config max_iters caps execution when feature always fails
    fl_fail = tmp_path / AGENTS_DIR / "fail_fl.json"
    fl.init_list(fl_fail, "epic-cfg")
    fl.add_feature(fl_fail, "F-C1", "Fail", ["no"], [sys.executable, "-c", "raise SystemExit(1)"])
    res_cap = al.run_loop(
        tmp_path,
        al.LoopConfig(max_consecutive_failures=10, run_init_first=False, feature_list_override=fl_fail),
        environ={},
    )
    assert res_cap.stop_reason == al.STOP_MAX_ITERS
    assert res_cap.iterations_run == 2

