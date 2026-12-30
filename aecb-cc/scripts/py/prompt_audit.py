#!/usr/bin/env python3
"""Auditor de calidad de prompts y skills (RF-05) en Python 3 stdlib."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from collections.abc import Sequence

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import file_lock  # noqa: E402

SEV_HIGH = "HIGH"
SEV_MEDIUM = "MEDIUM"
FAM_BOOSTER = "instruction_booster"
FAM_SCAFFOLD = "reasoning_scaffold"
FAM_DELEGATION = "mandatory_delegation"
FAM_REF = "broken_reference"
FAM_CONTRA = "contradiction"
FAM_CACHE_HYGIENE = "prompt_cache_hygiene"
FAM_SUBAGENT_MODEL = "subagent_model_tier"
FAM_CLAUDE_MD_BLOAT = "claude_md_bloat"
MAX_CLAUDE_MD_BYTES = 2_500
LIGHTWEIGHT_MODELS = frozenset({
    "flash", "flash_lite", "flash-lite", "haiku", "mini", "nano", "lite", "small", "fast",
})
_BULK_SEARCH_AGENT_RE = re.compile(
    r"\b(?:search|bulk[\s-]?read|mass[\s-]?read|grep|glob|explore(?:r)?|lookup|"
    r"crawl(?:er)?|scan(?:ner)?|index(?:er)?|scout|triage|b[uú]squeda|lectura\s+masiva|"
    r"explorador|rastreador)\b",
    re.IGNORECASE,
)

TARGET_ROOT_FILES = ("AGENTS.md", "CLAUDE.md")
TARGET_PY_FILES = ("aecb-cc/scripts/hooks/session_start_rules.py",)
TARGET_DIRS = ("rules", "skills", "agents", "aecb-cc/commands")
SKIP_DIRS = frozenset({"__pycache__", ".pytest_cache", "node_modules", ".git", "tests"})
STATIC_PREFIX_MAX_LINES = 30
_UTF8 = "utf-8"
_SESSION_RULES_NAME = "session_start_rules.py"
_DYNAMIC_FNS = frozenset({"backlog_brief", "worktree_notice"})
_CACHE_HYGIENE_MSG = (
    "Dato dinámico en prefijo estático ('{token}'); invalida prompt caching. "
    "Muévelo al final del contexto o envuélvelo en <system-reminder>."
)

_REMINDER_OPEN_RE = re.compile(r"<system-reminder\b[^>]*>", re.IGNORECASE)
_REMINDER_CLOSE_RE = re.compile(r"</system-reminder>", re.IGNORECASE)
_REMINDER_INLINE_RE = re.compile(r"<system-reminder\b[^>]*>.*?</system-reminder>", re.IGNORECASE)
_SUFFIX_HEADING_RE = re.compile(
    r"^\s{0,3}#{1,6}\s+.*\b(?:dynamic|din[aá]mic\w*|contextual\s+suffix|sufijo\s+contextual)\b",
    re.IGNORECASE,
)
_DEF_RE = re.compile(r"^def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_DYNAMIC_COMMON = (
    r"\b20\d{2}-\d{2}-\d{2}(?:[T\s]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:?\d{2})?)?\b"
    r"|\{\{\s*(?:date|time|timestamp|now|today|current_date|current_time|"
    r"branch|git_branch|current_branch|telemetry|tokens?|cost|session_id|uptime|latency)\s*\}\}"
    r"|\$\{?(?:CURRENT_BRANCH|GIT_BRANCH|TIMESTAMP|DATE|NOW|SESSION_ID|TOKEN_COUNT|TELEMETRY_\w*)\}?"
    r"|\bgit\s+(?:rev-parse\s+--abbrev-ref\s+HEAD|branch\s+--show-current)\b"
    r"|\b(?:tokens?_used|cache_hit_rate|latency_ms|session_cost|current_branch|"
    r"git_branch|rama\s+actual|fecha\s+actual|hora\s+actual)\s*[:=]"
)
_DYNAMIC_PREFIX_RE = re.compile(
    rf"(?:{_DYNAMIC_COMMON}|\$\(\s*(?:date\b|git\s+(?:rev-parse|branch)\b))",
    re.IGNORECASE,
)
_PY_DYNAMIC_PREFIX_RE = re.compile(
    rf"(?:{_DYNAMIC_COMMON}|\b(?:datetime\.(?:now|utcnow)|date\.today|time\.time|os\.popen)\s*\()",
    re.IGNORECASE,
)

_BOOSTER_RE = re.compile(
    r"(?:\b(?:IMPORTANT|MUST|CRITICAL|MANDATORY|REQUIRED|ALWAYS|NEVER)\b|\b(?i:be\s+thorough)\b)"
)
_SCAFFOLD_RE = re.compile(
    r"(?:</?(?:brainstorm|brainstorming|scratchpad)>|\bthink\s+step\s+by\s+step\b|"
    r"\bthink\s+hard(?:er|est)?\b|\bscratchpad\b|\bpiensa\s+paso\s+a\s+paso\b)",
    re.IGNORECASE,
)
_DELEGATION_RE = re.compile(
    r"(?:\b(?:must|always|shall)\s+delegate\b|\b(?:delega\s+siempre|siempre\s+delega|obligatorio\s+delegar)\b|"
    r"\bdouble[\s-]check\s+twice\b|\bverify\s+twice\b|\bdoble\s+verificaci[oó]n\s+obligatoria\b)",
    re.IGNORECASE,
)
_KNOWN_DEAD_REF_RE = re.compile(
    r"(?:scripts/claw\.js|scripts/setup-package-manager\.js|scripts/quality-gate\.py|~/\.claude/scripts/quality-gate\.py)"
)
_DEAD_SLASH_RE = re.compile(r"(?:^|[\s`\"(])(/prp-pr|/claw)(?=[\s`\".,;:)]|$)")
_CLAUDE_SKILL_SCRIPT_RE = re.compile(r"~/\.claude/skills/([A-Za-z0-9_.-]+)/scripts/([A-Za-z0-9_.-]+\.(?:sh|py|js|ps1))")
_SINGLE_LINE_COMMIT_RE = re.compile(
    r"(?:\b(?:single[\s-]line|one[\s-]line)\s+commit\b|\bcommit\s+(?:message\s+)?on\s+(?:one|a\s+single)\s+line\b|"
    r"\bcommit\s+en\s+(?:1|una)\s+(?:sola\s+)?l[ií]nea\b)",
    re.IGNORECASE,
)
_CONV_COMMIT_ONE_LINE_RE = re.compile(r'git\s+commit\s+-m\s+"<type>(?:\([^)]+\))?:')
_EXEMPT_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+")
_GFM_ALERT_RE = re.compile(r"^\s*>\s*\[!(?:IMPORTANT|NOTE|TIP|WARNING|CAUTION)\]", re.IGNORECASE)
_SEVERITY_CTX_RE = re.compile(
    r"(?:\[(?:CRITICAL|REQUIRED|IMPORTANT)(?:[-_]\d+)?\]|"
    r"\((?:CRITICAL|REQUIRED|IMPORTANT)(?:/|\))|"
    r"\|\s*\*{0,2}(?:CRITICAL|REQUIRED|IMPORTANT|PASS|FAIL)\*{0,2}\s*\||"
    r"\b(?:severity|status|nivel|ranked|level|estado|tagged)\s*[:=\s]+\*{0,2}(?:CRITICAL|REQUIRED|IMPORTANT)\b|"
    r"\bnever\s+CRITICAL\b|"
    r"\b(?:CRITICAL|HIGH)\s+(?:or|to|/|,)\s+(?:CRITICAL|HIGH|MEDIUM|LOW|WARNING|INFO)\b|"
    r"\bCRITICAL\s+(?:issues?|findings?|vulnerabilit(?:y|ies)|bugs?|errors?|alerts?|severity|paths?|security)\b|"
    r"\b(?:PASS|FAIL)\s*[:\-]|`(PASS|FAIL|CRITICAL|IMPORTANT|MUST|NEVER|ALWAYS|REQUIRED)`|"
    r'["\'](?:CRITICAL|IMPORTANT|MUST|NEVER|ALWAYS|REQUIRED|MANDATORY)[^"\']*["\']|'
    r"(?:\b(?:e\.g\.|p\.\s*ej\.|example|ejemplo|anti-pattern)\b|\b(?:antes|despu[eé]s|before|after):))",
    re.IGNORECASE,
)
_NEGATE_SINGLE_COMMIT_RE = re.compile(r"\b(?:never|no|not|prohibido|avoid|evitar|sin)\b", re.IGNORECASE)


@dataclass(frozen=True)
class PromptFinding:
    family: str
    severity: str
    path: str
    line: int
    excerpt: str
    message: str


def _collect_targets(root: Path, path_arg: Path | None) -> list[Path]:
    if path_arg is not None:
        target = path_arg if path_arg.is_absolute() else (root / path_arg)
        if target.is_file():
            return [target]
        if target.is_dir():
            return sorted(
                p for p in target.rglob("*.md")
                if not any(part in SKIP_DIRS for part in p.parts)
            )
        return []
    files: list[Path] = []
    for name in TARGET_ROOT_FILES:
        candidate = root / name
        if candidate.is_file():
            files.append(candidate)
    for rel_py in TARGET_PY_FILES:
        candidate = root / rel_py
        if candidate.is_file():
            files.append(candidate)
    for rel_dir in TARGET_DIRS:
        base = root / rel_dir
        if base.is_dir():
            files.extend(
                p for p in base.rglob("*.md")
                if not any(part in SKIP_DIRS for part in p.parts)
            )
    return sorted(set(files))


def _is_exempt_booster_line(line: str, match: re.Match[str]) -> bool:
    if _EXEMPT_HEADING_RE.match(line) or _GFM_ALERT_RE.match(line) or _SEVERITY_CTX_RE.search(line):
        return True
    token = match.group(0).strip()
    after = line[match.end():].lstrip()
    if token == "CRITICAL" and after.startswith(":") and "**NOT**" not in line and "MUST" not in line and "NEVER" not in line:
        return True
    if line.lstrip().startswith(">") and ('"' in line or "`" in line):
        return True
    return False


def _scan_dead_refs(line: str, lineno: int, rel: str, repo_root: Path) -> list[PromptFinding]:
    out: list[PromptFinding] = []
    seen_spans: set[tuple[int, int]] = set()
    for match in _KNOWN_DEAD_REF_RE.finditer(line):
        seen_spans.add(match.span())
        out.append(PromptFinding(
            FAM_REF, SEV_HIGH, rel, lineno, line.strip()[:120],
            f"Referencia a script obsoleto o inexistente: {match.group(0)}",
        ))
    for match in _DEAD_SLASH_RE.finditer(line):
        cmd = match.group(1)
        out.append(PromptFinding(
            FAM_REF, SEV_HIGH, rel, lineno, line.strip()[:120],
            f"Comando slash inexistente en el repo: {cmd}",
        ))
    skills_dir = repo_root / "skills"
    if skills_dir.is_dir():
        for match in _CLAUDE_SKILL_SCRIPT_RE.finditer(line):
            if any(s <= match.start() and match.end() <= e for s, e in seen_spans):
                continue
            skill_name, script_name = match.group(1), match.group(2)
            expected = skills_dir / skill_name / "scripts" / script_name
            if not expected.is_file():
                out.append(PromptFinding(
                    FAM_REF, SEV_HIGH, rel, lineno, line.strip()[:120],
                    f"Script inexistente bajo ~/.claude/skills/: {skill_name}/scripts/{script_name}",
                ))
    return out


def _scan_prose_line(line: str, lineno: int, rel: str) -> list[PromptFinding]:
    out: list[PromptFinding] = []
    b_match = _BOOSTER_RE.search(line)
    if b_match and not _is_exempt_booster_line(line, b_match):
        out.append(PromptFinding(
            FAM_BOOSTER, SEV_HIGH, rel, lineno, line.strip()[:120],
            f"Instruction booster prescriptivo '{b_match.group(0)}' sin justificación sintáctica.",
        ))
    s_match = _SCAFFOLD_RE.search(line)
    if s_match and not _EXEMPT_HEADING_RE.match(line):
        out.append(PromptFinding(
            FAM_SCAFFOLD, SEV_HIGH, rel, lineno, line.strip()[:120],
            f"Reasoning scaffold obsoleto detectado: '{s_match.group(0)}'.",
        ))
    d_match = _DELEGATION_RE.search(line)
    if d_match:
        out.append(PromptFinding(
            FAM_DELEGATION, SEV_HIGH, rel, lineno, line.strip()[:120],
            f"Delegación obligatoria o doble verificación redundante: '{d_match.group(0)}'.",
        ))
    if _SINGLE_LINE_COMMIT_RE.search(line) and not _NEGATE_SINGLE_COMMIT_RE.search(line):
        out.append(PromptFinding(
            FAM_CONTRA, SEV_HIGH, rel, lineno, line.strip()[:120],
            "Contradicción con rules/AGENTS.md: guía de commit en 1 línea frente a formato multi-línea.",
        ))
    if "commit" in rel.lower() and _CONV_COMMIT_ONE_LINE_RE.search(line):
        out.append(PromptFinding(
            FAM_CONTRA, SEV_HIGH, rel, lineno, line.strip()[:120],
            "Contradicción con rules/AGENTS.md: plantilla git commit sin prefijo [type]-[projects] ni body.",
        ))
    return out


def _strip_reminder_text(line: str, in_reminder: bool) -> tuple[str, bool]:
    if in_reminder:
        close_match = _REMINDER_CLOSE_RE.search(line)
        return ("", False) if close_match else ("", True)
    cleaned = _REMINDER_INLINE_RE.sub("", line)
    open_match = _REMINDER_OPEN_RE.search(cleaned)
    if open_match:
        return cleaned[:open_match.start()], True
    return cleaned, False


def _scan_cache_hygiene(
    line: str, lineno: int, rel: str, pattern: re.Pattern[str], raw_line: str
) -> list[PromptFinding]:
    match = pattern.search(line)
    if not match:
        return []
    return [PromptFinding(
        FAM_CACHE_HYGIENE, SEV_HIGH, rel, lineno, raw_line.strip()[:120],
        _CACHE_HYGIENE_MSG.format(token=match.group(0)),
    )]


def _next_docstring_state(stripped: str, quote: str | None) -> tuple[bool, str | None]:
    if quote is not None:
        return True, None if stripped.count(quote) % 2 == 1 else quote
    for delim in ('"""', "'''"):
        count = stripped.count(delim)
        if count:
            return True, delim if count % 2 == 1 else None
    return False, None


