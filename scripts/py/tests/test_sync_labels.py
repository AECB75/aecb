"""Tests de sync_labels.py y de los labels estándar (`.github/labels.json`)."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from collections.abc import Sequence

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "py"))

import backlog_gh  # noqa: E402
import sync_labels  # noqa: E402

MANIFEST = json.loads((ROOT / ".github" / "labels.json").read_text(encoding="utf-8"))


def _names(actions: Sequence[sync_labels.Action], kind: str) -> list[str]:
    return [a.target for a in actions if a.kind == kind]


def test_manifest_names_are_unique_and_prefixed() -> None:
    for repo in MANIFEST["repos"]:
        names = [s.name.lower() for s in sync_labels.load_specs(MANIFEST, repo)]
        assert len(names) == len(set(names)), repo
        assert all(re.fullmatch(r"[0-9A-F]{6}", s.color) for s in sync_labels.load_specs(MANIFEST, repo))
    types = [s.name for s in sync_labels.load_specs(MANIFEST, "AECB75/aecb") if s.name.startswith("type:")]
    assert types == [f"type:{t}" for t in ("feat", "fix", "refactor", "chore", "docs", "infra", "test", "epic")]
    common_names = {s.name for s in sync_labels.load_specs(MANIFEST, "AECB75/aecb")}
    assert "agent:stitch" in common_names
    assert "type:epic" in common_names
    homelab_names = {s.name for s in sync_labels.load_specs(MANIFEST, "AECB75/home-lab")}
    assert "area:live-editor" in homelab_names
    assert "agent:stitch" in homelab_names
    assert "type:epic" in homelab_names


def test_plan_renames_alias_creates_missing_and_prunes_only_on_request() -> None:
    specs = [
        sync_labels.LabelSpec("type:fix", "D73A4A", "Fallo", ("bug",)),
        sync_labels.LabelSpec("type:feat", "1D76DB", "Nueva", ("enhancement",)),
        sync_labels.LabelSpec("wontfix", "FFFFFF", "No se hará"),
    ]
    current = [
        {"name": "bug", "color": "d73a4a", "description": "x"},
        {"name": "wontfix", "color": "ffffff", "description": "No se hará"},
        {"name": "question", "color": "d876e3", "description": ""},
    ]
    actions = sync_labels.plan(specs, current, prune=False)
    assert [(a.kind, a.target) for a in actions] == [("rename", "bug"), ("create", "type:feat")]
    pruned = sync_labels.plan(specs, current, prune=True)
    assert _names(pruned, "delete") == ["question"]


def test_main_apply_issues_expected_gh_calls() -> None:
    calls: list[Sequence[str]] = []

    def fake_gh(args: Sequence[str]) -> str:
        calls.append(list(args))
        if args[:2] == ["api", "repos/AECB75/fractal/labels?per_page=100&page=1"]:
            return json.dumps([{"name": "live-editor", "color": "2f6bff", "description": ""}])
        return "{}"

    assert sync_labels.main(["--repo", "AECB75/fractal", "--apply"], gh=fake_gh) == 0
    patch = next(c for c in calls if "PATCH" in c)
    assert patch[3] == "repos/AECB75/fractal/labels/live-editor"
    assert "new_name=area:live-editor" in patch
    assert not any("DELETE" in c for c in calls)


def test_check_reports_drift_without_changes() -> None:
    calls: list[Sequence[str]] = []

    def fake_gh(args: Sequence[str]) -> str:
        calls.append(list(args))
        return "[]"

    assert sync_labels.main(["--repo", "AECB75/aecb", "--check"], gh=fake_gh) == 1
    assert all(c[1].startswith("repos/") for c in calls)


def test_issue_templates_use_only_standard_labels() -> None:
    known = {s.name for s in sync_labels.load_specs(MANIFEST, "AECB75/aecb")}
    for tpl in (ROOT / ".github" / "ISSUE_TEMPLATE").glob("*.md"):
        block = tpl.read_text(encoding="utf-8").split("labels:", 1)[1].split("\n---", 1)[0]
        labels = [ln.strip()[2:] for ln in block.splitlines() if ln.strip().startswith("- ")]
        assert labels and set(labels) <= known, tpl.name
        assert any(lbl.startswith("type:") for lbl in labels), tpl.name


def test_backlog_gh_status_labels() -> None:
    calls: list[tuple] = []

    class FakeGitHubGateway:
        def run(self, _cwd: Path, *args: str) -> str:
            calls.append(args)
            return ""

        def fetch_issues(self, _cwd: Path) -> list:
            return []

    fake_gh = FakeGitHubGateway()
    backlog_gh.sync_gh_status(Path("."), 7, "claude", backlog_gh.ST_BLOCKED, "¿Puerto 8443?", gh=fake_gh)
    assert ("issue", "edit", "7", "--add-label", "status:blocked") in calls
    assert any(c[:3] == ("issue", "comment", "7") and "**Bloqueado**" in c[-1] for c in calls)

    calls.clear()
    backlog_gh.sync_gh_status(Path("."), 7, "claude", backlog_gh.ST_HANDOFF, "sigue agy", gh=fake_gh)
    assert ("issue", "edit", "7", "--add-label", "status:handoff") in calls
    assert ("issue", "edit", "7", "--remove-label", "agent:claude") in calls

    calls.clear()
    backlog_gh.sync_gh_claim(Path("."), 7, "agy", "feat/aecb/x", gh=fake_gh)
    assert ("issue", "edit", "7", "--add-label", "agent:agy") in calls
    assert ("issue", "edit", "7", "--remove-label", "status:handoff") in calls
    assert backlog_gh.agent_label("stitch") == "agent:stitch"
    assert backlog_gh.agent_label("human") is None


def test_check_exits_zero_when_all_three_repos_match_manifest() -> None:
    def fake_gh(args: Sequence[str]) -> str:
        repo_path = args[1].split("/labels")[0].removeprefix("repos/")
        specs = sync_labels.load_specs(MANIFEST, repo_path)
        return json.dumps([{"name": s.name, "color": s.color, "description": s.description} for s in specs])

    rc = sync_labels.main(
        ["--repo", "AECB75/aecb", "--repo", "AECB75/home-lab", "--repo", "AECB75/fractal", "--check"],
        gh=fake_gh,
    )
    assert rc == 0
