"""Tests unitarios de gh_projects_sync.py (sincronización local $0 de Projects v2)."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import gh_projects_sync as gps  # noqa: E402


class FakeGhRunner:
    """Simula comandos git/gh para verificar descubrimiento y actualización de estados."""

    def __init__(self, open_issues=None, items_by_proj=None):
        self.calls = []
        self.open_issues = open_issues or []
        self.items_by_proj = items_by_proj or {}

    def __call__(self, argv, cwd):
        argv = list(argv)
        self.calls.append(argv)
        if argv[:3] == ["git", "remote", "get-url"]:
            return 0, "https://github.com/owner/demo-repo.git"
        if argv[:3] == ["gh", "project", "list"]:
            return 0, json.dumps({
                "projects": [
                    {"number": 1, "id": "PVT_1", "title": "Mission Control · Portfolio", "closed": False},
                    {"number": 2, "id": "PVT_2", "title": "demo-repo · Core", "closed": False},
                    {"number": 9, "id": "PVT_9", "title": "other-repo", "closed": False},
                ]
            })
        if argv[:3] == ["gh", "project", "field-list"]:
            return 0, json.dumps({
                "fields": [{
                    "id": "FLD_STATUS",
                    "name": "Status",
                    "options": [
                        {"id": "OPT_READY", "name": "🎯 Ready"},
                        {"id": "OPT_REV", "name": "👀 In Review"},
                        {"id": "OPT_DONE", "name": "✅ Done"},
                    ],
                }]
            })
        if argv[:3] == ["gh", "project", "item-add"]:
            return 0, json.dumps({"id": "ITEM_NEW"})
        if argv[:3] == ["gh", "project", "item-list"]:
            num = int(argv[3])
            return 0, json.dumps({"items": self.items_by_proj.get(num, [])})
        if argv[:3] == ["gh", "issue", "list"]:
            return 0, json.dumps(self.open_issues)
        if argv[:3] == ["gh", "pr", "list"]:
            return 0, "[]"
        if argv[:3] == ["gh", "api", "graphql"]:
            return 0, json.dumps({"data": {}})
        return 0, ""


def test_match_status_option_handles_emojis_and_plain_names():
    opts = [
        {"id": "1", "name": "🎯 Ready"},
        {"id": "2", "name": "👀 In Review"},
        {"id": "3", "name": "✅ Done"},
    ]
    assert gps.match_status_option(opts, "ready") == "1"
    assert gps.match_status_option(opts, "in_review") == "2"
    assert gps.match_status_option(opts, "done") == "3"
    assert gps.match_status_option([{"id": "4", "name": "Todo"}], "ready") == "4"


def test_discover_projects_selects_portfolio_and_repo(tmp_path):
    run = FakeGhRunner()
    projects = gps.discover_projects("owner", "demo-repo", tmp_path, run)
    assert [p["number"] for p in projects] == [1, 2]


def test_discover_projects_matches_projects_overview_title(tmp_path):
    class OverviewRunner(FakeGhRunner):
        def __call__(self, argv, cwd):
            if list(argv)[:3] == ["gh", "project", "list"]:
                return 0, json.dumps({
                    "projects": [
                        {"number": 1, "id": "PVT_1", "title": "🧭 Projects", "closed": False},
                        {"number": 2, "id": "PVT_2", "title": "⚡ demo-repo · Core", "closed": False},
                    ]
                })
            return super().__call__(argv, cwd)

    projects = gps.discover_projects("owner", "demo-repo", tmp_path, OverviewRunner())
    assert [p["number"] for p in projects] == [1, 2]


def test_sync_item_status_updates_both_portfolio_and_repo_projects(tmp_path):
    run = FakeGhRunner()
    res = gps.sync_item_status("https://github.com/owner/demo-repo/issues/5", "in_review", tmp_path, run=run)
    assert res["ok"] is True
    assert res["updated"] == [1, 2]
    gql_calls = [c for c in run.calls if c[:3] == ["gh", "api", "graphql"]]
    assert len(gql_calls) == 2
    assert any("optionId=OPT_REV" in c for c in gql_calls[0])


def test_sync_repo_adds_open_issues_and_closes_stale_items(tmp_path):
    open_url = "https://github.com/owner/demo-repo/issues/10"
    closed_url = "https://github.com/owner/demo-repo/issues/2"
    run = FakeGhRunner(
        open_issues=[{"url": open_url}],
        items_by_proj={
            1: [{"id": "IT_CLOSED", "status": "🎯 Ready", "content": {"url": closed_url}}],
            2: [{"id": "IT_OPEN", "status": "", "content": {"url": open_url}}],
        },
    )
    res = gps.sync_repo(tmp_path, run=run)
    assert res["ok"] is True
    assert res["projects"][1]["added"] == 1
    assert res["projects"][1]["marked_done"] == 1
    assert res["projects"][2]["marked_ready"] == 1


def _count_prefix(calls, prefix):
    return sum(1 for c in calls if c[: len(prefix)] == prefix)


def test_sync_repo_reuses_prefetched_metadata_benchmark_k0(tmp_path):
    open_issues = [{"url": f"https://github.com/owner/demo-repo/issues/{i}"} for i in range(1, 21)]
    run = FakeGhRunner(open_issues=open_issues, items_by_proj={1: [], 2: []})

    res = gps.sync_repo(tmp_path, run=run)

    assert res["ok"] is True
    assert res["projects"][1]["added"] == 20
    assert res["projects"][2]["added"] == 20
    assert len(run.calls) <= 88
    assert _count_prefix(run.calls, ["git", "remote", "get-url"]) == 1
    assert _count_prefix(run.calls, ["gh", "project", "list"]) == 1
    assert _count_prefix(run.calls, ["gh", "project", "field-list"]) == 2
    assert _count_prefix(run.calls, ["gh", "project", "item-add"]) == 40
    assert _count_prefix(run.calls, ["gh", "api", "graphql"]) == 40


def test_sync_repo_reuses_prefetched_metadata_benchmark_k10(tmp_path):
    open_issues = [{"url": f"https://github.com/owner/demo-repo/issues/{i}"} for i in range(1, 21)]
    stale_items = [
        {"id": f"IT_STALE_{i}", "status": "🎯 Ready", "content": {"url": f"https://github.com/owner/demo-repo/issues/{100 + i}"}}
        for i in range(1, 11)
    ]
    run = FakeGhRunner(open_issues=open_issues, items_by_proj={1: stale_items, 2: stale_items})

    res = gps.sync_repo(tmp_path, run=run)

    assert res["ok"] is True
    assert res["projects"][1] == {"added": 20, "marked_ready": 0, "marked_done": 10}
    assert res["projects"][2] == {"added": 20, "marked_ready": 0, "marked_done": 10}
    assert len(run.calls) <= 108
    assert _count_prefix(run.calls, ["git", "remote", "get-url"]) == 1
    assert _count_prefix(run.calls, ["gh", "project", "list"]) == 1
    assert _count_prefix(run.calls, ["gh", "project", "field-list"]) == 2


def test_sync_repo_adds_missing_issues_without_status_update_when_ready_option_absent(tmp_path):
    class NoReadyOptionRunner(FakeGhRunner):
        def __call__(self, argv, cwd):
            if list(argv)[:3] == ["gh", "project", "field-list"]:
                self.calls.append(list(argv))
                return 0, json.dumps({
                    "fields": [{
                        "id": "FLD_STATUS",
                        "name": "Status",
                        "options": [{"id": "OPT_DONE", "name": "✅ Done"}],
                    }]
                })
            return super().__call__(argv, cwd)

    open_issues = [{"url": "https://github.com/owner/demo-repo/issues/10"}]
    run = NoReadyOptionRunner(open_issues=open_issues, items_by_proj={1: [], 2: []})

    res = gps.sync_repo(tmp_path, run=run)

    assert res["ok"] is True
    assert res["projects"][1]["added"] == 1
    assert res["projects"][2]["added"] == 1
    assert _count_prefix(run.calls, ["gh", "project", "item-add"]) == 2
    assert _count_prefix(run.calls, ["gh", "api", "graphql"]) == 0


def test_sync_items_status_batches_multiple_urls_without_repeating_metadata(tmp_path):
    run = FakeGhRunner()
    urls = [
        "https://github.com/owner/demo-repo/pull/7",
        "https://github.com/owner/demo-repo/issues/42",
    ]
    res = gps.sync_items_status(urls, "in_review", tmp_path, run=run)

    assert res["ok"] is True
    assert res["items"] == {urls[0]: [1, 2], urls[1]: [1, 2]}
    assert _count_prefix(run.calls, ["git", "remote", "get-url"]) == 1
    assert _count_prefix(run.calls, ["gh", "project", "list"]) == 1
    assert _count_prefix(run.calls, ["gh", "project", "field-list"]) == 2
    assert _count_prefix(run.calls, ["gh", "project", "item-add"]) == 4
    assert _count_prefix(run.calls, ["gh", "api", "graphql"]) == 4
