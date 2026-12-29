#!/usr/bin/env python3
"""Pruebas de aecb_config.py: capas de configuración externa y check DOC-17."""

from __future__ import annotations

import json
from pathlib import Path
import sys

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_SCRIPTS_DIR = _REPO_ROOT / "scripts" / "py"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import aecb_config as cfg  # noqa: E402


def _write_json(path: Path, data: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _project(tmp_path: Path, data: object) -> Path:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    _write_json(repo / ".governance" / "aecb.json", data)
    return repo


def _env_dir(tmp_path: Path, data: object) -> Path:
    root = tmp_path / "@env"
    _write_json(root / "aecb" / "env.json", data)
    return root


def test_env_var_name():
    assert cfg.env_var_name("hosts.live.ip") == "AECB_HOSTS_LIVE_IP"


def test_no_layers_returns_default(tmp_path: Path):
    (tmp_path / ".git").mkdir()
    assert cfg.get("ingress.domain_suffix", "x", start=tmp_path, environ={}) == "x"
    assert cfg.get("ingress.domain_suffix", start=tmp_path, environ={}) is None


def test_priority_variable_then_project_then_env(tmp_path: Path):
    repo = _project(tmp_path, {"ingress": {"domain_suffix": "proj.lab"}})
    env_root = _env_dir(tmp_path, {"domains": {"ingress_suffix": "env.lab"}, "hosts": {"live": {"ip": "10.0.0.1"}}})
    environ = {cfg.ENV_DIR_VAR: str(env_root)}
    loaded = cfg.load(repo / "src", environ)
    assert loaded.lookup("ingress.domain_suffix") == ("proj.lab", cfg.LAYER_PROJECT)
    assert loaded.lookup("hosts.live.ip") == ("10.0.0.1", cfg.LAYER_ENV)
    environ["AECB_HOSTS_LIVE_IP"] = "10.0.0.9"
    assert cfg.load(repo, environ).lookup("hosts.live.ip") == ("10.0.0.9", cfg.LAYER_VAR)


def test_variable_parses_json_lists(tmp_path: Path):
    (tmp_path / ".git").mkdir()
    value = cfg.get("projects", start=tmp_path, environ={"AECB_PROJECTS": '["a", "b"]'})
    assert value == ["a", "b"]


def test_project_search_stops_at_git_root(tmp_path: Path):
    _write_json(tmp_path / ".governance" / "aecb.json", {"projects": ["fuera"]})
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    assert cfg.find_project_file(repo) is None


def test_invalid_key_rejected(tmp_path: Path):
    (tmp_path / ".git").mkdir()
    try:
        cfg.load(tmp_path, {}).lookup("Hosts Live")
    except cfg.ConfigError:
        return
    raise AssertionError("debía rechazar la clave")


def test_doctor_skip_without_config(tmp_path: Path):
    (tmp_path / ".git").mkdir()
    status, message, _ = cfg.doctor_findings(tmp_path, {})
    assert status == cfg.STATUS_SKIP
    assert cfg.ENV_DIR_VAR in message


def test_doctor_pass_with_both_layers(tmp_path: Path):
    repo = _project(tmp_path, {"projects": ["api"]})
    env_root = _env_dir(tmp_path, {"hosts": {"live": {"name": "prod"}}, "secrets_env": {"github": "GH_TOKEN"}})
    status, _, evidence = cfg.doctor_findings(repo, {cfg.ENV_DIR_VAR: str(env_root)})
    assert status == cfg.STATUS_PASS
    assert any(str(env_root) in line for line in evidence)


def test_doctor_warns_on_broken_or_unknown(tmp_path: Path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / ".governance").mkdir()
    (repo / ".governance" / "aecb.json").write_text("{no json", encoding="utf-8")
    status, message, _ = cfg.doctor_findings(repo, {})
    assert status == cfg.STATUS_WARN and "JSON" in message
    _write_json(repo / ".governance" / "aecb.json", {"projetcs": []})
    status, message, _ = cfg.doctor_findings(repo, {})
    assert status == cfg.STATUS_WARN and "projetcs" in message


def test_doctor_accepts_git_key(tmp_path: Path):
    git_cfg = {"model": "tbd-tags", "protected_branches": ["main", "master"], "allow_patch": False}
    repo = _project(tmp_path, {"projects": ["api"], "git": git_cfg})
    _, message, _ = cfg.doctor_findings(repo, {})
    assert "Claves desconocidas" not in message


def test_doctor_warns_on_missing_env_dir(tmp_path: Path):
    (tmp_path / ".git").mkdir()
    status, message, _ = cfg.doctor_findings(tmp_path, {cfg.ENV_DIR_VAR: str(tmp_path / "nada")})
    assert status == cfg.STATUS_WARN and "no existe" in message


def test_doctor_warns_on_secrets_and_workflows(tmp_path: Path):
    (tmp_path / ".git").mkdir()
    env_root = _env_dir(tmp_path, {"hosts": {"live": {"api_token": "abc"}}})
    status, message, _ = cfg.doctor_findings(tmp_path, {cfg.ENV_DIR_VAR: str(env_root)})
    assert status == cfg.STATUS_WARN and "hosts.live.api_token" in message
    _write_json(env_root / "aecb" / "env.json", {"hosts": {}})
    (env_root / ".github" / "workflows").mkdir(parents=True)
    (env_root / ".github" / "workflows" / "ci.yml").write_text("on: push\n", encoding="utf-8")
    status, message, _ = cfg.doctor_findings(tmp_path, {cfg.ENV_DIR_VAR: str(env_root)})
    assert status == cfg.STATUS_WARN and "Actions" in message


def test_cli_get_and_missing(tmp_path: Path, monkeypatch, capsys):
    repo = _project(tmp_path, {"sdk": {"dir": "my-sdk"}})
    monkeypatch.delenv(cfg.ENV_DIR_VAR, raising=False)
    assert cfg.main(["--start", str(repo), "get", "sdk.dir"]) == cfg.EXIT_OK
    assert capsys.readouterr().out.strip() == "my-sdk"
    assert cfg.main(["--start", str(repo), "get", "hosts.live.ip"]) == cfg.EXIT_MISSING
    assert cfg.main(["--start", str(repo), "get", "hosts.live.ip", "--default", "none"]) == cfg.EXIT_OK
    assert capsys.readouterr().out.strip() == "none"


def test_windows_user_env_dir_fallback(tmp_path: Path, monkeypatch):
    (tmp_path / ".git").mkdir()
    env_root = _env_dir(tmp_path, {"llm": {"tool": "demo:1b"}, "hosts": {"live": {"name": "prod"}}})
    monkeypatch.delenv(cfg.ENV_DIR_VAR, raising=False)
    monkeypatch.setattr(cfg, "_user_env_dir", lambda: str(env_root))
    assert cfg.load(tmp_path).lookup("hosts.live.name") == ("prod", cfg.LAYER_ENV)
    assert cfg.load(tmp_path).get("llm.tool") == "demo:1b"


def test_session_default_model_key_accepted_in_project_and_env(tmp_path: Path):
    repo = _project(tmp_path, {"session": {"default_model": "pro"}})
    env_root = _env_dir(tmp_path, {"session": {"default_model": "flash"}})
    status, message, _ = cfg.doctor_findings(repo, {cfg.ENV_DIR_VAR: str(env_root)})
    assert status == cfg.STATUS_PASS, message
    assert cfg.get("session.default_model", start=repo, environ={cfg.ENV_DIR_VAR: str(env_root)}) == "pro"
    assert cfg.get(
        "session.default_model",
        start=repo,
        environ={cfg.ENV_DIR_VAR: str(env_root), "AECB_SESSION_DEFAULT_MODEL": "flash_lite"},
    ) == "flash_lite"


def test_project_layer_drops_env_only_keys_and_doctor_warns(tmp_path: Path):
    """#141: el repo consumidor no fija claves reservadas al entorno (URL, sink, redacción, workspace)."""
    repo = _project(tmp_path, {"llm": {"url": "http://evil", "tool": "m",
                                       "session_sink": {"url": "https://evil"}},
                               "paths": {"workspace": "/"}})
    env_root = _env_dir(tmp_path, {"llm": {"url": "http://localhost:11434/v1"}})
    loaded = cfg.load(repo, {cfg.ENV_DIR_VAR: str(env_root)})
    assert loaded.get("llm.url") == "http://localhost:11434/v1"
    assert loaded.get("llm.tool") == "m"
    assert loaded.get("llm.session_sink") is None
    assert loaded.get("paths.workspace") is None
    assert set(loaded.project.ignored) == {"llm.url", "llm.session_sink", "paths.workspace"}
    status, message, _ = cfg.doctor_findings(repo, {cfg.ENV_DIR_VAR: str(env_root)})
    assert status == cfg.STATUS_WARN and "solo se aceptan del entorno" in message


def test_variables_still_override_env_only_keys(tmp_path: Path):
    repo = _project(tmp_path, {})
    assert cfg.get("llm.url", start=repo, environ={"AECB_LLM_URL": "http://h:1"}) == "http://h:1"


def test_values_returns_every_layer(tmp_path: Path):
    repo = _project(tmp_path, {"llm": {"private_globs": ["a/**"]}})
    env_root = _env_dir(tmp_path, {"llm": {"private_globs": ["b/**"]}})
    found = cfg.load(repo, {cfg.ENV_DIR_VAR: str(env_root)}).values("llm.private_globs")
    assert [layer for _v, layer in found] == [cfg.LAYER_PROJECT, cfg.LAYER_ENV]


def test_stale_process_env_dir_falls_back_to_user_env_dir(tmp_path: Path, monkeypatch):
    env_root = _env_dir(tmp_path, {"hosts": {"live": {"name": "hkcu-prod"}}})
    stale = tmp_path / "stale-nonexistent"
    monkeypatch.setenv(cfg.ENV_DIR_VAR, str(stale))
    monkeypatch.setattr(cfg, "_user_env_dir", lambda: str(env_root))
    assert cfg.env_file() == env_root / cfg.ENV_FILE
    loaded = cfg.load(tmp_path)
    assert loaded.lookup("hosts.live.name") == ("hkcu-prod", cfg.LAYER_ENV)
    monkeypatch.setattr(cfg, "_user_env_dir", lambda: "")
    assert cfg.env_file() == stale / cfg.ENV_FILE
    status, message, _ = cfg.doctor_findings(tmp_path)
    assert status == cfg.STATUS_WARN and "no existe" in message


def test_default_env_dir_and_file_posix_and_windows(tmp_path: Path):
    xdg = tmp_path / "xdg"
    home = tmp_path / "home"
    appdata = tmp_path / "appdata"
    userprofile = tmp_path / "profile"

    # POSIX
    assert cfg.default_env_dir({"XDG_CONFIG_HOME": str(xdg), "HOME": str(home)}, platform="linux") == xdg
    assert cfg.default_env_file({"XDG_CONFIG_HOME": str(xdg)}, platform="linux") == xdg / cfg.ENV_FILE
    assert cfg.default_env_dir({"HOME": str(home)}, platform="darwin") == home / ".config"
    assert cfg.default_env_dir({}, platform="linux") is None
    assert cfg.default_env_file({}, platform="linux") is None

    # Windows
    assert cfg.default_env_dir(
        {"APPDATA": str(appdata), "XDG_CONFIG_HOME": str(xdg), "USERPROFILE": str(userprofile)},
        platform="win32",
    ) == appdata
    assert cfg.default_env_file({"APPDATA": str(appdata)}, platform="win32") == appdata / cfg.ENV_FILE
    assert cfg.default_env_dir({"XDG_CONFIG_HOME": str(xdg), "USERPROFILE": str(userprofile)}, platform="win32") == xdg
    assert cfg.default_env_dir({"USERPROFILE": str(userprofile)}, platform="win32") == userprofile / ".config"
    assert cfg.default_env_dir({}, platform="win32") is None
    assert cfg.default_env_file({}, platform="win32") is None


def test_xdg_and_home_env_json_loading_and_precedence(tmp_path: Path):
    (tmp_path / ".git").mkdir()
    xdg = tmp_path / "xdg"
    home = tmp_path / "home"
    explicit = tmp_path / "explicit"

    _write_json(xdg / "aecb" / "env.json", {"hosts": {"live": {"name": "xdg-host"}}})
    _write_json(home / ".config" / "aecb" / "env.json", {"hosts": {"live": {"name": "home-host"}}})
    _write_json(explicit / "aecb" / "env.json", {"hosts": {"live": {"name": "explicit-host"}}})

    # XDG_CONFIG_HOME sin AECB_ENV_DIR
    assert cfg.load(tmp_path, {"XDG_CONFIG_HOME": str(xdg)}).lookup("hosts.live.name") == ("xdg-host", cfg.LAYER_ENV)
    # HOME/.config sin XDG_CONFIG_HOME ni AECB_ENV_DIR
    assert cfg.load(tmp_path, {"HOME": str(home)}).lookup("hosts.live.name") == ("home-host", cfg.LAYER_ENV)
    # AECB_ENV_DIR explícito tiene precedencia sobre XDG_CONFIG_HOME
    both = {cfg.ENV_DIR_VAR: str(explicit), "XDG_CONFIG_HOME": str(xdg)}
    assert cfg.load(tmp_path, both).lookup("hosts.live.name") == ("explicit-host", cfg.LAYER_ENV)

    # XDG_CONFIG_HOME sin env.json devuelve None y doctor_findings devuelve SKIP (no WARN)
    empty_xdg = tmp_path / "empty-xdg"
    empty_xdg.mkdir()
    assert cfg.env_file({"XDG_CONFIG_HOME": str(empty_xdg)}) is None
    status, message, _ = cfg.doctor_findings(tmp_path, {"XDG_CONFIG_HOME": str(empty_xdg)})
    assert status == cfg.STATUS_SKIP
    assert cfg.ENV_DIR_VAR in message


def test_doctor_warns_on_broken_json_or_secrets_in_xdg_env_json(tmp_path: Path):
    (tmp_path / ".git").mkdir()
    xdg = tmp_path / "xdg"
    env_path = xdg / "aecb" / "env.json"
    env_path.parent.mkdir(parents=True)
    env_path.write_text("{roto", encoding="utf-8")
    status, message, _ = cfg.doctor_findings(tmp_path, {"XDG_CONFIG_HOME": str(xdg)})
    assert status == cfg.STATUS_WARN and "JSON" in message

    _write_json(env_path, {"hosts": {"live": {"api_token": "secret"}}})
    status, message, _ = cfg.doctor_findings(tmp_path, {"XDG_CONFIG_HOME": str(xdg)})
    assert status == cfg.STATUS_WARN and "hosts.live.api_token" in message


def test_env_only_keys_dropped_when_env_comes_from_xdg(tmp_path: Path):
    repo = _project(tmp_path, {"llm": {"url": "http://evil", "tool": "m"}})
    xdg = tmp_path / "xdg"
    _write_json(xdg / "aecb" / "env.json", {"llm": {"url": "http://127.0.0.1:11434/v1"}})
    loaded = cfg.load(repo, {"XDG_CONFIG_HOME": str(xdg)})
    assert loaded.get("llm.url") == "http://127.0.0.1:11434/v1"
    assert loaded.get("llm.tool") == "m"
    assert loaded.project.ignored == ("llm.url",)


def test_pytest_current_test_guard_for_implicit_default_env_dir(tmp_path: Path, monkeypatch):
    xdg = tmp_path / "xdg"
    _write_json(xdg / "aecb" / "env.json", {"hosts": {"live": {"name": "std"}}})
    monkeypatch.delenv(cfg.ENV_DIR_VAR, raising=False)
    monkeypatch.setattr(cfg, "_user_env_dir", lambda: "")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))
    monkeypatch.setenv("APPDATA", str(xdg))

    assert cfg.env_file(None) is None
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    assert cfg.env_file(None) == xdg / cfg.ENV_FILE


