#!/usr/bin/env python3
"""
Validador de esquema canónico y reconciliación de logs de auditoría (CA-07).

Verifica muestras JSONL: timestamp UTC Z, event_id único, correlation_id libre
de tokens/secretos, vocabulario controlado, cero CRLF/ANSI/PII y reconciliación
esperados == recibidos. Coste 0 $, stdlib pura.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys
from typing import Dict, List, Mapping, Optional, Sequence, Set

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import secdev_core_bridge as bridge  # noqa: E402

K_TIMESTAMP = "timestamp"
K_EVENT_ID = "event_id"
K_CORRELATION_ID = "correlation_id"
REQUIRED_FIELDS = (K_TIMESTAMP, K_EVENT_ID, K_CORRELATION_ID, "event_type", "action", "result")
VALID_EVENT_TYPES = frozenset({
    "AUTH_EVENT", "AUTHZ_EVENT", "DATA_ACCESS", "ADMIN_ACTION", "SECURITY_ALERT", "SYSTEM_EVENT", "KEY_LIFECYCLE",
})
VALID_ACTIONS = frozenset({
    "LOGIN", "LOGOUT", "CREATE", "READ", "UPDATE", "DELETE", "EXPORT", "DENY", "ROTATE", "VERIFY",
})
VALID_RESULTS = frozenset({"SUCCESS", "FAILURE", "DENIED", "ERROR", "BLOCKED"})

_UTC_Z_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")
_SECRET_CORR_RE = re.compile(r"(?i)bearer\s+|eyJ[A-Za-z0-9_\-]{8,}\.|(?:sk_live|ghp|AIza)_?")
_CTRL_INJECTION_RE = re.compile(r"[\r\n\x00\x1b]")


@dataclass(frozen=True)
class LogIssue:
    line: int
    code: str
    field: str
    message: str


@dataclass(frozen=True)
class LogReport:
    valid_count: int
    total_count: int
    issues: tuple[LogIssue, ...]
    exit_code: int


def _validate_row(line_num: int, row: Mapping[str, object], seen_ids: Set[str]) -> List[LogIssue]:
    issues: List[LogIssue] = []
    for req in REQUIRED_FIELDS:
        if not str(row.get(req) or "").strip():
            issues.append(LogIssue(line_num, "LOG-MISSING-FIELD", req, f"Falta campo obligatorio '{req}'."))
    ts = str(row.get(K_TIMESTAMP) or "").strip()
    if ts and not _UTC_Z_RE.match(ts):
        issues.append(LogIssue(line_num, "LOG-TIMESTAMP-UTC", K_TIMESTAMP, "Timestamp debe usar ISO-8601 UTC con 'Z'."))
    eid = str(row.get(K_EVENT_ID) or "").strip()
    if eid:
        if eid in seen_ids:
            issues.append(LogIssue(line_num, "LOG-DUPLICATE-ID", K_EVENT_ID, f"event_id duplicado: {bridge.sanitize_text(eid, 48)}"))
        seen_ids.add(eid)
    corr = str(row.get(K_CORRELATION_ID) or "").strip()
    if corr and _SECRET_CORR_RE.search(corr):
        issues.append(LogIssue(line_num, "LOG-CORRELATION-SECRET", K_CORRELATION_ID, "correlation_id contiene un token/secreto."))
    _check_vocab(line_num, row, issues)
    _check_payload_hygiene(line_num, row, issues)
    return issues


def _check_vocab(line_num: int, row: Mapping[str, object], issues: List[LogIssue]) -> None:
    checks = (("event_type", VALID_EVENT_TYPES), ("action", VALID_ACTIONS), ("result", VALID_RESULTS))
    for field, allowed in checks:
        val = str(row.get(field) or "").strip()
        if val and val not in allowed:
            issues.append(LogIssue(line_num, "LOG-VOCAB", field, f"Valor '{bridge.sanitize_text(val, 32)}' fuera de vocabulario controlado."))


def _check_payload_hygiene(line_num: int, row: Mapping[str, object], issues: List[LogIssue]) -> None:
    for key, raw_val in row.items():
        if not isinstance(raw_val, str):
            continue
        if _CTRL_INJECTION_RE.search(raw_val):
            issues.append(LogIssue(line_num, "LOG-CRLF-INJECTION", str(key), "Contiene saltos de línea, NUL o secuencias ANSI."))
        _, hits = bridge.redact_sensitive(raw_val)
        if hits > 0 and key != K_CORRELATION_ID:
            issues.append(LogIssue(line_num, "LOG-PII-LEAK", str(key), "Contiene secreto o PII sin enmascarar."))


def _reconcile(seen_ids: Set[str], expected_ids_path: Optional[Path]) -> List[LogIssue]:
    if expected_ids_path is None:
        return []
    lines = expected_ids_path.read_text(encoding=bridge.ENCODING, errors="replace").splitlines()
    expected = [line.strip() for line in lines if line.strip()]
    missing = [eid for eid in expected if eid not in seen_ids]
    if not missing:
        return []
    return [LogIssue(0, "LOG-RECONCILE-MISSING", K_EVENT_ID,
                     f"Reconciliación fallida (esperados={len(expected)}, recibidos={len(seen_ids)}, "
                     f"faltan={len(missing)}: {', '.join(missing[:5])}).")]


def check_logs(input_path: Path, expected_ids_path: Optional[Path] = None) -> LogReport:
    if not input_path.is_file():
        return LogReport(0, 0, (LogIssue(0, "LOG-FILE-MISSING", "input", f"No existe {input_path}"),), 1)
    issues: List[LogIssue] = []
    seen_ids: Set[str] = set()
    valid = 0
    total = 0
    for num, raw in enumerate(input_path.read_text(encoding=bridge.ENCODING, errors="replace").splitlines(), start=1):
        if not raw.strip():
            continue
        total += 1
        try:
            row = json.loads(raw)
        except ValueError:
            issues.append(LogIssue(num, "LOG-JSON-INVALID", "line", "Línea JSONL malformada."))
            continue
        if not isinstance(row, dict):
            issues.append(LogIssue(num, "LOG-JSON-INVALID", "line", "Cada evento debe ser un objeto JSON."))
            continue
        row_issues = _validate_row(num, row, seen_ids)
        issues.extend(row_issues)
        if not row_issues:
            valid += 1
    issues.extend(_reconcile(seen_ids, expected_ids_path))
    return LogReport(valid, total, tuple(issues), 1 if issues else 0)


def main(argv: Optional[Sequence[str]] = None) -> int:
    bridge.configure_stdout()
    parser = argparse.ArgumentParser(description="Validador de esquema y reconciliación de audit logs.")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--expected-ids", type=Path, default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    bridge.emit_degraded_notice(start=args.input.parent)
    report = check_logs(args.input, args.expected_ids)
    if args.json:
        payload: Dict[str, object] = {
            "valid_count": report.valid_count,
            "total_count": report.total_count,
            "errors": [asdict(i) for i in report.issues],
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    elif report.exit_code == 0:
        print(f"[secdev-logs] PASS: {report.valid_count}/{report.total_count} eventos conformes.")
    else:
        for iss in report.issues:
            print(f"[secdev-logs] {iss.code} línea {iss.line} ({iss.field}): {iss.message}")
    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
