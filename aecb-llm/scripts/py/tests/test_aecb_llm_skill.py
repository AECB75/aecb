"""Tests herméticos de delegación de skills al LLM local (aecb_llm_skill.py / --skill, Issue #275)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any, List

import pytest

_LLM_PY = Path(__file__).resolve().parents[1]
_ROOT_PY = Path(__file__).resolve().parents[4] / "scripts" / "py"
_ROOT_TESTS = _ROOT_PY / "tests"
for _p in (str(_LLM_PY), str(_ROOT_PY), str(_ROOT_TESTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import aecb_llm_only as only  # noqa: E402
import aecb_llm_skill as skill_helper  # noqa: E402
import agy_sdk_fakes as fakes  # noqa: E402


class _SkillFakeAgent(fakes.FakeAgent):
    calls: List[str] = []

    def __init__(self, config: Any = None) -> None:
        super().__init__(config=config, sandbox_status={"enabled": True})
        self.conversation = fakes.FakeConversation(
            last_turn_usage=fakes.FakeUsage(prompt_tokens=6, completion_tokens=6, total_tokens=12),
            total_usage=fakes.FakeUsage(prompt_tokens=6, completion_tokens=6, total_tokens=12),
        )

    def run(self, prompt: str) -> fakes.FakeResponse:
        type(self).calls.append(prompt)
        if "Valida la siguiente respuesta" in prompt:
            return fakes.FakeResponse(text="VEREDICTO: OK (sin riesgos, token=sk-valsecret1234567890)")
        return fakes.FakeResponse(text="Borrador listo (token=sk-draftsecret1234567890)")


def _make_repo(tmp_path: Path) -> Path:
    (tmp_path / "skills" / "docs-helper").mkdir(parents=True)
    (tmp_path / "skills" / "docs-helper" / "SKILL.md").write_text(
        '---\nname: docs-helper\ndescription: "Draft documentation summaries."\n---\nResume de forma concisa.\n',
        encoding="utf-8",
    )
    (tmp_path / "skills" / "security-review").mkdir(parents=True)
    (tmp_path / "skills" / "security-review" / "SKILL.md").write_text(
        '---\nname: security-review\ndescription: "Audit security vulnerabilities."\n---\n',
        encoding="utf-8",
    )
    (tmp_path / ".governance").mkdir(parents=True)
    (tmp_path / ".governance" / "aecb.json").write_text(
        json.dumps({"llm": {"private_globs": ["secrets/**"], "private_policy": "block"}}),
        encoding="utf-8",
    )
    return tmp_path


def test_skill_delegation_allowed_with_redaction_and_validate_pass(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    _SkillFakeAgent.calls = []
    sdk = fakes.build_fake_sdk("0.1.24")
    sdk.Agent = _SkillFakeAgent

    res = only.run_skill_headless(
        "docs-helper",
        "haz un resumen de README con Bearer eyJhbGciOiJIUzI1NiJ9.abcdef",
        repo_root=repo,
        sdk=sdk,
        options={"validate_pass": True, "environ": {}},
    )
    assert res["status"] == "ok"
    assert res["exit_code"] == 0
    assert res["skill"] == "docs-helper"
    assert res["triple_check_required"] is True
    assert res["validate_pass"] is True
    assert len(_SkillFakeAgent.calls) == 2
    assert "sk-draftsecret1234567890" not in res["response"]
    assert "sk-valsecret1234567890" not in res["validator_response"]
    assert "eyJhbGciOiJIUzI1NiJ9" not in res["prompt"]
    assert res["redactions"] >= 3
    persisted = json.loads(Path(res["log_path"]).read_text(encoding="utf-8"))
    assert persisted["triple_check_required"] is True
    assert "sk-draftsecret1234567890" not in persisted["response"]


def test_skill_delegation_blocks_sensitive_task_skill_and_private_file(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    sdk = fakes.build_fake_sdk("0.1.24")
    sdk.Agent = _SkillFakeAgent

    sec_skill = only.run_skill_headless("security-review", "resumen general", repo_root=repo, sdk=sdk)
    assert sec_skill["status"] == "blocked"
    assert sec_skill["exit_code"] == 2
    assert Path(sec_skill["log_path"]).is_file()

    sec_prompt = only.run_skill_headless("docs-helper", "ejecuta rm -rf / en produccion", repo_root=repo, sdk=sdk)
    assert sec_prompt["status"] == "blocked"
    assert sec_prompt["exit_code"] == 2

    priv_file = only.run_skill_headless(
        "docs-helper",
        "haz un resumen",
        repo_root=repo,
        sdk=sdk,
        options={"files": ["secrets/id_rsa"]},
    )
    assert priv_file["status"] == "blocked"
    assert priv_file["exit_code"] == 2


@pytest.mark.parametrize("bad_name", ["", "../etc", "a/b", "a\\b", "..hidden"])
def test_skill_loader_rejects_path_traversal(tmp_path: Path, bad_name: str) -> None:
    repo = _make_repo(tmp_path)
    with pytest.raises(ValueError):
        skill_helper.load_skill_content(bad_name, repo)


def test_cli_skill_blocked_and_traversal_return_exit_2(tmp_path: Path, capsys) -> None:
    repo = _make_repo(tmp_path)
    rc_block = only.main(["--skill", "security-review", "--prompt", "resumen", "--repo", str(repo), "--json"])
    assert rc_block == 2
    assert json.loads(capsys.readouterr().out)["status"] == "blocked"

    rc_trav = only.main(["--skill", "../escape", "--prompt", "hola", "--repo", str(repo), "--json"])
    assert rc_trav == 2
    assert json.loads(capsys.readouterr().out)["status"] == "error"
