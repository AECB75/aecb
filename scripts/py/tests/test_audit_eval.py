"""Tests de la batería de evaluación $0 audit_eval.py (RF-11, CA-10)."""

from __future__ import annotations

from pathlib import Path
import sys

_PY_DIR = Path(__file__).resolve().parents[1]
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import audit_eval  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_audit_eval_passes_on_repo():
    report = audit_eval.run_eval(REPO_ROOT)
    assert report["ok"] is True
    assert report["tokens"]["total"] > 0
    assert report["prompt_audit"]["detected_noise"] is True
    assert report["prompt_audit"]["repo_clean"] is True
    assert report["harness_audit"]["detected_noise"] is True
    assert report["harness_audit"]["repo_clean"] is True
    assert all(c["status"] == "PASS" for c in report["contracts"])


def test_audit_eval_cli_check_exit_zero():
    assert audit_eval.main(["--repo", str(REPO_ROOT), "--check"]) == 0


def test_regression_bank_empty_passes(tmp_path: Path):
    res = audit_eval.evaluate_regression_bank(tmp_path)
    assert res == {"total": 0, "passed": 0, "failed": 0, "cases": [], "ok": True}


def test_register_incident_and_evaluate_regressions(tmp_path: Path, capsys):
    target = tmp_path / "scripts" / "py" / "auth.py"
    target.parent.mkdir(parents=True)
    target.write_text("def verify_sig(tok):\n    return tok == 'ok'\n", encoding="utf-8")

    code = audit_eval.main([
        "--repo", str(tmp_path),
        "--register-incident",
        "--case-id", "inc-sig-01",
        "--source", "fix/auth/verify-sig",
        "--summary", "Exigir verificación de firma",
        "--file", "scripts/py/auth.py",
        "--pattern-present", "scripts/py/auth.py::def verify_sig",
        "--pattern-absent", "scripts/py/auth.py::skip_verify",
    ])
    assert code == 0

    # Idempotencia al re-registrar el mismo id
    audit_eval.register_regression_case(tmp_path, {
        "id": "inc-sig-01",
        "kind": "incident",
        "source": "fix/auth/verify-sig",
        "summary": "Exigir verificación de firma (v2)",
        "assertions": [
            {"type": "file_exists", "path": "scripts/py/auth.py"},
            {"type": "pattern_present", "path": "scripts/py/auth.py", "pattern": "def verify_sig"},
            {"type": "pattern_absent", "path": "scripts/py/auth.py", "pattern": "skip_verify"},
        ],
    })
    bank = audit_eval.load_eval_bank(tmp_path)
    assert len(bank["cases"]) == 1
    assert bank["cases"][0]["summary"].endswith("(v2)")

    res_ok = audit_eval.evaluate_regression_bank(tmp_path)
    assert res_ok["ok"] is True and res_ok["passed"] == 1

    # Reintroducir antipatrón -> debe fallar
    target.write_text("def verify_sig(tok):\n    skip_verify = True\n", encoding="utf-8")
    res_fail = audit_eval.evaluate_regression_bank(tmp_path)
    assert res_fail["ok"] is False and res_fail["failed"] == 1

    # Listado CLI
    assert audit_eval.main(["--repo", str(tmp_path), "--list-cases"]) == 0
    assert "inc-sig-01" in capsys.readouterr().out


def test_register_incident_rejects_path_traversal(tmp_path: Path):
    audit_eval.register_regression_case(tmp_path, {
        "id": "bad-traversal",
        "kind": "incident",
        "source": "fix/sec/escape",
        "assertions": [{"type": "file_exists", "path": "../outside.txt"}],
    })
    res = audit_eval.evaluate_regression_bank(tmp_path)
    assert res["ok"] is False and res["failed"] == 1


def test_register_from_git_revert_and_postmortem(tmp_path: Path):
    import subprocess

    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "ci@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "CI"], cwd=tmp_path, check=True)

    f = tmp_path / "app.py"
    f.write_text("SAFE = True\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "chore-[app]: baseline"], cwd=tmp_path, check=True)

    f.write_text("SAFE = False\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "feat-[app]: broken change"], cwd=tmp_path, check=True)
    subprocess.run(["git", "revert", "--no-edit", "HEAD"], cwd=tmp_path, check=True)

    assert audit_eval.main(["--repo", str(tmp_path), "--register-revert", "HEAD"]) == 0
    bank = audit_eval.load_eval_bank(tmp_path)
    assert len(bank["cases"]) == 1
    assert bank["cases"][0]["kind"] == "revert"
    assert "app.py" in bank["cases"][0]["affected_files"]

    pm = tmp_path / "doc" / "05-post-mortems" / "PM_fix_app_sample_20261214_000000.md"
    pm.parent.mkdir(parents=True)
    pm.write_text(
        "# Postmortem 5W: fix/app/sample\n\n> **ID de Tarea**: `fix/app/sample`\n\n"
        "- **Problema**: Fallo de muestra.\n",
        encoding="utf-8",
    )
    assert audit_eval.main(["--repo", str(tmp_path), "--register-postmortem", str(pm)]) == 0
    bank2 = audit_eval.load_eval_bank(tmp_path)
    assert len(bank2["cases"]) == 2
    assert audit_eval.evaluate_regression_bank(tmp_path)["ok"] is True


def test_real_repo_regression_bank_passes():
    res = audit_eval.evaluate_regression_bank(REPO_ROOT)
    assert res["total"] >= 1
    assert res["ok"] is True


def test_kendall_tau_and_proxy_fidelity():
    import pytest

    assert audit_eval.kendall_tau([1, 2, 3, 4], [1, 2, 3, 4]) == pytest.approx(1.0)
    assert audit_eval.kendall_tau([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    assert audit_eval.kendall_tau([1, 2, 2, 3], [1, 2, 2, 3]) == pytest.approx(1.0)

    good = audit_eval.check_proxy_fidelity([1, 2, 3, 4], [1, 2, 4, 3], min_tau=0.5)
    assert good["ok"] is True and good["drift"] is False and good["tau"] >= 0.5

    bad = audit_eval.check_proxy_fidelity([1, 2, 3, 4], [4, 3, 2, 1], min_tau=0.5)
    assert bad["ok"] is False and bad["drift"] is True and bad["tau"] < 0.5

    with pytest.raises(ValueError):
        audit_eval.kendall_tau([1, 2], [1])
    with pytest.raises(ValueError):
        audit_eval.kendall_tau([1], [1])


def test_audit_eval_with_agy_sdk_skips_cleanly_or_runs_fake(monkeypatch, capsys):
    import builtins
    from types import SimpleNamespace

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name.startswith("google.antigravity"):
            raise ImportError("no sdk")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    monkeypatch.delitem(sys.modules, "google.antigravity", raising=False)

    assert audit_eval.main(["--repo", str(REPO_ROOT), "--with-agy-sdk", "--check"]) == 0
    out = capsys.readouterr().out
    assert "[SKIP] agy_sdk_eval:" in out

    fake_sdk = SimpleNamespace(__version__="0.1.24", eval=lambda repo_root: {"ok": True, "cases": 3})
    res = audit_eval.run_agy_sdk_eval(REPO_ROOT, sdk=fake_sdk)
    assert res["status"] == "PASS" and res["ok"] is True and res["cases"] == 3

