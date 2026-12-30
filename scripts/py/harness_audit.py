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
from typing import Any
from collections.abc import Sequence

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import env_issue_report as eir  # noqa: E402
import mods_check  # noqa: E402

SEV_HIGH = "HIGH"
SEV_MEDIUM = "MEDIUM"
SEV_LOW = "LOW"
MIN_CONTEXT_THRESHOLD = 80_000
MAX_RECOMMENDED_SUBAGENT_DEPTH = 5
_VAL_WORKTREE = "worktree"
VALID_EFFORT_VALUES = frozenset({"low", "medium", "high", "xhigh", "max"})
VALID_ISOLATION_VALUES = frozenset({_VAL_WORKTREE})
VALID_MEMORY_VALUES = frozenset({"user", "project", "local"})
VALID_WORKTREE_BASE_REFS = frozenset({"fresh", "head"})
VALID_AGY_HOOK_EVENTS = frozenset({
    "SessionStart", "UserPromptSubmit", "PreInvocation", "PostInvocation",
    "PreToolUse", "PostToolUse", "Stop",
})
VALID_CC_HOOK_EVENTS = frozenset({
    "SessionStart", "SessionEnd", "UserPromptSubmit", "PreToolUse", "PostToolUse",
    "Stop", "StopFailure", "Interrupt", "PreCompact", "Notification",
    "ConfigChange", "CwdChanged", "TeammateIdle", "TaskCompleted",
})
VALID_SANDBOX_CREDENTIAL_PRESETS = frozenset({"default", "strict", "none"})
MAX_MEMORY_MD_LINES = 200
MAX_MEMORY_MD_BYTES = 25_000
_MEMORY_MD_RELS: tuple[str, ...] = ("MEMORY.md", ".claude/MEMORY.md")
MUTATING_TOOLS = frozenset({"write", "edit", "multiedit", "notebookedit"})

OVERLAPPING_SKILL_PAIRS: tuple[tuple[str, str], ...] = (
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
_KEY_EFFORT = "effort"
_KEY_ISOLATION = "isolation"
_KEY_MEMORY = "memory"
_KEY_TOOLS = "tools"
_KEY_DISALLOWED = "disallowedtools"
_ENV_MAX_DEPTH = "CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH"
_KEY_MAX_DEPTH = "max_depth"
_KEY_SPARSE_PATHS = "sparsePaths"
_KEY_SPARSE_SNAKE = "sparse_paths"
_KEY_BASE_REF = "baseRef"
_KEY_WORKTREE = _VAL_WORKTREE
_VAL_PROJECT = "project"
_CHECK_INVALID_DEPTH = "invalid_subagent_depth"
_CHECK_EXCESSIVE_DEPTH = "excessive_subagent_depth"
_CHECK_INVALID_SPARSE = "invalid_worktree_sparse_paths"
_CHECK_SPARSE_ADVISORY = "worktree_sparse_paths_advisory"
_CHECK_INVALID_BASE_REF = "invalid_worktree_base_ref"
_SETTINGS_RELS: tuple[str, ...] = (
    ".claude/settings.json",
    ".claude/settings.local.json",
    "aecb-cc/project-template/.claude/settings.json",
)
_GOV_AECB_REL = ".governance/aecb.json"
_GOV_WORKTREES_REL = ".governance/agent-worktrees.json"
_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:")
_PATH_SEP_RE = re.compile(r"[/\\]")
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


def _iter_group_entries(prefix: str, val: Any) -> list[tuple[str, str, dict[str, Any]]]:
    rows: list[tuple[str, str, dict[str, Any]]] = []
    if isinstance(val, dict):
        for ev, entries in val.items():
            for entry in entries if isinstance(entries, list) else ():
                rows.extend(_extract_entry_hooks(f"{prefix}.{ev}", entry))
    elif isinstance(val, list):
        for entry in val:
            rows.extend(_extract_entry_hooks(prefix, entry))
    return rows


def _iter_hook_commands(data: Any) -> list[tuple[str, str, dict[str, Any]]]:
    if not isinstance(data, dict):
        return []
    root_map = data.get("hooks") if isinstance(data.get("hooks"), dict) else data
    if not isinstance(root_map, dict):
        return []
    rows: list[tuple[str, str, dict[str, Any]]] = []
    for key, val in root_map.items():
        rows.extend(_iter_group_entries(str(key), val))
    return rows


def _extract_entry_hooks(event: str, entry: Any) -> list[tuple[str, str, dict[str, Any]]]:
    if not isinstance(entry, dict):
        return []
    matcher = str(entry.get("matcher") or "")
    return [(event, matcher, hook) for hook in entry.get("hooks", []) if isinstance(hook, dict)]


def _load_json_dict(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding=_UTF8))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _audit_single_hook(
    event: str,
    matcher: str,
    hook: dict[str, Any],
    rel: str,
    is_claude: bool,
) -> list[HarnessFinding]:
    findings: list[HarnessFinding] = []
    valid_events = VALID_CC_HOOK_EVENTS if is_claude else VALID_AGY_HOOK_EVENTS
    event_name = event.rsplit(".", 1)[-1]
    if event_name not in valid_events:
        findings.append(HarnessFinding(
            "unknown_hook_event", SEV_LOW, rel,
            f"Evento de hook no reconocido para el harness: '{event_name}'.",
        ))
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
    if is_claude and event_name in {"StopFailure", "TaskCompleted"} and on_failure != _HOOK_BLOCK:
        findings.append(HarnessFinding(
            "advisory_hook_fail_open", SEV_LOW, rel,
            f"Hook '{event_name}' sin onFailure='block'; revise si debe fallar cerrado.",
        ))
    if ("pretooluse" in event.lower() or "posttooluse" in event.lower()) and _REDUNDANT_REVIEW_RE.search(cmd):
        findings.append(HarnessFinding(
            "redundant_intermediate_review", SEV_MEDIUM, rel,
            f"Revisión intermedia redundante por herramienta en {event}: {cmd[:80]}",
        ))
    return findings


