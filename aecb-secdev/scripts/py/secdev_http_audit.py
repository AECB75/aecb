#!/usr/bin/env python3
"""
Auditor HTTP estrictamente pasivo y de solo lectura de aecb-secdev ($0 stdlib, CA-08).

Solo ejecuta GET/HEAD/OPTIONS con timeout corto (2s-5s) y cero reintentos sobre
loopback (`127.0.0.1`, `localhost`, `::1`) o staging autorizado explícitamente.
Falla cerrado ante esquemas inválidos, credenciales embebidas o entornos productivos.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import ipaddress
import json
from pathlib import Path
import re
import sys
from typing import Dict, List, Mapping, Optional, Sequence, Tuple
import urllib.error
import urllib.parse
import urllib.request

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import secdev_core_bridge as bridge  # noqa: E402

ALLOWED_METHODS = ("GET", "HEAD", "OPTIONS")
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
PROD_HOST_LABELS = frozenset({"prod", "production", "live"})
MIN_TIMEOUT_S = 2.0
MAX_TIMEOUT_S = 5.0
REQUIRED_HEADERS = ("Content-Security-Policy", "X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy")

_LEAK_RE = re.compile(
    r"(Traceback \(most recent call last\)|SQLException|sqlite3\.OperationalError|"
    r"psycopg2\.|mysql\.connector|Syntax error in SQL|StackTrace:|NullPointerException)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class HttpFinding:
    code: str
    message: str


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102
        return None


def _is_loopback(host: str) -> bool:
    low = host.strip().lower()
    if low in LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(low).is_loopback
    except ValueError:
        return False


def validate_target(url: str, allow_nonlocal_staging: bool = False) -> Tuple[bool, str]:
    parsed = urllib.parse.urlparse((url or "").strip())
    if parsed.scheme not in ("http", "https"):
        return False, f"Esquema no permitido '{parsed.scheme}': solo http/https."
    if parsed.username or parsed.password:
        return False, "Credenciales embebidas prohibidas en la URL."
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False, "URL sin hostname."
    labels = set(host.split("."))
    if labels & PROD_HOST_LABELS:
        return False, f"Objetivo bloqueado (fail-closed): hostname '{host}' parece producción."
    if not _is_loopback(host) and not allow_nonlocal_staging:
        return False, f"Objetivo externo '{host}' bloqueado por defecto (requiere --allow-nonlocal-staging)."
    return True, "ok"


def _header_get(headers: Mapping[str, str], target: str) -> str:
    low = target.lower()
    for key, val in headers.items():
        if key.lower() == low:
            return val
    return ""


def _inspect_cookies(headers: object, is_https: bool) -> List[HttpFinding]:
    raw_cookies = headers.get_all("Set-Cookie") if hasattr(headers, "get_all") else []
    findings: List[HttpFinding] = []
    for cookie in raw_cookies or ():
        low = cookie.lower()
        name = cookie.split("=", 1)[0].strip()
        if "httponly" not in low:
            findings.append(HttpFinding("HTTP-COOKIE-HTTPONLY", f"Cookie '{bridge.sanitize_text(name, 32)}' sin HttpOnly."))
        if "samesite" not in low:
            findings.append(HttpFinding("HTTP-COOKIE-SAMESITE", f"Cookie '{bridge.sanitize_text(name, 32)}' sin SameSite."))
        if is_https and "secure" not in low:
            findings.append(HttpFinding("HTTP-COOKIE-SECURE", f"Cookie '{bridge.sanitize_text(name, 32)}' en HTTPS sin Secure."))
    return findings


def _inspect_headers(headers: Mapping[str, str], is_https: bool) -> List[HttpFinding]:
    findings: List[HttpFinding] = []
    for name in REQUIRED_HEADERS:
        if not _header_get(headers, name):
            findings.append(HttpFinding("HTTP-HEADER-MISSING", f"Falta cabecera '{name}'."))
    nosniff = _header_get(headers, "X-Content-Type-Options").strip().lower()
    if nosniff and nosniff != "nosniff":
        findings.append(HttpFinding("HTTP-NOSNIFF-WEAK", f"X-Content-Type-Options inválido: '{bridge.sanitize_text(nosniff, 32)}'."))
    if is_https and not _header_get(headers, "Strict-Transport-Security"):
        findings.append(HttpFinding("HTTP-HSTS-MISSING", "Falta Strict-Transport-Security bajo HTTPS."))
    return findings


def audit_url(url: str, method: str = "GET", timeout_s: float = 3.0,
              allow_nonlocal_staging: bool = False) -> Tuple[int, List[HttpFinding]]:
    ok, reason = validate_target(url, allow_nonlocal_staging=allow_nonlocal_staging)
    if not ok:
        return 2, [HttpFinding("HTTP-TARGET-BLOCKED", reason)]
    if method.upper() not in ALLOWED_METHODS:
        return 2, [HttpFinding("HTTP-METHOD-BLOCKED", f"Solo se permiten métodos pasivos {ALLOWED_METHODS}.")]
    clamped = max(MIN_TIMEOUT_S, min(MAX_TIMEOUT_S, float(timeout_s)))
    opener = urllib.request.build_opener(_NoRedirect())
    req = urllib.request.Request(url, method=method.upper(), headers={"User-Agent": "aecb-secdev-passive/0.1"})
    try:
        with opener.open(req, timeout=clamped) as resp:  # noqa: S310 - URL validada fail-closed arriba
            status, headers, body = resp.status, resp.headers, resp.read(32768).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        status, headers = exc.code, exc.headers
        body = exc.read(32768).decode("utf-8", errors="replace")
    except (OSError, ValueError) as exc:
        return 2, [HttpFinding("HTTP-UNREACHABLE", f"Error al consultar '{url}': {bridge.sanitize_text(str(exc), 120)}")]

    is_https = url.lower().startswith("https://")
    findings = _inspect_headers(headers, is_https) + _inspect_cookies(headers, is_https)
    if status >= 400 and _LEAK_RE.search(body):
        findings.append(HttpFinding("HTTP-ERROR-LEAK", f"Respuesta HTTP {status} expone traza o detalle SQL."))
    return (1 if findings else 0), findings


def main(argv: Optional[Sequence[str]] = None) -> int:
    bridge.configure_stdout()
    parser = argparse.ArgumentParser(description="Inspector HTTP pasivo fail-closed (aecb-secdev).")
    parser.add_argument("--url", required=True)
    parser.add_argument("--method", default="GET", choices=ALLOWED_METHODS)
    parser.add_argument("--timeout", type=float, default=3.0)
    parser.add_argument("--allow-nonlocal-staging", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    bridge.emit_degraded_notice(start=Path.cwd())
    code, findings = audit_url(args.url, args.method, args.timeout, args.allow_nonlocal_staging)
    if args.json:
        payload: Dict[str, object] = {"url": args.url, "exit_code": code,
                                      "findings": [asdict(f) for f in findings]}
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    elif code == 0:
        print(f"[secdev-http] PASS: auditoría pasiva sin hallazgos en {args.url}.")
    else:
        for f in findings:
            print(f"[secdev-http] {f.code}: {f.message}")
    return code


if __name__ == "__main__":
    sys.exit(main())
