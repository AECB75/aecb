#!/usr/bin/env python3
"""Pruebas de la guarda de push y --no-verify y del pre-push en clones nuevos (#324, ADR-0010)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import doctor_checks  # noqa: E402
import doctor_core  # noqa: E402
import install_git_hooks as igh  # noqa: E402
import push_guard  # noqa: E402
import session_init  # noqa: E402

POLICY = json.dumps({"git": {"protected_branches": ["main", "sandbox", "live"]}})


def _git(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                          cwd=cwd, capture_output=True, text=True, check=False)


def _repo(path: Path, policy: str = POLICY, branch: str = "feat/x/y") -> Path:
    path.mkdir(parents=True)
    _git("init", "-q", "-b", branch, cwd=path)
    if policy:
        (path / ".governance").mkdir()
        (path / ".governance" / "aecb.json").write_text(policy, encoding="utf-8")
    return path


@pytest.fixture(autouse=True)
def _isolated_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "xdg"))
    monkeypatch.delenv(push_guard.PROMOTE_VAR, raising=False)


DENIED = [
    "git commit --no-verify -m x", "git commit -n -m x", "git commit -anm x", "git push --no-verify",
    "git push --no-veri origin feat/x/y", "FOO=1 git commit --no-verify", "sudo git merge --no-verify feat/x/z",
    "git push origin main", "git push origin HEAD:sandbox", "git push origin feat/x/y:refs/heads/live",
    "git push origin feat/x/y main", "git push --delete origin live", "git push origin :live", "git push --all",
    "git push --mirror", "git push origin 'refs/heads/*:refs/heads/*'", "git status && git push origin main",
    "git push origin +main", "AECB_PROMOTE_FF=1 git push --force origin live", "AECB_PROMOTE_FF=1 git push origin :live",
]
ALLOWED = [
    "git commit -m 'explica --no-verify'", "git commit -am 'x -n'", "git commit -m '-n'", "git log -n 3",
    "git push -n origin main", "git push", "git push origin feat/x/y", "git push origin --tags", "git merge -n feat/x/z",
    "git push origin origin/main:feat/x/y", "AECB_PROMOTE_FF=1 git push origin origin/main:sandbox",
    "git commit -m 'nota\ngit push origin main'", "cat > doc.md <<'EOF'\ngit push origin main\nEOF",
    "echo git push origin main", "$env:AECB_PROMOTE_FF='1'; git push origin sandbox:live", "",
]


@pytest.mark.parametrize("command", DENIED)
def test_denies_even_without_local_hooks(command: str, tmp_path: Path) -> None:
    assert push_guard.command_rejection(command, {}, _repo(tmp_path / "r")).startswith("[PUSH-GUARD]"), command


@pytest.mark.parametrize("command", ALLOWED)
def test_allows_normal_work(command: str, tmp_path: Path) -> None:
    assert push_guard.command_rejection(command, {}, _repo(tmp_path / "r")) == "", command


def test_uses_the_repo_where_the_push_runs(tmp_path: Path) -> None:
    protected = _repo(tmp_path / "protected", branch="main")
    free = _repo(tmp_path / "free", policy="", branch="main")
    assert push_guard.command_rejection("git push", {}, protected)
    assert push_guard.command_rejection("git push", {}, free) == ""
    assert push_guard.command_rejection(f"cd {protected.as_posix()} && git push", {}, free)
    assert push_guard.command_rejection(f"git -C {protected.as_posix()} push", {}, free)
    assert push_guard.command_rejection("git push origin main", {push_guard.PROMOTE_VAR: "1"}, protected) == ""


@pytest.mark.parametrize("fmt,payload", [
    ("claude", {"tool_input": {"command": "git push origin live"}}),
    ("agy", {"toolCall": {"args": {"CommandLine": "git push origin live"}}}),
])
def test_hook_safety_denies_in_both_harnesses(fmt: str, payload: dict, tmp_path: Path) -> None:
    proc = subprocess.run([sys.executable, str(_SCRIPTS_DIR / "hook_safety.py"), "--format", fmt],
                          input=json.dumps(payload), cwd=_repo(tmp_path / "r"), capture_output=True, text=True, check=False)
    assert proc.returncode == 0 and "deny" in proc.stdout and "PUSH-GUARD" in proc.stdout


def test_global_template_protects_new_clones(tmp_path: Path) -> None:
    origin = _repo(tmp_path / "origin")
    (origin / ".githooks").mkdir()
    (origin / ".githooks" / "pre-push").write_text("#!/bin/sh\necho REPO-HOOK >&2\nexit 1\n", encoding="utf-8")
    _git("add", "-A", cwd=origin)
    _git("commit", "-q", "-m", "init", cwd=origin)

    assert igh.main(["--global-template"]) == 0
    assert igh.main(["--global-template"]) == 0
    clone = tmp_path / "clone"
    _git("clone", "-q", str(origin), str(clone), cwd=tmp_path)
    pushed = _git("push", "origin", "HEAD:refs/heads/feat/x/z", cwd=clone)
    assert pushed.returncode != 0 and "REPO-HOOK" in pushed.stderr

    (clone / ".githooks" / "pre-push").unlink()
    assert _git("push", "origin", "HEAD:refs/heads/feat/x/z", cwd=clone).returncode == 0

    assert igh.main(["--uninstall-global-template"]) == 0
    assert _git("config", "--global", "--get", igh.TEMPLATE_KEY, cwd=tmp_path).stdout == ""


def test_shim_runs_python_hooks(tmp_path: Path) -> None:
    repo = _repo(tmp_path / "r")
    (repo / "scripts" / "py" / "hooks").mkdir(parents=True)
    (repo / "scripts" / "py" / "hooks" / "pre-push").write_text(
        "#!/usr/bin/env python3\nimport sys\nprint('PY', sys.stdin.read().strip(), sys.argv[1])\nsys.exit(7)\n",
        encoding="utf-8")
    assert igh.main(["--shim", "--repo", str(repo)]) == 0
    env = {**os.environ, "PATH": os.pathsep.join([str(Path(sys.executable).parent), os.environ.get("PATH", "")])}
    sh = doctor_core.posix_shell("sh")  # En Windows, el sh de Git no suele estar en el PATH.
    if sh is None:
        pytest.skip("sin sh POSIX")
    proc = subprocess.run([sh, str(repo / ".git" / "hooks" / "pre-push"), "origin"], cwd=repo, env=env,
                          input="refs", capture_output=True, text=True, check=False)
    assert proc.returncode == 7 and proc.stdout.strip() == "PY refs origin"


def test_template_respects_foreign_configuration(tmp_path: Path) -> None:
    mine = tmp_path / "mine"
    (mine / "hooks").mkdir(parents=True)
    _git("config", "--global", igh.TEMPLATE_KEY, str(mine), cwd=tmp_path)
    assert igh.main(["--global-template"]) == 0
    assert igh.main(["--uninstall-global-template"]) == 0
    assert not (mine / "hooks" / "pre-push").exists()
    assert _git("config", "--global", "--get", igh.TEMPLATE_KEY, cwd=tmp_path).stdout.strip() == str(mine)

    (mine / "hooks" / "pre-push").write_text("#!/bin/sh\n", encoding="utf-8")
    assert igh.main(["--global-template"]) == 1
    assert igh.main(["--uninstall-global-template"]) == 0
    assert (mine / "hooks" / "pre-push").exists()


def test_doctor_warns_and_fix_is_idempotent(tmp_path: Path) -> None:
    repo = _repo(tmp_path / "r")
    res = doctor_checks.check_pre_push(repo)
    assert res.status == doctor_core.STATUS_WARN and res.fix is not None
    for _ in range(2):
        assert doctor_core.apply_fixes([res.fix], assume_yes=True, out=lambda _line: None) == 0
    assert doctor_checks.check_pre_push(repo).status == doctor_core.STATUS_PASS
    assert doctor_checks.check_pre_push(_repo(tmp_path / "free", policy="")).status == doctor_core.STATUS_SKIP


def test_session_start_warns_in_one_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _repo(tmp_path / "r")
    (repo / "sub").mkdir()
    assert session_init.main(["--repo", str(repo / "sub"), "--hook", "--format", "claude"]) == 0
    context = json.loads(capsys.readouterr().out)["hookSpecificOutput"]["additionalContext"]
    assert "pre-push" in context and "\n" not in context
    assert session_init.main(["--repo", str(repo), "--hook", "--format", "agy"]) == 0
    assert "pre-push" in capsys.readouterr().err

    igh.install_shim(repo)
    capsys.readouterr()
    assert session_init.main(["--repo", str(repo), "--hook", "--format", "claude"]) == 0
    assert capsys.readouterr().out == ""
