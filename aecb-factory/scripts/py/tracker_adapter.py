#!/usr/bin/env python3
"""
Adaptador y guardas $0 para abstracción de tracker (github | linear | dual).

Solo Python 3.12+ stdlib. Sin llamadas de red obligatorias ni dependencias externas.
- ``github`` es el proveedor por defecto (retrocompatible al 100 % con ``gh``).
- ``linear`` y ``dual`` aplican guardas del plan gratuito (250 issues activas, 2 equipos)
  y persisten cursores incrementales en ``.agents/bookmarks.json`` vía ``bookmarks.py``.
Se espeja en ``aecb-cc/scripts/py/`` mediante ``sync_harness.py``.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any
from collections.abc import Mapping, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
import factory_core_bridge as _fcb  # noqa: E402

_fcb.ensure_core_on_path()

import aecb_config  # noqa: E402
import bookmarks  # noqa: E402

ENCODING = "utf-8"
DEFAULT_PROVIDER = "github"
PROVIDER_LINEAR = "linear"
PROVIDER_DUAL = "dual"
VALID_PROVIDERS: tuple[str, ...] = (DEFAULT_PROVIDER, PROVIDER_LINEAR, PROVIDER_DUAL)
COST_FREE = "free"
LINEAR_FREE_ISSUE_CAP = 250
LINEAR_FREE_TEAM_CAP = 2
DEFAULT_WARN_THRESHOLD = 200
LINEAR_ID_RE = re.compile(r"^[A-Z][A-Z0-9]{1,9}-[1-9]\d*$")
STATUS_OK = "ok"
STATUS_WARN = "warn"
STATUS_BLOCKED = "blocked"


@dataclass(frozen=True)
class TrackerConfig:
    """Configuración efectiva e inmutable del puerto tracker."""

    provider: str = DEFAULT_PROVIDER
    cost: str = COST_FREE
    linear_team_key: str = ""
    linear_issue_cap: int = LINEAR_FREE_ISSUE_CAP
    linear_warn_at: int = DEFAULT_WARN_THRESHOLD
    linear_team_cap: int = LINEAR_FREE_TEAM_CAP
    linear_auto_archive_done: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class QuotaStatus:
    """Evaluación determinista de cuota gratuita de Linear."""

    status: str
    allowed: bool
    active_issues: int
    warn_at: int
    hard_cap: int
    message: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _positive_int(raw: Any, default: int) -> int:
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return default
    return val if val > 0 else default


def _as_bool(raw: Any, default: bool) -> bool:
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        low = raw.strip().lower()
        if low in ("true", "1", "yes", "si", "sí"):
            return True
        if low in ("false", "0", "no"):
            return False
    return default


def resolve_tracker_config(
    repo_root: Path,
    environ: Mapping[str, str] | None = None,
) -> TrackerConfig:
    """Resuelve configuración efectiva de tracker desde las 3 capas de ``aecb_config``."""
    cfg = aecb_config.load(repo_root, environ)
    raw_provider = str(cfg.get("tracker.provider", DEFAULT_PROVIDER) or DEFAULT_PROVIDER).strip().lower()
    if raw_provider not in VALID_PROVIDERS:
        raise ValueError(
            f"tracker.provider inválido '{raw_provider}' (usa: {', '.join(VALID_PROVIDERS)})."
        )
    raw_cost = str(cfg.get("tracker.cost", COST_FREE) or COST_FREE).strip().lower()
    team_key = str(cfg.get("tracker.linear.team_key", "") or "").strip().upper()
    issue_cap = _positive_int(cfg.get("tracker.linear.issue_cap_hard", LINEAR_FREE_ISSUE_CAP), LINEAR_FREE_ISSUE_CAP)
    warn_at = _positive_int(cfg.get("tracker.linear.issue_cap_warn", DEFAULT_WARN_THRESHOLD), DEFAULT_WARN_THRESHOLD)
    if warn_at > issue_cap:
        warn_at = issue_cap
    team_cap = _positive_int(cfg.get("tracker.linear.team_cap", LINEAR_FREE_TEAM_CAP), LINEAR_FREE_TEAM_CAP)
    auto_archive = _as_bool(cfg.get("tracker.linear.auto_archive_done", True), True)
    return TrackerConfig(
        provider=raw_provider,
        cost=raw_cost,
        linear_team_key=team_key,
        linear_issue_cap=issue_cap,
        linear_warn_at=warn_at,
        linear_team_cap=team_cap,
        linear_auto_archive_done=auto_archive,
    )


def validate_linear_id(raw: str) -> str:
    """Valida un identificador de issue de Linear (ej. ``ENG-42``)."""
    cleaned = str(raw or "").strip()
    if not LINEAR_ID_RE.match(cleaned):
        raise ValueError(
            f"Identificador de Linear inválido '{raw}' (formato esperado: TEAM-123, ej. ENG-42)."
        )
    return cleaned


def evaluate_linear_quota(
    active_issues: int,
    warn_at: int = DEFAULT_WARN_THRESHOLD,
    hard_cap: int = LINEAR_FREE_ISSUE_CAP,
) -> QuotaStatus:
    """Evalúa uso de issues activas frente al límite gratuito de Linear."""
    count = max(0, int(active_issues))
    if count >= hard_cap:
        msg = (
            f"Cuota gratuita de Linear agotada ({count}/{hard_cap} issues activas); "
            "archiva tareas cerradas antes de crear nuevas."
        )
        return QuotaStatus(STATUS_BLOCKED, False, count, warn_at, hard_cap, msg)
    if count >= warn_at:
        msg = (
            f"Aviso de cuota gratuita de Linear ({count}/{hard_cap} issues activas, "
            f"umbral {warn_at}); activa auto-archivo al fusionar PR."
        )
        return QuotaStatus(STATUS_WARN, True, count, warn_at, hard_cap, msg)
    msg = f"Cuota gratuita de Linear saludable ({count}/{hard_cap} issues activas)."
    return QuotaStatus(STATUS_OK, True, count, warn_at, hard_cap, msg)


def can_create_linear_issue(active_issues: int, cfg: TrackerConfig) -> tuple[bool, str]:
    """Devuelve ``(permitido, motivo)`` antes de crear una issue en Linear."""
    status = evaluate_linear_quota(
        active_issues,
        warn_at=cfg.linear_warn_at,
        hard_cap=cfg.linear_issue_cap,
    )
    return status.allowed, status.message


def record_linear_sync_cursor(
    repo_root: Path,
    seen_items: Sequence[Mapping[str, Any]],
) -> bookmarks.AdvanceResult:
    """Registra cursor idempotente de sincronización incremental de Linear en bookmarks."""
    tokens = sorted({
        f"{str(item.get('id') or '').strip()}:{str(item.get('updatedAt') or '').strip()}"
        for item in seen_items
        if str(item.get("id") or "").strip()
    })
    digest = hashlib.sha256("\n".join(tokens).encode(ENCODING)).hexdigest()[:16]
    cursor = f"count:{len(tokens)}:{digest}"
    return bookmarks.advance_bookmark(
        repo_root,
        bookmarks.SOURCE_TRACKER_LINEAR,
        cursor,
        seen_ids=tokens,
        metadata={"count": len(tokens), "source": PROVIDER_LINEAR},
    )


def format_pr_tracker_refs(
    gh_issue: int = 0,
    linear_id: str = "",
    provider: str = DEFAULT_PROVIDER,
) -> list[str]:
    """Devuelve las líneas de referencia para ``## 2. Issues`` según el proveedor."""
    eff_provider = str(provider or DEFAULT_PROVIDER).strip().lower()
    if eff_provider not in VALID_PROVIDERS:
        raise ValueError(f"Proveedor inválido '{provider}'.")
    refs: list[str] = []
    if eff_provider in (DEFAULT_PROVIDER, PROVIDER_DUAL) and gh_issue > 0:
        refs.append(f"- Closes #{gh_issue}")
    if eff_provider in (PROVIDER_LINEAR, PROVIDER_DUAL) and linear_id.strip():
        refs.append(f"- Linear: {validate_linear_id(linear_id)}")
    return refs


