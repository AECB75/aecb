#!/usr/bin/env python3
"""Gate determinista de tarjetas/endpoints post-despliegue ($0 stdlib, sin promedios)."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sys
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import factory_core_bridge as bridge  # noqa: E402

DEFAULT_TIMEOUT_S = 5
MAX_TIMEOUT_S = 10
ALLOWED_SCHEMES = frozenset({"http", "https"})
ALLOWED_METHODS = frozenset({"GET", "HEAD"})
Transport = Callable[[str, str, float], tuple[int, str]]


@dataclass(frozen=True)
class CardResult:
    card_id: str
    url: str
    required: bool
    ok: bool
    status_code: int
    reason: str


@dataclass(frozen=True)
class GateReport:
    environment: str
    mode: str
    ok: bool
    total: int
    failed_required: int
    results: tuple[CardResult, ...]


def validate_url(url: str) -> str:
    """Valida que la URL sea ``http``/``https`` sin credenciales embebidas ni host vacío."""
    raw = (url or "").strip()
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in ALLOWED_SCHEMES:
        raise ValueError(f"Esquema no permitido en URL: '{parsed.scheme}'.")
    if not parsed.hostname:
        raise ValueError(f"URL sin host válido: '{bridge.sanitize_text(raw)}'.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("URL con credenciales embebidas prohibida.")
    return raw


def _validate_timeout(raw: Any) -> float:
    if raw is None:
        return float(DEFAULT_TIMEOUT_S)
    value = float(raw)
    if not 1.0 <= value <= float(MAX_TIMEOUT_S):
        raise ValueError(f"timeout_s debe estar entre 1 y {MAX_TIMEOUT_S}s (recibido: {value}).")
    return value


def _default_transport(url: str, method: str, timeout_s: float) -> tuple[int, str]:
    req = urllib.request.Request(url, method=method, headers={"User-Agent": "aecb-factory-gate/0.1"})
    opener = urllib.request.build_opener()
    try:
        with opener.open(req, timeout=timeout_s) as resp:  # noqa: S310 - esquema http/https validado
            body = resp.read(8192).decode(bridge.ENCODING, errors="replace")
            return int(resp.status), body
    except urllib.error.HTTPError as exc:
        body = exc.read(2048).decode(bridge.ENCODING, errors="replace") if exc.fp else ""
        return int(exc.code), body
    except (urllib.error.URLError, OSError) as exc:
        msg, _ = bridge.redact_sensitive(str(exc))
        raise RuntimeError(bridge.sanitize_text(msg)) from exc


def _evaluate_card(
    card: dict[str, Any],
    timeout_s: float,
    transport: Transport,
    dry_run: bool,
) -> CardResult:
    card_id = str(card.get("id") or "card").strip()
    required = bool(card.get("required", True))
    method = str(card.get("method") or "GET").upper()
    expected = int(card.get("expected_status", 200))
    contains = str(card.get("contains") or "")
    try:
        url = validate_url(str(card.get("url") or ""))
        if method not in ALLOWED_METHODS:
            raise ValueError(f"Método no permitido: '{method}' (usa GET o HEAD).")
    except ValueError as exc:
        return CardResult(card_id, "", required, False, 0, str(exc))
    if dry_run:
        return CardResult(card_id, url, required, True, 0, "Esquema y URL válidos (dry-run).")
    try:
        status_code, body = transport(url, method, timeout_s)
    except RuntimeError as exc:
        return CardResult(card_id, url, required, False, 0, f"Error de conexión: {exc}")
    if status_code != expected:
        return CardResult(
            card_id, url, required, False, status_code,
            f"HTTP {status_code} != esperado {expected}.",
        )
    if contains and contains not in body:
        return CardResult(
            card_id, url, required, False, status_code,
            f"Respuesta sin marcador requerido '{bridge.sanitize_text(contains, 40)}'.",
        )
    return CardResult(card_id, url, required, True, status_code, "OK")


def run_gate(
    manifest: dict[str, Any],
    *,
    transport: Transport | None = None,
    dry_run: bool = False,
) -> GateReport:
    """Ejecuta el gate de tarjetas sin promediar fallos obligatorios."""
    env_name = str(manifest.get("environment") or "sandbox").strip()
    cards = manifest.get("cards")
    if not isinstance(cards, list) or not cards:
        raise ValueError("El manifiesto debe declarar una lista no vacía 'cards'.")
    timeout_s = _validate_timeout(manifest.get("timeout_s"))
    runner = transport or _default_transport
    results = tuple(
        _evaluate_card(item, timeout_s, runner, dry_run)
        for item in cards
        if isinstance(item, dict)
    )
    failed_req = sum(1 for item in results if item.required and not item.ok)
    mode = "dry-run" if dry_run else "live"
    return GateReport(env_name, mode, failed_req == 0, len(results), failed_req, results)


def main(argv: Sequence[str] | None = None) -> int:
    bridge.configure_stdout()
    parser = argparse.ArgumentParser(description="Gate de tarjetas post-despliegue (aecb-factory).")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        data = json.loads(args.manifest.read_text(encoding=bridge.ENCODING))
        if not isinstance(data, dict):
            raise ValueError("El manifiesto JSON debe ser un objeto.")
        report = run_gate(data, dry_run=args.dry_run)
    except (OSError, ValueError) as exc:
        print(f"[factory-deploy-gate] ERROR: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(asdict(report), indent=2, ensure_ascii=False))
    else:
        verdict = "PASS" if report.ok else "FAIL"
        print(f"[factory-deploy-gate] {verdict} ({report.environment}, {report.mode}): {report.failed_required} fallo(s) obligatorio(s).")
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