def _audit_hooks_file(path: Path, rel: str, is_claude: bool) -> list[HarnessFinding]:
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding=_UTF8))
    except (OSError, json.JSONDecodeError) as exc:
        return [HarnessFinding("invalid_hooks_json", SEV_HIGH, rel, f"JSON inválido: {exc}")]

    findings: list[HarnessFinding] = []
    for event, matcher, hook in _iter_hook_commands(data):
        findings.extend(_audit_single_hook(event, matcher, hook, rel, is_claude))
    return findings


def _audit_budgets(root: Path) -> list[HarnessFinding]:
    py_dir = root / "scripts" / "py"
    if not py_dir.is_dir():
        return []
    findings: list[HarnessFinding] = []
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


def _audit_autonomous_loop(root: Path) -> list[HarnessFinding]:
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


def _audit_skills(root: Path) -> list[HarnessFinding]:
    skills_dir = root / "skills"
    if not skills_dir.is_dir():
        return []
    findings: list[HarnessFinding] = []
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


def _parse_frontmatter(text: str) -> dict[str, str]:
    fm = _FRONTMATTER_RE.match(text)
    if not fm:
        return {}
    fields: dict[str, str] = {}
    for raw_ln in fm.group(1).splitlines():
        if ":" not in raw_ln:
            continue
        key, raw_val = raw_ln.split(":", 1)
        fields[key.strip().lower()] = raw_val.strip().strip("\"'")
    return fields


def _split_tool_list(raw: str) -> frozenset[str]:
    return frozenset(tok.strip().lower() for tok in re.split(r"[,\s]+", raw) if tok.strip())


def _check_agent_frontmatter(fields: dict[str, str], rel: str) -> tuple[list[HarnessFinding], bool, bool]:
    findings: list[HarnessFinding] = []
    if _KEY_EFFORT in fields:
        effort = fields[_KEY_EFFORT].lower()
        if effort not in VALID_EFFORT_VALUES:
            findings.append(HarnessFinding(
                "invalid_agent_effort", SEV_HIGH, rel,
                f"Valor 'effort:' inválido '{effort}' (válidos: low, medium, high, xhigh, max).",
            ))
    isolation = fields.get(_KEY_ISOLATION, "").lower()
    if isolation and isolation not in VALID_ISOLATION_VALUES:
        findings.append(HarnessFinding(
            "invalid_agent_isolation", SEV_MEDIUM, rel,
            f"Valor 'isolation:' inválido '{isolation}' (válido: worktree).",
        ))
    memory = fields.get(_KEY_MEMORY, "").lower()
    if memory and memory not in VALID_MEMORY_VALUES:
        findings.append(HarnessFinding(
            "invalid_agent_memory", SEV_MEDIUM, rel,
            f"Valor 'memory:' inválido '{memory}' (válidos: user, project, local).",
        ))
    tools = _split_tool_list(fields.get(_KEY_TOOLS, ""))
    disallowed = _split_tool_list(fields.get(_KEY_DISALLOWED, ""))
    mutating = (tools & MUTATING_TOOLS) - disallowed
    if mutating and isolation != _VAL_WORKTREE:
        joined = ", ".join(sorted(mutating))
        findings.append(HarnessFinding(
            "mutating_agent_without_worktree_isolation", SEV_LOW, rel,
            f"Agente mutador ({joined}) sin 'isolation: worktree' recomendado.",
        ))
    return findings, bool(mutating), memory == _VAL_PROJECT


