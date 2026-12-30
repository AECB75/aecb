#!/usr/bin/env python3
"""Suite de pruebas para el despliegue automatizado por etiquetas en git_flow_helper.py."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_PY_SCRIPT = _REPO_ROOT / "aecb-factory" / "scripts" / "py" / "git_flow_helper.py"
_HOSTS = {"AECB_HOSTS_SANDBOX": "host-sandbox", "AECB_HOSTS_LIVE": "host-live"}


def _env(with_hosts: bool = True) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("AECB_HOSTS")}
    env.pop("AECB_ENV_DIR", None)
    if with_hosts:
        env.update(_HOSTS)
    return env


def test_dry_run_sandbox_promotion() -> None:
    proc = subprocess.run(
        [sys.executable, str(_PY_SCRIPT), "--action", "promote", "--tag", "v9.9.9-sandbox", "--deploy", "--dry-run"],
        capture_output=True, text=True, check=False, env=_env(),
    )
    assert proc.returncode == 0
    assert "[DRY-RUN]" in proc.stdout and "sandbox" in proc.stdout.lower()
    assert "v9.9.9-sandbox" in proc.stdout and "host-sandbox" in proc.stdout


def test_dry_run_live_promotion() -> None:
    proc = subprocess.run(
        [sys.executable, str(_PY_SCRIPT), "--action", "promote", "--tag", "v9.9.9", "--deploy", "--environment", "live", "--dry-run"],
        capture_output=True, text=True, check=False, env=_env(),
    )
    assert proc.returncode == 0
    assert "[DRY-RUN]" in proc.stdout and "live" in proc.stdout.lower() and "host-live" in proc.stdout


def test_deploy_without_tag_fails() -> None:
    proc = subprocess.run(
        [sys.executable, str(_PY_SCRIPT), "--action", "promote", "--deploy", "--dry-run"],
        capture_output=True, text=True, check=False, env=_env(),
    )
    assert proc.returncode != 0


def test_deploy_without_declared_host_stops_and_explains() -> None:
    proc = subprocess.run(
        [sys.executable, str(_PY_SCRIPT), "--action", "promote", "--tag", "v9.9.9-sandbox", "--deploy", "--dry-run"],
        capture_output=True, text=True, check=False, env=_env(with_hosts=False),
    )
    assert proc.returncode != 0
    assert "hosts.sandbox" in proc.stdout + proc.stderr


def test_rollback_has_health_probe_and_compose_down() -> None:
    import ast

    text = _PY_SCRIPT.read_text(encoding="utf-8")
    assert "health=unhealthy" in text
    assert '"docker", DOCKER_COMPOSE, "down"' in text
    tree = ast.parse(text)
    assert not any(
        isinstance(node, ast.keyword) and node.arg == "shell" and isinstance(node.value, ast.Constant) and node.value.value
        for node in ast.walk(tree)
    )
    assert b"\r\n" not in _PY_SCRIPT.read_bytes()
