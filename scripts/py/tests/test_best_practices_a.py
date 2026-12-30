#!/usr/bin/env python3
"""Pruebas de aceptación TDD del Bloque A (RF-01..RF-04, CA-01..CA-03)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SCRIPTS_DIR = _REPO_ROOT / "scripts" / "py"
_CLAUDE_SCRIPTS_DIR = _REPO_ROOT / "aecb-cc" / "scripts" / "py"
for _p in (_SCRIPTS_DIR, _CLAUDE_SCRIPTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import doc_templates as dt  # noqa: E402
import doctor_claude as dc  # noqa: E402
import doctor_core as core  # noqa: E402
import feature_list as fl  # noqa: E402
import optimize_catalog_tokens as octok  # noqa: E402
import workspace_audit as wa  # noqa: E402


# --------------------------------------------------------------------------- #
# CA-01: Higiene de reglas, paths: scoped rules y plantilla .claude/settings.json
# --------------------------------------------------------------------------- #
def test_ca01_rules_hygiene_and_project_template_caps() -> None:
    rules_text = (_REPO_ROOT / "rules" / "AGENTS.md").read_text(encoding="utf-8")
    assert "Estoy cansado, jefe" not in rules_text
    assert len(rules_text.encode("utf-8")) <= 12 * 1024

    claude_md = (_REPO_ROOT / "aecb-cc" / "project-template" / "CLAUDE.md").read_text(encoding="utf-8")
    assert len(claude_md.splitlines()) < 200
    assert "@AGENTS.md" in claude_md
    assert "rules/AGENTS.md" not in claude_md and "Branch" not in claude_md


def test_ca01_template_scoped_rules_and_settings_json() -> None:
    rules_dir = _REPO_ROOT / "aecb-cc" / "project-template" / ".claude" / "rules"
    assert (rules_dir / "python-paths.md").is_file()
    assert core.validate_scoped_rules(rules_dir) == []
    assert wa.audit_scoped_rules(_REPO_ROOT) == []

    settings_path = _REPO_ROOT / "aecb-cc" / "project-template" / ".claude" / "settings.json"
    assert settings_path.is_file()
    data = json.loads(settings_path.read_text(encoding="utf-8"))
    perms = data["permissions"]
    for denied in ("Read(./.env)", "Read(./.env.*)", "Read(./.env.local)", "Read(./secrets/**)",
                   "Edit(./.env)", "Edit(./.env.*)", "Edit(./.env.local)", "Edit(./secrets/**)",
                   "Bash(git * --hard*)", "Bash(git clean *)", "Bash(git checkout -- *)"):
        assert denied in perms["deny"]
    assert "Bash(git push *)" not in perms["ask"]
    assert "Bash(gh pr merge *)" in perms["ask"]
    assert any("ci_local.py" in entry for entry in perms["allow"])
    assert perms["blockReadsOutsideWorkingDirectories"] is True
    assert perms["blockWritesOutsideWorkingDirectories"] is True
    assert "$defaults" in data["autoMode"]["allow"]


@pytest.mark.parametrize(
    ("filename", "content", "should_pass"),
    [
        ("valid-block.md", "---\npaths:\n  - \"**/*.py\"\n---\n# Py\n", True),
        ("valid-inline.md", "---\npaths: [\"**/*.py\", \"src/{a,b}.ts\"]\n---\n# Mix\n", True),
        ("global-no-fm.md", "# Global rule without frontmatter\n", True),
        ("unclosed-fm.md", "---\npaths:\n  - \"**/*.py\"\n# no closing\n", False),
        ("empty-inline.md", "---\npaths: []\n---\n# Empty\n", False),
        ("empty-block.md", "---\npaths:\n---\n# Empty\n", False),
        ("scalar-paths.md", "---\npaths: \"**/*.py\"\n---\n# Scalar\n", False),
        ("empty-item.md", "---\npaths:\n  - \"\"\n---\n# Empty item\n", False),
        ("unclosed-bracket.md", "---\npaths: [\"**/*.py\"\n---\n# Bad\n", False),
        ("unclosed-quote.md", "---\npaths:\n  - \"**/*.py\n---\n# Bad\n", False),
        ("tab-indent.md", "---\npaths:\n\t- \"**/*.py\"\n---\n# Tabs\n", False),
    ],
)
def test_ca01_validate_scoped_rules_cases(
    tmp_path: Path, filename: str, content: str, should_pass: bool
) -> None:
    rules_dir = tmp_path / ".claude" / "rules"
    rules_dir.mkdir(parents=True)
    (rules_dir / filename).write_text(content, encoding="utf-8")
    problems = core.validate_scoped_rules(rules_dir)
    if should_pass:
        assert problems == [], problems
    else:
        assert len(problems) >= 1


def test_ca01_doc13_validates_rules_settings_and_automode(tmp_path: Path) -> None:
    home = tmp_path / "home"
    claude_home = home / ".claude"
    claude_home.mkdir(parents=True)
    repo = tmp_path / "repo"
    (repo / "aecb-cc" / "project-template").mkdir(parents=True)
    shutil.copytree(
        _REPO_ROOT / "aecb-cc" / "project-template",
        repo / "aecb-cc" / "project-template",
        dirs_exist_ok=True,
    )
    project = tmp_path / "project"
    shutil.copytree(repo / "aecb-cc" / "project-template", project)

    def run_doc13() -> core.CheckResult:
        args = dc.parse_args(["--home", str(home), "--claude-home", str(claude_home),
                              "--repo-root", str(repo), "--project", str(project)])
        return dc.check_project(dc.build_context(args))

    # Plantilla válida + settings válidos -> PASS
    assert run_doc13().status == core.STATUS_PASS

    # Regla con paths: vacío -> WARN
    (project / ".claude" / "rules" / "bad.md").write_text("---\npaths: []\n---\n# bad\n", encoding="utf-8")
    res_bad_rule = run_doc13()
    assert res_bad_rule.status == core.STATUS_WARN
    assert "bad.md" in (res_bad_rule.message + " ".join(res_bad_rule.evidence))
    (project / ".claude" / "rules" / "bad.md").unlink()

    # settings.json sin protección de .env/secrets -> WARN
    (project / ".claude" / "settings.json").write_text('{"permissions": {"deny": []}}', encoding="utf-8")
    res_no_deny = run_doc13()
    assert res_no_deny.status == core.STATUS_WARN
    assert ".env" in res_no_deny.message

    # settings.json corrupto -> WARN
    (project / ".claude" / "settings.json").write_text("{corrupt", encoding="utf-8")
    assert run_doc13().status == core.STATUS_WARN

    # Restaura settings válidos y prueba autoMode sin "$defaults" -> WARN; con "$defaults" -> PASS
    shutil.copy2(
        repo / "aecb-cc" / "project-template" / ".claude" / "settings.json",
        project / ".claude" / "settings.json",
    )
    (claude_home / "settings.json").write_text(json.dumps({"autoMode": {"allow": ["Bash(ls)"]}}), encoding="utf-8")
    res_automode = run_doc13()
    assert res_automode.status == core.STATUS_WARN and "$defaults" in res_automode.message

    (claude_home / "settings.json").write_text(
        json.dumps({"autoMode": {"allow": ["$defaults", "Bash(ls)"]}}), encoding="utf-8"
    )
    assert run_doc13().status == core.STATUS_PASS


def test_ca01_install_py_preserves_existing_settings_json(tmp_path: Path) -> None:
    fake_repo = tmp_path / "aecb"
    (fake_repo / "scripts" / "py").mkdir(parents=True)
    for mod in ("sync_harness.py", "install_manifest.py"):
        (fake_repo / "scripts" / "py" / mod).write_text("import sys; sys.exit(0)\n", encoding="utf-8")
    shutil.copytree(_REPO_ROOT / "aecb-cc" / "project-template", fake_repo / "aecb-cc" / "project-template")
    shutil.copy2(_REPO_ROOT / "install.py", fake_repo / "install.py")
    shutil.copy2(_REPO_ROOT / "harnesses.json", fake_repo / "harnesses.json")
    for mod in ("harness_registry.py", "aecb_python.py"):
        shutil.copy2(_REPO_ROOT / "scripts" / "py" / mod, fake_repo / "scripts" / "py" / mod)

    dest = tmp_path / "consumer-proj"
    (dest / ".claude").mkdir(parents=True)
    custom = '{"custom": true, "permissions": {"deny": ["Read(./.env)", "Read(./secrets/**)"]}}\n'
    (dest / ".claude" / "settings.json").write_text(custom, encoding="utf-8")

    env = dict(os.environ, AECB_NO_PLUGIN="1")
    proc = subprocess.run(
        [sys.executable, str(fake_repo / "install.py"), "aecb-cc", str(dest)],
        env=env, capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert (dest / "CLAUDE.md").is_file()
    assert (dest / ".claude" / "rules" / "python-paths.md").is_file()
    assert (dest / ".claude" / "settings.json").read_text(encoding="utf-8") == custom

    # Si no existe settings.json en destino, sí lo copia desde la plantilla
    dest_fresh = tmp_path / "fresh-proj"
    proc2 = subprocess.run(
        [sys.executable, str(fake_repo / "install.py"), "aecb-cc", str(dest_fresh)],
        env=env, capture_output=True, text=True, check=False,
    )
    assert proc2.returncode == 0, proc2.stderr
    assert (dest_fresh / ".claude" / "settings.json").is_file()


# --------------------------------------------------------------------------- #
# CA-02: disable-model-invocation y exclusión del cálculo eager
# --------------------------------------------------------------------------- #
MUTATING_COMMANDS = (
    "pr.md", "prp-commit.md", "epic-close.md", "evolve.md", "promote.md",
    "aecb-worktree.md", "checkpoint.md", "refactor-clean.md", "epic-decompose.md",
)
READONLY_COMMANDS = ("aecb-doctor.md", "aside.md", "epic-sync.md", "model-route.md", "plan.md", "resume-session.md")
MANUAL_SKILLS = (
    "git-workflow", "conventional-commit-review", "todo-lifecycle",
    "agent-worktrees", "opensource-pipeline", "deployment-patterns",
)
AUTO_SKILLS = ("tdd-workflow", "security-review", "sonarqube-quality-gate", "search-first")


def _find_asset(subdir: str, name: str, suffix: str = "") -> Path:
    for base in ("aecb-cc", "aecb-factory", ""):
        cand = (_REPO_ROOT / base / subdir / name) if base else (_REPO_ROOT / subdir / name)
        if suffix:
            cand = cand / suffix
        if cand.is_file():
            return cand
    return _REPO_ROOT / subdir / name


def test_ca02_commands_and_skills_disable_model_invocation() -> None:
    for cmd in MUTATING_COMMANDS:
        text = _find_asset("commands", cmd).read_text(encoding="utf-8")
        assert octok.has_disable_model_invocation(octok.extract_frontmatter(text)), cmd
    for cmd in READONLY_COMMANDS:
        text = _find_asset("commands", cmd).read_text(encoding="utf-8")
        assert not octok.has_disable_model_invocation(octok.extract_frontmatter(text)), cmd
    for skill in MANUAL_SKILLS:
        text = _find_asset("skills", skill, "SKILL.md").read_text(encoding="utf-8")
        assert octok.has_disable_model_invocation(octok.extract_frontmatter(text)), skill
    for skill in AUTO_SKILLS:
        text = _find_asset("skills", skill, "SKILL.md").read_text(encoding="utf-8")
        assert not octok.has_disable_model_invocation(octok.extract_frontmatter(text)), skill
    summary = octok.catalog_invocation_summary(_REPO_ROOT)
    assert summary["skills_manual_only"] >= len(MANUAL_SKILLS)
    assert summary["commands_manual_only"] >= len(MUTATING_COMMANDS)


def test_ca02_eager_tokens_excludes_disable_model_invocation_but_checks_desc_len(tmp_path: Path) -> None:
    plugin = tmp_path / "plugin"
    skills = plugin / "skills"
    (skills / "auto-skill").mkdir(parents=True)
    (skills / "auto-skill" / "SKILL.md").write_text(
        '---\nname: auto-skill\ndescription: "' + ("a" * 38) + '"\n---\nBody\n', encoding="utf-8"
    )
    (skills / "manual-skill").mkdir(parents=True)
    (skills / "manual-skill" / "SKILL.md").write_text(
        '---\nname: manual-skill\ndescription: "' + ("b" * 130) + '"\ndisable-model-invocation: true\n---\nBody\n',
        encoding="utf-8",
    )
    (skills / "manual-too-long").mkdir(parents=True)
    (skills / "manual-too-long" / "SKILL.md").write_text(
        '---\nname: manual-too-long\ndescription: "' + ("c" * 141) + '"\ndisable-model-invocation: true\n---\nBody\n',
        encoding="utf-8",
    )

    report = wa.audit_target_budget(wa.AgentTarget("test", plugin, is_plugin=True))
    assert report.skill_count == 3
    assert report.manual_only_skill_count == 2
    assert report.eager_skills_desc_chars == 38
    assert report.eager_customization_tokens == 10  # ceil(38 / 3.8)
    assert any("manual-too-long" in v and ">140 max" in v for v in report.violations)
    assert [name for name, _ in octok.eager_skill_descriptions(skills)] == ["auto-skill"]


# --------------------------------------------------------------------------- #
# CA-03: Stop exit 2 + cap, onFailure: block y fail-closed en las 6 guardas
# --------------------------------------------------------------------------- #
def test_ca03_hooks_json_fail_closed_and_on_failure() -> None:
    claude_hooks = json.loads((_REPO_ROOT / "aecb-cc" / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    pre = claude_hooks["PreToolUse"][0]["hooks"][0]
    assert pre["command"].endswith("--fail-closed-guards all")
    assert pre["onFailure"] == "block"

    stop_hooks = claude_hooks["Stop"][0]["hooks"]
    gate_handlers = [h for h in stop_hooks if "session_gate.py" in h["command"]]
    telemetry_handlers = [h for h in stop_hooks if "session_gate.py" not in h["command"]]
    assert len(gate_handlers) == 1 and gate_handlers[0]["onFailure"] == "block"
    assert all("onFailure" not in h for h in telemetry_handlers)

    agy_hooks = json.loads((_REPO_ROOT / "aecb-agy" / "hooks.json").read_text(encoding="utf-8"))
    pre_entries = agy_hooks["aecb-pretool-guard"]["PreToolUse"]
    assert len(pre_entries) >= 11
    for entry in pre_entries:
        for h in entry["hooks"]:
            assert h["command"].endswith("--fail-closed-guards all")
            assert h["timeout"] == 5


def test_ca03_session_gate_subprocess_exit_2(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    fl_path = fl.resolve_path(repo)
    fl.init_list(fl_path, "e1")
    fl.add_feature(fl_path, "F-01", "d", ["c"], [sys.executable, "-c", "print('ok')"])
    env = dict(os.environ, AECB_WORKFLOW_MODE="auto", CLAUDE_CODE_STOP_HOOK_BLOCK_CAP="2")
    proc = subprocess.run(
        [sys.executable, str(_SCRIPTS_DIR / "session_gate.py"), "--hook", "--format", "claude"],
        input=json.dumps({"cwd": str(repo), "stop_hook_active": False}),
        env=env, capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 2
    assert proc.stdout == ""
    assert "F-01" in proc.stderr


def test_req_and_plan_documents_follow_templates() -> None:
    plans = _REPO_ROOT / "doc" / "06-backlog" / "plans"
    for name in (
        "REQ_aecb_claude_best_practices_unhobbling_mods.md",
        "PLAN_aecb_claude_best_practices_unhobbling_mods.md",
    ):
        text = (plans / name).read_text(encoding="utf-8")
        assert dt.check_template(text) == [], name