def _audit_python_prefix(text: str, rel: str) -> list[PromptFinding]:
    findings: list[PromptFinding] = []
    in_reminder = False
    doc_quote: str | None = None
    in_dynamic_fn = False
    in_build_tail = False
    for idx, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        is_doc, doc_quote = _next_docstring_state(stripped, doc_quote)
        if is_doc or not stripped or stripped.startswith("#"):
            continue
        def_match = _DEF_RE.match(raw_line)
        if def_match:
            in_dynamic_fn = def_match.group(1) in _DYNAMIC_FNS
            in_build_tail = False
            continue
        if not raw_line[0].isspace():
            in_dynamic_fn = False
            in_build_tail = False
        elif stripped.startswith("if extra:"):
            in_build_tail = True
        cleaned, in_reminder = _strip_reminder_text(raw_line, in_reminder)
        if not in_dynamic_fn and not in_build_tail and cleaned.strip():
            findings.extend(_scan_cache_hygiene(cleaned, idx, rel, _PY_DYNAMIC_PREFIX_RE, raw_line))
    return findings


def _audit_markdown(text: str, rel: str, repo_root: Path, check_prefix: bool) -> list[PromptFinding]:
    findings: list[PromptFinding] = []
    in_fence = False
    in_reminder = False
    in_suffix = False
    for idx, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            findings.extend(_scan_dead_refs(raw_line, idx, rel, repo_root))
            continue
        findings.extend(_scan_dead_refs(raw_line, idx, rel, repo_root))
        if in_fence:
            continue
        findings.extend(_scan_prose_line(raw_line, idx, rel))
        if not check_prefix or in_suffix or idx > STATIC_PREFIX_MAX_LINES:
            continue
        if _SUFFIX_HEADING_RE.match(raw_line):
            in_suffix = True
            continue
        cleaned, in_reminder = _strip_reminder_text(raw_line, in_reminder)
        if cleaned.strip():
            findings.extend(_scan_cache_hygiene(cleaned, idx, rel, _DYNAMIC_PREFIX_RE, raw_line))
    return findings


