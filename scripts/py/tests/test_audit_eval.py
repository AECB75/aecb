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


def test_split_assignment_deterministic_and_overfit_warning(tmp_path: Path, capsys):
    import json
    import eval_split

    explicit_train = {"id": "c1", "split": "train"}
    explicit_held = {"id": "c2", "split": "held-out"}
    assert eval_split.assign_split(explicit_train, held_out_ratio=1.0) == "train"
    assert eval_split.assign_split(explicit_held, held_out_ratio=0.0) == "held-out"

    # Hash estable sin campo split
    unlabeled = [{"id": f"case-{i}"} for i in range(20)]
    p1 = eval_split.partition_cases(unlabeled, held_out_ratio=0.3)
    p2 = eval_split.partition_cases(unlabeled, held_out_ratio=0.3)
    assert [c["id"] for c in p1["train"]] == [c["id"] for c in p2["train"]]
    assert [c["id"] for c in p1["held-out"]] == [c["id"] for c in p2["held-out"]]
    assert len(p1["train"]) > 0 and len(p1["held-out"]) > 0

    # Detección de sobreajuste: train mejora y held-out empeora
    overfit = eval_split.detect_overfit(1.0, 0.5, baseline_train=0.5, baseline_held_out=1.0)
    assert overfit["overfit_warning"] is True
    assert overfit["train_delta"] == 0.5
    assert overfit["held_out_delta"] == -0.5

    no_overfit = eval_split.detect_overfit(1.0, 1.0, baseline_train=0.5, baseline_held_out=0.5)
    assert no_overfit["overfit_warning"] is False

    # CLI --regressions-only --baseline --json
    ok_file = tmp_path / "ok.txt"
    ok_file.write_text("present\n", encoding="utf-8")
    audit_eval.register_regression_case(tmp_path, {
        "id": "tr-1", "kind": "incident", "source": "s1", "split": "train",
        "assertions": [{"type": "file_exists", "path": "ok.txt"}],
    })
    audit_eval.register_regression_case(tmp_path, {
        "id": "ho-1", "kind": "incident", "source": "s2", "split": "held-out",
        "assertions": [{"type": "file_exists", "path": "missing.txt"}],
    })
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"splits": {"train": {"score": 0.5}, "held-out": {"score": 1.0}}}), encoding="utf-8")
    rc = audit_eval.main([
        "--repo", str(tmp_path), "--regressions-only", "--held-out-ratio", "0.4",
        "--baseline", str(baseline), "--json",
    ])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["splits"]["train"]["score"] == 1.0
    assert payload["splits"]["held-out"]["score"] == 0.0
    assert payload["overfit_warning"] is True


def test_check_grader_consistency_and_cli(tmp_path: Path, capsys):
    import json
    import eval_split

    stable = eval_split.check_grader_consistency(eval_split.default_eval_grader, ["Passed exit code 0."])
    assert stable["ok"] is True and stable["flip_rate"] == 0.0 and stable["flips"] == 0

    calls = {"n": 0}

    def flaky(_text: str):
        calls["n"] += 1
        return {"verdict": "PASS" if calls["n"] % 2 == 1 else "FAIL"}

    unstable = eval_split.check_grader_consistency(flaky, ["sample-a", "sample-b"], runs=2, max_flip_rate=0.0)
    assert unstable["ok"] is False and unstable["flips"] == 2 and unstable["flip_rate"] == 1.0

    # CLI --check-grader --json con fichero JSONL
    samples = tmp_path / "samples.jsonl"
    samples.write_text(json.dumps({"output": "All passed (exit code 0). Verified."}) + "\n", encoding="utf-8")
    rc = audit_eval.main(["--repo", str(REPO_ROOT), "--check-grader", "--grader-file", str(samples), "--check", "--json"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True and out["flip_rate"] == 0.0 and out["total"] == 1


def test_eval_split_validation_errors():
    import pytest
    import eval_split

    with pytest.raises(ValueError):
        eval_split.assign_split({"id": "x"}, held_out_ratio=1.5)
    with pytest.raises(ValueError):
        eval_split.check_grader_consistency(lambda s: s, ["a"], runs=1)
    with pytest.raises(ValueError):
        eval_split.check_grader_consistency(lambda s: s, ["a"], max_flip_rate=-0.1)


