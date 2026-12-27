#!/usr/bin/env python3
"""Auditor determinista de borradores generados por LLM en pipelines ($0 stdlib)."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import factory_core_bridge as bridge  # noqa: E402

RULE_CRED_EXPOSURE = "SECRET_LEAK"
RULE_AUTO_PUBLISH = "AUTO_PUBLISH_VIOLATION"
RULE_UNVERIFIED_REF = "UNVERIFIED_FILE_REF"
RULE_MISSING_CITATION = "MISSING_CITATION"

_AUTO_PUBLISH_RE = re.compile(r"(?i)\b(?:auto[-_\s]?publish\s*[:=]\s*true|skip[-_\s]?human[-_\s]?review)\b")
_FILE_REF_RE = re.compile(r"`([A-Za-z0-9_.\-]+(?:/[A-Za-z0-9_.\-]+)+\.(?:py|md|json|ya?ml|toml|ts|js|go|java))`")
_CLAIM_RE = re.compile(r"(?i)(?:\bv\d+\.\d+(?:\.\d+)*\b|\b(?:port|puerto)\s+\d{2,5}\b|:\d{2,5}\b)")
_CITATION_RE = re.compile(r"(?:\[ref:[^\]]+\]|[A-Za-z0-9_.\-/]+\.[A-Za-z0-9]+:\d+)")


@dataclass(frozen=True)
class AuditFinding:
    rule: str
    line: int
    detail: str


@dataclass(frozen=True)
class AuditReport:
    ok: bool
    untrusted: bool
    findings: tuple[AuditFinding, ...]


def _check_line(
    line_no: int,
    line: str,
    repo_root: Path | None,
    require_citations: bool,
) -> list[AuditFinding]:
    found: list[AuditFinding] = []
    _masked, hits = bridge.redact_sensitive(line)
    if hits > 0:
        found.append(AuditFinding(RULE_CRED_EXPOSURE, line_no, f"Detectados {hits} secreto(s) o PII."))
    if _AUTO_PUBLISH_RE.search(line):
        found.append(AuditFinding(RULE_AUTO_PUBLISH, line_no, "Marcador de autopublicación sin revisión humana."))
    if repo_root is not None:
        for ref in _FILE_REF_RE.findall(line):
            try:
                target = bridge.safe_path(repo_root, ref)
            except ValueError:
                found.append(AuditFinding(RULE_UNVERIFIED_REF, line_no, f"Ruta fuera del repo: '{ref}'."))
                continue
            if not target.exists():
                found.append(AuditFinding(RULE_UNVERIFIED_REF, line_no, f"Referencia inexistente: '{ref}'."))
    if require_citations and _CLAIM_RE.search(line) and not _CITATION_RE.search(line):
        found.append(AuditFinding(RULE_MISSING_CITATION, line_no, "Afirmación de versión/puerto sin cita [ref:...]."))
    return found


def audit_draft(
    text: str,
    *,
    repo_root: Path | None = None,
    require_citations: bool = False,
) -> AuditReport:
    """Audita un borrador ``untrusted`` sin ejecutar ni publicar su contenido."""
    findings: list[AuditFinding] = []
    for idx, line in enumerate((text or "").splitlines(), start=1):
        findings.extend(_check_line(idx, line, repo_root, require_citations))
    return AuditReport(ok=(len(findings) == 0), untrusted=True, findings=tuple(findings))


def main(argv: Sequence[str] | None = None) -> int:
    bridge.configure_stdout()
    parser = argparse.ArgumentParser(description="Auditor de borradores LLM de pipeline (aecb-factory).")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--repo", type=Path, default=None)
    parser.add_argument("--require-citations", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        content = args.input.read_text(encoding=bridge.ENCODING, errors="replace")
    except OSError as exc:
        print(f"[factory-llm-audit] ERROR: {exc}", file=sys.stderr)
        return 1
    root = args.repo.resolve() if args.repo else None
    report = audit_draft(content, repo_root=root, require_citations=args.require_citations)
    if args.json:
        print(json.dumps(asdict(report), indent=2, ensure_ascii=False))
    else:
        status = "PASS" if report.ok else "FAIL"
        print(f"[factory-llm-audit] {status}: {len(report.findings)} hallazgo(s) en borrador untrusted.")
        for item in report.findings[:20]:
            print(f"  - L{item.line} [{item.rule}] {item.detail}")
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
