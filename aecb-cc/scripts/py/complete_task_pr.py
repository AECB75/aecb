#!/usr/bin/env python3
"""
Fase 4 (complete_task_pr.py): revisión previa, gate de calidad, commit, push y PR.

Motor único de los dos plugins. Se lanza con ``aecb complete-task-pr`` (lanzador
``scripts/py/aecb.py``) y ``claude`` lo trae en
``scripts/py/`` (sync_harness.py), así que
funciona en cualquier repo con solo los scripts del plugin (CA-06).

1. Valida la rama (``<tipo>/<proyecto>/<nombre>``) y detecta la issue
   (``--issue``, rama ``gh-<N>`` o ``.governance/active-issue.json``).
2. Muestra la revisión previa; ``--review-only`` para aquí.
3. Gate: ``ci_local.py run`` y los ``checks`` que declare el repo en
   ``.governance/docs-map.json`` (RF-15), sin que el plugin los conozca.
4. Archiva las tareas ``[x]`` y, en ramas ``fix/*``, genera el postmortem.
5. Commit, push y PR con las secciones comunes y ``Closes #N``.
6. Fusión según el modo de operación (``workflow_mode.py``, #175):
   - ``manual`` (por defecto): pregunta antes de publicar y solo fusiona con ``--merge``
     (una persona lo pide).
   - ``auto``: no pregunta y fusiona solo si el gate de esta ejecución salió en verde;
     con ``--skip-gate`` nunca fusiona sola.
   Después recicla el worktree del agente o vuelve a la rama destino.

Uso::

    python complete_task_pr.py --review-only [--issue N]
    python complete_task_pr.py --yes --title "[feat]-[aecb]: ..." [--body ...] [--merge]
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from collections.abc import Callable, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
import harness_registry as _hr  # noqa: E402

_hr.ensure_factory_on_path(_HERE)

from validate_branch import validate_branch_name  # noqa: E402
import gh_projects_sync  # noqa: E402
import workflow_mode  # noqa: E402

ENCODING = "utf-8"
PY = sys.executable or "python"
ACTIVE_ISSUE_REL = Path(".governance") / "active-issue.json"
DOCS_MAP_REL = Path(".governance") / "docs-map.json"
CHECKS_KEY = "checks"
WORKTREE_ROLES = ("agy", "claude")
EXIT_DIRTY_WORKTREE = 3
_ISSUE_IN_BRANCH = re.compile(r"(?:gh|issue)-(\d+)(?:-|$)")
_COMPLETED = re.compile(r"^[\s*\-]*\[x\]", re.MULTILINE | re.IGNORECASE)
_CLOSES = r"\b(closes|fixes|resolves)\s+#{n}\b"
_REFS = r"\brefs\s+#{n}\b"
_TYPED_TITLE = re.compile(r"^\[(?P<type>feat|fix|refactor|chore|docs|infra|test)\]-\[(?P<scope>[^\]]+)\]:\s+\S")
_ISSUES_HEADING = "## 2. Issues"
_AREA_LIVE_EDITOR = "area:live-editor"
_AGENT_LABEL_MAP = {"claude": "agent:claude", "agy": "agent:agy", "stitch": "agent:stitch"}
_AREA_PREFIX_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?:^|/)live-editor(?:/|$)"), _AREA_LIVE_EDITOR),
    (re.compile(r"(?:^|/)scripts/"), "area:scripts"),
    (re.compile(r"(?:^|/)(?:skills|agents)/"), "area:skills"),
    (re.compile(r"(?:^|/)(?:\.github|infra|templates/github-actions)/"), "area:infra"),
    (re.compile(r"(?:^|/)(?:docs?|doc)/"), "area:docs"),
    (re.compile(r"(?:^|/)homelab-core/"), "area:core"),
    (re.compile(r"(?:^|/)homelab-sdk/"), "area:sdk"),
    (re.compile(r"(?:^|/)platform/"), "area:platform"),
)
_SUBPROJECT_AREA_RE = re.compile(r"^(?:app|services)/([a-z0-9-]+)(?:/|$)")
RISK_LOW = "bajo"
RISK_MEDIUM = "medio"
RISK_HIGH = "alto"
RISK_SECTION_HEADING = "## Riesgo de revisión"
_REVIEW_MD_FILE = "REVIEW.md"
_SECTION_ROLLBACK = "## 6. Rollback"
_MULTI_FILE_THRESHOLD = 4

_HIGH_RISK_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("hooks/", re.compile(r"(?:^|/)(?:hooks/.*|hooks\.json|hook_[^/]+\.py|\.git/hooks/.*)$")),
    (
        "seguridad",
        re.compile(
            r"(?:^|/)(?:security|seguridad|secdev|secrets?|crypto|kms|vault|firewall|tls|certs?|policy)"
            r"(?:/|[._-]|$)|(?:^|/)\.governance/aecb-security\.json$|(?:^|/)security\.md$"
            r"|(?:^|/)\.claude/settings[^/]*\.json$"
        ),
    ),
    (
        "auth",
        re.compile(
            r"(?:^|/)(?:auth|oauth|oidc|saml|jwt|rbac|acl|iam|sso|login|credentials?|permissions?)"
            r"(?:/|[._-]|$)"
        ),
    ),
    (
        "migraciones",
        re.compile(
            r"(?:^|/)(?:migrations?|migraciones?|migrate|alembic|flyway|liquibase|schema)"
            r"(?:/|[._-]|$)|(?:^|/)(?:db|sql|migrations?)/[^/]+\.sql$"
        ),
    ),
    (
        "infra",
        re.compile(
            r"(?:^|/)(?:infra|infrastructure|terraform|tofu|ansible|helm|k8s|kubernetes|docker|compose|"
            r"traefik|nginx|caddy|systemd|deploy|deployment)(?:/|[._-]|$)"
            r"|(?:^|/)(?:dockerfile[^/]*|containerfile[^/]*|docker-compose[^/]*|install\.(?:ps1|sh))$"
            r"|(?:^|/)\.github/workflows/[^/]+\.ya?ml$|\.tfvars?$"
        ),
    ),
)
_TEST_PATH_RE = re.compile(
    r"(?:^|/)(?:tests?|__tests__|spec)(?:/|$)|(?:^|/)(?:test_[^/]+|[^/]+_test|[^/]+\.(?:spec|test)\.[^/]+)$"
)
_DOC_PATH_RE = re.compile(
    r"(?:^|/)(?:docs?|doc)(?:/|$)|(?:^|/)(?:readme|changelog|license)[^/]*\.md$"
)
_MEDIUM_CONFIG_RE = re.compile(
    r"(?:^|/)(?:review\.md|agents\.md|claude\.md|harnesses\.json|pyproject\.toml|package\.json|"
    r"package-lock\.json|go\.mod|pom\.xml|requirements[^/]*\.txt|\.governance/[^/]+\.json|\.claude/rules/[^/]+\.md)$"
)
_CORE_SCRIPT_RE = re.compile(r"(?:^|/)scripts/(?:py|ps1|sh)/[^/]+$")
_RISK_RECOMMENDATIONS: dict[str, str] = {
    RISK_HIGH: (
        "Revisión humana obligatoria enfocada en invariantes de seguridad, autorización, migraciones/hooks, "
        "tests de regresión y plan de rollback (< 2 min)."
    ),
    RISK_MEDIUM: (
        "Revisión estándar: verificar diseño, cobertura de pruebas, contratos REVIEW.md aplicables y ci_local.py en verde."
    ),
    RISK_LOW: (
        "Revisión ligera: comprobar linters, enlaces/tests y criterios de aceptación sin bloquear por nits."
    ),
}

Runner = Callable[[Sequence[str], Path], tuple[int, str]]


def default_runner(argv: Sequence[str], cwd: Path) -> tuple[int, str]:
    """Ejecuta un comando y devuelve (código, stdout); la salida de error va a la consola."""
    try:
        proc = subprocess.run(list(argv), cwd=str(cwd), stdout=subprocess.PIPE, text=True,  # noqa: S603
                              encoding=ENCODING, errors="replace", check=False)
    except OSError as exc:
        return 127, str(exc)
    return proc.returncode, (proc.stdout or "").strip()


def passthrough_runner(argv: Sequence[str], cwd: Path) -> tuple[int, str]:
    """Como default_runner, pero con la salida en la consola (gates largos)."""
    try:
        return subprocess.call(list(argv), cwd=str(cwd)), ""  # noqa: S603
    except OSError as exc:
        return 127, str(exc)


@dataclass(frozen=True)
class RiskAssessment:
    level: str
    categories: tuple[str, ...] = ()
    matched_paths: tuple[str, ...] = ()
    recommendation: str = _RISK_RECOMMENDATIONS[RISK_LOW]
    review_docs: tuple[str, ...] = ()


@dataclass(frozen=True)
class PrOptions:
    epic: int = 0
    agent: str = ""
    linear: str = ""


@dataclass
class Plan:
    branch: str
    target: str
    title: str
    body: str
    issue: int = 0
    linear: str = ""
    epic: int = 0
    agent: str = ""
    inferred_labels: tuple[str, ...] = ()
    completed_todos: bool = False
    changes: list[str] = field(default_factory=list)
    risk: RiskAssessment = field(default_factory=lambda: RiskAssessment(level=RISK_LOW))


class PhaseError(Exception):
    """Error que para la fase 4 con un mensaje para el usuario."""


def _script(name: str) -> str:
    direct = _HERE / name
    if direct.is_file():
        return str(direct)
    factory_dir = _hr.factory_scripts_dir(_HERE)
    if factory_dir is not None and (factory_dir / name).is_file():
        return str(factory_dir / name)
    return str(direct)


def current_branch(root: Path, run: Runner) -> str:
    code, out = run(["git", "branch", "--show-current"], root)
    branch = out.strip() if code == 0 else ""
    branch = branch or os.environ.get("GITHUB_HEAD_REF", "") or os.environ.get("GITHUB_REF_NAME", "")
    if not branch:
        raise PhaseError("HEAD desacoplado: no se puede determinar la rama de trabajo.")
    return branch


def detect_issue(branch: str, root: Path, explicit: int = 0) -> int:
    if explicit > 0:
        return explicit
    match = _ISSUE_IN_BRANCH.search(branch)
    if match:
        return int(match.group(1))
    try:
        data = json.loads((root / ACTIVE_ISSUE_REL).read_text(encoding=ENCODING))
        return int(data.get("issue") or 0)
    except (OSError, ValueError, TypeError, AttributeError):
        return 0


def detect_linear_issue(root: Path, explicit: str = "") -> str:
    """Resuelve ID de Linear desde ``--linear`` o ``.governance/active-issue.json`` (fail-open)."""
    import tracker_adapter  # noqa: PLC0415

    candidate = explicit.strip()
    if not candidate:
        try:
            data = json.loads((root / ACTIVE_ISSUE_REL).read_text(encoding=ENCODING))
            candidate = str(data.get("linear") or "").strip()
        except (OSError, ValueError, TypeError, AttributeError):
            return ""
    if not candidate:
        return ""
    try:
        return tracker_adapter.validate_linear_id(candidate)
    except ValueError:
        return ""


def with_linear_ref(body: str, linear_id: str) -> str:
    """Añade de forma idempotente ``- Linear: <ID>`` bajo ``## 2. Issues``."""
    if not linear_id or re.search(rf"\bLinear:\s*{re.escape(linear_id)}\b", body, re.IGNORECASE):
        return body
    return _insert_issue_line(body, f"- Linear: {linear_id}")


