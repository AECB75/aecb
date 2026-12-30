"""Skills de Google Stitch, filtro de skills de pago y secretos en cabeceras MCP (#332)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

_PY_DIR = Path(__file__).resolve().parents[1]
_REPO_ROOT = _PY_DIR.parents[1]
sys.path.insert(0, str(_PY_DIR))
sys.path.insert(0, str(_REPO_ROOT / "aecb-llm" / "scripts" / "py"))

import aecb_config  # noqa: E402
import aecb_sync  # noqa: E402
import doc_templates  # noqa: E402
import mcp_registry  # noqa: E402
import security_audit  # noqa: E402
import skill_router  # noqa: E402
import stack_profiles  # noqa: E402
import sync_harness  # noqa: E402

_COSTS = {"stitch-loop": "free", "stitch-loop-optimize": "paid", "design-md": "free", "enhance-prompt": "free"}
_TEMPLATES = _REPO_ROOT / "aecb-factory" / "skills" / "stitch-loop" / "templates"
_PAID = "stitch-loop-optimize"


@pytest.fixture
def budget(monkeypatch, tmp_path: Path):
    """Fija ``AECB_BUDGET`` sin leer la configuración real de la máquina."""
    monkeypatch.setenv("AECB_ENV_DIR", str(tmp_path / "env"))

    def _set(value: str) -> None:
        monkeypatch.setenv("AECB_BUDGET", value)

    return _set


@pytest.mark.parametrize(("name", "cost"), _COSTS.items())
def test_skill_declares_cost(name: str, cost: str) -> None:
    cand = _REPO_ROOT / "skills" / name / "SKILL.md"
    if not cand.is_file():
        cand = _REPO_ROOT / "aecb-factory" / "skills" / name / "SKILL.md"
    assert aecb_config.skill_cost(cand) == cost


@pytest.mark.parametrize("profile", ["generic", "angular"])
def test_named_profiles_hide_paid_skill_without_budget(budget, profile: str) -> None:
    budget("0")
    skills = (stack_profiles.expected_catalog(_REPO_ROOT, profile) or ((), ()))[0]
    assert _PAID not in skills
    budget("5")
    assert _PAID in (stack_profiles.expected_catalog(_REPO_ROOT, profile) or ((), ()))[0]


@pytest.mark.parametrize(("value", "installed"), [("0", False), ("5", True)])
def test_sync_stages_paid_skill_only_with_budget(budget, tmp_path: Path, value: str, installed: bool) -> None:
    budget(value)
    (tmp_path / "skills").mkdir()
    (tmp_path / "agents").mkdir()
    notes = aecb_sync._stage_skills_and_agents(_REPO_ROOT, tmp_path, "generic")
    assert (_REPO_ROOT / "aecb-factory" / "skills" / "stitch-loop").is_dir()
    assert (tmp_path / "skills" / _PAID).is_dir() is installed
    assert any(_PAID in n and "pago omitida" in n for n in notes) is not installed


def test_router_refreshes_cache_when_budget_changes(budget) -> None:
    budget("0")
    assert _PAID not in {e.name for e in skill_router.index_catalog(_REPO_ROOT)}
    budget("5")
    assert _PAID in {e.name for e in skill_router.index_catalog(_REPO_ROOT)}
    budget("0")
    assert _PAID not in {e.name for e in skill_router.index_catalog(_REPO_ROOT)}


@pytest.mark.parametrize("name", ["stitch-loop", _PAID])
def test_stitch_loops_never_go_to_local_model(name: str) -> None:
    allowed, _ = skill_router.is_local_delegation_allowed("resumir docs", skill_name=name)
    assert allowed is False


def test_claude_core_never_ships_paid_skill() -> None:
    packs = sync_harness.plan_packs(_REPO_ROOT)
    assert [name for name, (skills, _) in packs.items() if _PAID in skills] == ["extras"]
    assert (_REPO_ROOT / "aecb-factory" / "skills" / "stitch-loop" / "SKILL.md").is_file()


def test_templates_are_valid_and_carry_no_secret() -> None:
    raw = (_TEMPLATES / "mcp-stitch.example.json").read_text(encoding="utf-8")
    server = json.loads(raw)["servers"][0]
    assert server["transport"]["url"] == "https://stitch.googleapis.com/mcp"
    assert server["denied_tools"] == ["delete_*"]
    assert mcp_registry.parse_registry(json.loads(raw))
    assert doc_templates.check_design_md((_TEMPLATES / "DESIGN.md").read_text(encoding="utf-8")) == []
    baton = (_TEMPLATES / "next-prompt.md").read_text(encoding="utf-8")
    assert baton.startswith("---\npage: index\n---\n")
    assert "**DESIGN SYSTEM (REQUIRED):**" in baton


def _scan_headers(headers: dict[str, object]) -> list[str]:
    content = json.dumps({"mcpServers": {"stitch": {"url": "https://mcp.example/mcp", "headers": headers}}})
    return [f.rule_id for f in security_audit.scan_agentshield_mcp(".mcp.json", content)]


@pytest.mark.parametrize("headers", [
    {"X-Goog-Api-Key": "abcd1234abcd1234"},
    {"Authorization": "Bearer abcd1234"},
    {"Authorization": "Bearer ${TOKEN}abcd1234"},
    {"X-Custom": "sk-" + "a" * 24},
    {"Cookie": "session=abcd1234"},
])
def test_literal_header_secret_is_high(headers: dict[str, object]) -> None:
    assert _scan_headers(headers) == [security_audit.RULE_AGENTSHIELD_MCP_SECRET]


@pytest.mark.parametrize("headers", [
    {"Accept": "application/json, text/event-stream"},
    {"X-Goog-Api-Key": "${STITCH_API_KEY}"},
    {"Authorization": "Bearer ${STITCH_ACCESS_TOKEN}"},
    {"Authorization": "Bearer <YOUR_TOKEN>"},
    {"X-Goog-User-Project": "my-long-project-identifier"},
    {"X-Api-Key": 3},
])
def test_benign_headers_pass(headers: dict[str, object]) -> None:
    assert _scan_headers(headers) == []
