#!/usr/bin/env python3
"""Triaje local y redacción de informes SARIF 2.1.0 (results.sarif) para aecb-secdev."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import secdev_core_bridge as bridge  # noqa: E402

SEV_CRITICAL, SEV_HIGH, SEV_MEDIUM, SEV_LOW, SEV_INFO = "CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"
SEVERITY_ORDER: Tuple[str, ...] = (SEV_CRITICAL, SEV_HIGH, SEV_MEDIUM, SEV_LOW, SEV_INFO)
SEVERITY_RANK: Dict[str, int] = {sev: idx for idx, sev in enumerate(SEVERITY_ORDER)}
LEVEL_TO_SEV: Dict[str, str] = {"error": SEV_HIGH, "warning": SEV_MEDIUM, "note": SEV_LOW, "none": SEV_INFO}
FAIL_ON_CHOICES: Tuple[str, ...] = (SEV_CRITICAL, SEV_HIGH, SEV_MEDIUM, SEV_LOW)

_K_PROPERTIES, _K_TAGS, _K_SEC_SEV, _UNKNOWN = "properties", "tags", "security-severity", "unknown"
_CWE_RE = re.compile(r"\bCWE-(\d+)\b", re.IGNORECASE)
_OWASP_RE = re.compile(r"\b(A(?:0[1-9]|10)):(20\d\d)\b", re.IGNORECASE)
_OWASP_21_TO_25: Dict[str, str] = {
    "A01": "A01", "A02": "A04", "A03": "A05", "A04": "A06", "A05": "A02",
    "A06": "A03", "A07": "A07", "A08": "A08", "A09": "A09", "A10": "A01",
}
_CWE_TO_OWASP_25: Dict[str, str] = {
    "22": "A01", "284": "A01", "285": "A01", "352": "A01", "639": "A01", "918": "A01",
    "78": "A05", "79": "A05", "89": "A05", "94": "A05", "200": "A01", "295": "A04",
    "321": "A04", "502": "A08", "532": "A09", "798": "A04", "1104": "A03",
}


@dataclass(frozen=True)
class SarifFinding:
    """Hallazgo normalizado extraído de un run SARIF 2.1.0."""
    tool: str
    rule_id: str
    severity: str
    cwe: str
    owasp_2025: str
    path: str
    line: int
    message: str
    suppressed: bool
    fingerprint: str


@dataclass(frozen=True)
class SarifReport:
    """Resumen estructurado del triaje SARIF."""
    status: str
    schema_version: str
    total_count: int
    active_count: int
    suppressed_count: int
    by_severity: Dict[str, int]
    findings: Tuple[SarifFinding, ...]
    error: str
    exit_code: int


def _extract_cwe(values: Sequence[object]) -> str:
    for val in values:
        match = _CWE_RE.search(str(val))
        if match:
            return f"CWE-{match.group(1)}"
    return ""


def _extract_owasp(tags: Sequence[object], cwe: str) -> str:
    for tag in tags:
        match = _OWASP_RE.search(str(tag))
        if match:
            code, year = match.group(1).upper(), match.group(2)
            return code if year >= "2025" else _OWASP_21_TO_25.get(code, code)
    return _CWE_TO_OWASP_25.get(cwe.removeprefix("CWE-"), "")


def _cvss_to_severity(raw_score: object) -> Optional[str]:
    try:
        score = float(str(raw_score))
    except (TypeError, ValueError):
        return None
    for threshold, label in ((9.0, SEV_CRITICAL), (7.0, SEV_HIGH), (4.0, SEV_MEDIUM), (0.0001, SEV_LOW)):
        if score >= threshold:
            return label
    return SEV_INFO


def _resolve_severity(result: Mapping[str, object], rule_meta: Mapping[str, object]) -> str:
    for props in (result.get(_K_PROPERTIES), rule_meta.get(_K_PROPERTIES)):
        if isinstance(props, dict) and _K_SEC_SEV in props:
            mapped = _cvss_to_severity(props.get(_K_SEC_SEV))
            if mapped is not None:
                return mapped
    default_cfg = rule_meta.get("defaultConfiguration")
    d_level = default_cfg.get("level") if isinstance(default_cfg, dict) else ""
    for raw in (result.get("level"), d_level):
        level = str(raw or "").strip().lower()
        if level in LEVEL_TO_SEV:
            return LEVEL_TO_SEV[level]
    return SEV_MEDIUM


def _extract_location(result: Mapping[str, object]) -> Tuple[str, int]:
    locations = result.get("locations")
    phys = locations[0].get("physicalLocation") if isinstance(locations, list) and locations and isinstance(locations[0], dict) else None
    if not isinstance(phys, dict):
        return "", 0
    art, region = phys.get("artifactLocation"), phys.get("region")
    uri = bridge.sanitize_text(str(art.get("uri") or ""), 200) if isinstance(art, dict) else ""
    raw_line = region.get("startLine", 0) if isinstance(region, dict) else 0
    return uri, raw_line if isinstance(raw_line, int) and raw_line >= 0 else 0


def _is_suppressed(result: Mapping[str, object]) -> bool:
    suppressions = result.get("suppressions")
    if not isinstance(suppressions, list):
        return False
    for entry in suppressions:
        if not isinstance(entry, dict):
            continue
        state = str(entry.get("status") or "").strip().lower()
        kind = str(entry.get("kind") or "").strip().lower()
        if state == "accepted" or (not state and kind in ("insource", "external")):
            return True
    return False


def _extract_fingerprint(result: Mapping[str, object]) -> str:
    for field_name in ("partialFingerprints", "fingerprints"):
        fp_map = result.get(field_name)
        if isinstance(fp_map, dict) and fp_map:
            return bridge.sanitize_text(str(next(iter(fp_map.values()))), 80)
    return ""


def _parse_single_result(
    tool_name: str,
    result: Mapping[str, object],
    rules_map: Mapping[str, Mapping[str, object]],
) -> SarifFinding:
    rule_id = bridge.sanitize_text(str(result.get("ruleId") or _UNKNOWN), 120)
    rule_meta = rules_map.get(rule_id, {})
    rule_props = rule_meta.get(_K_PROPERTIES) if isinstance(rule_meta.get(_K_PROPERTIES), dict) else {}
    res_props = result.get(_K_PROPERTIES) if isinstance(result.get(_K_PROPERTIES), dict) else {}
    tags: List[object] = []
    for src in (res_props.get(_K_TAGS), rule_props.get(_K_TAGS)):
        if isinstance(src, list):
            tags.extend(src)
    cwe = _extract_cwe([*tags, rule_id, res_props.get("cwe", ""), rule_props.get("cwe", "")])
    msg_obj = result.get("message")
    raw_msg = str(msg_obj.get("text") or msg_obj.get("markdown") or "") if isinstance(msg_obj, dict) else ""
    redacted_msg, _ = bridge.redact_sensitive(bridge.sanitize_text(raw_msg, 240))
    path, line = _extract_location(result)
    return SarifFinding(
        tool=tool_name, rule_id=rule_id, severity=_resolve_severity(result, rule_meta),
        cwe=cwe, owasp_2025=_extract_owasp(tags, cwe), path=path, line=line,
        message=redacted_msg, suppressed=_is_suppressed(result), fingerprint=_extract_fingerprint(result),
    )


def _error_report(message: str, exit_code: int = 2) -> SarifReport:
    return SarifReport("ERROR", "", 0, 0, 0, {}, (), bridge.sanitize_text(message), exit_code)


def _collect_run_findings(run: Mapping[str, object]) -> List[SarifFinding]:
    tool_obj = run.get("tool")
    driver = tool_obj.get("driver") if isinstance(tool_obj, dict) and isinstance(tool_obj.get("driver"), dict) else {}
    tool_name = bridge.sanitize_text(str(driver.get("name") or _UNKNOWN), 80)
    raw_rules = driver.get("rules")
    rules_map = {str(r["id"]): r for r in raw_rules if isinstance(r, dict) and r.get("id")} if isinstance(raw_rules, list) else {}
    raw_results = run.get("results")
    if not isinstance(raw_results, list):
        return []
    return [_parse_single_result(tool_name, item, rules_map) for item in raw_results if isinstance(item, dict)]


def triage_sarif(input_path: Path, fail_on: str = SEV_HIGH, min_severity: str = SEV_INFO) -> SarifReport:
    """Lee un fichero SARIF 2.1.0, redacta hallazgos y evalúa el umbral de salida."""
    if not input_path.is_file():
        return _error_report(f"Fichero SARIF no encontrado: {input_path}")
    try:
        data = json.loads(input_path.read_text(encoding=bridge.ENCODING))
    except (OSError, json.JSONDecodeError) as exc:
        return _error_report(f"No se pudo parsear SARIF: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("runs"), list):
        return _error_report("Estructura SARIF inválida: se esperaba objeto con lista 'runs'.")

    findings = [f for run in data["runs"] if isinstance(run, dict) for f in _collect_run_findings(run)]
    findings.sort(key=lambda f: (SEVERITY_RANK.get(f.severity, 9), f.path, f.line, f.rule_id))
    active = [f for f in findings if not f.suppressed]
    by_sev = {sev: sum(1 for f in active if f.severity == sev) for sev in SEVERITY_ORDER if any(f.severity == sev for f in active)}
    fail_rank = SEVERITY_RANK.get(fail_on.upper(), SEVERITY_RANK[SEV_HIGH])
    blocked = any(SEVERITY_RANK.get(f.severity, 9) <= fail_rank for f in active)
    min_rank = SEVERITY_RANK.get(min_severity.upper(), SEVERITY_RANK[SEV_INFO])
    visible = tuple(f for f in findings if SEVERITY_RANK.get(f.severity, 9) <= min_rank)
    return SarifReport(
        status="FAIL" if blocked else "PASS",
        schema_version=bridge.sanitize_text(str(data.get("version") or _UNKNOWN), 20),
        total_count=len(findings), active_count=len(active), suppressed_count=len(findings) - len(active),
        by_severity=by_sev, findings=visible, error="", exit_code=1 if blocked else 0,
    )


def _emit_report(report: SarifReport, as_json: bool) -> None:
    if as_json:
        print(json.dumps(asdict(report), indent=2, ensure_ascii=False))
        return
    if report.error:
        print(f"[sarif-triage] ERROR: {report.error}")
        return
    print(
        f"[sarif-triage] {report.status} (v{report.schema_version}): "
        f"activos={report.active_count}, suprimidos={report.suppressed_count}, total={report.total_count}"
    )
    for finding in report.findings:
        tag = "SUPPRESSED" if finding.suppressed else finding.severity
        loc = f"{finding.path}:{finding.line}" if finding.path else "-"
        print(f"- [{tag}] {finding.rule_id} ({finding.tool}) {loc} {finding.message}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    bridge.configure_stdout()
    parser = argparse.ArgumentParser(description="Triaje local de informes SARIF 2.1.0 (results.sarif).")
    parser.add_argument("--input", "-i", type=Path, required=True, help="Ruta al fichero results.sarif.")
    parser.add_argument("--fail-on", choices=FAIL_ON_CHOICES, default=SEV_HIGH, help="Severidad mínima bloqueante.")
    parser.add_argument("--min-severity", choices=SEVERITY_ORDER, default=SEV_INFO, help="Filtro mínimo de salida.")
    parser.add_argument("--json", action="store_true", help="Emite salida estructurada JSON.")
    args = parser.parse_args(argv)
    bridge.emit_degraded_notice(start=args.input.parent)
    report = triage_sarif(args.input, fail_on=args.fail_on, min_severity=args.min_severity)
    _emit_report(report, args.json)
    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