def _check_agent_file(agent_file: Path, root: Path) -> tuple[list[HarnessFinding], bool, bool]:
    text = agent_file.read_text(encoding=_UTF8, errors="replace")
    rel = agent_file.relative_to(root).as_posix()
    findings, is_mutating, has_proj_mem = _check_agent_frontmatter(_parse_frontmatter(text), rel)
    for match in _DEPRECATED_SKILL_REF_RE.finditer(text):
        ref = match.group(1) or match.group(2)
        findings.append(HarnessFinding(
            "stale_skill_reference", SEV_HIGH, rel,
            f"Referencia a skill consolidada/eliminada: '{ref}'.",
        ))
    return findings, is_mutating, has_proj_mem


def _audit_agents(root: Path) -> tuple[list[HarnessFinding], int, int]:
    agents_dir = root / "agents"
    if not agents_dir.is_dir():
        return [], 0, 0
    findings: list[HarnessFinding] = []
    agent_files = sorted(agents_dir.glob("*.md"))
    mutating_count = 0
    project_mem_count = 0
    for agent_file in agent_files:
        item_findings, is_mutating, has_proj_mem = _check_agent_file(agent_file, root)
        findings.extend(item_findings)
        mutating_count += int(is_mutating)
        project_mem_count += int(has_proj_mem)
    if (len(agent_files) >= 2 or mutating_count > 0) and project_mem_count == 0:
        findings.append(HarnessFinding(
            "missing_agent_project_memory", SEV_LOW, "agents",
            "Ningún subagente declara 'memory: project'; considere habilitarlo para memoria persistente de proyecto.",
        ))
    return findings, len(agent_files), mutating_count


def _parse_positive_int(raw: Any) -> int | None:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if raw >= 1 else None
    if isinstance(raw, str) and raw.strip().isdigit():
        val = int(raw.strip())
        return val if val >= 1 else None
    return None


def _check_depth_value(raw: Any, rel: str, label: str) -> list[HarnessFinding]:
    val = _parse_positive_int(raw)
    if val is None:
        return [HarnessFinding(
            _CHECK_INVALID_DEPTH, SEV_MEDIUM, rel,
            f"Valor inválido para {label}: {raw!r} (se espera entero >= 1).",
        )]
    if val > MAX_RECOMMENDED_SUBAGENT_DEPTH:
        return [HarnessFinding(
            _CHECK_EXCESSIVE_DEPTH, SEV_MEDIUM, rel,
            f"Límite de profundidad elevado ({label}={val} > {MAX_RECOMMENDED_SUBAGENT_DEPTH}); se recomienda 1..3.",
        )]
    return []


def _audit_subagent_depth(root: Path, agent_count: int, mutating_count: int) -> list[HarnessFinding]:
    findings: list[HarnessFinding] = []
    declared = False
    for rel in _SETTINGS_RELS:
        data = _load_json_dict(root / rel)
        env = data.get("env") if data else None
        if isinstance(env, dict) and _ENV_MAX_DEPTH in env:
            declared = True
            findings.extend(_check_depth_value(env[_ENV_MAX_DEPTH], rel, _ENV_MAX_DEPTH))
    gov = _load_json_dict(root / _GOV_AECB_REL)
    if gov is not None:
        if _KEY_MAX_DEPTH in gov:
            declared = True
            findings.extend(_check_depth_value(gov[_KEY_MAX_DEPTH], _GOV_AECB_REL, _KEY_MAX_DEPTH))
        subagents = gov.get("subagents")
        if isinstance(subagents, dict) and _KEY_MAX_DEPTH in subagents:
            declared = True
            findings.extend(_check_depth_value(subagents[_KEY_MAX_DEPTH], _GOV_AECB_REL, "subagents.max_depth"))
    if not declared and (agent_count >= 2 or mutating_count > 0):
        findings.append(HarnessFinding(
            "missing_subagent_depth_limit", SEV_LOW, "agents",
            f"Falta límite de profundidad de subagentes ({_ENV_MAX_DEPTH} / {_KEY_MAX_DEPTH}); se recomienda 1..3.",
        ))
    return findings


