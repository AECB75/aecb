"""Fase 4 con motor Python único (complete_task_pr.py, #95)."""

import json
from pathlib import Path
import shutil
import os
import subprocess
import sys
from collections.abc import Sequence

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import complete_task_pr as ctp  # noqa: E402
import doctor_core  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]
TITLE = "[feat]-[aecb]: algo nuevo"


class FakeRunner:
    """Simula git y gh: responde por prefijo de comando y guarda las llamadas."""

    def __init__(self, branch: str = "feat/aecb/gh-42-algo", dirty: str = "", pr: str = "", fail: Sequence[str] = ()):
        self.calls: list[list[str]] = []
        self.branch, self.dirty, self.pr, self.fail = branch, dirty, pr, tuple(fail)
        self.created = False

    def __call__(self, argv: Sequence[str], cwd: Path) -> tuple[int, str]:
        argv = list(argv)
        self.calls.append(argv)
        joined = " ".join(argv)
        if any(f in joined for f in self.fail):
            return 1, ""
        if argv[:3] == ["git", "branch", "--show-current"]:
            return 0, self.branch
        if argv[:2] == ["git", "status"]:
            return 0, self.dirty
        if argv[:3] == ["gh", "pr", "create"]:
            self.created = True
            return 0, "https://github.com/o/r/pull/7"
        if argv[:3] == ["gh", "pr", "list"]:
            return 0, self.pr or ("7" if self.created else "")
        if argv[:3] == ["gh", "issue", "view"]:
            return 0, json.dumps({"labels": [{"name": "bug"}], "milestone": {"title": "M1"}, "projectItems": []})
        if argv[-1:] == ["where"]:
            return 0, "main"
        return 0, ""

    def ran(self, *prefix: str) -> bool:
        return any(c[: len(prefix)] == list(prefix) for c in self.calls)


def _args(tmp_path: Path, *extra: str):
    return ctp.parse_args(["--repo", str(tmp_path), "--title", TITLE, "--yes", *extra])


def test_issue_detection_order(tmp_path):
    assert ctp.detect_issue("feat/x/y", tmp_path, 5) == 5
    assert ctp.detect_issue("feat/aecb/gh-42-algo", tmp_path) == 42
    (tmp_path / ".governance").mkdir()
    (tmp_path / ctp.ACTIVE_ISSUE_REL).write_text('{"issue": 9}', encoding="utf-8")
    assert ctp.detect_issue("feat/aecb/algo", tmp_path) == 9


def test_with_closes_injects_once():
    body = ctp.default_body("feat/x/y", "main")
    once = ctp.with_closes(body, 61)
    assert once.count("Closes #61") == 1
    assert ctp.with_closes(once, 61) == once
    assert "Closes #3" in ctp.with_closes("texto", 3)


