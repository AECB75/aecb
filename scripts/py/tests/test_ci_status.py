"""Pipeline de Woodpecker de aecb y publicación de su estado en GitHub (home-lab#760)."""

from __future__ import annotations

import io
import json
from pathlib import Path
import sys

import pytest
import yaml

SCRIPTS_PY = Path(__file__).resolve().parents[1]
REPO_ROOT = SCRIPTS_PY.parents[1]
if str(SCRIPTS_PY) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_PY))

import ci_status  # noqa: E402

SHA = "a" * 40


def test_el_pipeline_es_de_solo_lectura_y_corre_la_misma_ci() -> None:
    raw = (REPO_ROOT / ".woodpecker" / "pr.yaml").read_text(encoding="utf-8")
    steps = {step["name"]: step for step in yaml.safe_load(raw)["steps"]}
    assert "docker.sock" not in raw and "volumes" not in raw
    assert "python3 scripts/py/ci_local.py run" in steps["ci-local"]["commands"]
    # El paso que ejecuta el código de la PR no recibe el token.
    assert "environment" not in steps["ci-local"]
    secrets = {v["from_secret"] for s in steps.values() for v in s.get("environment", {}).values()}
    assert secrets == {"github_status_token"}


def test_sin_token_avisa_y_no_falla(capsys: pytest.CaptureFixture[str]) -> None:
    assert ci_status.main(["--state", "pending", "--sha", SHA], env={}) == 0
    assert "Falta GITHUB_STATUS_TOKEN" in capsys.readouterr().err


@pytest.mark.parametrize(("repo", "sha", "state"), [("aecb", SHA, "success"), ("a/b", "corto", "success"), ("a/b", SHA, "raro")])
def test_rechaza_datos_no_validos(repo: str, sha: str, state: str) -> None:
    with pytest.raises(ValueError):
        ci_status.post_commit_status(repo, sha, state, "tok")


def test_publica_el_estado_del_commit(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = []

    def fake(req, timeout):
        sent.append((req.full_url, json.loads(req.data)))
        return io.BytesIO(b"{}")

    monkeypatch.setattr(ci_status.urllib.request, "urlopen", fake)
    env = {"GITHUB_STATUS_TOKEN": "tok", "CI_COMMIT_SHA": "b" * 40, "CI_PR_HEAD_SHA": SHA}
    assert ci_status.main(["--state", "success"], env=env) == 0
    url, body = sent[0]
    assert url.endswith(f"/repos/AECB75/aecb/statuses/{SHA}")
    assert (body["state"], body["context"]) == ("success", "woodpecker/pr")


def test_un_error_de_red_no_ensena_el_token(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def fake(req, timeout):
        raise OSError("fallo con tok-secreto")

    monkeypatch.setattr(ci_status.urllib.request, "urlopen", fake)
    assert ci_status.main(["--state", "failure", "--sha", SHA], env={"GITHUB_STATUS_TOKEN": "tok-secreto"}) == 1
    assert "tok-secreto" not in capsys.readouterr().err
