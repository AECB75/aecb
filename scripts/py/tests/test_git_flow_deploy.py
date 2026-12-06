#!/usr/bin/env python3
"""Suite de pruebas unitarias para el despliegue automatizado por etiquetas en git-flow-helper."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

# Asegurar import de modulos aecb
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_PS_SCRIPT = _REPO_ROOT / "scripts" / "ps1" / "git-flow-helper.ps1"
_SH_SCRIPT = _REPO_ROOT / "scripts" / "sh" / "git-flow-helper.sh"
sys.path.insert(0, str(_REPO_ROOT / "scripts" / "py"))
import doctor_core  # noqa: E402

# sh POSIX real: en Windows, el de Git (no está en el PATH por defecto ni vale el de WSL) (#122, CA-04).
_SH = doctor_core.posix_shell("sh")
requires_sh = pytest.mark.skipif(_SH is None, reason="necesita sh POSIX (en Windows, Git Bash)")
# Sin pwsh (contenedores Linux) estos casos salen SKIP, no FAIL: en Windows el recuento de SKIP
# debe bajar (#122, CA-04).
requires_pwsh = pytest.mark.skipif(shutil.which("pwsh") is None, reason="necesita pwsh")
_HOSTS = {"AECB_HOSTS_SANDBOX": "host-sandbox", "AECB_HOSTS_LIVE": "host-live"}


def _env(with_hosts: bool = True) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("AECB_HOSTS")}
    env.pop("AECB_ENV_DIR", None)
    if with_hosts:
        env.update(_HOSTS)
    return env


@requires_pwsh
def test_dry_run_sandbox_promotion() -> None:
    """Verifica ejecucion en modo -DryRun para promocion a entorno sandbox."""
    proc = subprocess.run(
        [
            "pwsh",
            "-NoProfile",
            "-File",
            str(_PS_SCRIPT),
            "-Action",
            "promote",
            "-Tag",
            "v9.9.9-sandbox",
            "-Deploy",
            "-DryRun",
        ],
        capture_output=True,
        text=True,
        check=False,
        env=_env(),
    )
    assert proc.returncode == 0
    assert "[DRY-RUN]" in proc.stdout
    assert "sandbox" in proc.stdout.lower()
    assert "v9.9.9-sandbox" in proc.stdout
    assert "host-sandbox" in proc.stdout


@requires_pwsh
def test_dry_run_live_promotion() -> None:
    """Verifica ejecucion en modo -DryRun para promocion a entorno live."""
    proc = subprocess.run(
        [
            "pwsh",
            "-NoProfile",
            "-File",
            str(_PS_SCRIPT),
            "-Action",
            "promote",
            "-Tag",
            "v9.9.9",
            "-Deploy",
            "-Environment",
            "live",
            "-DryRun",
        ],
        capture_output=True,
        text=True,
        check=False,
        env=_env(),
    )
    assert proc.returncode == 0
    assert "[DRY-RUN]" in proc.stdout
    assert "live" in proc.stdout.lower()
    assert "host-live" in proc.stdout


@requires_pwsh
def test_deploy_without_tag_throws() -> None:
    """Verifica que la promocion con -Deploy sin -Tag arroje error."""
    proc = subprocess.run(
        [
            "pwsh",
            "-NoProfile",
            "-File",
            str(_PS_SCRIPT),
            "-Action",
            "promote",
            "-Deploy",
            "-DryRun",
        ],
        capture_output=True,
        text=True,
        check=False,
        env=_env(),
    )
    assert proc.returncode != 0


@requires_sh
def test_deploy_without_declared_host_stops_and_explains() -> None:
    """Sin hosts.sandbox en la configuración no hay valor por defecto: para y dice qué falta."""
    cmds = [[_SH, _SH_SCRIPT.as_posix()]]
    if shutil.which("pwsh"):
        cmds.insert(0, ["pwsh", "-NoProfile", "-File", str(_PS_SCRIPT)])
    for cmd in cmds:
        proc = subprocess.run([*cmd, "-Action", "promote", "-Tag", "v9.9.9-sandbox", "-Deploy", "-DryRun"],
                              capture_output=True, text=True, check=False, env=_env(with_hosts=False))
        assert proc.returncode != 0
        assert "hosts.sandbox" in proc.stdout + proc.stderr


@requires_sh
def test_sh_dry_run_uses_declared_host() -> None:
    proc = subprocess.run([_SH, _SH_SCRIPT.as_posix(), "-Action", "promote", "-Tag", "v9.9.9", "-Deploy",
                           "-Environment", "live", "-DryRun"], capture_output=True, text=True, check=False, env=_env())
    assert proc.returncode == 0 and "host-live" in proc.stdout


@requires_sh
def test_sh_delegation_preserves_remaining_args() -> None:
    """git-flow-helper.sh conserva $@ al delegar a aecb.sh complete-task-pr (no lo vacía con shift)."""
    proc = subprocess.run(
        [_SH, _SH_SCRIPT.as_posix(), "--action", "complete-task", "--review-only",
         "--title", "[feat]-[aecb]: prueba de delegacion"],
        capture_output=True, text=True, check=False, cwd=_REPO_ROOT, env=_env(),
    )
    assert proc.returncode != 127
    combined = proc.stdout + proc.stderr
    assert "prueba de delegacion" in combined or "Gobernanza" in combined or "desacoplado" in combined
    assert "--title" not in proc.stderr


def test_sh_rollback_has_health_probe_and_compose_down() -> None:
    text = _SH_SCRIPT.read_text(encoding="utf-8")
    assert "health=unhealthy" in text
    assert "docker compose down" in text
    assert b"\r\n" not in _SH_SCRIPT.read_bytes()


def test_lint_markdown_sh_parses_root_without_shift_in_for(tmp_path: Path) -> None:
    """lint-markdown.sh no usa shift dentro de for ni corrompe --root."""
    lint_sh = _REPO_ROOT / "scripts" / "sh" / "lint-markdown.sh"
    text = lint_sh.read_text(encoding="utf-8")
    assert "for arg in" not in text
    assert b"\r\n" not in lint_sh.read_bytes()
    bash = doctor_core.posix_shell("bash")
    if bash is None:
        pytest.skip("necesita bash POSIX (en Windows, Git Bash)")
    missing_root = tmp_path / "no-config"
    missing_root.mkdir()
    res = subprocess.run(
        [bash, lint_sh.as_posix(), "--root", missing_root.as_posix(), "--check-only", "README.md"],
        capture_output=True, text=True, check=False, cwd=_REPO_ROOT,
    )
    assert res.returncode == 1
    assert f"{missing_root.as_posix()}/.markdownlint.json" in res.stderr


def test_orphan_sh_hooks_directory_removed() -> None:
    assert not (_REPO_ROOT / "scripts" / "sh" / "hooks").exists()