def _parse_frontmatter(text: str) -> tuple[dict[str, str], dict[str, int]]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, {}
    fields: dict[str, str] = {}
    line_nos: dict[str, int] = {}
    for idx, raw in enumerate(lines[1:], start=2):
        if raw.strip() == "---":
            return fields, line_nos
        if ":" not in raw:
            continue
        key, value = raw.split(":", 1)
        norm_key = key.strip().lower()
        fields[norm_key] = value.strip().strip('"').strip("'")
        line_nos[norm_key] = idx
    return {}, {}


def _scan_agent_model(text: str, rel: str, path: Path) -> list[PromptFinding]:
    parts = Path(rel).parts
    is_agent = (
        path.suffix == ".md"
        and path.name.lower() != "readme.md"
        and (parts[:1] == ("agents",) or (len(parts) >= 2 and parts[-2] == "agents"))
    )
    if not is_agent:
        return []
    fields, line_nos = _parse_frontmatter(text)
    if not fields:
        return []
    haystack = f"{fields.get('name', '')} {fields.get('description', '')}"
    if not _BULK_SEARCH_AGENT_RE.search(haystack):
        return []
    model_val = fields.get("model", "").strip().lower()
    if model_val in LIGHTWEIGHT_MODELS:
        return []
    label = model_val or "omitido"
    lineno = line_nos.get("model", 1)
    excerpt = f"model: {model_val}" if model_val else fields.get("description", path.stem)[:120]
    return [PromptFinding(
        FAM_SUBAGENT_MODEL,
        SEV_MEDIUM,
        rel,
        lineno,
        excerpt[:120],
        f"Subagente de búsqueda/lectura masiva usa model='{label}' en lugar de un modelo ligero (p. ej. flash/haiku/flash_lite).",
    )]


