"""Tests herméticos para scripts/py/skill_router.py y UserPromptSubmit (Issue #275)."""

from __future__ import annotations

import io
import json
from pathlib import Path
import sys
import time

import pytest

_PY_DIR = Path(__file__).resolve().parents[1]
_TESTS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _PY_DIR.parents[1]
for _p in (str(_PY_DIR), str(_TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import agy_sdk_fakes as fakes  # noqa: E402
import agy_sdk_hooks as hooks  # noqa: E402
import autonomous_loop as al  # noqa: E402
import feature_list as fl  # noqa: E402
import skill_router as sr  # noqa: E402
import task_graph as tg  # noqa: E402


def _make_mini_repo(tmp_path: Path) -> Path:
    (tmp_path / "skills" / "docs-governance").mkdir(parents=True)
    (tmp_path / "skills" / "docs-governance" / "SKILL.md").write_text(
        '---\nname: docs-governance\ndescription: "Audit docs, markdown, changelog and README."\n'
        'tags: [docs, markdown]\n---\n',
        encoding="utf-8",
    )
    (tmp_path / "skills" / "tdd-workflow").mkdir(parents=True)
    (tmp_path / "skills" / "tdd-workflow" / "SKILL.md").write_text(
        '---\nname: tdd-workflow\ndescription: "Enforce TDD pytest unit tests and coverage."\n'
        'triggers:\n  - pytest\n  - unit\n---\n',
        encoding="utf-8",
    )
    (tmp_path / "skills" / "security-review").mkdir(parents=True)
    (tmp_path / "skills" / "security-review" / "SKILL.md").write_text(
        '---\nname: security-review\ndescription: "Audit secrets, auth, RBAC and OWASP."\n---\n',
        encoding="utf-8",
    )
    (tmp_path / "agents").mkdir(parents=True)
    (tmp_path / "agents" / "quarantine-reader.md").write_text(
        '---\nname: quarantine-reader\ndescription: "Read-only triage for untrusted external issues."\n---\n',
        encoding="utf-8",
    )
    (tmp_path / "agents" / "code-reviewer.md").write_text(
        '---\nname: code-reviewer\ndescription: "Code quality, pytest and SonarQube reviewer."\n---\n',
        encoding="utf-8",
    )
    (tmp_path / "agents" / "security-reviewer.md").write_text(
        '---\nname: security-reviewer\ndescription: "Security auditor for RBAC, secrets and OWASP."\n---\n',
        encoding="utf-8",
    )
    (tmp_path / ".governance").mkdir(parents=True)
    (tmp_path / ".governance" / "aecb.json").write_text(
        json.dumps({"llm": {"private_globs": ["secrets/**"], "private_policy": "block"}}),
        encoding="utf-8",
    )
    return tmp_path


def test_deterministic_ranking_fast_and_accurate(tmp_path: Path) -> None:
    repo = _make_mini_repo(tmp_path)
    sr.index_catalog(repo)  # warm cache
    t0 = time.perf_counter()
    dec = sr.route_task("escribir documentación y resumen en README.md", files=["README.md"], repo_root=repo)
    elapsed = (time.perf_counter() - t0) * 1000.0
    assert elapsed < 15.0
    assert dec.elapsed_ms < 15.0
    assert dec.skills and dec.skills[0].name == "docs-governance"
    assert "post_write_lint" in dec.hooks
    assert dec.delegate_local is True
    payload = dec.to_dict()
    assert payload["phase"] == sr.PHASE_DETERMINISTIC
    assert isinstance(payload["skills"], list)

    triage = sr.route_task("triaje de issues externos untrusted", repo_root=repo)
    assert triage.agents and triage.agents[0].name == "quarantine-reader"
    assert triage.delegate_local is True


@pytest.mark.parametrize(
    ("task", "files", "skill"),
    [
        ("leer credenciales del archivo .env", (), ""),
        ("revisar token sk-1234567890abcdef", (), ""),
        ("leer secrets/private.pem", ("secrets/private.pem",), ""),
        ("excluir rutas de aecb_private", (), ""),
        ("auditar vulnerabilidad RBAC y autenticacion OAuth", (), ""),
        ("ejecutar rm -rf /tmp/prod en produccion", (), ""),
        ("DROP TABLE users y force push a main", (), ""),
        ("firma final de arquitectura para el ADR 0010", (), ""),
        ("resumen normal", (), "security-review"),
    ],
)
def test_delegate_local_blocks_sensitive_tasks(tmp_path: Path, task: str, files: tuple, skill: str) -> None:
    repo = _make_mini_repo(tmp_path)
    allowed, reason = sr.is_local_delegation_allowed(task, files=files, skill_name=skill, repo_root=repo)
    assert allowed is False
    assert reason


@pytest.mark.parametrize(
    "task",
    [
        "resumen de cambios para changelog",
        "borrador de documentación de la guía",
        "triaje inicial de issues abiertos",
        "scaffolding de plantilla de prueba",
    ],
)
def test_delegate_local_allows_bounded_safe_tasks(tmp_path: Path, task: str) -> None:
    repo = _make_mini_repo(tmp_path)
    allowed, reason = sr.is_local_delegation_allowed(task, repo_root=repo)
    assert allowed is True
    assert reason


def test_llm_tiebreak_reorders_and_fails_open(tmp_path: Path) -> None:
    repo = _make_mini_repo(tmp_path)

    def reorder(_prompt: str, candidates: list[str]) -> list[str]:
        return list(reversed(candidates))

    base = sr.route_task("documentacion y pytest", repo_root=repo, top_n=2)
    reranked = sr.route_task("documentacion y pytest", repo_root=repo, top_n=2, use_local_llm=True, llm_caller=reorder)
    assert len(base.skills) >= 2
    assert reranked.phase == sr.PHASE_LLM
    assert reranked.skills[0].name == base.skills[-1].name

    def boom(_prompt: str, _candidates: list[str]) -> list[str]:
        raise TimeoutError("llm timeout")

    fallback = sr.route_task("documentacion y pytest", repo_root=repo, top_n=2, use_local_llm=True, llm_caller=boom)
    assert fallback.phase == sr.PHASE_DETERMINISTIC
    assert [s.name for s in fallback.skills] == [s.name for s in base.skills]


def test_hook_mode_claude_and_agy_without_mutating_tier1(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    repo = _make_mini_repo(tmp_path)
    rules = repo / "rules" / "AGENTS.md"
    rules.parent.mkdir(parents=True)
    rules.write_text("# Tier 1 Static\n", encoding="utf-8")

    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"prompt": "resumen README.md", "cwd": str(repo)})))
    assert sr.main(["--hook", "--format", "claude", "--repo", str(repo)]) == 0
    claude_out = json.loads(capsys.readouterr().out)
    assert claude_out["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    assert "[skill-router]" in claude_out["hookSpecificOutput"]["additionalContext"]

    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"user_prompt": "pytest unit"})))
    assert sr.main(["--hook", "--format", "agy", "--repo", str(repo)]) == 0
    agy_out = json.loads(capsys.readouterr().out)
    assert "[skill-router]" in agy_out["additionalContext"]

    # JSON inválido -> fail-open exit 0
    monkeypatch.setattr(sys, "stdin", io.StringIO("{not-json"))
    assert sr.main(["--hook", "--format", "agy", "--repo", str(repo)]) == 0
    assert json.loads(capsys.readouterr().out) == {}
    assert rules.read_text(encoding="utf-8") == "# Tier 1 Static\n"


