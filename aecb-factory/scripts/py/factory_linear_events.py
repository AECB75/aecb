#!/usr/bin/env python3
"""Traductor determinista de eventos de la fábrica a operaciones Linear (aecb-factory, $0 stdlib).

No hace red: produce ``LinearOp`` idempotentes que el agente ejecuta vía MCP oficial o que
``factory_linear_client.py`` aplica bajo opt-in explícito. Todo texto saliente se sanea y redacta.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
import sys
from typing import Any

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import factory_core_bridge as bridge  # noqa: E402
import factory_deploy_gate as gate  # noqa: E402
import factory_linear_config as lcfg  # noqa: E402
import factory_linear_outbox as lob  # noqa: E402

QuotaFn = Callable[[int], tuple[bool, str]]
HEALTH_ON = "onTrack"
HEALTH_RISK = "atRisk"
HEALTH_OFF = "offTrack"
LBL_CI_FAILED = "ci-failed"
LBL_DEPLOY_BLOCKED = "deploy-blocked"
LBL_LLM_AUDIT = "llm-audit"
_MARKER = "<!-- aecb-factory:{event}:{key} -->"
_FAILED_REQUIRED = "failed_required"
_KEY_RESULTS = "results"


@dataclass(frozen=True)
class EventContext:
    """Datos verificables del evento (nunca contenido libre de terceros sin sanear)."""

    sha: str = ""
    pr_url: str = ""
    ci_url: str = ""
    environment: str = ""
    tag: str = ""
    url: str = ""
    gate_report: Mapping[str, Any] | None = None
    audit_report: Mapping[str, Any] | None = None
    active_issues: int | None = None


@dataclass
class PlanResult:
    ops: list[lob.LinearOp] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _clean(text: str, max_len: int = 240) -> str:
    redacted, _ = bridge.redact_sensitive(text or "")
    return bridge.sanitize_text(redacted, max_len)


def _safe_url(raw: str) -> str:
    if not raw:
        return ""
    try:
        return gate.validate_url(raw)
    except ValueError:
        return ""


def _short(sha: str) -> str:
    return _clean(sha, 12)[:12]


def _facts(ctx: EventContext) -> list[str]:
    facts: list[str] = []
    pairs = (("Commit", f"`{_short(ctx.sha)}`" if ctx.sha else ""), ("Entorno", _clean(ctx.environment, 40)),
             ("Tag", f"`{_clean(ctx.tag, 40)}`" if ctx.tag else ""), ("PR", _safe_url(ctx.pr_url)),
             ("CI", _safe_url(ctx.ci_url)), ("URL", _safe_url(ctx.url)))
    for label, value in pairs:
        if value:
            facts.append(f"- **{label}**: {value}")
    return facts


def _gate_details(report: Mapping[str, Any] | None) -> list[str]:
    if not report:
        return []
    failed = [r for r in report.get(_KEY_RESULTS, []) if isinstance(r, Mapping) and not r.get("ok")]
    if not failed:
        return []
    lines = [f"+++ Tarjetas en fallo ({len(failed)})"]
    for item in failed[:20]:
        req = "obligatoria" if item.get("required", True) else "opcional"
        lines.append(f"- `{_clean(str(item.get('card_id', 'card')), 60)}` ({req}): {_clean(str(item.get('reason', '')), 160)}")
    lines.append("+++")
    return lines


def _audit_details(report: Mapping[str, Any] | None) -> list[str]:
    if not report:
        return []
    rules = Counter(_clean(str(f.get("rule", "?")), 40) for f in report.get("findings", []) if isinstance(f, Mapping))
    if not rules:
        return []
    lines = ["+++ Hallazgos de auditoría LLM (solo recuento, contenido untrusted no publicado)"]
    lines.extend(f"- `{rule}`: {count}" for rule, count in sorted(rules.items()))
    lines.append("+++")
    return lines


_TITLES = {
    lcfg.EV_BRANCH: "Rama de trabajo creada", lcfg.EV_PR_OPENED: "PR abierta",
    lcfg.EV_PR_MERGED: "PR fusionada", lcfg.EV_CI_FAILED: "CI local en rojo",
    lcfg.EV_CI_PASSED: "CI local en verde", lcfg.EV_PROMOTED: "Promoción fast-forward",
    lcfg.EV_GATE_FAILED: "Deploy gate BLOQUEADO", lcfg.EV_GATE_PASSED: "Deploy gate superado",
    lcfg.EV_AUDIT_FAILED: "Auditoría de borrador LLM con hallazgos", lcfg.EV_RELEASED: "Release publicada",
}


def render_comment(event: str, ctx: EventContext, key: str) -> str:
    """Cuerpo Markdown determinista (sin marcas de tiempo) con marcador oculto de idempotencia."""
    lines = [f"**aecb-factory · {_TITLES.get(event, event)}**", ""]
    lines.extend(_facts(ctx))
    details = _gate_details(ctx.gate_report) + _audit_details(ctx.audit_report)
    if details:
        lines.append("")
        lines.extend(details)
    lines.extend(["", _MARKER.format(event=event, key=key)])
    return "\n".join(lines)


def project_health(report: Mapping[str, Any] | None) -> str:
    """``onTrack`` sin fallos, ``atRisk`` con fallos opcionales, ``offTrack`` con obligatorios (sin promedios)."""
    if not report:
        return HEALTH_ON
    if int(report.get(_FAILED_REQUIRED, 0) or 0) > 0 or report.get("ok") is False:
        return HEALTH_OFF
    if any(isinstance(r, Mapping) and not r.get("ok") for r in report.get(_KEY_RESULTS, [])):
        return HEALTH_RISK
    return HEALTH_ON


def _event_key(ctx: EventContext) -> str:
    return "|".join(p for p in (_short(ctx.sha), _clean(ctx.environment, 40), _clean(ctx.tag, 40)) if p) or "manual"


def _label_ops(event: str, ident: str, cfg: lcfg.LinearFactoryConfig, ctx: EventContext) -> list[lob.LinearOp]:
    adds: dict[str, list[str]] = {
        lcfg.EV_CI_FAILED: [LBL_CI_FAILED], lcfg.EV_GATE_FAILED: [LBL_DEPLOY_BLOCKED],
        lcfg.EV_AUDIT_FAILED: [LBL_LLM_AUDIT],
    }
    removes: dict[str, list[str]] = {
        lcfg.EV_CI_PASSED: [LBL_CI_FAILED], lcfg.EV_GATE_PASSED: [LBL_DEPLOY_BLOCKED],
        lcfg.EV_RELEASED: [LBL_CI_FAILED, LBL_DEPLOY_BLOCKED],
    }
    key = _event_key(ctx)
    ops = [lob.make_op(lob.K_LABEL_ADD, ident, event, {"label": cfg.label(s)}, key) for s in adds.get(event, [])]
    if event == lcfg.EV_PROMOTED and ctx.environment:
        ops.append(lob.make_op(lob.K_LABEL_ADD, ident, event, {"label": f"env:{_clean(ctx.environment, 30)}"}, key))
    ops.extend(lob.make_op(lob.K_LABEL_REMOVE, ident, event, {"label": cfg.label(s)}, key) for s in removes.get(event, []))
    return ops


def _link_ops(event: str, ident: str, ctx: EventContext) -> list[lob.LinearOp]:
    links: list[tuple[str, str]] = []
    if event in (lcfg.EV_PR_OPENED, lcfg.EV_PR_MERGED) and _safe_url(ctx.pr_url):
        links.append((_safe_url(ctx.pr_url), "Pull request"))
    if event == lcfg.EV_PROMOTED and _safe_url(ctx.url):
        links.append((_safe_url(ctx.url), f"Despliegue {_clean(ctx.environment, 30) or 'entorno'}"))
    if event == lcfg.EV_RELEASED and _safe_url(ctx.url):
        links.append((_safe_url(ctx.url), f"Release {_clean(ctx.tag, 40)}".strip()))
    return [lob.make_op(lob.K_LINK, ident, event, {"url": url, "title": title}) for url, title in links]


def _issue_ops(event: str, ident: str, cfg: lcfg.LinearFactoryConfig, ctx: EventContext) -> list[lob.LinearOp]:
    ops: list[lob.LinearOp] = []
    key = _event_key(ctx)
    spec = cfg.transitions.get(event)
    if spec:
        ops.append(lob.make_op(lob.K_TRANSITION, ident, event, dict(spec), key))
    ops.extend(_label_ops(event, ident, cfg, ctx))
    ops.extend(_link_ops(event, ident, ctx))
    if event in cfg.comment_events:
        ops.append(lob.make_op(lob.K_COMMENT, ident, event, {"body": render_comment(event, ctx, key)}))
    return ops


def _bug_issue_ops(parent: str, cfg: lcfg.LinearFactoryConfig, ctx: EventContext, quota_fn: QuotaFn | None) -> PlanResult:
    result = PlanResult()
    report = ctx.gate_report or {}
    failed = [r for r in report.get(_KEY_RESULTS, []) if isinstance(r, Mapping) and r.get("required", True) and not r.get("ok")]
    if not failed:
        return result
    if ctx.active_issues is None or quota_fn is None:
        result.warnings.append("Creación de bugs omitida (fail-closed): falta --active o el puerto tracker_adapter.")
        return result
    allowed, message = quota_fn(ctx.active_issues + len(failed) - 1)
    if not allowed:
        result.warnings.append(_clean(message))
        return result
    env = _clean(str(report.get("environment") or ctx.environment or "entorno"), 30)
    team_key = parent.split("-", 1)[0] if parent else (cfg.team_keys[0] if cfg.team_keys else "")
    for item in failed:
        card = _clean(str(item.get("card_id", "card")), 60)
        payload = {
            "title": f"[deploy-gate] {env}: la tarjeta {card} falla",
            "description": "\n".join([
                f"Tarjeta obligatoria `{card}` en fallo tras desplegar `{env}`.", "",
                f"- **Motivo**: {_clean(str(item.get('reason', '')), 200)}",
                f"- **Commit**: `{_short(ctx.sha)}`" if ctx.sha else "- **Commit**: n/d",
                "", "Bloquea el avance a `live` hasta corregir la causa raíz del endpoint (deploy gate sin promedios).",
            ]),
            "team_key": team_key, "priority": 1,
        }
        result.ops.append(lob.make_op(lob.K_CREATE_ISSUE, parent, lcfg.EV_GATE_FAILED, payload, _event_key(ctx)))
    return result


def _project_update_op(ids: Sequence[str], cfg: lcfg.LinearFactoryConfig, ctx: EventContext) -> lob.LinearOp | None:
    if not cfg.project_id:
        return None
    health = project_health(ctx.gate_report)
    body_lines = [f"**Release `{_clean(ctx.tag, 40) or 'sin tag'}`** · salud `{health}`", ""]
    body_lines.extend(_facts(ctx))
    if ids:
        body_lines.extend(["", "Issues incluidas: " + ", ".join(ids[:50])])
    body_lines.extend(_gate_details(ctx.gate_report))
    payload = {"project_id": cfg.project_id, "health": health, "body": "\n".join(body_lines)}
    return lob.make_op(lob.K_PROJECT_UPDATE, "", lcfg.EV_RELEASED, payload, _event_key(ctx))


def plan_event(
    event: str,
    ids: Sequence[str],
    ctx: EventContext,
    cfg: lcfg.LinearFactoryConfig,
    quota_fn: QuotaFn | None = None,
) -> PlanResult:
    """Planifica las operaciones Linear de ``event`` para cada issue en ``ids``."""
    if event not in lcfg.EVENTS:
        raise ValueError(f"Evento desconocido '{event}' (usa: {', '.join(lcfg.EVENTS)}).")
    result = PlanResult()
    if not cfg.enabled:
        result.warnings.append(f"tracker.provider={cfg.provider}: Linear no está activo (usa linear o dual).")
    if not ids and event != lcfg.EV_RELEASED:
        result.warnings.append("Sin identificadores de Linear: nada que sincronizar.")
        return result
    for ident in ids:
        result.ops.extend(_issue_ops(event, ident, cfg, ctx))
    if event == lcfg.EV_GATE_FAILED and cfg.create_bug_issues:
        bugs = _bug_issue_ops(ids[0], cfg, ctx, quota_fn)
        result.ops.extend(bugs.ops)
        result.warnings.extend(bugs.warnings)
    if event == lcfg.EV_RELEASED:
        update = _project_update_op(ids, cfg, ctx)
        if update is not None:
            result.ops.append(update)
    return result