def _is_safe_sparse_path(entry: Any) -> bool:
    if not isinstance(entry, str):
        return False
    cleaned = entry.strip()
    if not cleaned or "\x00" in cleaned:
        return False
    if cleaned.startswith(("/", "\\")) or _DRIVE_PREFIX_RE.match(cleaned):
        return False
    return ".." not in _PATH_SEP_RE.split(cleaned)


def _validate_sparse_paths(raw: Any, rel: str) -> list[HarnessFinding]:
    if not isinstance(raw, list) or not raw:
        return [HarnessFinding(
            _CHECK_INVALID_SPARSE, SEV_MEDIUM, rel,
            "sparsePaths debe ser una lista no vacía de rutas relativas seguras.",
        )]
    bad = [item for item in raw if not _is_safe_sparse_path(item)]
    if not bad:
        return []
    return [HarnessFinding(
        _CHECK_INVALID_SPARSE, SEV_MEDIUM, rel,
        f"Entradas inseguras o vacías en sparsePaths: {bad!r}.",
    )]


def _audit_worktree_settings_entry(wt: dict[str, Any], rel: str) -> list[HarnessFinding]:
    findings: list[HarnessFinding] = []
    if _KEY_SPARSE_PATHS in wt:
        findings.extend(_validate_sparse_paths(wt[_KEY_SPARSE_PATHS], rel))
    else:
        findings.append(HarnessFinding(
            _CHECK_SPARSE_ADVISORY, SEV_LOW, rel,
            "Configuración worktree sin sparsePaths; considere declararlo en monorepos grandes.",
        ))
    if _KEY_BASE_REF in wt:
        base_ref = str(wt[_KEY_BASE_REF]).strip().lower()
        if base_ref not in VALID_WORKTREE_BASE_REFS:
            findings.append(HarnessFinding(
                _CHECK_INVALID_BASE_REF, SEV_MEDIUM, rel,
                f"Valor 'worktree.baseRef' inválido '{base_ref}' (válidos: fresh, head).",
            ))
    return findings


def _audit_worktree_config(root: Path) -> list[HarnessFinding]:
    findings: list[HarnessFinding] = []
    for rel in _SETTINGS_RELS:
        data = _load_json_dict(root / rel)
        wt = data.get(_KEY_WORKTREE) if data else None
        if isinstance(wt, dict):
            findings.extend(_audit_worktree_settings_entry(wt, rel))
    gov_wt = _load_json_dict(root / _GOV_WORKTREES_REL)
    if gov_wt is not None:
        key = _KEY_SPARSE_PATHS if _KEY_SPARSE_PATHS in gov_wt else _KEY_SPARSE_SNAKE if _KEY_SPARSE_SNAKE in gov_wt else ""
        if key:
            findings.extend(_validate_sparse_paths(gov_wt[key], _GOV_WORKTREES_REL))
        else:
            findings.append(HarnessFinding(
                _CHECK_SPARSE_ADVISORY, SEV_LOW, _GOV_WORKTREES_REL,
                "Configuración de worktrees sin sparsePaths; considere declararlo cuando proceda.",
            ))
    return findings


def _audit_env_issues(root: Path) -> tuple[list[HarnessFinding], list[dict[str, Any]]]:
    issues = eir.load_issues(root)
    if not issues:
        return [], []
    counts: Counter[tuple[str, str]] = Counter(
        (str(item.get("category", "unknown")), str(item.get("summary", ""))[:80])
        for item in issues
    )
    recurring: list[dict[str, Any]] = []
    findings: list[HarnessFinding] = []
    for (category, summary), count in counts.most_common():
        if count >= 2:
            recurring.append({"category": category, "summary": summary, "count": count})
            sev = SEV_HIGH if count >= 3 else SEV_MEDIUM
            findings.append(HarnessFinding(
                "recurring_env_issue", sev, ".agents/env-issues.jsonl",
                f"Incidencia recurrente ({count}x) [{category}]: {summary}",
            ))
    return findings, recurring


