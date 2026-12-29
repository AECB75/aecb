#!/usr/bin/env python3
"""Tests TDD para scripts/py/audit_html.py e integración --html en auditores (Issue #260)."""

from __future__ import annotations

import os
from pathlib import Path
import re
import sys

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import audit_eval  # noqa: E402
import audit_html  # noqa: E402
import harness_audit  # noqa: E402
import security_audit  # noqa: E402
import sync_harness  # noqa: E402
import workspace_audit  # noqa: E402

REPO_ROOT = _SCRIPTS_DIR.parent.parent


def test_audit_html_is_mirrored() -> None:
    assert "audit_html.py" in sync_harness.MIRRORED_PY_MODULES


def test_render_report_is_self_contained_and_xss_safe() -> None:
    xss = "<script>alert(1)</script><img src=x onerror=\"alert('x')\">"
    html_text = audit_html.render_report(
        title=f"Report {xss}",
        summary=f"Summary {xss}",
        metrics=[(f"Metric {xss}", xss)],
        sections=[
            audit_html.HtmlSection(
                title=f"Sec {xss}",
                headers=[f"Col {xss}", "Estado"],
                rows=[[xss, "PASS"], ["safe", "HIGH"]],
                empty_message=xss,
            ),
            audit_html.HtmlSection(
                title="Vacía",
                headers=["A"],
                rows=[],
                empty_message=f"Nada {xss}",
            ),
        ],
        ok=True,
    )
    assert html_text.startswith("<!DOCTYPE html>")
    assert "default-src 'none'; style-src 'unsafe-inline'" in html_text
    assert "<script" not in html_text.lower()
    assert "<img" not in html_text.lower()
    assert re.search(r"""(?:src|href)\s*=\s*["']https?://""", html_text, re.IGNORECASE) is None
    assert "@import" not in html_text.lower()
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_text
    assert "&lt;img src=x onerror=&quot;alert(&#x27;x&#x27;)&quot;&gt;" in html_text
    assert security_audit.scan_html_xss("report.html", html_text) == []


def test_emit_html_file_and_stdout(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    content = audit_html.render_report("Demo", ok=True)
    out_file = tmp_path / "out" / "report.html"
    written = audit_html.emit_html(content, str(out_file))
    assert written == out_file
    assert out_file.read_text(encoding="utf-8") == content + "\n"

    assert audit_html.emit_html(content, "-") is None
    assert capsys.readouterr().out == content + "\n"


def test_harness_audit_html_cli_stdout_and_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "bad.md").write_text("---\nname: bad\neffort: <script>x</script>\n---\n", encoding="utf-8")

    rc = harness_audit.main(["--repo", str(tmp_path), "--html"])
    assert rc == 0
    stdout_html = capsys.readouterr().out
    assert stdout_html.startswith("<!DOCTYPE html>")
    assert "&lt;script&gt;x&lt;/script&gt;" in stdout_html
    assert "<script" not in stdout_html.lower()
    assert security_audit.scan_html_xss("harness.html", stdout_html) == []

    dest = tmp_path / "harness.html"
    rc_file = harness_audit.main(["--repo", str(tmp_path), "--html", str(dest)])
    assert rc_file == 0
    assert dest.is_file()
    assert "<!DOCTYPE html>" in dest.read_text(encoding="utf-8")


def test_workspace_audit_html_cli_stdout_and_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # Windows no admite < ni > en nombres de fichero: allí se comprueba el escape de &.
    name, escaped = ("orphan-&script&", "&amp;script&amp;") if os.name == "nt" else ("orphan-<script>", "&lt;script&gt;")
    (tmp_path / "skills" / name).mkdir(parents=True)
    rc = workspace_audit.main(["--root", str(tmp_path), "--skip-sonar", "--skip-security", "--html"])
    assert rc == 1
    out = capsys.readouterr().out
    assert out.startswith("<!DOCTYPE html>")
    assert "<script" not in out.lower()
    assert escaped in out
    assert security_audit.scan_html_xss("ws.html", out) == []

    dest = tmp_path / "workspace.html"
    workspace_audit.main(["--root", str(tmp_path), "--skip-sonar", "--skip-security", "--html", str(dest)])
    assert dest.is_file()
    assert "<!DOCTYPE html>" in dest.read_text(encoding="utf-8")
    assert security_audit.scan_html_xss(str(dest), dest.read_text(encoding="utf-8")) == []


def test_audit_eval_html_cli_stdout_and_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc = audit_eval.main(["--repo", str(REPO_ROOT), "--html"])
    assert rc == 0
    out = capsys.readouterr().out
    assert out.startswith("<!DOCTYPE html>")
    assert "audit_eval" in out.lower() or "evaluaci" in out.lower()
    assert "<script" not in out.lower()
    assert security_audit.scan_html_xss("eval.html", out) == []

    dest = tmp_path / "eval.html"
    rc_file = audit_eval.main(["--repo", str(REPO_ROOT), "--regressions-only", "--html", str(dest)])
    assert rc_file == 0
    assert dest.is_file()
    assert "<!DOCTYPE html>" in dest.read_text(encoding="utf-8")
