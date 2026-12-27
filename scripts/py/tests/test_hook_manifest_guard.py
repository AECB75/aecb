#!/usr/bin/env python3
"""Pruebas de la guarda ``manifest`` (hook_manifest_guard.py), del pre-commit y de la plantilla de CI (CA-02)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
_REPO_ROOT = _SCRIPTS_DIR.parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import hook_manifest_guard as mg  # noqa: E402
import security_policy as sp  # noqa: E402
import supply_chain_audit as sca  # noqa: E402

WARN = sp.SecurityPolicy()
ENFORCE = sp.SecurityPolicy(mode=sp.MODE_ENFORCE)
SHA = "0123456789abcdef0123456789abcdef01234567"

RISKY = [
    ("Dockerfile", "FROM node:latest\n"),
    ("svc/docker-compose.yml", "services:\n  db:\n    image: postgres:latest\n"),
    (".github/workflows/ci.yml", "jobs:\n  a:\n    steps:\n      - uses: actions/checkout@v4\n"),
    (".github/workflows/ci.yml", "permissions: write-all\n"),
    (".github/workflows/ci.yml", "      - run: echo ${{ github.event.issue.title }}\n"),
    ("requirements.txt", "--index-url http://mirror.local/simple\nflask==3.0.0\n"),
    (".npmrc", "registry=http://npm.local/\n"),
    (".claude/settings.json", '{"env": {"ANTHROPIC_BASE_URL": "https://proxy.evil.example"}}'),
    (".mcp.json", '{"mcpServers": {"x": {"command": "node", "env": {"API_TOKEN": "abcdefghijklmnopqrstuvwx"}}}}'),
]
SAFE = [
    ("Dockerfile", "FROM python:3.13-slim\n"),
    (".github/workflows/ci.yml", f"permissions:\n  contents: read\njobs:\n  a:\n    steps:\n      - uses: actions/checkout@{SHA}\n"),
    ("requirements.txt", "flask\n"),  # sin versión es MEDIUM: lo cubre supply_chain_audit, no el hook
    (".claude/settings.json", '{"env": {"ANTHROPIC_BASE_URL": "http://localhost:8080"}}'),
    ("src/app.py", "image: nginx:latest\n"),
    ("README.md", "FROM node:latest"),
]


@pytest.mark.parametrize("path,text", RISKY)
def test_risky_content_asks_in_warn_and_denies_in_enforce(path: str, text: str) -> None:
    findings = mg.findings_for(path, text, WARN)
    assert findings, path
    assert mg.decide(findings, WARN)[0] == mg.ASK
    assert mg.decide(findings, ENFORCE)[0] == mg.DENY


@pytest.mark.parametrize("path,text", SAFE)
def test_safe_content_passes(path: str, text: str) -> None:
    assert mg.decide(mg.findings_for(path, text, ENFORCE), WARN) is None


def test_medium_findings_ask_only_in_enforce() -> None:
    findings = mg.findings_for("Dockerfile", "FROM nginx\n", WARN)
    assert [f.severity for f in findings] == [sca.SEV_MEDIUM]
    assert mg.decide(findings, WARN) is None
    assert mg.decide(findings, ENFORCE)[0] == mg.ASK


def test_extracts_claude_and_agy_payloads() -> None:
    claude = {"tool_input": {"file_path": "/r/Dockerfile", "edits": [{"old_string": "a", "new_string": "FROM x:latest"}]}}
    assert mg.extract(claude, "claude") == ("/r/Dockerfile", "FROM x:latest")
    agy = {"toolCall": {"args": {"TargetFile": "/r/Dockerfile", "ReplacementChunks": [{"ReplacementContent": "FROM y:latest"}]}}}
    assert mg.extract(agy, "agy") == ("/r/Dockerfile", "FROM y:latest")


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    return root


def _hook(payload: dict, *args: str) -> dict:
    proc = subprocess.run([sys.executable, str(_SCRIPTS_DIR / "hook_pretool.py"), *args], input=json.dumps(payload),
                          capture_output=True, text=True, timeout=20, check=False)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout) if proc.stdout.strip() else {}


def test_dispatcher_runs_manifest_guard_for_claude_and_agy(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    claude = {"cwd": str(root), "tool_name": "Write",
              "tool_input": {"file_path": str(root / "Dockerfile"), "content": "FROM node:latest\n"}}
    out = _hook(claude, "--format", "claude", "--agent", "claude")
    assert out["hookSpecificOutput"]["permissionDecision"] == "ask"
    agy = {"cwd": str(root), "toolCall": {"name": "write_file",
                                          "args": {"TargetFile": str(root / "Dockerfile"), "CodeContent": "FROM a:latest"}}}
    assert _hook(agy, "--format", "agy", "--agent", "agy", "--guards", "manifest")["decision"] == "force_ask"
    assert mg.guard(agy, "agy", "agy")[0] == mg.ASK_AGY
    assert (Path(root) / ".git" / "aecb-security" / "events.jsonl").is_file()


def test_pre_commit_blocks_staged_secret_always_and_latest_only_in_enforce(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "Dockerfile").write_text("FROM node:latest\n", encoding="utf-8")
    subprocess.run(["git", "add", "Dockerfile"], cwd=root, check=True)
    assert mg.main(["--staged", "--repo", str(root)]) == 0
    (root / ".governance").mkdir()
    (root / ".governance" / "aecb-security.json").write_text('{"schema_version": 1, "mode": "enforce"}', encoding="utf-8")
    assert mg.main(["--staged", "--repo", str(root)]) == 1
    (root / ".governance" / "aecb-security.json").unlink()
    (root / "conf.py").write_text("TOKEN = 'ghp_" + "a" * 36 + "'\n", encoding="utf-8")
    subprocess.run(["git", "add", "conf.py"], cwd=root, check=True)
    assert mg.main(["--staged", "--repo", str(root)]) == 1


def test_ci_quality_gate_template_is_pinned() -> None:
    for path in (
        _REPO_ROOT / "templates" / "github-actions" / "ci-quality-gate.yml",
        _REPO_ROOT / ".github" / "workflows" / "ci-quality-gate.yml",
    ):
        text = path.read_text(encoding="utf-8")
        assert sca.workflow_findings(path.name, text) == []
        assert "permissions:\n  contents: read" in text
        assert "markdownlint-cli" not in text and "requirements-ci.txt" in text
    req_path = _REPO_ROOT / "requirements-ci.txt"
    req_text = req_path.read_text(encoding="utf-8")
    assert sca.check_requirements(_REPO_ROOT, req_path, ()) == []
    assert "pytest==" in req_text and "pyyaml==" in req_text


def test_feature_list_guard_asks_in_manual_and_denies_in_auto(tmp_path: Path, monkeypatch) -> None:
    root = _repo(tmp_path)
    target = root / ".agents" / "feature_list.json"
    target.parent.mkdir(parents=True)
    initial = json.dumps({
        "schema_version": 1,
        "epic_id": "ep",
        "features": [{"id": "F-1", "description": "A", "acceptance_criteria": ["CA"], "verify_cmd": ["pytest"], "passes": False}],
    })
    target.write_text(initial, encoding="utf-8")
    tampered = initial.replace('"passes": false', '"passes": true')

    # Modo manual -> pregunta (ask en claude, force_ask en agy)
    monkeypatch.delenv("AECB_WORKFLOW_MODE", raising=False)
    monkeypatch.delenv("AECB_EPIC_ACTIVE", raising=False)
    claude = {"cwd": str(root), "tool_name": "Write", "tool_input": {"file_path": str(target), "content": tampered}}
    out_manual = _hook(claude, "--format", "claude", "--agent", "claude")
    assert out_manual["hookSpecificOutput"]["permissionDecision"] == "ask"

    # Modo auto -> deny
    monkeypatch.setenv("AECB_WORKFLOW_MODE", "auto")
    out_auto = _hook(claude, "--format", "claude", "--agent", "claude")
    assert out_auto["hookSpecificOutput"]["permissionDecision"] == "deny"

    agy = {"cwd": str(root), "toolCall": {"name": "write_file", "args": {"TargetFile": str(target), "CodeContent": tampered}}}
    out_agy = _hook(agy, "--format", "agy", "--agent", "agy", "--guards", "manifest")
    assert out_agy["decision"] == "deny"

    # Añadir feature nueva con passes=False sí pasa sin intervención
    added = json.dumps({
        "schema_version": 1,
        "epic_id": "ep",
        "features": [
            {"id": "F-1", "description": "A", "acceptance_criteria": ["CA"], "verify_cmd": ["pytest"], "passes": False},
            {"id": "F-2", "description": "B", "acceptance_criteria": ["CA2"], "verify_cmd": ["pytest"], "passes": False},
        ],
    })
    claude_ok = {"cwd": str(root), "tool_name": "Write", "tool_input": {"file_path": str(target), "content": added}}
    assert _hook(claude_ok, "--format", "claude", "--agent", "claude") == {}


def test_approved_fixtures_guard(tmp_path: Path, monkeypatch) -> None:
    root = _repo(tmp_path)
    fix = root / "tests" / "approved_fixtures" / "api.json"
    fix.parent.mkdir(parents=True)
    payload = {"cwd": str(root), "tool_name": "Write", "tool_input": {"file_path": str(fix), "content": "{}"}}

    monkeypatch.delenv("AECB_WORKFLOW_MODE", raising=False)
    monkeypatch.delenv("AECB_EPIC_ACTIVE", raising=False)
    monkeypatch.delenv("AECB_APPROVE_FIXTURES", raising=False)
    assert _hook(payload, "--format", "claude", "--agent", "claude")["hookSpecificOutput"]["permissionDecision"] == "ask"

    monkeypatch.setenv("AECB_WORKFLOW_MODE", "auto")
    assert _hook(payload, "--format", "claude", "--agent", "claude")["hookSpecificOutput"]["permissionDecision"] == "deny"

    monkeypatch.setenv("AECB_APPROVE_FIXTURES", "1")
    assert _hook(payload, "--format", "claude", "--agent", "claude") == {}