def _audit_sandbox_credentials(root: Path) -> list[HarnessFinding]:
    findings: list[HarnessFinding] = []
    for rel in _SETTINGS_RELS:
        data = _load_json_dict(root / rel)
        sandbox = data.get("sandbox") if data else None
        creds = sandbox.get("credentials") if isinstance(sandbox, dict) else None
        preset = creds.get("preset") if isinstance(creds, dict) else None
        if preset is None:
            continue
        low = str(preset).strip().lower()
        if low not in VALID_SANDBOX_CREDENTIAL_PRESETS:
            findings.append(HarnessFinding(
                "invalid_sandbox_credentials_preset", SEV_MEDIUM, rel,
                f"sandbox.credentials.preset inválido '{preset}' (válidos: default, strict, none).",
            ))
        elif low == "none":
            findings.append(HarnessFinding(
                "sandbox_credentials_disabled", SEV_MEDIUM, rel,
                "sandbox.credentials.preset='none' expone credenciales de usuario en comandos sandbox.",
            ))
    return findings


def _audit_memory_md_budget(root: Path) -> list[HarnessFinding]:
    findings: list[HarnessFinding] = []
    for rel in _MEMORY_MD_RELS:
        mem_file = root / rel
        if not mem_file.is_file():
            continue
        raw = mem_file.read_bytes()
        line_count = len(raw.decode(_UTF8, errors="replace").splitlines())
        if line_count > MAX_MEMORY_MD_LINES or len(raw) > MAX_MEMORY_MD_BYTES:
            findings.append(HarnessFinding(
                "memory_md_budget", SEV_MEDIUM, rel,
                f"MEMORY.md supera umbral oficial ({line_count} líneas / {len(raw)} bytes; límite 200 líneas o 25 KB).",
            ))
    return findings


def audit_harness(repo_root: Path) -> dict[str, Any]:
    root = Path(repo_root).resolve()
    findings: list[HarnessFinding] = []
    findings.extend(_audit_hooks_file(root / "aecb-agy" / "hooks.json", "aecb-agy/hooks.json", is_claude=False))
    findings.extend(_audit_hooks_file(root / "aecb-cc" / "hooks" / "hooks.json", "aecb-cc/hooks/hooks.json", is_claude=True))
    findings.extend(_audit_budgets(root))
    findings.extend(_audit_autonomous_loop(root))
    findings.extend(_audit_skills(root))
    agent_findings, agent_count, mutating_count = _audit_agents(root)
    findings.extend(agent_findings)
    findings.extend(_audit_subagent_depth(root, agent_count, mutating_count))
    findings.extend(_audit_worktree_config(root))
    findings.extend(_audit_sandbox_credentials(root))
    findings.extend(_audit_memory_md_budget(root))
    env_findings, recurring_env = _audit_env_issues(root)
    findings.extend(env_findings)
    for mod_item in mods_check.audit_mods(root):
        findings.append(HarnessFinding(mod_item.check, mod_item.severity, mod_item.path, mod_item.message))

    high_count = sum(1 for item in findings if item.severity == SEV_HIGH)
    medium_count = sum(1 for item in findings if item.severity == SEV_MEDIUM)
    low_count = sum(1 for item in findings if item.severity == SEV_LOW)
    return {
        "total": len(findings),
        "high": high_count,
        "medium": medium_count,
        "low": low_count,
        "recurring_env_issues": recurring_env,
        "findings": [asdict(item) for item in findings],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audita arquitectura y guardarraíles del harness (RF-06).")
    parser.add_argument("--repo", default=".", help="Raíz del repositorio.")
    parser.add_argument("--check", action="store_true", help="Devuelve 1 si existen hallazgos HIGH.")
    parser.add_argument("--json", action="store_true", help="Emite reporte JSON.")
    parser.add_argument("--html", nargs="?", const="-", default=None, metavar="RUTA",
                        help="Emite reporte HTML estático (stdout si se omite ruta).")

    args = parser.parse_args(argv)
    report = audit_harness(Path(args.repo))
    if args.html is not None:
        import audit_html  # noqa: PLC0415
        audit_html.emit_html(audit_html.render_harness_report(report), args.html)
    elif args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(
            f"[harness-audit] Hallazgos: {report['total']} "
            f"(HIGH={report['high']}, MEDIUM={report['medium']}, LOW={report['low']})"
        )
        for item in report["findings"]:
            print(f"- [{item['severity']}] ({item['check']}) {item['path']} - {item['message']}")
    if args.check and report["high"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