def _emit(payload: Mapping[str, Any], as_json: bool, line: str) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(line)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Adaptador y guardas $0 de tracker (github | linear | dual).")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_status = sub.add_parser("status", help="Muestra la configuración efectiva del tracker.")
    p_status.add_argument("--repo", type=Path, default=Path.cwd())
    p_status.add_argument("--json", action="store_true")

    p_quota = sub.add_parser("check-quota", help="Evalúa la cuota gratuita de issues activas de Linear.")
    p_quota.add_argument("--active", type=int, required=True)
    p_quota.add_argument("--repo", type=Path, default=Path.cwd())
    p_quota.add_argument("--json", action="store_true")

    p_val = sub.add_parser("validate-id", help="Valida un identificador de issue de Linear (ej. ENG-42).")
    p_val.add_argument("linear_id")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "status":
            cfg = resolve_tracker_config(args.repo.resolve())
            line = (
                f"[tracker] provider={cfg.provider} cost={cfg.cost} "
                f"linear_cap={cfg.linear_warn_at}/{cfg.linear_issue_cap}"
            )
            _emit(cfg.to_dict(), args.json, line)
            return 0
        if args.cmd == "check-quota":
            cfg = resolve_tracker_config(args.repo.resolve())
            status = evaluate_linear_quota(
                args.active,
                warn_at=cfg.linear_warn_at,
                hard_cap=cfg.linear_issue_cap,
            )
            _emit(status.to_dict(), args.json, f"[tracker:{status.status}] {status.message}")
            return 0 if status.allowed else 1
        valid = validate_linear_id(args.linear_id)
        print(f"[PASS] {valid}")
        return 0
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