def default_body(branch: str, target: str) -> str:
    """Cuerpo con las secciones comunes de issues, PR y TODO (#93)."""
    return (
        f"## 1. Motivación\n\n- Tarea terminada en la rama `{branch}`.\n\n"
        f"{_ISSUES_HEADING}\n\n"
        "## 3. Criterios de aceptación\n\n- [x] `python scripts/py/ci_local.py run` en verde.\n\n"
        "## 4. Paridad antigravity ↔ claude\n\n- [ ] Igual en los dos plugins o asimetría declarada.\n\n"
        "## 5. Artefactos\n\n- Ver los ficheros de la PR.\n\n"
        f"{_SECTION_ROLLBACK}\n\n- `git revert` del squash en `{target}`.\n"
    )


def _insert_issue_line(body: str, line: str) -> str:
    if f"{_ISSUES_HEADING}\n" in body:
        return body.replace(f"{_ISSUES_HEADING}\n", f"{_ISSUES_HEADING}\n\n{line}\n", 1)
    return f"{body.rstrip()}\n\n{_ISSUES_HEADING}\n\n{line}\n"


def with_closes(body: str, issue: int) -> str:
    if issue <= 0 or re.search(_CLOSES.format(n=issue), body, re.IGNORECASE):
        return body
    return _insert_issue_line(body, f"- Closes #{issue}")


