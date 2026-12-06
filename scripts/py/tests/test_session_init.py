#!/usr/bin/env python3
"""Pruebas TDD de session_init.py (Bloque A: RF-02, CA-03)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import session_init as si  # noqa: E402


def test_skip_when_no_init_configured(tmp_path: Path, capsys) -> None:
    res = si.run_init(tmp_path)
    assert res.status == si.STATUS_SKIP and res.command == ()
    assert si.main(["--repo", str(tmp_path), "--hook", "--format", "claude"]) == 0
    assert capsys.readouterr().out.strip() == ""


def test_runs_configured_init_cmd_ok_and_fail(tmp_path: Path, capsys) -> None:
    (tmp_path / ".governance").mkdir()
    (tmp_path / ".governance" / "aecb.json").write_text(
        json.dumps({"session": {"init_cmd": [sys.executable, "-c", "print('env ready')"]}}),
        encoding="utf-8",
    )
    res = si.run_init(tmp_path)
    assert res.status == si.STATUS_OK and "env ready" in res.output

    assert si.main(["--repo", str(tmp_path), "--hook", "--format", "claude"]) == 0
    payload = json.loads(capsys.readouterr().out)
    ctx = payload["hookSpecificOutput"]["additionalContext"]
    assert "\n" not in ctx and len(ctx) <= 160

    (tmp_path / ".governance" / "aecb.json").write_text(
        json.dumps({"session": {"init_cmd": [sys.executable, "-c", "import sys; sys.exit(3)"]}}),
        encoding="utf-8",
    )
    assert si.main(["--repo", str(tmp_path)]) == 1
    assert si.main(["--repo", str(tmp_path), "--hook", "--format", "agy"]) == 0
    err = capsys.readouterr().err
    assert "init" in err.lower()


def test_runs_governance_init_script_and_handles_timeout(tmp_path: Path) -> None:
    if sys.platform == "win32":
        script = tmp_path / ".governance" / "init.ps1"
        script.parent.mkdir(parents=True)
        script.write_text("Write-Output 'ok'\n", encoding="utf-8")
    else:
        script = tmp_path / ".governance" / "init.sh"
        script.parent.mkdir(parents=True)
        script.write_text("#!/usr/bin/env bash\necho ok\n", encoding="utf-8")
        res = si.run_init(tmp_path)
        assert res.status == si.STATUS_OK and "ok" in res.output

    (tmp_path / ".governance" / "aecb.json").write_text(
        json.dumps({"session": {"init_cmd": [sys.executable, "-c", "import time; time.sleep(5)"]}}),
        encoding="utf-8",
    )
    res_to = si.run_init(tmp_path, timeout_s=1.0)
    assert res_to.status == si.STATUS_FAIL and "timeout" in res_to.output.lower()


def test_rejects_dangerous_init_cmd(tmp_path: Path) -> None:
    (tmp_path / ".governance").mkdir()
    (tmp_path / ".governance" / "aecb.json").write_text(
        json.dumps({"session": {"init_cmd": ["rm", "-rf", "/"]}}),
        encoding="utf-8",
    )
    res = si.run_init(tmp_path)
    assert res.status == si.STATUS_FAIL
