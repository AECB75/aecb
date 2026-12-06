#!/usr/bin/env python3
"""Tests TDD para secdev_http_audit.py (CA-08): auditor pasivo local fail-closed."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import sys
import threading

_PY_DIR = Path(__file__).resolve().parent.parent
if str(_PY_DIR) not in sys.path:
    sys.path.insert(0, str(_PY_DIR))

import secdev_http_audit as ha  # noqa: E402


class _MockApp(BaseHTTPRequestHandler):
    seen_methods: list[str] = []

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def do_GET(self) -> None:  # noqa: N802
        self.__class__.seen_methods.append("GET")
        if self.path.startswith("/good"):
            self.send_response(200)
            self.send_header("Content-Security-Policy", "default-src 'self'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Set-Cookie", "sid=abc; HttpOnly; SameSite=Strict")
            self.end_headers()
            self.wfile.write(b"ok")
        else:
            self.send_response(500)
            self.send_header("Set-Cookie", "sid=abc; Path=/")
            self.end_headers()
            self.wfile.write(b"Traceback (most recent call last):\n  sqlite3.OperationalError: syntax")

    def do_POST(self) -> None:  # noqa: N802
        self.__class__.seen_methods.append("POST")
        self.send_response(200)
        self.end_headers()


def _serve():
    _MockApp.seen_methods = []
    srv = HTTPServer(("127.0.0.1", 0), _MockApp)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def test_passive_http_audit_good_and_bad_endpoints(capsys) -> None:
    srv, base = _serve()
    try:
        assert ha.main(["--url", f"{base}/good"]) == 0
        assert ha.main(["--url", f"{base}/bad", "--json"]) == 1
        assert set(_MockApp.seen_methods) == {"GET"}
    finally:
        srv.shutdown()


def test_fail_closed_blocks_external_creds_bad_scheme_and_prod() -> None:
    assert ha.validate_target("ftp://127.0.0.1/a")[0] is False
    assert ha.validate_target("http://user:pass@127.0.0.1/a")[0] is False
    assert ha.validate_target("https://staging.example.test/")[0] is False
    assert ha.validate_target("https://staging.example.test/", allow_nonlocal_staging=True)[0] is True
    assert ha.validate_target("https://api.prod.example.test/", allow_nonlocal_staging=True)[0] is False
    assert ha.main(["--url", "https://api.production.example.test/"]) == 2