def with_epic_ref(body: str, epic: int) -> str:
    if epic <= 0 or re.search(_REFS.format(n=epic), body, re.IGNORECASE):
        return body
    return _insert_issue_line(body, f"- Refs #{epic}")


def _areas_for_path(norm: str) -> list[str]:
    areas: list[str] = []
    sub = _SUBPROJECT_AREA_RE.match(norm)
    if sub:
        areas.append(f"area:{sub.group(1)}")
    for pattern, area in _AREA_PREFIX_RULES:
        if pattern.search(norm) and area not in areas:
            areas.append(area)
    return areas


def infer_pr_labels(title: str, paths: Sequence[str], agent: str | None = None) -> list[str]:
    """Infiere labels estándar (agent:*, type:*, area:*) desde título, agente y rutas tocadas."""
    labels: list[str] = []
    resolved_agent = (agent or os.environ.get("AECB_AGENT", "")).strip().lower()
    if resolved_agent in _AGENT_LABEL_MAP:
        labels.append(_AGENT_LABEL_MAP[resolved_agent])

    match = _TYPED_TITLE.match(title or "")
    if match:
        labels.append(f"type:{match.group('type')}")
        if "live-editor" in match.group("scope").strip().lower():
            labels.append(_AREA_LIVE_EDITOR)

    for raw in paths:
        norm = _normalize_rel(raw).lower()
        if norm:
            labels.extend(_areas_for_path(norm))
    return list(dict.fromkeys(labels))


