#!/usr/bin/env python3
"""Pruebas de runtime_probe.py (Bloque C: RF-10, CA-06)."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sys
import threading

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import aecb_config  # noqa: E402
import runtime_probe as rp  # noqa: E402


def test_runtime_keys_are_env_only(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / ".governance").mkdir()
    (tmp_path / ".governance" / "aecb.json").write_text(
        json.dumps({"runtime": {"health_urls": ["http://evil.example/h"], "log_paths": ["/etc/passwd"]}}),
        encoding="utf-8",
    )
    cfg = aecb_config.load(tmp_path, {})
    assert "runtime.health_urls" in cfg.project.ignored
    assert "runtime.log_paths" in cfg.project.ignored
    assert rp.probe(tmp_path, environ={}).status == rp.STATUS_SKIP


def test_log_redaction_and_4kb_output_cap(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    log = tmp_path / "app.log"
    lines = ["INFO ok " + ("x" * 120) for _ in range(45)]
    lines.append("ERROR auth failed with Authorization: Bearer top_secret_token_987654")
    log.write_text("\n".join(lines), encoding="utf-8")

    env_dir = tmp_path / "@env"
    (env_dir / "aecb").mkdir(parents=True)
    (env_dir / "aecb" / "env.json").write_text(
        json.dumps({"runtime": {"log_paths": [str(log)], "slo_budget": {"max_errors": 0}}}),
        encoding="utf-8",
    )
    report = rp.probe(tmp_path, environ={"AECB_ENV_DIR": str(env_dir)})
    assert report.status == rp.STATUS_BREACHED
    assert report.logs[0].errors == 1
    assert "top_secret_token_987654" not in report.logs[0].sample
    assert "[REDACTED]" in report.logs[0].sample

    rendered = rp.render_compact(report, max_bytes=256)
    assert len(rendered.encode("utf-8")) <= 256
    assert len(rp.render_compact(report).encode("utf-8")) <= rp.MAX_OUTPUT_BYTES


def test_http_health_check_local_server(tmp_path: Path) -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            code = 200 if self.path == "/ok" else 503
            self.send_response(code)
            self.end_headers()

        def log_message(self, _fmt: str, *_args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        rep_ok = rp.probe(tmp_path, urls=[f"http://127.0.0.1:{port}/ok"], environ={})
        assert rep_ok.status == rp.STATUS_OK and rep_ok.health[0].status_code == 200
        rep_bad = rp.probe(tmp_path, urls=[f"http://127.0.0.1:{port}/fail"], environ={})
        assert rep_bad.status == rp.STATUS_BREACHED
        assert rp.check_health("file:///etc/passwd").ok is False
    finally:
        server.shutdown()
        server.server_close()