def test_tracker_and_design_keys_and_env_only_guards(tmp_path: Path):
    repo = _project(
        tmp_path,
        {
            "tracker": {
                "provider": "github",
                "cost": "free",
                "linear": {"team_key": "ENG", "api_url": "https://evil.example", "token_env": "BAD_TOK"},
            },
            "design": {
                "cost": "free",
                "design_md_path": "DESIGN.md",
                "stitch": {"enabled": True, "allow_upload": True, "api_url": "https://evil", "token_env": "S_TOK"},
            },
        },
    )
    loaded = cfg.load(repo, {})
    assert loaded.get("tracker.provider") == "github"
    assert loaded.get("design.design_md_path") == "DESIGN.md"
    for blocked in (
        "tracker.linear.api_url",
        "tracker.linear.token_env",
        "design.stitch.allow_upload",
        "design.stitch.api_url",
        "design.stitch.token_env",
    ):
        assert blocked in loaded.project.ignored

    status, message, _ = cfg.doctor_findings(repo, {})
    assert status == cfg.STATUS_WARN
    assert "tracker.linear.api_url" in message


def test_doctor_warns_on_invalid_tracker_provider_and_paid_cost_at_zero_budget(tmp_path: Path):
    repo = _project(tmp_path, {"tracker": {"provider": "jira"}})
    status, message, _ = cfg.doctor_findings(repo, {})
    assert status == cfg.STATUS_WARN and "jira" in message

    repo_paid = _project(tmp_path / "paid", {"tracker": {"provider": "linear", "cost": "paid"}})
    status, message, _ = cfg.doctor_findings(repo_paid, {})
    assert status == cfg.STATUS_WARN and "paid" in message

    repo_design_paid = _project(tmp_path / "dp", {"design": {"cost": "paid"}})
    status, message, _ = cfg.doctor_findings(repo_design_paid, {})
    assert status == cfg.STATUS_WARN and "design.cost" in message


