#!/usr/bin/env python3
"""
Observabilidad de runtime para el agente (runtime_probe.py, Bloque C: RF-10, CA-06).

Lee ``runtime.health_urls``, ``runtime.log_paths`` y ``runtime.slo_budget`` desde
la capa de entorno (``ENV_ONLY_KEYS``) o argumentos CLI, comprueba salud HTTP, resume
logs redactando secretos con ``redact_secrets`` y acota la salida a <= 4 KB.

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
import urllib.error
import urllib.parse
import urllib.request

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_config  # noqa: E402
from instinct_manager import redact_secrets  # noqa: E402

ENCODING = "utf-8"
MAX_OUTPUT_BYTES = 4096
HTTP_TIMEOUT_S = 2.0
MAX_TAIL_LINES = 50
MAX_SAMPLE_CHARS = 300

STATUS_OK = "ok"
STATUS_BREACHED = "breached"
STATUS_SKIP = "skip"

KEY_HEALTH_URLS = "runtime.health_urls"
KEY_LOG_PATHS = "runtime.log_paths"
KEY_SLO_BUDGET = "runtime.slo_budget"


@dataclass(frozen=True)
class HealthCheck:
    url: str
    ok: bool
    status_code: int
    latency_ms: int
    error: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class LogSummary:
    path: str
    lines_read: int
    errors: int
    warnings: int
    sample: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ProbeReport:
    status: str
    health: Tuple[HealthCheck, ...]
    logs: Tuple[LogSummary, ...]
    slo_breaches: Tuple[str, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "health": [h.to_dict() for h in self.health],
            "logs": [item.to_dict() for item in self.logs],
            "slo_breaches": list(self.slo_breaches),
        }


def _safe_redact(text: str, limit: int = MAX_SAMPLE_CHARS) -> str:
    cleaned, _ = redact_secrets(text or "")
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(0, limit - 3)].rstrip() + "..."


def check_health(url: str, timeout_s: float = HTTP_TIMEOUT_S) -> HealthCheck:
    parsed = urllib.parse.urlsplit((url or "").strip())
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return HealthCheck(url=url, ok=False, status_code=0, latency_ms=0, error="Esquema HTTP(S) requerido.")
    start = time.monotonic()
    req = urllib.request.Request(url.strip(), method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310 - scheme validado arriba
            code = int(getattr(resp, "status", 200) or 200)
            elapsed = int((time.monotonic() - start) * 1000)
            return HealthCheck(url=url, ok=200 <= code < 400, status_code=code, latency_ms=elapsed, error="")
    except urllib.error.HTTPError as exc:
        elapsed = int((time.monotonic() - start) * 1000)
        return HealthCheck(url=url, ok=False, status_code=exc.code, latency_ms=elapsed, error=f"HTTP {exc.code}")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        elapsed = int((time.monotonic() - start) * 1000)
        return HealthCheck(url=url, ok=False, status_code=0, latency_ms=elapsed, error=_safe_redact(str(exc), 120))


def summarize_log(path: Path, max_lines: int = MAX_TAIL_LINES) -> LogSummary:
    if not path.is_file():
        return LogSummary(path=str(path), lines_read=0, errors=1, warnings=0, sample="Fichero de log no encontrado.")
    try:
        lines = path.read_text(encoding=ENCODING, errors="replace").splitlines()
    except OSError as exc:
        return LogSummary(path=str(path), lines_read=0, errors=1, warnings=0, sample=_safe_redact(str(exc), 120))
    tail = lines[-max_lines:] if max_lines > 0 else lines
    err_lines: List[str] = []
    warn_count = 0
    for line in tail:
        low = line.lower()
        if "error" in low or "exception" in low or "traceback" in low or "critical" in low:
            err_lines.append(line)
        elif "warn" in low:
            warn_count += 1
    sample_raw = "\n".join(err_lines[-3:]) if err_lines else (tail[-1] if tail else "")
    return LogSummary(
        path=str(path),
        lines_read=len(tail),
        errors=len(err_lines),
        warnings=warn_count,
        sample=_safe_redact(sample_raw, MAX_SAMPLE_CHARS),
    )


def _str_list(raw: Any) -> Tuple[str, ...]:
    if isinstance(raw, list):
        return tuple(str(x).strip() for x in raw if str(x).strip())
    if isinstance(raw, str) and raw.strip():
        return (raw.strip(),)
    return ()


def _check_slo_breaches(health: Sequence[HealthCheck], logs: Sequence[LogSummary],
                        slo: Mapping[str, Any]) -> Tuple[str, ...]:
    breaches: List[str] = []
    for h in health:
        if not h.ok:
            breaches.append(f"Health FAIL {h.url} ({h.error or h.status_code})")
    max_lat = slo.get("max_latency_ms")
    if isinstance(max_lat, (int, float)):
        for h in health:
            if h.ok and h.latency_ms > max_lat:
                breaches.append(f"Latencia {h.latency_ms}ms > {int(max_lat)}ms en {h.url}")
    max_err = slo.get("max_errors")
    if isinstance(max_err, (int, float)):
        total_errors = sum(item.errors for item in logs)
        if total_errors > max_err:
            breaches.append(f"Errores en logs {total_errors} > {int(max_err)}")
    return tuple(breaches)


def probe(root: Path, urls: Sequence[str] = (), log_files: Sequence[Path] = (),
          environ: Optional[Mapping[str, str]] = None) -> ProbeReport:
    repo_root = root.resolve()
    cfg = aecb_config.load(repo_root, environ)
    target_urls = tuple(dict.fromkeys([*_str_list(cfg.get(KEY_HEALTH_URLS)), *urls]))
    cfg_logs = [Path(p) if Path(p).is_absolute() else (repo_root / p) for p in _str_list(cfg.get(KEY_LOG_PATHS))]
    target_logs = tuple(dict.fromkeys([*cfg_logs, *(p.resolve() if not p.is_absolute() else p for p in log_files)]))
    raw_slo = cfg.get(KEY_SLO_BUDGET)
    slo = raw_slo if isinstance(raw_slo, Mapping) else {}

    if not target_urls and not target_logs:
        return ProbeReport(STATUS_SKIP, (), (), ())

    health = tuple(check_health(u) for u in target_urls)
    logs = tuple(summarize_log(p) for p in target_logs)
    breaches = _check_slo_breaches(health, logs, slo)
    return ProbeReport(STATUS_BREACHED if breaches else STATUS_OK, health, logs, breaches)


def render_compact(report: ProbeReport, max_bytes: int = MAX_OUTPUT_BYTES) -> str:
    lines: List[str] = [f"[runtime-probe] status={report.status}"]
    for h in report.health:
        state = "OK" if h.ok else "FAIL"
        lines.append(f"- health {state} {h.url} code={h.status_code} {h.latency_ms}ms {h.error}".rstrip())
    for item in report.logs:
        lines.append(f"- log {Path(item.path).name} lines={item.lines_read} err={item.errors} warn={item.warnings}")
        if item.sample:
            lines.append(f"  sample: {item.sample}")
    for breach in report.slo_breaches:
        lines.append(f"- BREACH: {breach}")
    text = "\n".join(lines)
    encoded = text.encode(ENCODING)
    if len(encoded) <= max_bytes:
        return text
    suffix = "\n... (truncado a 4 KB)"
    limit = max(0, max_bytes - len(suffix.encode(ENCODING)))
    clipped = encoded[:limit].decode(ENCODING, errors="ignore").rstrip()
    return clipped + suffix


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sonda de runtime acotada (<= 4 KB) con redacción.")
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--url", action="append", default=[])
    parser.add_argument("--log-file", action="append", type=Path, default=[])
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    report = probe(args.repo, urls=args.url, log_files=args.log_file)
    if args.json:
        print(json.dumps(report.to_dict(), ensure_ascii=False))
    else:
        print(render_compact(report))
    return 1 if report.status == STATUS_BREACHED else 0


if __name__ == "__main__":
    sys.exit(main())