def test_rejects_invalid_branch_and_detached_head(tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_HEAD_REF", raising=False)
    monkeypatch.delenv("GITHUB_REF_NAME", raising=False)
    with pytest.raises(ctp.PhaseError, match="Gobernanza"):
        ctp.build_plan(tmp_path, FakeRunner(branch="main"), TITLE)
    with pytest.raises(ctp.PhaseError, match="desacoplado"):
        ctp.build_plan(tmp_path, FakeRunner(branch=""), TITLE)


def test_requires_typed_title(tmp_path):
    with pytest.raises(ctp.PhaseError, match="title"):
        ctp.build_plan(tmp_path, FakeRunner(), "")


def test_review_only_changes_nothing(tmp_path, capsys):
    run = FakeRunner()
    assert ctp.run_phase(ctp.parse_args(["--repo", str(tmp_path), "--title", TITLE, "--review-only"]), run, run) == 0
    out = capsys.readouterr().out
    assert "AVISO DE" in out and "Closes #42" in out and "--review-only" in out
    assert not run.ran("git", "push") and not run.ran("gh", "pr", "create")


def test_full_flow_opens_pr_without_merging(tmp_path, capsys):
    run = FakeRunner(dirty=" M a.py")
    assert ctp.run_phase(_args(tmp_path), run, run) == 0
    assert run.ran(ctp.PY, ctp._script("ci_local.py"))
    assert run.ran("git", "commit", "-m", TITLE)
    create = next(c for c in run.calls if c[:3] == ["gh", "pr", "create"])
    assert "--assignee" in create and "--label" in create and "--milestone" in create
    assert not run.ran("gh", "pr", "merge")
    assert "Sin auto-merge" in capsys.readouterr().out


def test_merge_only_when_asked(tmp_path):
    run = FakeRunner(pr="7")
    assert ctp.run_phase(_args(tmp_path, "--merge"), run, run) == 0
    assert run.ran("gh", "pr", "merge", "7", "--squash", "--delete-branch")
    assert run.ran("git", "checkout", "main")


def test_gate_failure_stops_before_commit(tmp_path):
    run = FakeRunner(dirty=" M a.py", fail=("ci_local.py",))
    with pytest.raises(ctp.PhaseError, match="gate"):
        ctp.run_phase(_args(tmp_path), run, run)
    assert not run.ran("git", "commit")


def test_declared_checks_run_after_ci_local(tmp_path):
    (tmp_path / ".governance").mkdir()
    (tmp_path / ctp.DOCS_MAP_REL).write_text(json.dumps({"checks": ["python check_sdk.py --strict"]}), encoding="utf-8")
    run = FakeRunner()
    ctp.quality_gate(tmp_path, run)
    assert run.calls[-1] == ["python", "check_sdk.py", "--strict"]


def test_fix_branch_generates_postmortem(tmp_path):
    run = FakeRunner(branch="fix/aecb/roto")
    ctp.run_phase(_args(tmp_path, "--skip-gate"), run, run)
    assert any("generate_postmortem.py" in " ".join(c) and "--register-eval" in c for c in run.calls)


@pytest.mark.parametrize(
    ("paths", "expected_level", "expected_cat"),
    [
        ([], "bajo", ""),
        (["README.md", "doc/00-governance/the-security-guide.md", "scripts/py/tests/test_auth.py"], "bajo", ""),
        (["src/utils/strings.py"], "bajo", ""),
        (["src/a.py", "src/b.py", "src/c.py", "src/d.py"], "medio", "multi"),
        (["pyproject.toml"], "medio", "config"),
        (["src/auth/REVIEW.md"], "medio", "review"),
        (["scripts/py/security_audit.py"], "alto", "seguridad"),
        (["src/auth/login.py"], "alto", "auth"),
        (["db/migrations/002_users.sql"], "alto", "migraciones"),
        (["infra/k8s/deployment.yaml"], "alto", "infra"),
        (["aecb-cc/hooks/hooks.json"], "alto", "hooks/"),
        ([r"src\auth\jwt.py"], "alto", "auth"),
        (["./scripts/py/hook_pretool.py"], "alto", "hooks/"),
    ],
)
def test_classify_pr_risk_deterministic(paths, expected_level, expected_cat):
    assessment = ctp.classify_pr_risk(paths)
    assert assessment.level == expected_level
    assert assessment.recommendation
    if expected_cat:
        assert any(expected_cat in cat for cat in assessment.categories)


def test_build_plan_detects_diff_risk_and_review_md_into_pr_body(tmp_path):
    (tmp_path / "REVIEW.md").write_text("# Root review\n", encoding="utf-8")
    mod = tmp_path / "src" / "auth"
    mod.mkdir(parents=True)
    (mod / "REVIEW.md").write_text("# Auth review\n", encoding="utf-8")

    class DiffRunner(FakeRunner):
        def __call__(self, argv, cwd):
            if argv[:3] == ["git", "diff", "--name-only"]:
                return 0, "src/auth/login.py\nREADME.md\n"
            return super().__call__(argv, cwd)

    run = DiffRunner(dirty=" M aecb-cc/hooks/hooks.json")
    plan = ctp.build_plan(tmp_path, run, TITLE, body="## 1. Motivación\n\nCustom.\n")
    assert plan.risk.level == ctp.RISK_HIGH
    assert "auth" in plan.risk.categories and "hooks/" in plan.risk.categories
    assert "src/auth/REVIEW.md" in plan.risk.review_docs
    assert "REVIEW.md" in plan.risk.review_docs
    assert "## Riesgo de revisión" in plan.body
    assert "alto" in plan.body and "src/auth/login.py" in plan.body
    assert ctp.with_risk_assessment(plan.body, plan.risk) == plan.body
    rendered = "\n".join(ctp.review_lines(plan))
    assert "Riesgo PR:" in rendered and "alto" in rendered


def test_collect_changed_paths_fallback_origin_and_renames(tmp_path):
    class FallbackRunner(FakeRunner):
        def __call__(self, argv, cwd):
            if argv == ["git", "diff", "--name-only", "main...HEAD"]:
                return 1, ""
            if argv == ["git", "diff", "--name-only", "origin/main...HEAD"]:
                return 0, "docs/a.md\n"
            return super().__call__(argv, cwd)

    run = FallbackRunner(dirty='R  "old name.py" -> "src/new_mod.py"\n M ./scripts/py/a.py')
    paths = ctp.collect_changed_paths(tmp_path, run, "main")
    assert paths == ["docs/a.md", "scripts/py/a.py", "src/new_mod.py"]

    default_rendered = ctp.with_risk_assessment(ctp.default_body("feat/x/y", "main"), ctp.classify_pr_risk(["src/auth/x.py"]))
    assert default_rendered.index(ctp.RISK_SECTION_HEADING) < default_rendered.index("## 6. Rollback")


def test_complete_task_pr_runners_errors_and_worktree_merge(tmp_path, capsys):
    code, out = ctp.default_runner([sys.executable, "-c", "print('hola')"], tmp_path)
    assert code == 0 and out == "hola"
    code_err, _ = ctp.default_runner(["__comando_inexistente_aecb__"], tmp_path)
    assert code_err == 127

    assert ctp.main(["--repo", str(tmp_path), "--review-only"]) == 1
    assert "Error:" in capsys.readouterr().err

    class WorktreeRunner(FakeRunner):
        def __call__(self, argv, cwd):
            if argv[-1:] == ["where"]:
                return 0, "agy"
            if "recycle" in argv:
                return ctp.EXIT_DIRTY_WORKTREE, ""
            return super().__call__(argv, cwd)

    wrun = WorktreeRunner(pr="7")
    assert ctp.run_phase(_args(tmp_path, "--merge", "--skip-gate"), wrun, wrun) == 0
    assert "no se ha reciclado" in capsys.readouterr().out

    with pytest.raises(ctp.PhaseError, match="git push"):
        ctp.publish(ctp.Plan("feat/a/b", "main", TITLE, "body"), tmp_path, FakeRunner(fail=("git push",)))
    with pytest.raises(ctp.PhaseError, match="gh pr create"):
        ctp.publish(ctp.Plan("feat/a/b", "main", TITLE, "body"), tmp_path, FakeRunner(fail=("gh pr create",)))


def test_launchers_are_thin_and_generic():
    text = (REPO_ROOT / "scripts/py/aecb.py").read_text(encoding="utf-8")
    assert "complete_task_pr" not in text and "gh pr" not in text and len(text.splitlines()) < 100


def test_engine_is_mirrored_in_aecb_claude():
    for name in ("complete_task_pr.py", "generate_postmortem.py", "ci_local.py", "validate_branch.py"):
        assert (REPO_ROOT / "aecb-cc" / "scripts" / "py" / name).is_file(), name
    for name in ("archive_todo.py", "pr_steward.py", "pr_steward_ops.py"):
        assert (REPO_ROOT / "aecb-factory" / "scripts" / "py" / name).is_file(), name


def test_complete_task_pr_with_steward_flag_runs_post_pr_checks(tmp_path, monkeypatch):
    import workflow_mode as wm  # noqa: E402

    monkeypatch.setenv(wm.ENV_VAR, wm.MODE_AUTO)

    class StewardRunner(FakeRunner):
        def __call__(self, argv, cwd):
            if argv[:3] == ["gh", "pr", "view"] and any("statusCheckRollup" in a for a in argv):
                return 0, json.dumps({
                    "number": 7,
                    "url": "https://github.com/o/r/pull/7",
                    "title": TITLE,
                    "state": "OPEN",
                    "headRefName": self.branch,
                    "baseRefName": "main",
                    "mergeable": "MERGEABLE",
                    "mergeStateStatus": "CLEAN",
                    "reviewDecision": "APPROVED",
                    "statusCheckRollup": [],
                    "comments": [],
                    "reviews": [],
                })
            if argv[:3] == ["gh", "pr", "checks"]:
                return 0, json.dumps([{"name": "ci", "state": "SUCCESS", "bucket": "pass"}])
            if argv[:2] == ["gh", "api"]:
                return 0, "[]"
            return super().__call__(argv, cwd)

    run = StewardRunner(dirty=" M a.py")
    args = ctp.parse_args(["--repo", str(tmp_path), "--title", TITLE, "--yes", "--steward", "--steward-max-iters", "2"])
    assert ctp.run_phase(args, run, run) == 0
    assert run.ran("gh", "pr", "view")
    assert run.ran("gh", "pr", "merge", "7", "--squash", "--delete-branch")


def test_complete_task_pr_steward_never_merges_when_checks_fail(tmp_path, monkeypatch):
    import workflow_mode as wm  # noqa: E402

    monkeypatch.setenv(wm.ENV_VAR, wm.MODE_AUTO)

    class RedPrRunner(FakeRunner):
        def __call__(self, argv, cwd):
            if argv[:3] == ["gh", "pr", "view"] and any("statusCheckRollup" in a for a in argv):
                return 0, json.dumps({
                    "number": 7,
                    "url": "https://github.com/o/r/pull/7",
                    "title": TITLE,
                    "state": "OPEN",
                    "headRefName": self.branch,
                    "baseRefName": "main",
                    "mergeable": "MERGEABLE",
                    "mergeStateStatus": "UNSTABLE",
                    "reviewDecision": "",
                    "statusCheckRollup": [],
                    "comments": [],
                    "reviews": [],
                })
            if argv[:3] == ["gh", "pr", "checks"]:
                return 0, json.dumps([{"name": "ci", "state": "FAILURE", "bucket": "fail"}])
            if argv[:2] == ["gh", "api"]:
                return 0, "[]"
            return super().__call__(argv, cwd)

    run = RedPrRunner(dirty=" M a.py")
    args = ctp.parse_args(["--repo", str(tmp_path), "--title", TITLE, "--yes", "--steward", "--steward-max-iters", "1"])
    with pytest.raises(ctp.PhaseError, match="pr-steward"):
        ctp.run_phase(args, run, run)
    assert not run.ran("gh", "pr", "merge")


def test_py_launcher_review_only_runs_engine():
    branch = subprocess.run(["git", "branch", "--show-current"], capture_output=True, text=True, cwd=REPO_ROOT).stdout.strip()
    py_launcher = REPO_ROOT / "scripts/py/aecb.py"
    # En GitHub Actions el checkout es desacoplado y la rama sale de estas variables: aquí decide solo git.
    env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_HEAD_REF", "GITHUB_REF_NAME")}
    res = subprocess.run([sys.executable, str(py_launcher), "complete-task-pr", "--review-only", "--title", TITLE],
                         capture_output=True, text=True, cwd=REPO_ROOT, check=False, env=env)
    assert res.returncode != 127, f"python falló con 127: {res.stderr}"
    if ctp.validate_branch_name(branch)[0]:
        assert res.returncode == 0 and "AVISO DE" in res.stdout
    else:
        combined = res.stdout + res.stderr
        assert res.returncode != 0 and ("Gobernanza" in combined or "desacoplado" in combined)


def test_launcher_resolves_doctor_claude():
    py_launcher = REPO_ROOT / "scripts/py/aecb.py"
    assert "claude/scripts/py/" not in py_launcher.read_text(encoding="utf-8")
    res = subprocess.run(
        [sys.executable, str(py_launcher), "doctor-claude", "--help"],
        capture_output=True, text=True, cwd=REPO_ROOT, check=False,
    )
    assert res.returncode == 0, f"aecb.py doctor-claude falló: {res.stderr}"


def test_rejects_non_compliant_explicit_title(tmp_path):
    with pytest.raises(ctp.PhaseError, match="title"):
        ctp.build_plan(tmp_path, FakeRunner(), "Plain prose title without type prefix")
    with pytest.raises(ctp.PhaseError, match="title"):
        ctp.build_plan(tmp_path, FakeRunner(), "[unknown]-[aecb]: invalid type")


def test_epic_flag_injects_refs_alongside_closes_and_attaches_stitch_and_area_labels(tmp_path):
    run = FakeRunner(dirty=" M scripts/py/backlog.py\n M app/live-editor/main.go")
    args = ctp.parse_args([
        "--repo", str(tmp_path),
        "--title", "[feat]-[home-lab]: sync live-editor backlog",
        "--epic", "90",
        "--agent", "stitch",
        "--yes",
        "--skip-gate",
    ])
    assert ctp.run_phase(args, run, run) == 0
    create = next(c for c in run.calls if c[:3] == ["gh", "pr", "create"])
    body = create[create.index("--body") + 1]
    assert "Closes #42" in body
    assert "Refs #90" in body
    labels = [create[i + 1] for i, tok in enumerate(create) if tok == "--label"]
    assert "agent:stitch" in labels
    assert "type:feat" in labels
    assert "area:scripts" in labels
    assert "area:live-editor" in labels
    assert len(labels) == len(set(labels))

def test_sync_gh_projects_batches_pr_and_issue_metadata_queries(tmp_path):
    class ProjectSyncRunner(FakeRunner):
        def __call__(self, argv, cwd):
            argv = list(argv)
            if argv[:3] == ["gh", "pr", "view"]:
                self.calls.append(argv)
                return 0, "https://github.com/owner/demo-repo/pull/7"
            if argv[:3] == ["gh", "issue", "view"]:
                self.calls.append(argv)
                return 0, "https://github.com/owner/demo-repo/issues/42"
            if argv[:3] == ["git", "remote", "get-url"]:
                self.calls.append(argv)
                return 0, "https://github.com/owner/demo-repo.git"
            if argv[:3] == ["gh", "project", "list"]:
                self.calls.append(argv)
                return 0, json.dumps({
                    "projects": [
                        {"number": 1, "id": "PVT_1", "title": "Mission Control · Portfolio", "closed": False},
                        {"number": 2, "id": "PVT_2", "title": "demo-repo · Core", "closed": False},
                    ]
                })
            if argv[:3] == ["gh", "project", "field-list"]:
                self.calls.append(argv)
                return 0, json.dumps({
                    "fields": [{
                        "id": "FLD_STATUS",
                        "name": "Status",
                        "options": [
                            {"id": "OPT_REV", "name": "👀 In Review"},
                            {"id": "OPT_DONE", "name": "✅ Done"},
                        ],
                    }]
                })
            if argv[:3] == ["gh", "project", "item-add"]:
                self.calls.append(argv)
                return 0, json.dumps({"id": "ITEM_NEW"})
            if argv[:3] == ["gh", "api", "graphql"]:
                self.calls.append(argv)
                return 0, json.dumps({"data": {}})
            return super().__call__(argv, cwd)

    run = ProjectSyncRunner()
    plan = ctp.Plan("feat/aecb/gh-42-algo", "main", TITLE, "body", issue=42)
    ctp._sync_gh_projects(plan, "7", "in_review", tmp_path, run)

    assert sum(1 for c in run.calls if c[:3] == ["git", "remote", "get-url"]) == 1
    assert sum(1 for c in run.calls if c[:3] == ["gh", "project", "list"]) == 1
    assert sum(1 for c in run.calls if c[:3] == ["gh", "project", "field-list"]) == 2
    assert sum(1 for c in run.calls if c[:3] == ["gh", "project", "item-add"]) == 4
    assert sum(1 for c in run.calls if c[:3] == ["gh", "api", "graphql"]) == 4


def test_script_resolves_factory_archive_todo() -> None:
    resolved = Path(ctp._script("archive_todo.py"))
    assert resolved.is_file()
    assert resolved.parts[-4:] == ("aecb-factory", "scripts", "py", "archive_todo.py")
