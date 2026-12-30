#!/usr/bin/env python3
"""
Auto-routing determinista de skills/agentes/hooks y elegibilidad LLM local (skill_router.py).

Indexa frontmatter de skills/*/SKILL.md y agents/*.md con caché por (mtime_ns, size).
Ranking en dos fases: scorer léxico stdlib (< 15 ms, $0, offline) + desempate opcional
gemma4:12b (<= 3 s, fail-open). Hook UserPromptSubmit fail-open (exit 0) sin mutar Tier 1.
Python 3.12+ stdlib pura. Espejado en aecb-cc/scripts/py/ vía sync_harness.py.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re, sys, time, unicodedata, urllib.error, urllib.request
from typing import Any
from collections.abc import Callable, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_config, aecb_private  # noqa: E402, E401

DEFAULT_TOP_N, DEFAULT_MODEL, DEFAULT_LLM_TIMEOUT_S = 3, "gemma4:12b", 3.0
DEFAULT_LLM_URL = "http://localhost:11434/v1/chat/completions"
FRONTMATTER_MAX_BYTES, MAX_CONTEXT_CHARS = 2048, 260
PHASE_DETERMINISTIC, PHASE_LLM = "deterministic", "llm-tiebreak"
FMT_CLAUDE, FMT_AGY, HOOK_EVENT = "claude", "agy", "UserPromptSubmit"
KEY_ADDITIONAL_CONTEXT, ENCODING = "additionalContext", "utf-8"
KIND_SKILL, KIND_AGENT, DIR_SKILLS, DIR_AGENTS = "skill", "agent", "skills", "agents"
PROFILES_REL = Path(".governance") / "aecb-profiles.json"
K_MARKDOWN, K_TYPESCRIPT, K_KUBERNETES, K_CONTENT = "markdown", "typescript", "kubernetes", "content"

STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "into", "when", "use", "only",
    "del", "las", "los", "una", "uno", "para", "con", "por", "que", "como", "esta", "este",
    "sobre", "sin", "sus", "mas", "pero", "donde", "todo", "toda", "todos", "todas", "file",
    "files", "code", "task", "user", "make", "need", "should", "will", "not", "are", "you",
})
DOMAIN_SYNONYMS: dict[str, tuple[str, ...]] = {
    "test": ("testing", "tdd", "pytest", "unit", "coverage", "prueba", "pruebas"),
    "doc": ("docs", "documentation", "documentacion", K_MARKDOWN, "readme", "changelog", "guide"),
    "summary": ("resumen", "summarize", "resumir", "recap", "digest", "draft", "borrador"),
    "triage": ("triaje", "classify", "clasificar", "issue", "issues", "quarantine", "untrusted"),
    "review": ("revisar", "revision", "audit", "auditar", "sonar", "sonarqube", "quality"),
    "sec": ("security", "seguridad", "owasp", "rbac", "auth", "vuln", "secret"),
    "sql": ("postgres", "postgresql", "database", "migration", "schema", "query"),
    "git": ("branch", "commit", "merge", "pull", "request", "workflow", "conventional"),
    "python": ("py", "pytest", "stdlib", "fastapi"), "go": ("golang", "goroutine", "mod"),
    "java": ("spring", "springboot", "maven", "gradle", "jpa"),
    "angular": (K_TYPESCRIPT, "ts", "frontend", "component", "e2e"),
    "docker": ("container", "dockerfile", "compose", K_KUBERNETES, "k8s", "deploy"),
    "scaffold": ("scaffolding", "template", "plantilla", "skeleton", "boilerplate"),
}
EXT_HINTS: dict[str, tuple[str, ...]] = {
    ".py": ("python", "pytest", "tdd"), ".go": ("golang", "go", "testing"), ".java": ("java", "springboot"),
    ".ts": (K_TYPESCRIPT, "angular"), ".tsx": (K_TYPESCRIPT, "frontend"), ".md": ("docs", K_MARKDOWN, "documentation"),
    ".sql": ("postgres", "database", "migrations"), ".yml": ("docker", "deployment", K_KUBERNETES), ".yaml": ("docker", "deployment", K_KUBERNETES),
}
BLOCKED_SKILLS = frozenset({"security-review", "agent-security-hardening", "springboot-security", "devsecops-verification", "mcp-dependency-review", "secrets-manager", "stitch-loop", "stitch-loop-optimize"})
BLOCK_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("secretos o credenciales", re.compile(r"\b(?:secret|secreto|secretos|credential|credencial|credenciales|password|passwd|contrasena|api[_-]?key|token|private[_\s-]?key|id_rsa|sk-[a-z0-9_-]{8,}|gh[pousr]_[a-z0-9]{8,}|akia[0-9a-z]{8,})\b|(?<![a-z0-9])\.env(?:\.[a-z0-9_-]+)?(?![a-z0-9])|\.(?:pem|key|pfx|p12)\b")),
    ("rutas privadas (aecb_private)", re.compile(r"\b(?:aecb_private|private_globs|private_policy)\b|secrets/")),
    ("seguridad crítica o auth/RBAC", re.compile(r"\b(?:security|seguridad|vulnerab\w*|rbac|authn|authz|authentication|authorization|autenticacion|autorizacion|oauth\w*|jwt|cryptograph\w*|cifrado|exploit\w*|owasp|injection|inyeccion|sqli|ssrf|xss|csrf|iam|privilege\w*|hardening|pentest\w*|cve-\d+)\b")),
    ("operación destructiva o producción", re.compile(r"rm\s+-rf|drop\s+(?:table|database|schema|index)|truncate\s+table|delete\s+from|force[\s-]?push|--force(?:-with-lease)?|git\s+reset\s+--hard|git\s+clean\s+-[a-z]*f|\b(?:produccion|production|destruir)\b|prod\s+deploy|wipe\s+data")),
    ("firma final de arquitectura o ADR", re.compile(r"\badr\b|architecture\s+sign[\s-]?off|firma\s+(?:final\s+)?de\s+arquitectura|firma\s+final|aprobar\s+arquitectura|approve\s+architecture|architecture\s+approval|arquitectura\s+final|decision\s+de\s+arquitectura")),
)
SAFE_LOCAL_RE = re.compile(r"\b(?:doc|docs|document|documentacion|readme|changelog|resumen|resumir|summarize|summary|draft|borrador|triage|triaje|clasificar|classify|scaffold|scaffolding|plantilla|template|explicar|explain|read|leer|listar|list|lint|format|formatear|nota|notes|checklist|outline)\b")
HOOK_EDIT_RE = re.compile(r"\b(?:edit|editar|write|escribir|implement|implementar|refactor|fix|arreglar|crear|create|patch|update)\b")
HOOK_SUPPLY_RE = re.compile(r"\b(?:pip|npm|pnpm|yarn|install|instalar|dependency|dependencia|package|paquete|lock|url|fetch|curl|mcp)\b")
PATH_TOKEN_RE = re.compile(r"[A-Za-z0-9_.\-/\\]+(?:\.[A-Za-z0-9]{1,8}|/[A-Za-z0-9_.\-/]+)")
_FM_LIST_INLINE = re.compile(r"^\[(.*)\]$")
_FILE_CACHE: dict[Path, tuple[int, int, "CatalogEntry"]] = {}
_DIR_CACHE: dict[tuple[Path, str], tuple[tuple[int, int, str], list["CatalogEntry"]]] = {}


@dataclass(frozen=True)
class CatalogEntry:
    kind: str; name: str; description: str; tags: tuple[str, ...]
    name_tokens: frozenset[str]; text_tokens: frozenset[str]


@dataclass(frozen=True)
class RoutingEntry:
    name: str; score: float; reason: str
    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "score": round(self.score, 2), "reason": self.reason}


@dataclass(frozen=True)
class RoutingDecision:
    skills: tuple[RoutingEntry, ...]; agents: tuple[RoutingEntry, ...]; hooks: tuple[str, ...]
    delegate_local: bool; delegate_reason: str; phase: str = PHASE_DETERMINISTIC; elapsed_ms: float = 0.0
    def to_dict(self) -> dict[str, Any]:
        return {"skills": [s.to_dict() for s in self.skills], "agents": [a.to_dict() for a in self.agents], "hooks": list(self.hooks), "delegate_local": self.delegate_local, "delegate_reason": self.delegate_reason, "phase": self.phase, "elapsed_ms": round(self.elapsed_ms, 2)}
    def format_context(self) -> str:
        sk, ag = ",".join(s.name for s in self.skills) or "none", ",".join(a.name for a in self.agents) or "none"
        return f"[skill-router] skills={sk} | agents={ag} | hooks={','.join(self.hooks)} | local={'allow' if self.delegate_local else 'block'} ({self.delegate_reason})"[:MAX_CONTEXT_CHARS]


def normalize_text(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", str(text or "")) if not unicodedata.combining(c)).lower()


def tokenize(text: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", normalize_text(text)) if len(t) >= 2 and t not in STOPWORDS]


def _expand_tokens(tokens: Sequence[str]) -> set[str]:
    expanded = set(tokens)
    for canon, syns in DOMAIN_SYNONYMS.items():
        group = {canon, *syns}
        if expanded & group:
            expanded |= group
    return expanded


def _parse_list_value(raw: str) -> list[str]:
    match = _FM_LIST_INLINE.match(raw.strip())
    body = match.group(1) if match else raw.strip()
    return [item.strip().strip("\"'") for item in body.split(",") if item.strip().strip("\"'")]


def parse_frontmatter(raw_text: str) -> dict[str, Any]:
    lines = raw_text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    meta: dict[str, Any] = {}
    key = ""
    for line in lines[1:]:
        s = line.strip()
        if s == "---":
            break
        if s.startswith("- ") and key:
            meta.setdefault(key, []).append(s[2:].strip().strip("\"'"))
        elif ":" in line:
            k, v = line.split(":", 1)
            key = k.strip().lower()
            meta[key] = _parse_list_value(v) if key in ("tags", "triggers") else v.strip().strip("\"'")
    return meta


def _read_entry(path: Path, kind: str, default_name: str) -> CatalogEntry | None:
    try:
        st = path.stat()
    except OSError:
        return None
    cached = _FILE_CACHE.get(path)
    if cached and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
        return cached[2]
    try:
        with path.open("rb") as fh:
            head = fh.read(FRONTMATTER_MAX_BYTES).decode(ENCODING, errors="replace")
    except OSError:
        return None
    meta = parse_frontmatter(head)
    name = str(meta.get("name") or default_name).strip()
    desc = str(meta.get("description") or "").strip()
    tags = tuple(str(t).strip() for t in (list(meta.get("tags") or []) + list(meta.get("triggers") or [])) if str(t).strip())
    entry = CatalogEntry(kind, name, desc, tags, frozenset(tokenize(name)), frozenset(tokenize(f"{desc} {' '.join(tags)}")))
    _FILE_CACHE[path] = (st.st_mtime_ns, st.st_size, entry)
    return entry


def _active_allowlist(repo_root: Path) -> tuple[str, set[str] | None, set[str] | None]:
    cfg_path = repo_root / PROFILES_REL
    if not cfg_path.is_file():
        return "all", None, None
    try:
        profiles = [str(p) for p in json.loads(cfg_path.read_text(encoding=ENCODING)).get("profiles", []) if str(p).strip()]
        import stack_profiles  # noqa: PLC0415
    except (OSError, ValueError, ImportError):
        return "all", None, None
    if not profiles:
        return "all", None, None
    allowed_s, allowed_a = set(), set()
    for pname in ("generic", *profiles):
        spec = stack_profiles.get_profile(pname)
        if spec:
            allowed_s.update(spec.skills)
            allowed_a.update(spec.agents)
    return ",".join(sorted(set(profiles))), allowed_s, allowed_a


def _collect_skills(skills_dir: Path, allow: set[str] | None, paid_ok: bool = True) -> list[CatalogEntry]:
    if not skills_dir.is_dir():
        return []
    blocked = set() if paid_ok else set(aecb_config.paid_skills(skills_dir))
    items = (_read_entry(c / "SKILL.md", KIND_SKILL, c.name) for c in sorted(skills_dir.iterdir()) if c.is_dir() and c.name not in blocked and (allow is None or c.name in allow))
    return [i for i in items if i is not None]


def _collect_agents(agents_dir: Path, allow: set[str] | None) -> list[CatalogEntry]:
    if not agents_dir.is_dir():
        return []
    items = (_read_entry(md, KIND_AGENT, md.stem) for md in sorted(agents_dir.glob("*.md")) if allow is None or md.name in allow)
    return [i for i in items if i is not None]


def _dir_mtime(folder: Path) -> int:
    try:
        return folder.stat().st_mtime_ns
    except OSError:
        return 0


def index_catalog(repo_root: Path) -> list[CatalogEntry]:
    root = repo_root.resolve()
    prof_sig, allow_s, allow_a = _active_allowlist(root)
    paid_ok = aecb_config.paid_allowed(start=root)
    prof_sig = f"{prof_sig}|paid={paid_ok}"
    skills_dir, agents_dir = root / DIR_SKILLS, root / DIR_AGENTS
    factory_skills_dir = root / "aecb-factory" / DIR_SKILLS
    dir_sig = (_dir_mtime(skills_dir), _dir_mtime(factory_skills_dir), _dir_mtime(agents_dir), prof_sig)
    hit = _DIR_CACHE.get((root, prof_sig))
    if hit and hit[0] == dir_sig:
        return hit[1]
    entries = _collect_skills(skills_dir, allow_s, paid_ok) + _collect_agents(agents_dir, allow_a)
    seen_skills = {e.name for e in entries if e.kind == KIND_SKILL}
    for entry in _collect_skills(factory_skills_dir, None, paid_ok):
        if entry.name not in seen_skills:
            entries.append(entry)
    _DIR_CACHE[(root, prof_sig)] = (dir_sig, entries)
    return entries


def _file_tokens(files: Sequence[str]) -> set[str]:
    found: set[str] = set()
    for raw in files:
        norm = str(raw).replace("\\", "/")
        found.update(tokenize(norm))
        found.update(EXT_HINTS.get(Path(norm).suffix.lower(), ()))
    return found


def _rank_kind(entries: Sequence[CatalogEntry], kind: str, tokens: tuple[set[str], set[str], set[str]], top_n: int) -> tuple[RoutingEntry, ...]:
    raw_toks, expanded, file_toks = tokens
    scored: list[RoutingEntry] = []
    for e in entries:
        if e.kind != kind:
            continue
        ne, np = raw_toks & e.name_tokens, (expanded | file_toks) & e.name_tokens
        te, tp = raw_toks & e.text_tokens, (expanded | file_toks) & e.text_tokens
        score = len(ne) * 4.0 + len(np - ne) * 1.5 + len(te) * 1.8 + len(tp - te) * 0.6
        if score > 0.0:
            hits = sorted(ne | te)[:3] or sorted(np | tp)[:3]
            scored.append(RoutingEntry(e.name, score, f"match: {', '.join(hits)}"))
    scored.sort(key=lambda item: (-item.score, item.name))
    return tuple(scored[: max(1, top_n)])


def _required_hooks(task: str, files: Sequence[str]) -> tuple[str, ...]:
    norm = normalize_text(task)
    hooks: list[str] = ["safety", "private"]
    if HOOK_SUPPLY_RE.search(norm) or any(Path(f).name in ("package.json", "requirements.txt", "go.mod", "pom.xml") for f in files):
        hooks.append("supply")
    if files or HOOK_EDIT_RE.search(norm):
        hooks.extend(("worktree", "manifest"))
    if any(str(f).lower().endswith(".md") for f in files) or K_MARKDOWN in norm or "readme" in norm:
        hooks.append("post_write_lint")
    return tuple(dict.fromkeys(hooks))


def _check_private_paths(task: str, files: Sequence[str], repo_root: Path | None) -> str | None:
    if repo_root is None:
        return None
    try:
        globs = aecb_private.merged_globs(aecb_config.load(repo_root))
    except Exception as exc:  # noqa: BLE001
        _ = exc
        return None
    for raw in (list(files) + PATH_TOKEN_RE.findall(task or "")) if globs else ():
        if aecb_private.is_private(raw, globs, repo_root.resolve()):
            return f"ruta privada protegida ({raw})"
    return None


def is_local_delegation_allowed(task: str, files: Sequence[str] = (), skill_name: str = "", repo_root: Path | None = None) -> tuple[bool, str]:
    clean_skill = (skill_name or "").strip().lower()
    if clean_skill in BLOCKED_SKILLS:
        return False, f"skill sensible bloqueada ({clean_skill})"
    priv_hit = _check_private_paths(task, files, repo_root)
    if priv_hit:
        return False, f"bloqueado por {priv_hit}"
    haystack = normalize_text(" ".join((task or "", " ".join(files), clean_skill)))
    for label, pattern in BLOCK_RULES:
        if pattern.search(haystack):
            return False, f"bloqueado por {label}"
    return True, ("tarea acotada/read-only/docs elegible para gemma4:12b" if SAFE_LOCAL_RE.search(haystack) else "sin bloqueos sensibles; elegible local")


def _default_llm_caller(prompt: str, candidates: list[str], timeout_s: float) -> list[str] | None:
    payload = json.dumps({"model": DEFAULT_MODEL, "temperature": 0.0, "messages": [
        {"role": "system", K_CONTENT: "Return a JSON array of candidate names ordered by relevance."},
        {"role": "user", K_CONTENT: f"Task: {prompt[:400]}\nCandidates: {candidates}"},
    ]}).encode(ENCODING)
    req = urllib.request.Request(DEFAULT_LLM_URL, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=min(max(0.1, float(timeout_s)), DEFAULT_LLM_TIMEOUT_S)) as resp:  # nosec B310
        body = json.loads(resp.read().decode(ENCODING, errors="replace"))
    parsed = json.loads(str(body["choices"][0]["message"][K_CONTENT]))
    return [str(x) for x in parsed if str(x) in candidates] if isinstance(parsed, list) else None


def _apply_llm_tiebreak(task: str, skills: tuple[RoutingEntry, ...], caller: Callable[[str, list[str]], list[str] | None]) -> tuple[tuple[RoutingEntry, ...], str]:
    if len(skills) < 2:
        return skills, PHASE_DETERMINISTIC
    try:
        ordered = caller(task, [s.name for s in skills])
    except (OSError, ValueError, KeyError, TimeoutError, urllib.error.URLError, RuntimeError) as exc:
        _ = exc
        return skills, PHASE_DETERMINISTIC
    if not ordered:
        return skills, PHASE_DETERMINISTIC
    by_name = {s.name: s for s in skills}
    reranked = [by_name[n] for n in dict.fromkeys(ordered) if n in by_name]
    reranked.extend(s for s in skills if s.name not in set(ordered))
    return tuple(reranked), PHASE_LLM


def route_task(
    task: str, files: Sequence[str] = (), *, repo_root: Path | None = None, top_n: int = DEFAULT_TOP_N,
    use_local_llm: bool = False, llm_caller: Callable[[str, list[str]], list[str] | None] | None = None,
    llm_timeout_s: float = DEFAULT_LLM_TIMEOUT_S,
) -> RoutingDecision:
    started = time.perf_counter()
    root = (repo_root or _HERE.parents[1]).resolve()
    entries = index_catalog(root)
    raw_toks = set(tokenize(task))
    tokens = (raw_toks, _expand_tokens(list(raw_toks)), _file_tokens(files))
    skills, agents = _rank_kind(entries, KIND_SKILL, tokens, top_n), _rank_kind(entries, KIND_AGENT, tokens, top_n)
    phase = PHASE_DETERMINISTIC
    if use_local_llm and skills:
        skills, phase = _apply_llm_tiebreak(task, skills, llm_caller or (lambda p, c: _default_llm_caller(p, c, llm_timeout_s)))
    allowed, reason = is_local_delegation_allowed(task, files, repo_root=root)
    return RoutingDecision(skills, agents, _required_hooks(task, files), allowed, reason, phase, (time.perf_counter() - started) * 1000.0)


def handle_hook(fmt: str, stdin_text: str, repo_root: Path | None = None, use_local_llm: bool = False) -> dict[str, Any]:
    try:
        data = json.loads(stdin_text) if stdin_text.strip() else {}
    except ValueError:
        data = {}
    prompt = str(data.get("prompt") or data.get("user_prompt") or data.get("message") or "").strip() if isinstance(data, dict) else ""
    if not prompt:
        return {}
    raw_files = data.get("files") or data.get("paths") or ()
    files = [str(f) for f in raw_files] if isinstance(raw_files, list) else ()
    cwd_raw = str(data.get("cwd") or "").strip()
    root = Path(cwd_raw) if cwd_raw and (Path(cwd_raw) / DIR_SKILLS).is_dir() else (repo_root or _HERE.parents[1])
    ctx = route_task(prompt, files, repo_root=root, use_local_llm=use_local_llm).format_context()
    return {"hookSpecificOutput": {"hookEventName": HOOK_EVENT, KEY_ADDITIONAL_CONTEXT: ctx}} if fmt == FMT_CLAUDE else {KEY_ADDITIONAL_CONTEXT: ctx}


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Auto-router de skills/agentes/hooks y delegación local.")
    for opt in ("--task", "--repo"):
        p.add_argument(opt, default="")
    p.add_argument("--file", action="append", default=[])
    p.add_argument("--top-n", type=int, default=DEFAULT_TOP_N)
    p.add_argument("--use-local-llm", action="store_true")
    p.add_argument("--hook", action="store_true")
    p.add_argument("--format", choices=(FMT_CLAUDE, FMT_AGY), default=FMT_CLAUDE)
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    root = Path(args.repo).resolve() if args.repo else _HERE.parents[1]
    if args.hook:
        try:
            raw = sys.stdin.read() if not sys.stdin.isatty() else ""
            print(json.dumps(handle_hook(args.format, raw, repo_root=root, use_local_llm=args.use_local_llm), ensure_ascii=False))
        except Exception as exc:  # noqa: BLE001
            print(f"[skill-router] warn: {exc}", file=sys.stderr)
            print("{}")
        return 0
    dec = route_task(args.task, args.file, repo_root=root, top_n=args.top_n, use_local_llm=args.use_local_llm)
    print(json.dumps(dec.to_dict(), ensure_ascii=False, indent=2) if args.json else dec.format_context())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