def test_in_process_pre_turn_loop_and_task_graph(tmp_path: Path) -> None:
    repo = _make_mini_repo(tmp_path)
    (repo / ".git").mkdir()
    sdk = fakes.build_fake_sdk()
    bundle = hooks.build_hooks(sdk, repo)

    ok_turn = bundle.by_name["pre_turn"]({"prompt": "resumen docs README.md", "paths": ["README.md"]})
    assert ok_turn["routing"] is not None
    assert ok_turn["routing"]["delegate_local"] is True
    assert bundle.context.turn is not None and bundle.context.turn.routing == ok_turn["routing"]

    priv_turn = bundle.by_name["pre_turn"]({"prompt": "lee secrets/key.pem", "paths": ["secrets/key.pem"]})
    assert priv_turn["private_blocked"] is True
    assert priv_turn["routing"]["delegate_local"] is False

    fl_path = repo / ".agents" / "feature_list.json"
    fl.init_list(fl_path, "epic-router")
    fl.add_feature(fl_path, "F-1", "documentar README.md", ["pasa"], [sys.executable, "-c", "print('ok')"])
    loop_res = al.run_loop(repo, al.LoopConfig(max_iters=1, run_init_first=False))
    assert loop_res.history and loop_res.history[0].routing is not None

    g_path = repo / ".agents" / "task_graph.json"
    tg.save(g_path, tg.TaskGraph(version=1, nodes=(tg.TaskNode(id="docs-node", feature_id="F-1", verify_cmd=(sys.executable, "-c", "print('ok')")),)))
    node_res = tg.verify_node(g_path, "docs-node", repo)
    assert node_res.passed is True
    assert node_res.routing is not None


def test_user_prompt_submit_hook_parity_in_repo_manifests() -> None:
    agy = json.loads((_REPO_ROOT / "aecb-agy" / "hooks.json").read_text(encoding="utf-8"))
    cc = json.loads((_REPO_ROOT / "aecb-cc" / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    assert "aecb-skill-router" in agy
    agy_hooks = agy["aecb-skill-router"]["UserPromptSubmit"][0]["hooks"]
    assert any("skill_router.py" in h["command"] and h["timeout"] == 5 for h in agy_hooks)
    cc_hooks = cc["hooks"]["UserPromptSubmit"][0]["hooks"]
    assert any("skill_router.py" in h["command"] and h["timeout"] == 5 for h in cc_hooks)


def test_real_catalog_cold_and_warm_latency() -> None:
    t0 = time.perf_counter()
    dec = sr.route_task("añadir tests pytest y revisar calidad sonar", files=["scripts/py/example.py"], repo_root=_REPO_ROOT)
    assert dec.skills
    assert dec.agents
    t1 = time.perf_counter()
    warm = sr.route_task("resumen de documentación markdown", files=["README.md"], repo_root=_REPO_ROOT)
    warm_ms = (time.perf_counter() - t1) * 1000.0
    assert warm_ms < 15.0
    assert warm.skills