def _todo_path(root: Path) -> Path | None:
    try:
        from docs_map import resolve_doc_path  # noqa: PLC0415

        return resolve_doc_path(root, "todo")
    except (ImportError, ValueError, KeyError):
        return None


def _normalize_rel(raw: str) -> str:
    cleaned = raw.strip().strip('"').replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


def _parse_status_path(line: str) -> str:
    if len(line) < 4:
        return ""
    raw = line[3:].strip()
    if " -> " in raw:
        raw = raw.split(" -> ", 1)[1].strip()
    return _normalize_rel(raw)


def collect_changed_paths(root: Path, run: Runner, target: str = "main") -> list[str]:
    """Recopila rutas únicas tocadas en la rama (diff frente a target + cambios locales)."""
    code, diff_out = run(["git", "diff", "--name-only", f"{target}...HEAD"], root)
    if code != 0 and not target.startswith("origin/"):
        code, diff_out = run(["git", "diff", "--name-only", f"origin/{target}...HEAD"], root)
    paths = [_normalize_rel(ln) for ln in (diff_out if code == 0 else "").splitlines() if ln.strip()]
    _, status_out = run(["git", "status", "--short"], root)
    paths.extend(_parse_status_path(ln) for ln in status_out.splitlines() if ln.strip())
    return sorted({p for p in paths if p})


def find_applicable_review_docs(root: Path, paths: Sequence[str]) -> list[str]:
    """Localiza contratos REVIEW.md desde cada directorio tocado hasta la raíz."""
    found: set[str] = set()
    root_resolved = root.resolve()
    root_review = root_resolved / _REVIEW_MD_FILE
    if root_review.is_file():
        found.add(_REVIEW_MD_FILE)
    for raw in paths:
        rel = _normalize_rel(raw)
        if not rel:
            continue
        current = (root_resolved / rel).parent
        while True:
            candidate = current / _REVIEW_MD_FILE
            if candidate.is_file():
                found.add(candidate.relative_to(root_resolved).as_posix())
            if current == root_resolved or root_resolved not in current.parents:
                break
            current = current.parent
    return sorted(found)


