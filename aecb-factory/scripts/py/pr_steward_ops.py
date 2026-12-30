#!/usr/bin/env python3
"""
Núcleo de inspección, límites y estado para la automatización post-PR (pr_steward_ops.py, #248).

Solo Python 3 stdlib. Espejado en ``aecb-cc/scripts/py/`` vía ``sync_harness.py``.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, UTC
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any
from collections.abc import Callable, Mapping, Sequence
from urllib.parse import urlparse

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
import factory_core_bridge as _fcb  # noqa: E402

_fcb.ensure_core_on_path()

import aecb_config  # noqa: E402
import file_lock  # noqa: E402
import instinct_manager  # noqa: E402

ENCODING = "utf-8"
PY = sys.executable or "python"
AGENTS_DIR = ".agents"
STATE_FILE = "pr-steward-state.json"
STATE_LOCK = "pr-steward-state.lock"
STOP_FILE = "pr-steward-stop.json"
STOP_LOCK = "pr-steward-stop.lock"
STEWARD_TAG = "[pr-steward]"

DEFAULT_MAX_ITERS = 3
DEFAULT_MAX_MINUTES = 15.0
DEFAULT_SPEND_CAP_USD = 0.0
DEFAULT_TOKEN_CAP = 0
DEFAULT_STEP_TIMEOUT_S = 120.0

STATE_CHECK_PASS = "PASS"
STATE_CHECK_FAIL = "FAIL"
STATE_CHECK_PENDING = "PENDING"
STATE_CHECK_SKIP = "SKIP"

K_MAX_ITERS = "max_iters"
K_MAX_MINUTES = "max_minutes"
K_SPEND_CAP = "spend_cap_usd"
K_TOKEN_CAP = "token_cap"
K_STEP_TIMEOUT = "step_timeout_s"
K_AUTO_REBASE = "auto_rebase"
_STATE_CHANGES_REQ = "CHANGES_REQUESTED"
_K_IN_REPLY_TO = "in_reply_to_id"
_K_AUTO_MERGE_ALLOWED = "autoMergeAllowed"

_FAIL_STATES = frozenset({"FAILURE", "ERROR", "TIMED_OUT", "ACTION_REQUIRED", "CANCELLED", "STARTUP_FAILURE", "FAIL"})
_PENDING_STATES = frozenset({"PENDING", "QUEUED", "IN_PROGRESS", "WAITING", "EXPECTED", "REQUESTED"})
_SKIP_STATES = frozenset({"SKIPPED", "NEUTRAL"})

_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]+")
_GH_TOKEN_RE = re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}\b")
_PR_VIEW_FIELDS = (
    "number,url,title,state,headRefName,baseRefName,mergeable,"
    "mergeStateStatus,reviewDecision,statusCheckRollup,comments,reviews"
)

Runner = Callable[[Sequence[str], Path], tuple[int, str]]


class StewardError(Exception):
    """Error controlado durante la inspección o ejecución post-PR."""


@dataclass(frozen=True)
class StewardConfig:
    max_iters: int = DEFAULT_MAX_ITERS
    max_minutes: float = DEFAULT_MAX_MINUTES
    spend_cap_usd: float = DEFAULT_SPEND_CAP_USD
    token_cap: int = DEFAULT_TOKEN_CAP
    step_timeout_s: float = DEFAULT_STEP_TIMEOUT_S
    fast_ci: bool = False
    auto_rebase: bool = True
    auto_merge: bool = False
    fix_cmd: tuple[str, ...] = ()
    base_branch: str = ""
    poll_interval_s: float = 0.0
    step_cost_usd: float = 0.0


@dataclass(frozen=True)
class InspectOptions:
    gate_run: Runner | None = None
    fast_ci: bool = False
    skip_local_ci: bool = False
    base_override: str = ""


@dataclass(frozen=True)
class CheckItem:
    name: str
    state: str
    detail: str = ""


@dataclass(frozen=True)
class ReviewComment:
    author: str
    path: str
    line: int
    body: str
    source: str = "comment"


@dataclass(frozen=True)
class PrInspection:
    pr_number: int
    url: str
    title: str
    state: str
    head_branch: str
    base_branch: str
    mergeable: str
    merge_state: str
    review_decision: str
    remote_checks: tuple[CheckItem, ...]
    local_ci_ok: bool
    local_ci_summary: str
    has_rebase_conflict: bool
    behind_base: bool
    pending_comments: tuple[ReviewComment, ...]
    recommendations: tuple[str, ...]
    auto_merge_allowed: bool = False

    @property
    def failing_remote_checks(self) -> tuple[CheckItem, ...]:
        return tuple(c for c in self.remote_checks if c.state == STATE_CHECK_FAIL)

    @property
    def pending_remote_checks(self) -> tuple[CheckItem, ...]:
        return tuple(c for c in self.remote_checks if c.state == STATE_CHECK_PENDING)

    @property
    def passing_remote_checks(self) -> tuple[CheckItem, ...]:
        return tuple(c for c in self.remote_checks if c.state == STATE_CHECK_PASS)

    @property
    def is_green(self) -> bool:
        return (
            self.state.upper() == "OPEN"
            and self.local_ci_ok
            and not self.has_rebase_conflict
            and bool(self.passing_remote_checks)
            and not self.failing_remote_checks
            and not self.pending_remote_checks
            and self.review_decision.upper() != _STATE_CHANGES_REQ
            and not self.pending_comments
        )

    @property
    def can_queue_auto_merge(self) -> bool:
        return (
            self.state.upper() == "OPEN"
            and self.auto_merge_allowed
            and self.local_ci_ok
            and not self.has_rebase_conflict
            and not self.failing_remote_checks
            and bool(self.pending_remote_checks)
            and self.review_decision.upper() != _STATE_CHANGES_REQ
            and not self.pending_comments
        )

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["failing_remote_checks"] = [asdict(c) for c in self.failing_remote_checks]
        data["pending_remote_checks"] = [asdict(c) for c in self.pending_remote_checks]
        data["is_green"] = self.is_green
        data["can_queue_auto_merge"] = self.can_queue_auto_merge
        return data


@dataclass(frozen=True)
class IterationRecord:
    iteration: int
    actions: tuple[str, ...]
    local_ci_ok: bool
    remote_failing: int
    remote_pending: int
    has_conflict: bool
    pending_comments: int
    cost_usd: float
    tokens_used: int
    note: str = ""


@dataclass(frozen=True)
class StewardResult:
    stop_reason: str
    pr_number: int
    workflow_mode: str
    iterations_run: int
    spent_usd: float
    tokens_used: int
    merged: bool
    inspection: PrInspection | None
    history: tuple[IterationRecord, ...]
    detail: str
    exit_code: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "stop_reason": self.stop_reason,
            "pr_number": self.pr_number,
            "workflow_mode": self.workflow_mode,
            "iterations_run": self.iterations_run,
            "spent_usd": self.spent_usd,
            "tokens_used": self.tokens_used,
            "merged": self.merged,
            "inspection": self.inspection.to_dict() if self.inspection else None,
            "history": [asdict(item) for item in self.history],
            "detail": self.detail,
            "exit_code": self.exit_code,
        }


def default_runner(argv: Sequence[str], cwd: Path) -> tuple[int, str]:
    """Ejecuta un comando sin shell=True y devuelve (código, stdout|stderr)."""
    try:
        proc = subprocess.run(  # noqa: S603
            list(argv), cwd=str(cwd), capture_output=True, text=True,
            encoding=ENCODING, errors="replace", check=False,
        )
    except OSError as exc:
        return 127, str(exc)
    out = (proc.stdout or "").strip()
    return proc.returncode, out or (proc.stderr or "").strip()


def sanitize_comment_text(raw: str, limit: int = 240) -> str:
    """Limpia caracteres de control y redacta secretos de comentarios externos."""
    collapsed = _CONTROL_RE.sub(" ", raw or "").strip()
    redacted, _ = instinct_manager.redact_secrets(collapsed)
    clean = _GH_TOKEN_RE.sub("[REDACTED_TOKEN]", redacted)
    return clean if len(clean) <= limit else clean[: max(1, limit - 3)].rstrip() + "..."


def _num_val(raw: Any) -> float | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _strict_cap(cfg: aecb_config.Config, key: str, default: float, minimum: float) -> float:
    """Resuelve un tope numérico; entre proyecto y entorno prevalece el más estricto (> 0)."""
    entries = cfg.values(f"pr_steward.{key}")
    var_vals = [_num_val(v) for v, layer in entries if layer == aecb_config.LAYER_VAR]
    if var_vals and var_vals[0] is not None and var_vals[0] >= minimum:
        return var_vals[0]
    scoped = [
        num for num in (_num_val(v) for v, layer in entries if layer != aecb_config.LAYER_VAR)
        if num is not None and num >= minimum
    ]
    if not scoped:
        return default
    positives = [n for n in scoped if n > 0]
    return min(positives) if positives else 0.0


def _bool_setting(cfg: aecb_config.Config, key: str, default: bool) -> bool:
    entries = cfg.values(f"pr_steward.{key}")
    if not entries:
        return default
    for val, layer in entries:
        if layer == aecb_config.LAYER_VAR:
            return str(val).strip().lower() in ("1", "true", "yes", "si", "sí")
    return all(bool(v) if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "yes") for v, _ in entries)


def resolve_config(
    root: Path,
    overrides: Mapping[str, Any] | None = None,
    environ: Mapping[str, str] | None = None,
) -> StewardConfig:
    """Carga límites y opciones desde `.governance/aecb.json`, `env.json` y `AECB_PR_STEWARD_*`."""
    try:
        cfg = aecb_config.load(start=root, environ=environ)
    except (aecb_config.ConfigError, OSError, ValueError):
        return StewardConfig()
    ov = dict(overrides or {})
    return StewardConfig(
        max_iters=max(1, int(ov[K_MAX_ITERS])) if ov.get(K_MAX_ITERS) is not None else int(_strict_cap(cfg, K_MAX_ITERS, float(DEFAULT_MAX_ITERS), 1.0)),
        max_minutes=max(0.1, float(ov[K_MAX_MINUTES])) if ov.get(K_MAX_MINUTES) is not None else _strict_cap(cfg, K_MAX_MINUTES, DEFAULT_MAX_MINUTES, 0.1),
        spend_cap_usd=max(0.0, float(ov[K_SPEND_CAP])) if ov.get(K_SPEND_CAP) is not None else _strict_cap(cfg, K_SPEND_CAP, DEFAULT_SPEND_CAP_USD, 0.0),
        token_cap=max(0, int(ov[K_TOKEN_CAP])) if ov.get(K_TOKEN_CAP) is not None else int(_strict_cap(cfg, K_TOKEN_CAP, float(DEFAULT_TOKEN_CAP), 0.0)),
        step_timeout_s=max(1.0, float(ov[K_STEP_TIMEOUT])) if ov.get(K_STEP_TIMEOUT) is not None else _strict_cap(cfg, K_STEP_TIMEOUT, DEFAULT_STEP_TIMEOUT_S, 1.0),
        fast_ci=bool(ov.get("fast_ci", False)),
        auto_rebase=bool(ov[K_AUTO_REBASE]) if K_AUTO_REBASE in ov else _bool_setting(cfg, K_AUTO_REBASE, True),
        auto_merge=bool(ov.get("auto_merge", False)),
        fix_cmd=tuple(ov.get("fix_cmd") or ()),
        base_branch=str(ov.get("base_branch") or ""),
        poll_interval_s=max(0.0, float(ov.get("poll_interval_s", 0.0))),
        step_cost_usd=max(0.0, float(ov.get("step_cost_usd", 0.0))),
    )


def _normalize_check_state(bucket: str, state: str, status: str) -> str:
    b = bucket.strip().lower()
    upper = (state or status or "").strip().upper()
    if b in ("fail", "cancel") or upper in _FAIL_STATES:
        return STATE_CHECK_FAIL
    if b == "pending" or upper in _PENDING_STATES:
        return STATE_CHECK_PENDING
    if b == "skipping" or upper in _SKIP_STATES:
        return STATE_CHECK_SKIP
    return STATE_CHECK_PASS


def _parse_json_list(raw: str) -> list[dict[str, Any]]:
    text = (raw or "").strip()
    if not text.startswith("["):
        return []
    try:
        parsed = json.loads(text)
        return [item for item in parsed if isinstance(item, dict)] if isinstance(parsed, list) else []
    except ValueError:
        return []


def parse_checks(checks_raw: str, rollup: Sequence[Mapping[str, Any]] = ()) -> tuple[CheckItem, ...]:
    """Normaliza checks de `gh pr checks --json` con respaldo en `statusCheckRollup`."""
    items: list[CheckItem] = [
        CheckItem(
            name=str(row.get("name") or row.get("context") or "check"),
            state=_normalize_check_state(str(row.get("bucket") or ""), str(row.get("state") or ""), str(row.get("status") or "")),
            detail=sanitize_comment_text(str(row.get("description") or ""), 120),
        )
        for row in _parse_json_list(checks_raw)
    ]
    if items:
        return tuple(items)
    return tuple(
        CheckItem(
            name=str(row.get("name") or row.get("context") or "check"),
            state=_normalize_check_state("", str(row.get("conclusion") or row.get("state") or ""), str(row.get("status") or "")),
        )
        for row in rollup if isinstance(row, Mapping)
    )


def _author_name(item: Mapping[str, Any]) -> str:
    for key in ("author", "user"):
        obj = item.get(key)
        if isinstance(obj, Mapping) and obj.get("login"):
            return str(obj["login"])
    return "reviewer"


def _collect_review_requests(reviews: Sequence[Any]) -> list[ReviewComment]:
    latest: dict[str, tuple[str, str]] = {}
    for rev in reviews:
        if not isinstance(rev, Mapping):
            continue
        state = str(rev.get("state") or "").upper()
        if state in ("APPROVED", _STATE_CHANGES_REQ, "DISMISSED"):
            latest[_author_name(rev)] = (state, str(rev.get("body") or ""))
    return [
        ReviewComment(author, "", 0, sanitize_comment_text(body or "Changes requested"), "review")
        for author, (state, body) in latest.items() if state == _STATE_CHANGES_REQ
    ]


def _collect_inline_comments(inline_comments: Sequence[Mapping[str, Any]]) -> list[ReviewComment]:
    replied = {int(c[_K_IN_REPLY_TO]) for c in inline_comments if isinstance(c, Mapping) and c.get(_K_IN_REPLY_TO)}
    found: list[ReviewComment] = []
    for item in inline_comments:
        if not isinstance(item, Mapping) or item.get(_K_IN_REPLY_TO):
            continue
        cid = item.get("id")
        if cid is not None and int(cid) in replied:
            continue
        found.append(ReviewComment(
            _author_name(item), str(item.get("path") or ""),
            int(item.get("line") or item.get("original_line") or 0),
            sanitize_comment_text(str(item.get("body") or "")), "thread",
        ))
    return found


def _collect_pr_comments(comments: Sequence[Any]) -> list[ReviewComment]:
    found: list[ReviewComment] = []
    for item in comments:
        if not isinstance(item, Mapping):
            continue
        body = sanitize_comment_text(str(item.get("body") or ""))
        if body and not body.startswith(STEWARD_TAG):
            found.append(ReviewComment(_author_name(item), "", 0, body, "comment"))
    return found


def parse_pending_comments(
    view_data: Mapping[str, Any],
    inline_comments: Sequence[Mapping[str, Any]] = (),
) -> tuple[ReviewComment, ...]:
    """Extrae revisiones `CHANGES_REQUESTED`, comentarios inline sin responder y comentarios recientes."""
    found = _collect_review_requests(view_data.get("reviews") or ())
    found.extend(_collect_inline_comments(inline_comments))
    found.extend(_collect_pr_comments(view_data.get("comments") or ()))
    return tuple(found)


def _repo_slug_from_url(url: str) -> str:
    parts = [p for p in urlparse(url or "").path.split("/") if p]
    return f"{parts[0]}/{parts[1]}" if len(parts) >= 4 and parts[2] == "pull" else ""


def _check_git_rebase(root: Path, base_branch: str, run: Runner) -> tuple[bool, bool]:
    if run(["git", "fetch", "origin", base_branch], root)[0] != 0:
        return False, False
    c_rev, rev_out = run(["git", "rev-list", "--left-right", "--count", f"origin/{base_branch}...HEAD"], root)
    behind = bool(c_rev == 0 and rev_out and rev_out.split()[0].isdigit() and int(rev_out.split()[0]) > 0)
    c_tree, _ = run(["git", "merge-tree", "--write-tree", "HEAD", f"origin/{base_branch}"], root)
    return behind, c_tree == 1


def _fetch_pr_view(root: Path, pr_number: int, run: Runner) -> dict[str, Any]:
    view_cmd = ["gh", "pr", "view", *([str(pr_number)] if pr_number > 0 else []), "--json", _PR_VIEW_FIELDS]
    code, raw_view = run(view_cmd, root)
    if code != 0:
        raise StewardError(f"No se pudo consultar la PR con gh: {sanitize_comment_text(raw_view, 160)}")
    try:
        data = json.loads(raw_view)
    except ValueError as exc:
        raise StewardError(f"Respuesta inválida de gh pr view: {exc}") from exc
    if not isinstance(data, dict):
        raise StewardError("Respuesta inesperada de gh pr view.")
    return data


def _run_local_ci(root: Path, opts: InspectOptions, run: Runner) -> tuple[bool, str]:
    if opts.skip_local_ci:
        return True, "omitido"
    local = root / "scripts" / "py" / "ci_local.py"
    script = str(local if local.is_file() else _HERE / "ci_local.py")
    ci_runner = opts.gate_run or run
    ci_cmd = [PY, script, "--repo", str(root), "run", *(["--fast"] if opts.fast_ci else [])]
    ci_rc, ci_out = ci_runner(ci_cmd, root)
    return ci_rc == 0, ("OK" if ci_rc == 0 else sanitize_comment_text(ci_out or f"ci_local exit {ci_rc}", 160))


def _fetch_auto_merge_allowed(root: Path, slug: str, view_data: Mapping[str, Any], run: Runner) -> bool:
    if _K_AUTO_MERGE_ALLOWED in view_data:
        return bool(view_data.get(_K_AUTO_MERGE_ALLOWED))
    cmd = ["gh", "repo", "view", *([slug] if slug else []), "--json", _K_AUTO_MERGE_ALLOWED]
    rc, raw = run(cmd, root)
    if rc != 0 or not raw.strip().startswith("{"):
        return False
    try:
        parsed = json.loads(raw)
        return bool(parsed.get(_K_AUTO_MERGE_ALLOWED)) if isinstance(parsed, dict) else False
    except ValueError:
        return False


def _build_recommendations(
    info_flags: tuple[bool, Sequence[CheckItem], Sequence[CheckItem], Sequence[CheckItem], bool, bool, Sequence[ReviewComment]],
) -> tuple[str, ...]:
    local_ok, all_remote, failing, pending, conflict, behind, comments = info_flags
    recs: list[str] = []
    if conflict:
        recs.append("Resolver conflictos de rebase frente a la rama base (git fetch && git rebase).")
    elif behind:
        recs.append("Actualizar rama con rebase limpio sobre origin/<base>.")
    if not local_ok:
        recs.append("Corregir fallos reportados por ci_local.py antes de volver a publicar.")
    if not all_remote:
        recs.append("Esperar al menos un check remoto en verde (fail-closed: sin checks remotos).")
    if failing:
        recs.append("Corregir checks remotos en rojo: " + ", ".join(c.name for c in failing[:5]))
    if pending:
        recs.append("Esperar checks remotos pendientes: " + ", ".join(c.name for c in pending[:5]))
    if comments:
        recs.append(f"Atender {len(comments)} comentario(s)/revisión(es) pendiente(s) en la PR.")
    return tuple(recs)


def inspect_pr(
    root: Path, pr_number: int = 0, run: Runner | None = None, options: InspectOptions | None = None,
) -> PrInspection:
    """Inspecciona PR abierta (`gh pr view/checks`), `ci_local.py`, rebase y comentarios pendientes."""
    active_run = run or default_runner
    opts = options or InspectOptions()
    view_data = _fetch_pr_view(root, pr_number, active_run)
    number = int(view_data.get("number") or pr_number or 0)
    url = str(view_data.get("url") or "")
    base_branch = opts.base_override or str(view_data.get("baseRefName") or "main")

    _, raw_checks = active_run(["gh", "pr", "checks", str(number), "--json", "name,state,bucket,description"], root)
    remote_checks = parse_checks(raw_checks, view_data.get("statusCheckRollup") or ())
    slug = _repo_slug_from_url(url)
    auto_merge_allowed = _fetch_auto_merge_allowed(root, slug, view_data, active_run)
    api_target = f"repos/{slug}/pulls/{number}/comments" if slug else f"repos/:owner/:repo/pulls/{number}/comments"
    c_api, raw_inline = active_run(["gh", "api", api_target], root)
    pending_comments = parse_pending_comments(view_data, _parse_json_list(raw_inline) if c_api == 0 else [])

    behind_git, conflict_git = _check_git_rebase(root, base_branch, active_run)
    mergeable = str(view_data.get("mergeable") or "UNKNOWN").upper()
    merge_state = str(view_data.get("mergeStateStatus") or "UNKNOWN").upper()
    has_conflict = conflict_git or mergeable == "CONFLICTING" or merge_state == "DIRTY"
    behind_base = behind_git or merge_state == "BEHIND"

    local_ok, local_summary = _run_local_ci(root, opts, active_run)
    failing = [c for c in remote_checks if c.state == STATE_CHECK_FAIL]
    pending = [c for c in remote_checks if c.state == STATE_CHECK_PENDING]
    recs = _build_recommendations((local_ok, remote_checks, failing, pending, has_conflict, behind_base, pending_comments))
    return PrInspection(
        pr_number=number, url=url, title=sanitize_comment_text(str(view_data.get("title") or ""), 160),
        state=str(view_data.get("state") or "OPEN").upper(), head_branch=str(view_data.get("headRefName") or ""),
        base_branch=base_branch, mergeable=mergeable, merge_state=merge_state,
        review_decision=str(view_data.get("reviewDecision") or ""), remote_checks=remote_checks,
        local_ci_ok=local_ok, local_ci_summary=local_summary, has_rebase_conflict=has_conflict,
        behind_base=behind_base, pending_comments=pending_comments, recommendations=recs,
        auto_merge_allowed=auto_merge_allowed,
    )


def _agents_path(root: Path, filename: str) -> Path:
    return Path(root).resolve() / AGENTS_DIR / filename


def stop_signal_path(root: Path, pr_number: int = 0) -> Path:
    return _agents_path(root, f"pr-steward-stop-{pr_number}.json" if pr_number > 0 else STOP_FILE)


def write_stop_signal(root: Path, pr_number: int = 0, reason: str = "Parada segura solicitada") -> Path:
    target = stop_signal_path(root, pr_number)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "stopped": True, "pr": pr_number,
        "reason": sanitize_comment_text(reason, 200) or "Parada segura solicitada",
        "requested_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    with file_lock.file_lock(_agents_path(root, STOP_LOCK)):
        file_lock.write_atomic(target, json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding=ENCODING)
    return target


def is_stop_requested(root: Path, pr_number: int = 0) -> tuple[bool, str]:
    candidates = [stop_signal_path(root, pr_number), stop_signal_path(root, 0)] if pr_number > 0 else [stop_signal_path(root, 0)]
    for path in candidates:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding=ENCODING))
        except (OSError, ValueError):
            return True, "Señal de parada segura activa."
        if isinstance(data, dict) and data.get("stopped", True):
            return True, str(data.get("reason") or "Parada segura solicitada.")
    return False, ""


def clear_stop_signal(root: Path, pr_number: int = 0) -> bool:
    removed = False
    targets = [stop_signal_path(root, 0)] + ([stop_signal_path(root, pr_number)] if pr_number > 0 else [])
    with file_lock.file_lock(_agents_path(root, STOP_LOCK)):
        for path in targets:
            if path.is_file():
                path.unlink()
                removed = True
    return removed


def save_state(root: Path, payload: Mapping[str, Any]) -> Path:
    target = _agents_path(root, STATE_FILE)
    target.parent.mkdir(parents=True, exist_ok=True)
    with file_lock.file_lock(_agents_path(root, STATE_LOCK)):
        file_lock.write_atomic(target, json.dumps(dict(payload), indent=2, ensure_ascii=False) + "\n", encoding=ENCODING)
    return target


def load_state(root: Path) -> dict[str, Any]:
    target = _agents_path(root, STATE_FILE)
    if not target.is_file():
        return {}
    try:
        data = json.loads(target.read_text(encoding=ENCODING))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}
