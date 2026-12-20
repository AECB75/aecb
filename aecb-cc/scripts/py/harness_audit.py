#!/usr/bin/env python3
"""Auditor de diseño de harness, guardarraíles y señales del entorno (RF-06)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import env_issue_report as eir  # noqa: E402
import mods_check  # noqa: E402

SEV_HIGH = "HIGH"
SEV_MEDIUM = "MEDIUM"
MIN_CONTEXT_THRESHOLD = 80_000
VALID_EFFORT_VALUES = frozenset({"low", "medium", "high", "xhigh", "max"})

OVERLAPPING_SKILL_PAIRS: Tuple[Tuple[str, str], ...] = (
    ("autonomous-loops", "continuous-agent-loop"),
    ("security-scan", "security-review"),
    ("workspace-surface-audit", "workspace-health-audit"),
    ("rules-distill", "prompt-optimizer"),
)

_UTF8 = "utf-8"
_HOOK_BLOCK = "block"
_HOOK_PRETOOL_SCRIPT = "hook_pretool.py"
_HOOK_SESSION_GATE = "session_gate.py"
_FAIL_CLOSED_FLAG = "--fail-closed-guards"
_THRESHOLD_ASSIGN_RE = re.compile(
    r"^\s*(?:DEFAULT_THRESHOLD|TOKEN_BUDGET|CONTEXT_THRESHOLD)\s*(?::\s*int)?\s*=\s*([0-9][0-9_]*)\b",
    re.MULTILINE,
)
_REDUNDANT_REVIEW_RE = re.compile(
    r"(?:code[-_]review|intermediate[-_]review|review[-_]every[-_]edit|double[-_]check)",
    re.IGNORECASE,
)
_FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", re.DOTALL)
_DEPRECATED_SKILL_REF_RE = re.compile(
    r"(?:skills/(autonomous-loops|security-scan|workspace-surface-audit|rules-distill)/"
    r"|skill:\s*(autonomous-loops|security-scan|workspace-surface-audit|rules-distill)\b)"
)


@dataclass(frozen=True)
class HarnessFinding:
    check: str
    severity: str
    path: str
    message: str


def _iter_group_entries(prefix: str, val: Any) -> List[Tuple[str, str, Dict[str, Any]]]:
    rows: List[Tuple[str, str, Dict[str, Any]]] = []
    if isinstance(val, dict):
        for ev, entries in val.items():
            for entry in entries if isinstance(entries, list) else ():
                rows.extend(_extract_entry_hooks(f"{prefix}.{ev}", entry))
    elif isinstance(val, list):
        for entry in val:
            rows.extend(_extract_entry_hooks(prefix, entry))
    return rows


def _iter_hook_commands(data: Any) -> List[Tuple[str, str, Dict[str, Any]]]:
    if not isinstance(data, dict):
        return []
    root_map = data.get("hooks") if isinstance(data.get("hooks"), dict) else data
    if not isinstance(root_map, dict):
        return []
    rows: List[Tuple[str, str, Dict[str, Any]]] = []
    for key, val in root_map.items():
        rows.extend(_iter_group_entries(str(key), val))
    return rows


def _extract_entry_hooks(event: str, entry: Any) -> List[Tuple[str, str, Dict[str, Any]]]:
    if not isinstance(entry, dict):
        return []
    matcher = str(entry.get("matcher") or "")
    return [(event, matcher, hook) for hook in entry.get("hooks", []) if isinstance(hook, dict)]


def _audit_hooks_file(path: Path, rel: str, is_claude: bool) -> List[HarnessFinding]:
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding=_UTF8))
    except (OSError, json.JSONDecodeError) as exc:
        return [HarnessFinding("invalid_hooks_json", SEV_HIGH, rel, f"JSON inválido: {exc}")]

    findings: List[HarnessFinding] = []
    for event, matcher, hook in _iter_hook_commands(data):
        cmd = str(hook.get("command") or "")
        on_failure = str(hook.get("onFailure") or "").lower()
        is_pretool = "pretooluse" in event.lower() or _HOOK_PRETOOL_SCRIPT in cmd
        if is_pretool and on_failure != _HOOK_BLOCK and _FAIL_CLOSED_FLAG not in cmd:
            findings.append(HarnessFinding(
                "unprotected_critical_hook", SEV_HIGH, rel,
                f"Hook crítico ({event} matcher='{matcher}') sin onFailure='block' ni {_FAIL_CLOSED_FLAG}.",
            ))
        if is_claude and _HOOK_SESSION_GATE in cmd and on_failure != _HOOK_BLOCK:
            findings.append(HarnessFinding(
                "unprotected_critical_hook", SEV_HIGH, rel,
                f"Gate crítico {_HOOK_SESSION_GATE} sin onFailure='block'.",
            ))
        if ("pretooluse" in event.lower() or "posttooluse" in event.lower()) and _REDUNDANT_REVIEW_RE.search(cmd):
            findings.append(HarnessFinding(
                "redundant_intermediate_review", SEV_MEDIUM, rel,
                f"Revisión intermedia redundante por herramienta en {event}: {cmd[:80]}",
            ))
    return findings


def _audit_budgets(root: Path) -> List[HarnessFinding]:
    py_dir = root / "scripts" / "py"
    if not py_dir.is_dir():
        return []
    findings: List[HarnessFinding] = []
    for py_file in sorted(py_dir.glob("*.py")):
        if py_file.name in {"harness_audit.py", "prompt_audit.py"}:
            continue
        text = py_file.read_text(encoding=_UTF8, errors="replace")
        for match in _THRESHOLD_ASSIGN_RE.finditer(text):
            val = int(match.group(1).replace("_", ""))
            if val < MIN_CONTEXT_THRESHOLD:
                rel = py_file.relative_to(root).as_posix()
                findings.append(HarnessFinding(
                    "undersized_budget", SEV_HIGH, rel,
                    f"Umbral fijo infradimensionado ({val} < {MIN_CONTEXT_THRESHOLD}).",
                ))
    return findings


def _audit_autonomous_loop(root: Path) -> List[HarnessFinding]:
    loop_file = root / "scripts" / "py" / "autonomous_loop.py"
    if not loop_file.is_file():
        return []
    text = loop_file.read_text(encoding=_UTF8, errors="replace")
    required_signals = ("{elapsed_s}", "{remaining_s}", "AECB_LOOP_ELAPSED_S")
    missing = [sig for sig in required_signals if sig not in text]
    if not missing:
        return []
    return [HarnessFinding(
        "missing_loop_time_signal", SEV_HIGH, "scripts/py/autonomous_loop.py",
        f"Falta señal de tiempo transcurrido/restante en autonomous_loop.py: {', '.join(missing)}.",
    )]


def _audit_skills(root: Path) -> List[HarnessFinding]:
    skills_dir = root / "skills"
    if not skills_dir.is_dir():
        return []
    findings: List[HarnessFinding] = []
    for old_name, new_name in OVERLAPPING_SKILL_PAIRS:
        old_exists = (skills_dir / old_name / "SKILL.md").is_file()
        new_exists = (skills_dir / new_name / "SKILL.md").is_file()
        if old_exists and new_exists:
            findings.append(HarnessFinding(
                "overlapping_skills", SEV_HIGH, f"skills/{old_name}",
                f"Skill solapada sin consolidar: '{old_name}' coexiste con '{new_name}'.",
            ))
        elif old_exists:
            findings.append(HarnessFinding(
                "deprecated_skill_present", SEV_HIGH, f"skills/{old_name}",
                f"Skill deprecada '{old_name}' aún presente; consolidar en '{new_name}'.",
            ))
    for md_file in sorted(skills_dir.rglob("*.md")):
        if "tests" in md_file.parts:
            continue
        text = md_file.read_text(encoding=_UTF8, errors="replace")
        for match in _DEPRECATED_SKILL_REF_RE.finditer(text):
            ref = match.group(1) or match.group(2)
            rel = md_file.relative_to(root).as_posix()
            findings.append(HarnessFinding(
                "stale_skill_reference", SEV_HIGH, rel,
                f"Referencia a skill consolidada/eliminada: '{ref}'.",
            ))
    return findings


def _check_agent_file(agent_file: Path, root: Path) -> List[HarnessFinding]:
    text = agent_file.read_text(encoding=_UTF8, errors="replace")
    rel = agent_file.relative_to(root).as_posix()
    findings: List[HarnessFinding] = []
    fm = _FRONTMATTER_RE.match(text)
    if fm:
        for raw_ln in fm.group(1).splitlines():
            if not raw_ln.strip().startswith("effort:"):
                continue
            val = raw_ln.split(":", 1)[1].strip().strip("\"'").lower()
            if val not in VALID_EFFORT_VALUES:
                findings.append(HarnessFinding(
                    "invalid_agent_effort", SEV_HIGH, rel,
                    f"Valor 'effort:' inválido '{val}' (válidos: low, medium, high, xhigh, max).",
                ))
    for match in _DEPRECATED_SKILL_REF_RE.finditer(text):
        ref = match.group(1) or match.group(2)
        findings.append(HarnessFinding(
            "stale_skill_reference", SEV_HIGH, rel,
            f"Referencia a skill consolidada/eliminada: '{ref}'.",
        ))
    return findings


def _audit_agents(root: Path) -> List[HarnessFinding]:
    agents_dir = root / "agents"
    if not agents_dir.is_dir():
        return []
    findings: List[HarnessFinding] = []
    for agent_file in sorted(agents_dir.glob("*.md")):
        findings.extend(_check_agent_file(agent_file, root))
    return findings


def _audit_env_issues(root: Path) -> Tuple[List[HarnessFinding], List[Dict[str, Any]]]:
    issues = eir.load_issues(root)
    if not issues:
        return [], []
    counts: Counter[Tuple[str, str]] = Counter(
        (str(item.get("category", "unknown")), str(item.get("summary", ""))[:80])
        for item in issues
    )
    recurring: List[Dict[str, Any]] = []
    findings: List[HarnessFinding] = []
    for (category, summary), count in counts.most_common():
        if count >= 2:
            recurring.append({"category": category, "summary": summary, "count": count})
            sev = SEV_HIGH if count >= 3 else SEV_MEDIUM
            findings.append(HarnessFinding(
                "recurring_env_issue", sev, ".agents/env-issues.jsonl",
                f"Incidencia recurrente ({count}x) [{category}]: {summary}",
            ))
    return findings, recurring


def audit_harness(repo_root: Path) -> Dict[str, Any]:
    root = Path(repo_root).resolve()
    findings: List[HarnessFinding] = []
    findings.extend(_audit_hooks_file(root / "aecb-agy" / "hooks.json", "aecb-agy/hooks.json", is_claude=False))
    findings.extend(_audit_hooks_file(root / "aecb-cc" / "hooks" / "hooks.json", "aecb-cc/hooks/hooks.json", is_claude=True))
    findings.extend(_audit_budgets(root))
    findings.extend(_audit_autonomous_loop(root))
    findings.extend(_audit_skills(root))
    findings.extend(_audit_agents(root))
    env_findings, recurring_env = _audit_env_issues(root)
    findings.extend(env_findings)
    for mod_item in mods_check.audit_mods(root):
        findings.append(HarnessFinding(mod_item.check, mod_item.severity, mod_item.path, mod_item.message))

    high_count = sum(1 for item in findings if item.severity == SEV_HIGH)
    return {
        "total": len(findings),
        "high": high_count,
        "recurring_env_issues": recurring_env,
        "findings": [asdict(item) for item in findings],
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Audita arquitectura y guardarraíles del harness (RF-06).")
    parser.add_argument("--repo", default=".", help="Raíz del repositorio.")
    parser.add_argument("--check", action="store_true", help="Devuelve 1 si existen hallazgos HIGH.")
    parser.add_argument("--json", action="store_true", help="Emite reporte JSON.")

    args = parser.parse_args(argv)
    report = audit_harness(Path(args.repo))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"[harness-audit] Hallazgos: {report['total']} (HIGH={report['high']})")
        for item in report["findings"]:
            print(f"- [{item['severity']}] ({item['check']}) {item['path']} - {item['message']}")
    if args.check and report["high"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