def _classify_single_path(norm: str) -> tuple[str, tuple[str, ...]]:
    low = norm.lower()
    leaf = low.rsplit("/", 1)[-1]
    if leaf == "review.md":
        return RISK_MEDIUM, ("contratos-review",)
    if _TEST_PATH_RE.search(low) or _DOC_PATH_RE.search(low):
        return RISK_LOW, ()
    hits = tuple(cat for cat, pattern in _HIGH_RISK_RULES if pattern.search(low))
    if hits:
        return RISK_HIGH, hits
    if _MEDIUM_CONFIG_RE.search(low):
        return RISK_MEDIUM, ("configuración",)
    if _CORE_SCRIPT_RE.search(low):
        return RISK_MEDIUM, ("scripts-core",)
    return "code", ()


def classify_pr_risk(paths: Sequence[str], review_docs: Sequence[str] = ()) -> RiskAssessment:
    """Clasifica determinísticamente el riesgo de una PR (bajo|medio|alto) según rutas tocadas."""
    high_cats: list[str] = []
    med_cats: list[str] = []
    high_paths: list[str] = []
    code_count = 0

    for raw in paths:
        norm = _normalize_rel(raw)
        if not norm:
            continue
        tier, cats = _classify_single_path(norm)
        if tier == RISK_HIGH:
            high_paths.append(norm)
            high_cats.extend(c for c in cats if c not in high_cats)
        elif tier == RISK_MEDIUM:
            med_cats.extend(c for c in cats if c not in med_cats)
        elif tier == "code":
            code_count += 1

    if high_cats:
        level, cats = RISK_HIGH, tuple(high_cats)
    elif med_cats or code_count >= _MULTI_FILE_THRESHOLD:
        if code_count >= _MULTI_FILE_THRESHOLD and "multi-fichero" not in med_cats:
            med_cats.append("multi-fichero")
        level, cats = RISK_MEDIUM, tuple(med_cats)
    else:
        level, cats = RISK_LOW, ()

    return RiskAssessment(
        level=level,
        categories=cats,
        matched_paths=tuple(high_paths[:10]),
        recommendation=_RISK_RECOMMENDATIONS[level],
        review_docs=tuple(review_docs),
    )


def with_risk_assessment(body: str, assessment: RiskAssessment) -> str:
    """Inserta de forma idempotente el resumen de riesgo y REVIEW.md aplicables en el cuerpo de la PR."""
    if RISK_SECTION_HEADING in body:
        return body
    signals = ", ".join(f"`{c}`" for c in assessment.categories) if assessment.categories else "`sin rutas sensibles`"
    lines = [
        RISK_SECTION_HEADING,
        "",
        f"- **Nivel**: `{assessment.level}` | **Señales**: {signals}",
    ]
    if assessment.matched_paths:
        lines.append("- **Rutas sensibles**: " + ", ".join(f"`{p}`" for p in assessment.matched_paths))
    lines.append(f"- **Recomendación**: {assessment.recommendation}")
    if assessment.review_docs:
        lines.append("- **Contratos `REVIEW.md` aplicables**: " + ", ".join(f"`{d}`" for d in assessment.review_docs))
    section = "\n".join(lines) + "\n"
    if _SECTION_ROLLBACK in body:
        return body.replace(_SECTION_ROLLBACK, section + f"\n{_SECTION_ROLLBACK}", 1)
    return f"{body.rstrip()}\n\n{section}"


def build_plan(root: Path, run: Runner, title: str = "", body: str = "", target: str = "main",
               issue: int = 0, options: PrOptions | None = None) -> Plan:
    opts = options or PrOptions()
    branch = current_branch(root, run)
    valid, _reason = validate_branch_name(branch)
    if not valid:
        raise PhaseError(f"Gobernanza de ramas rechazada para '{branch}' (usa <tipo>/<proyecto>/<nombre>).")
    if not title:
        code, last = run(["git", "log", "-1", "--pretty=format:%s"], root)
        title = last if code == 0 and _TYPED_TITLE.match(last) else ""
    if not title or not _TYPED_TITLE.match(title):
        raise PhaseError("El --title debe cumplir el formato [type]-[projects]: <título>.")
    number = detect_issue(branch, root, issue)
    linear_id = detect_linear_issue(root, opts.linear)
    todo = _todo_path(root)
    completed = bool(todo and todo.is_file() and _COMPLETED.search(todo.read_text(encoding=ENCODING)))
    _, status = run(["git", "status", "--short"], root)
    touched = collect_changed_paths(root, run, target)
    review_docs = find_applicable_review_docs(root, touched)
    risk = classify_pr_risk(touched, review_docs)
    rendered_body = with_epic_ref(with_closes(body or default_body(branch, target), number), opts.epic)
    rendered_body = with_linear_ref(rendered_body, linear_id)
    rendered_body = with_risk_assessment(rendered_body, risk)
    inferred = tuple(infer_pr_labels(title, touched, agent=opts.agent))
    return Plan(branch=branch, target=target, title=title, issue=number, linear=linear_id, epic=opts.epic,
                agent=opts.agent, inferred_labels=inferred, completed_todos=completed,
                body=rendered_body, changes=[line for line in status.splitlines() if line.strip()][:15],
                risk=risk)


