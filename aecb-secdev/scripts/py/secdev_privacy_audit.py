#!/usr/bin/env python3
"""
Auditor estático de privacidad, dumps y PII extendida de aecb-secdev ($0 stdlib, CA-06).

Complementa a `security_audit.py` sin duplicar reglas genéricas de secretos:
detecta volcados de payload (`request.body`, `req.headers`, `.__dict__`),
fugas de JWT en logs, `SELECT *` / retorno directo ORM, tokens efímeros
sin TTL/expiración y PII real en código o fixtures sin marcador sintético.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys
from typing import Dict, List, Optional, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import secdev_core_bridge as bridge  # noqa: E402

SEV_HIGH = "HIGH"
SEV_MEDIUM = "MEDIUM"
SYNTHETIC_MARKERS = ("synthetic", "mock", "dummy", "placeholder", "fake", "sample")
_SYNTHETIC_MARKER_RE = re.compile(r"\b(?:" + "|".join(SYNTHETIC_MARKERS) + r")\b", re.IGNORECASE)

_RULES: Sequence[tuple[str, str, re.Pattern[str], str]] = (
    ("PRV-PAYLOAD-DUMP", SEV_HIGH, re.compile(r"\b(?:request\.body|request\.POST|req\.headers|\w+\.__dict__)\b"),
     "Posible volcado completo de payload/objeto/cabeceras."),
    ("PRV-JWT-LEAK", SEV_HIGH, re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b"),
     "Posible token JWT sin enmascarar."),
    ("PRV-SELECT-STAR", SEV_MEDIUM, re.compile(r"(?i)\bSELECT\s+\*\s+FROM\b|\.objects\.all\(\s*\)"),
     "Consulta sin proyección DTO (posible sobreexposición BOPLA)."),
)
_EPHEMERAL_RE = re.compile(r"\bcreate_reset_token\s*\(|\bissue_ephemeral_token\s*\(|\bcreate_otp\s*\(")
_TTL_HINT_RE = re.compile(r"\b(?:expires_at|ttl|exp|max_age)\b", re.IGNORECASE)
_IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b")
_ID_DOC_RE = re.compile(r"\b(?:\d{8}|[XYZ]\d{7})[A-HJ-NP-TV-Z]\b")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@([A-Za-z0-9.\-]+\.[A-Za-z]{2,})\b")
_CARD_RE = re.compile(r"\b(?:\d[ \-]?){13,19}\b")


@dataclass(frozen=True)
class PrivacyFinding:
    rule_id: str
    severity: str
    path: str
    line: int
    message: str
    snippet: str


def _luhn_ok(raw: str) -> bool:
    digits = [int(c) for c in raw if c.isdigit()]
    if not (13 <= len(digits) <= 19) or len(set(digits)) == 1:
        return False
    total = 0
    for idx, val in enumerate(reversed(digits)):
        if idx % 2 == 1:
            val *= 2
            if val > 9:
                val -= 9
        total += val
    return total % 10 == 0


def _has_synthetic_context(line: str) -> bool:
    return bool(_SYNTHETIC_MARKER_RE.search(line or ""))


def _check_pii_line(line: str) -> Optional[str]:
    if _IBAN_RE.search(line):
        return "Posible IBAN real detectado."
    if _ID_DOC_RE.search(line):
        return "Posible identificador personal DNI/NIE detectado."
    for match in _CARD_RE.finditer(line):
        if _luhn_ok(match.group(0)):
            return "Posible número de tarjeta válido por Luhn detectado."
    if not _has_synthetic_context(line):
        for email in _EMAIL_RE.finditer(line):
            if not bridge.is_synthetic_domain(email.group(1)):
                return "Posible correo real sin marcador sintético o dominio reservado."
    return None


def _make_finding(rule_id: str, severity: str, rel: str, num: int, msg: str, line: str) -> PrivacyFinding:
    redacted, _ = bridge.redact_sensitive(line.strip())
    return PrivacyFinding(rule_id, severity, rel, num, msg, bridge.sanitize_text(redacted, 120))


def scan_file(root: Path, path: Path) -> List[PrivacyFinding]:
    rel = path.relative_to(root).as_posix() if root.is_dir() else path.name
    try:
        text = path.read_text(encoding=bridge.ENCODING, errors="replace")
    except OSError:
        return []
    findings: List[PrivacyFinding] = []
    for num, line in enumerate(text.splitlines(), start=1):
        for rule_id, sev, pat, msg in _RULES:
            if pat.search(line):
                findings.append(_make_finding(rule_id, sev, rel, num, msg, line))
        if _EPHEMERAL_RE.search(line) and not _TTL_HINT_RE.search(line):
            findings.append(_make_finding("PRV-TOKEN-NO-TTL", SEV_MEDIUM, rel, num,
                                          "Token efímero sin expires_at o TTL explícito.", line))
        pii_msg = _check_pii_line(line)
        if pii_msg:
            findings.append(_make_finding("PRV-PII-EXPOSURE", SEV_HIGH, rel, num, pii_msg, line))
    return findings


def scan_repo(root: Path) -> List[PrivacyFinding]:
    findings: List[PrivacyFinding] = []
    resolved = root.resolve()
    for file_path in bridge.iter_repo_files(resolved):
        findings.extend(scan_file(resolved, file_path))
    return findings


def main(argv: Optional[Sequence[str]] = None) -> int:
    bridge.configure_stdout()
    parser = argparse.ArgumentParser(description="Auditor estático de privacidad y dumps (aecb-secdev).")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    bridge.emit_degraded_notice(start=args.root)
    findings = scan_repo(args.root)
    if args.json:
        payload: Dict[str, object] = {"root": str(args.root), "count": len(findings),
                                      "findings": [asdict(f) for f in findings]}
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    elif not findings:
        print("[secdev-privacy] PASS: 0 hallazgos de privacidad o dumps.")
    else:
        for item in findings:
            print(f"[secdev-privacy] {item.severity} {item.rule_id} {item.path}:{item.line} - {item.message}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
