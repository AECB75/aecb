#!/usr/bin/env python3
"""
SAST delegado (sast_adapters.py): ejecuta herramientas OSS existentes y unifica su salida.

El plugin no reimplementa OWASP Top 10 con regex. Este módulo solo lanza las
herramientas gratuitas que estén instaladas y traduce su JSON a un hallazgo
común (``tool``, ``rule_id``, ``owasp_2025``, ``cwe``, ``severity``, ``kind``)
usando los metadatos que publica cada herramienta:

- ``semgrep`` (reglas ``semgrep_config`` de la política, por defecto ``p/owasp-top-ten``)
- ``bandit`` (si hay Python), ``gosec`` (si hay Go)
- ``gitleaks`` (secretos) y ``trivy config`` (IaC y contenedores)

``kind`` distingue ``vulnerability`` (alta confianza) de ``hotspot`` (revisión
manual: confianza baja o reglas de auditoría). La categoría OWASP 2025 sale de
los metadatos de la herramienta (etiquetas 2021 traducidas a 2025) o, si no
los trae, de su CWE con una tabla corta.

Decisión: en ``enforce`` bloquea una ``vulnerability`` con severidad en
``severity_gate.block_on``. Una herramienta obligatoria ausente con
``fail_closed_on_missing`` falla. Timeout o error de red: ``DEGRADED`` (75).

Uso::

    python sast_adapters.py [--repo <raíz>] [--json]

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import shutil
import sys
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import security_governance as sg  # noqa: E402
import security_policy as sp  # noqa: E402
import supply_chain_audit as sca  # noqa: E402

ENCODING = "utf-8"
KIND_VULN = "vulnerability"
KIND_HOTSPOT = "hotspot"
CRITICAL, HIGH, MEDIUM, LOW = "CRITICAL", "HIGH", "MEDIUM", "LOW"
STATUS_BLOCK = "FAIL"
STATUS_REPORT = "WARN"
STATUS_WAIVED = "WAIVED"
STATUS_DEGRADED = "DEGRADED"
C_TOOL_MISSING = "SAST-TOOL-MISSING"
C_TOOL_ERROR = "SAST-TOOL-ERROR"
SEMGREP, BANDIT, GOSEC, GITLEAKS, TRIVY = "semgrep", "bandit", "gosec", "gitleaks", "trivy"

# OWASP Top 10:2021 -> 2025 (las herramientas aún etiquetan con 2021).
OWASP_2021_TO_2025: Dict[str, str] = {
    "A01": "A01", "A02": "A04", "A03": "A05", "A04": "A06", "A05": "A02",
    "A06": "A03", "A07": "A07", "A08": "A08", "A09": "A09", "A10": "A01",
}
# CWE frecuentes -> OWASP 2025, solo cuando la herramienta no trae categoría.
CWE_TO_OWASP_2025: Dict[str, str] = {
    "22": "A01", "284": "A01", "285": "A01", "352": "A01", "639": "A01", "918": "A01",
    "16": "A02", "611": "A02", "614": "A02", "1004": "A02", "942": "A02",
    "1104": "A03", "494": "A08", "502": "A08", "829": "A03",
    "259": "A04", "295": "A04", "311": "A04", "319": "A04", "326": "A04", "327": "A04",
    "328": "A04", "330": "A04", "798": "A04", "916": "A04",
    "20": "A05", "74": "A05", "77": "A05", "78": "A05", "79": "A05", "89": "A05", "94": "A05",
    "95": "A05", "117": "A09", "532": "A09", "778": "A09",
    "287": "A07", "306": "A07", "384": "A07", "521": "A07",
    "209": "A10", "390": "A10", "396": "A10", "703": "A10", "754": "A10", "755": "A10",
}
_OWASP_RE = re.compile(r"\b(A(?:0[1-9]|10)):(20\d\d)")
_CWE_RE = re.compile(r"CWE-(\d+)")


@dataclass(frozen=True)
class SastFinding:
    tool: str
    rule_id: str
    severity: str
    kind: str
    owasp_2025: str
    cwe: str
    path: str
    line: int
    message: str
    status: str = STATUS_REPORT


@dataclass(frozen=True)
class Adapter:
    tool: str
    argv: Callable[[sp.SecurityPolicy], Tuple[str, ...]]
    parse: Callable[[Any], List[SastFinding]]
    stacks: Tuple[str, ...] = ("any",)
    ok_codes: Tuple[int, ...] = (0, 1)


# --------------------------------------------------------------------------- normalización


def owasp_from(labels: Iterable[str], cwe: str) -> str:
    """Categoría 2025 a partir de etiquetas de la herramienta o, si no hay, del CWE."""
    for label in labels:
        match = _OWASP_RE.search(str(label))
        if match:
            code, year = match.groups()
            return code if year >= "2025" else OWASP_2021_TO_2025.get(code, code)
    return CWE_TO_OWASP_2025.get(cwe, "")


def cwe_from(values: Iterable[Any]) -> str:
    for value in values:
        match = _CWE_RE.search(str(value))
        if match:
            return match.group(1)
        if isinstance(value, int) or (isinstance(value, str) and value.isdigit()):
            return str(value)
    return ""


def _sev(raw: Any, default: str = MEDIUM) -> str:
    text = str(raw or "").upper()
    return {"ERROR": HIGH, "WARNING": MEDIUM, "INFO": LOW}.get(text, text if text in (CRITICAL, HIGH, MEDIUM, LOW) else default)


def _as_list(value: Any) -> List[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def parse_semgrep(data: Any) -> List[SastFinding]:
    out = []
    for item in (data or {}).get("results", []):
        extra = item.get("extra", {})
        meta = extra.get("metadata", {})
        cwe = cwe_from(_as_list(meta.get("cwe")))
        audit = "audit" in _as_list(meta.get("subcategory")) or str(meta.get("confidence", "")).upper() == LOW
        out.append(SastFinding(SEMGREP, item.get("check_id", ""), _sev(extra.get("severity")),
                               KIND_HOTSPOT if audit else KIND_VULN, owasp_from(_as_list(meta.get("owasp")), cwe),
                               cwe, item.get("path", ""), int(item.get("start", {}).get("line", 0)),
                               str(extra.get("message", ""))[:200]))
    return out


def parse_bandit(data: Any) -> List[SastFinding]:
    out = []
    for item in (data or {}).get("results", []):
        cwe = cwe_from([(item.get("issue_cwe") or {}).get("id", "")])
        low = str(item.get("issue_confidence", "")).upper() == LOW
        out.append(SastFinding(BANDIT, item.get("test_id", ""), _sev(item.get("issue_severity")),
                               KIND_HOTSPOT if low else KIND_VULN, owasp_from([], cwe), cwe,
                               item.get("filename", ""), int(item.get("line_number", 0)),
                               str(item.get("issue_text", ""))[:200]))
    return out


def parse_gosec(data: Any) -> List[SastFinding]:
    out = []
    for item in (data or {}).get("Issues", []):
        cwe = cwe_from([(item.get("cwe") or {}).get("id", "")])
        low = str(item.get("confidence", "")).upper() == LOW
        line = str(item.get("line", "0")).split("-")[0]
        out.append(SastFinding(GOSEC, item.get("rule_id", ""), _sev(item.get("severity")),
                               KIND_HOTSPOT if low else KIND_VULN, owasp_from([], cwe), cwe,
                               item.get("file", ""), int(line) if line.isdigit() else 0,
                               str(item.get("details", ""))[:200]))
    return out


def parse_gitleaks(data: Any) -> List[SastFinding]:
    return [SastFinding(GITLEAKS, item.get("RuleID", ""), HIGH, KIND_VULN, "A04", "798",
                        item.get("File", ""), int(item.get("StartLine", 0)),
                        f"secreto detectado ({item.get('Description', '')})"[:200])
            for item in (data or []) if isinstance(item, dict)]


def parse_trivy(data: Any) -> List[SastFinding]:
    out = []
    for result in (data or {}).get("Results", []) or []:
        for item in result.get("Misconfigurations", []) or []:
            out.append(SastFinding(TRIVY, item.get("ID", ""), _sev(item.get("Severity")), KIND_VULN, "A02", "16",
                                   result.get("Target", ""), int((item.get("CauseMetadata") or {}).get("StartLine", 0)),
                                   str(item.get("Title", ""))[:200]))
    return out


ADAPTERS: Tuple[Adapter, ...] = (
    Adapter(SEMGREP, lambda p: (SEMGREP, "scan", "--config", p.semgrep_config, "--json", "--metrics=off"),
            parse_semgrep),
    Adapter(BANDIT, lambda _p: (BANDIT, "-r", ".", "-f", "json", "-q", "-x", "./.git,./node_modules,./.venv"),
            parse_bandit, stacks=("python",)),
    Adapter(GOSEC, lambda _p: (GOSEC, "-fmt", "json", "-quiet", "./..."), parse_gosec, stacks=("go",)),
    Adapter(GITLEAKS, lambda _p: (GITLEAKS, "detect", "--no-banner", "--report-format", "json",
                                     "--report-path", "-", "--exit-code", "0"), parse_gitleaks),
    Adapter(TRIVY, lambda _p: (TRIVY, "config", "--format", "json", "--quiet", "."), parse_trivy),
)
ADAPTER_BY_TOOL = {a.tool: a for a in ADAPTERS}


# --------------------------------------------------------------------------- ejecución


def _decode(output: str) -> Any:
    start = min((i for i in (output.find("{"), output.find("[")) if i >= 0), default=-1)
    if start < 0:
        return None
    try:
        return json.JSONDecoder().raw_decode(output[start:])[0]
    except ValueError:
        return None


def _problem(tool: str, control: str, message: str, status: str) -> SastFinding:
    return SastFinding(tool, control, HIGH, KIND_VULN, "", "", tool, 0, message, status)


def run_adapter(adapter: Adapter, root: Path, policy: sp.SecurityPolicy,
                runner: sca.ToolRunner) -> List[SastFinding]:
    run = runner(adapter.argv(policy), root, policy.tool_timeout_s)
    if run.timed_out:
        return [_problem(adapter.tool, C_TOOL_ERROR, "timeout: resultado degradado", STATUS_DEGRADED)]
    data = _decode(run.output)
    if data is None or run.code not in adapter.ok_codes:
        degraded = bool(sca._NET_ERROR.search(run.output))  # noqa: SLF001 - mismo criterio que SCA
        return [_problem(adapter.tool, C_TOOL_ERROR, f"salida no válida (código {run.code})",
                         STATUS_DEGRADED if degraded else STATUS_REPORT)]
    return adapter.parse(data)


def classify(findings: Iterable[SastFinding], policy: sp.SecurityPolicy, waived: frozenset) -> List[SastFinding]:
    out = []
    for f in findings:
        if f.status in (STATUS_DEGRADED, STATUS_BLOCK):
            out.append(f)
        elif f.rule_id in waived or (f.cwe and f"CWE-{f.cwe}" in waived):
            out.append(_with_status(f, STATUS_WAIVED))
        elif policy.enforcing and f.kind == KIND_VULN and f.severity in policy.block_on:
            out.append(_with_status(f, STATUS_BLOCK))
        else:
            out.append(f)
    return out


def _with_status(f: SastFinding, status: str) -> SastFinding:
    return SastFinding(**{**asdict(f), "status": status})


def audit(root: Path, environ=None, runner: sca.ToolRunner = sca._run_tool,  # noqa: SLF001
          which: sca.Which = shutil.which) -> Tuple[sp.LoadedPolicy, List[SastFinding], List[str]]:
    """(política, hallazgos, herramientas ejecutadas)."""
    loaded = sp.load_policy(root, environ)
    policy = loaded.policy
    if policy.mode == sp.MODE_OFF:
        return loaded, [], []
    stacks = sca.detect_stacks(root)
    required = [t for t in policy.tools_for(stacks) if t in ADAPTER_BY_TOOL]
    findings: List[SastFinding] = []
    ran: List[str] = []
    for adapter in ADAPTERS:
        applies = "any" in adapter.stacks or any(s in stacks for s in adapter.stacks)
        if not which(adapter.tool):
            if adapter.tool in required:
                status = STATUS_BLOCK if policy.fail_closed else STATUS_REPORT
                findings.append(_problem(adapter.tool, C_TOOL_MISSING,
                                         f"herramienta obligatoria '{adapter.tool}' no instalada", status))
            continue
        if applies or adapter.tool in required:
            ran.append(adapter.tool)
            findings.extend(run_adapter(adapter, root, policy, runner))
    _entries, _problems, waived = sg.exceptions_report(root, policy)
    return loaded, classify(findings, policy, waived), ran


def exit_code(findings: Sequence[SastFinding]) -> int:
    statuses = {f.status for f in findings}
    if STATUS_BLOCK in statuses:
        return sca.EXIT_FAIL
    return sca.EXIT_DEGRADED if STATUS_DEGRADED in statuses else sca.EXIT_OK


def main(argv: Optional[Sequence[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding=ENCODING)
    parser = argparse.ArgumentParser(description="SAST delegado en herramientas OSS instaladas.")
    parser.add_argument("--repo", type=Path, default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = sp._git_root(args.repo or Path.cwd())  # noqa: SLF001 - helper compartido
    loaded, findings, ran = audit(root)
    code = exit_code(findings)
    if args.json:
        print(json.dumps({"mode": loaded.policy.mode, "exit": code, "tools": ran,
                          "findings": [asdict(f) for f in findings]}, indent=2, ensure_ascii=False))
        return code
    if not ran and not findings:
        print("[sast] SKIP: ninguna herramienta SAST instalada (semgrep, bandit, gosec, gitleaks, trivy).")
        return sca.EXIT_OK
    for f in findings:
        where = f"{f.path}:{f.line}" if f.line else f.path
        print(f"[sast] {f.status:<8} {f.tool}/{f.rule_id} {f.owasp_2025 or '-'} CWE-{f.cwe or '?'} {f.kind} {where}: {f.message}")
    print(f"[sast] modo {loaded.policy.mode}, herramientas: {', '.join(ran) or 'ninguna'}; {len(findings)} hallazgo(s).")
    return code


if __name__ == "__main__":
    sys.exit(main())