def review_lines(plan: Plan) -> list[str]:
    cats = ", ".join(plan.risk.categories) if plan.risk.categories else "estándar"
    lines = [
        "=======================================================",
        "       AVISO DE REVISIÓN MANUAL PREVIA A EJECUCIÓN     ",
        "=======================================================",
        f"Rama origen:  {plan.branch}",
        f"Rama destino: {plan.target}",
        f"Título:       {plan.title}",
        f"Riesgo PR:    {plan.risk.level} ({cats})",
    ]
    if plan.issue:
        lines.append(f"Issue:        #{plan.issue}")
    if plan.linear:
        lines.append(f"Linear:       {plan.linear}")
    if plan.epic:
        lines.append(f"Épica:        #{plan.epic}")
    if plan.inferred_labels:
        lines.append(f"Labels:       {', '.join(plan.inferred_labels)}")
    if plan.completed_todos:
        lines.append("Tareas [x]:   se archivarán antes del commit")
    lines += ["", "Cambios:", *(plan.changes or ["(sin cambios locales)"]), "", "Cuerpo:", plan.body]
    return lines


def declared_checks(root: Path) -> list[list[str]]:
    """``checks`` de docs-map.json: comandos de pre-merge propios del repo (RF-15)."""
    try:
        data = json.loads((root / DOCS_MAP_REL).read_text(encoding=ENCODING))
    except (OSError, ValueError):
        return []
    raw = data.get(CHECKS_KEY) if isinstance(data, dict) else None
    return [shlex.split(str(cmd)) for cmd in raw if str(cmd).strip()] if isinstance(raw, list) else []


def quality_gate(root: Path, run: Runner) -> None:
    commands = [[PY, _script("ci_local.py"), "--repo", str(root), "run"], *declared_checks(root)]
    for argv in commands:
        print(f"[+] {' '.join(argv)}")
        code, _ = run(argv, root)
        if code != 0:
            raise PhaseError(f"El gate de calidad falló en: {' '.join(argv)}")


def prepare_tree(plan: Plan, root: Path, run: Runner) -> None:
    if plan.completed_todos:
        run([PY, _script("archive_todo.py"), "--repo-root", str(root), "--all-completed"], root)
    if plan.branch.startswith("fix/"):
        run([PY, _script("generate_postmortem.py"), "--repo-root", str(root), "--branch", plan.branch, "--register-eval"], root)
    _, dirty = run(["git", "status", "--porcelain"], root)
    if dirty:
        run(["git", "add", "-A"], root)
        code, _ = run(["git", "commit", "-m", plan.title, "-m", plan.body], root)
        if code != 0:
            raise PhaseError("git commit falló (revisa los hooks de pre-commit).")


def _issue_meta_args(plan: Plan, root: Path, run: Runner) -> list[str]:
    meta: dict[str, object] = {}
    if plan.issue > 0:
        code, raw = run(["gh", "issue", "view", str(plan.issue), "--json", "labels,milestone,projectItems"], root)
        try:
            meta = json.loads(raw) if code == 0 else {}
        except ValueError:
            meta = {}
    args: list[str] = []
    seen_labels: set[str] = set()
    for label in meta.get("labels") or []:
        name = str(label.get("name") or "").strip()
        if name and name not in seen_labels:
            seen_labels.add(name)
            args += ["--label", name]
    for name in plan.inferred_labels:
        if name and name not in seen_labels:
            seen_labels.add(name)
            args += ["--label", name]
    milestone = meta.get("milestone") if isinstance(meta.get("milestone"), dict) else {}
    if milestone.get("title"):
        args += ["--milestone", str(milestone["title"])]
    for item in meta.get("projectItems") or []:
        args += ["--project", str(item.get("title"))]
    return args