def audit_file(path: Path, repo_root: Path) -> list[PromptFinding]:
    try:
        text = path.read_text(encoding=_UTF8, errors="replace")
    except OSError:
        return []
    try:
        rel = path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        rel = path.as_posix()
    if path.suffix == ".py":
        is_target = rel in TARGET_PY_FILES or path.name == _SESSION_RULES_NAME
        return _audit_python_prefix(text, rel) if is_target else []
    findings = _audit_markdown(text, rel, repo_root, path.name in TARGET_ROOT_FILES)
    if path.name == "CLAUDE.md" and len(text.encode(_UTF8)) > MAX_CLAUDE_MD_BYTES:
        size = len(text.encode(_UTF8))
        findings.append(PromptFinding(
            FAM_CLAUDE_MD_BLOAT,
            SEV_MEDIUM,
            rel,
            1,
            f"{size} bytes (> {MAX_CLAUDE_MD_BYTES})",
            "CLAUDE.md supera el presupuesto recomendado (~500 tokens); mueve reglas detalladas a skills o @AGENTS.md.",
        ))
    findings.extend(_scan_agent_model(text, rel, path))
    return findings


def audit_repo(repo_root: Path, path_arg: Path | None = None) -> list[PromptFinding]:
    root = Path(repo_root).resolve()
    findings: list[PromptFinding] = []
    for target in _collect_targets(root, path_arg):
        findings.extend(audit_file(target, root))
    return findings