def _sync_gh_projects(plan: Plan, number: str, status_key: str, root: Path, run: Runner) -> None:
    """Actualiza el estado de la issue/PR en GitHub Projects v2 (fail-open)."""
    try:
        urls: list[str] = []
        if number:
            code, pr_url = run(["gh", "pr", "view", number, "--json", "url", "--jq", ".url"], root)
            if code == 0 and pr_url.startswith("http"):
                urls.append(pr_url.strip())
        if plan.issue > 0:
            code, iss_url = run(["gh", "issue", "view", str(plan.issue), "--json", "url", "--jq", ".url"], root)
            if code == 0 and iss_url.startswith("http"):
                urls.append(iss_url.strip())
        if urls:
            gh_projects_sync.sync_items_status(urls, status_key, root, run=run)
    except Exception as exc:
        print(f"[WARN] Sincronización de GitHub Projects omitida: {exc}", file=sys.stderr)


def publish(plan: Plan, root: Path, run: Runner) -> str:
    """Push y PR (crea la PR si no existe). Devuelve su número."""
    if run(["git", "push", "-u", "origin", "HEAD"], root)[0] != 0:
        raise PhaseError("git push falló.")
    lookup = ["gh", "pr", "list", "--head", plan.branch, "--base", plan.target, "--json", "number", "--jq", ".[0].number"]
    number = run(lookup, root)[1]
    if number:
        _sync_gh_projects(plan, number, "in_review", root, run)
        return number
    base = ["gh", "pr", "create", "--base", plan.target, "--head", plan.branch, "--title", plan.title,
            "--body", plan.body, "--assignee", "@me"]
    if run(base + _issue_meta_args(plan, root, run), root)[0] != 0 and run(base, root)[0] != 0:
        raise PhaseError("gh pr create falló.")
    number = run(lookup, root)[1]
    if not number:
        raise PhaseError("No encuentro la PR recién creada.")
    _sync_gh_projects(plan, number, "in_review", root, run)
    return number


def _post_merge_cleanup(plan: Plan, number: str, root: Path, run: Runner) -> None:
    """Actualiza GitHub Projects, limpia active-issue.json y recicla worktree o vuelve a target."""
    _sync_gh_projects(plan, number, "done", root, run)
    (root / ACTIVE_ISSUE_REL).unlink(missing_ok=True)
    role = run([PY, _script("agent_worktree.py"), "where"], root)[1].strip()
    if role in WORKTREE_ROLES:
        code, _ = run([PY, _script("agent_worktree.py"), "recycle", "--agent", role, "--if-merged", "--wait", "120"], root)
        if code == EXIT_DIRTY_WORKTREE:
            print("[!] El worktree tiene trabajo sin guardar: no se ha reciclado.")
        return
    if run(["git", "checkout", plan.target], root)[0] != 0:
        raise PhaseError(f"No se pudo volver a '{plan.target}': hay cambios locales. La PR ya está fusionada.")
    run(["git", "pull", "origin", plan.target], root)
    run(["git", "branch", "-D", plan.branch], root)


def merge_and_sync(plan: Plan, number: str, root: Path, run: Runner) -> None:
    """Solo con --merge: squash, borrar la rama y dejar el checkout al día."""
    if run(["gh", "pr", "merge", number, "--squash", "--delete-branch"], root)[0] != 0:
        raise PhaseError(f"No se pudo fusionar la PR #{number} (¿checks o revisiones pendientes?).")
    _post_merge_cleanup(plan, number, root, run)


def _run_steward_after_publish(
    args: argparse.Namespace,
    plan: Plan,
    number: str,
    root: Path,
    runners: tuple[Runner, Runner, Callable[[str], str]],
) -> int:
    import pr_steward  # noqa: PLC0415
    import pr_steward_ops  # noqa: PLC0415

    run, gate_run, ask = runners
    auto = workflow_mode.is_auto(root)
    auto_merge = bool(args.merge or (auto and not args.skip_gate))
    overrides: dict[str, object] = {"auto_merge": auto_merge, "base_branch": plan.target}
    if getattr(args, "steward_max_iters", 0) > 0:
        overrides["max_iters"] = args.steward_max_iters
    if getattr(args, "steward_spend_cap", -1.0) >= 0.0:
        overrides["spend_cap_usd"] = args.steward_spend_cap
    cfg = pr_steward_ops.resolve_config(root, overrides=overrides)
    hooks = pr_steward.StewardHooks(run=run, gate_run=gate_run, ask=ask)
    res = pr_steward.run_steward(root, pr_number=int(number), config=cfg, hooks=hooks)
    print(f"[pr-steward] {res.stop_reason} (PR #{number}, mode={res.workflow_mode}): {res.detail}")
    if res.merged:
        _post_merge_cleanup(plan, number, root, run)
        return 0
    if res.exit_code != 0:
        raise PhaseError(f"pr-steward detuvo la PR #{number} ({res.stop_reason}): {res.detail}")
    return 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fase 4: revisión, gate, commit, push y PR (merge según el modo).")
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--title", default="")
    parser.add_argument("--body", default="")
    parser.add_argument("--target", default="main")
    parser.add_argument("--issue", type=int, default=0)
    parser.add_argument("--linear", default="", help="Referencia opcional a issue de Linear (ej. ENG-42).")
    parser.add_argument("--epic", type=int, default=0, help="Número de épica padre para inyectar Refs #N.")
    parser.add_argument("--agent", default="", help="Agente autor (claude|agy|stitch) para label agent:*.")
    parser.add_argument("--review-only", action="store_true")
    parser.add_argument("--yes", action="store_true", help="No pedir confirmación.")
    parser.add_argument("--merge", action="store_true", help="Fusionar la PR (solo si una persona lo pide).")
    parser.add_argument("--skip-gate", action="store_true", help="No ejecutar el gate (ya pasó en pre-push).")
    parser.add_argument("--steward", action="store_true", help="Ejecutar seguimiento post-PR (pr-steward) tras publicar.")
    parser.add_argument("--steward-max-iters", type=int, default=0, help="Tope de iteraciones para --steward.")
    parser.add_argument("--steward-spend-cap", type=float, default=-1.0, help="Tope de gasto USD para --steward.")
    return parser.parse_args(argv)


def run_phase(args: argparse.Namespace, run: Runner = default_runner, gate_run: Runner = passthrough_runner,
              ask: Callable[[str], str] = input) -> int:
    root = args.repo.resolve()
    opts = PrOptions(epic=getattr(args, "epic", 0), agent=getattr(args, "agent", ""),
                     linear=getattr(args, "linear", ""))
    plan = build_plan(root, run, args.title, args.body, args.target, args.issue, options=opts)
    print("\n".join(review_lines(plan)))
    if args.review_only:
        print("[OK] Modo --review-only: revisión completada sin cambios.")
        return 0
    auto = workflow_mode.is_auto(root)
    confirmed = args.yes or auto
    if not confirmed and ask("¿Commit, push y PR? (s/N): ").strip().lower() not in ("s", "y", "si", "sí", "yes"):
        print("[CANCELADO] Operación cancelada por el usuario.")
        return 0
    if not args.skip_gate:
        quality_gate(root, gate_run)
    prepare_tree(plan, root, run)
    number = publish(plan, root, run)
    print(f"[OK] PR #{number} lista para revisión.")
    if getattr(args, "steward", False):
        return _run_steward_after_publish(args, plan, number, root, (run, gate_run, ask))
    auto_merge = auto and not args.skip_gate
    if args.merge or auto_merge:
        merge_and_sync(plan, number, root, run)
        how = " (modo auto, gate en verde)" if auto_merge and not args.merge else ""
        print(f"[OK] PR #{number} fusionada en '{plan.target}'{how}.")
    elif auto:
        print("[i] modo auto sin gate en esta ejecución (--skip-gate): la PR no se fusiona sola.")
    else:
        print(f"[i] Sin auto-merge (modo manual): la PR la fusiona una persona (seguimiento: aecb pr-steward inspect --pr {number}).")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding=ENCODING)
    try:
        return run_phase(parse_args(argv))
    except PhaseError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