def _apply_safe_fixes(root: Path, findings: Sequence[PromptFinding], auto_yes: bool) -> int:
    if not findings:
        return 0
    if not auto_yes:
        if not sys.stdin.isatty():
            return 0
        reply = input(f"[prompt-audit] ¿Aplicar correcciones seguras sobre {len(findings)} hallazgos? [y/N]: ")
        if reply.strip().lower() not in {"y", "yes", "s", "si", "sí"}:
            return 0
    changed = 0
    touched_paths = sorted({root / f.path for f in findings})
    for file_path in touched_paths:
        if not file_path.is_file():
            continue
        original = file_path.read_text(encoding=_UTF8)
        updated = original.replace("/prp-pr", "/pr")
        updated = re.sub(r"</?(?:brainstorm|brainstorming|scratchpad)>", "", updated, flags=re.IGNORECASE)
        updated = re.sub(r"\b(?:think step by step|think hard(?:er|est)?|piensa paso a paso)\b", "", updated, flags=re.IGNORECASE)
        if updated != original:
            file_lock.write_atomic(file_path, updated, encoding=_UTF8)
            changed += 1
    return changed


def _format_summary(findings: Sequence[PromptFinding]) -> dict[str, object]:
    by_family: dict[str, int] = {}
    high_count = 0
    for item in findings:
        by_family[item.family] = by_family.get(item.family, 0) + 1
        if item.severity == SEV_HIGH:
            high_count += 1
    return {
        "total": len(findings),
        "high": high_count,
        "by_family": by_family,
        "findings": [asdict(item) for item in findings],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audita prompts y skills (RF-05).")
    parser.add_argument("--repo", default=".", help="Raíz del repositorio.")
    parser.add_argument("--path", default=None, help="Archivo o subdirectorio específico a auditar.")
    parser.add_argument("--check", action="store_true", help="Devuelve 1 si existen hallazgos HIGH.")
    parser.add_argument("--json", action="store_true", help="Emite reporte JSON.")
    parser.add_argument("--fix", action="store_true", help="Aplica correcciones seguras.")
    parser.add_argument("--yes", action="store_true", help="Confirma --fix sin preguntar.")

    args = parser.parse_args(argv)
    root = Path(args.repo).resolve()
    target_path = Path(args.path) if args.path else None
    findings = audit_repo(root, path_arg=target_path)
    fixed = _apply_safe_fixes(root, findings, args.yes) if args.fix else 0
    if fixed:
        findings = audit_repo(root, path_arg=target_path)

    payload = _format_summary(findings)
    if args.fix:
        payload["files_fixed"] = fixed
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"[prompt-audit] Hallazgos: {payload['total']} (HIGH={payload['high']})")
        for item in findings:
            print(f"- [{item.severity}] ({item.family}) {item.path}:{item.line} - {item.message}")
    if args.check and payload["high"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
