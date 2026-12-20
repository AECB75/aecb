#!/usr/bin/env python3
"""Renderizador HTML5 estático y autocontenido para auditores de aecb (Issue #260).

Solo stdlib. Se espeja en aecb-cc/scripts/py/ mediante sync_harness.py.
Garantías de seguridad:
- 0 CDNs externos, 0 etiquetas ``<script>``, 0 manejadores inline.
- Cabecera CSP ``default-src 'none'; style-src 'unsafe-inline'``.
- Escape estricto ``html.escape(str(val), quote=True)`` sobre todo dato dinámico.
- Escritura atómica en disco vía ``file_lock.write_atomic``.
"""

from __future__ import annotations

from dataclasses import dataclass
import html
from pathlib import Path
import sys
from typing import Any, List, Mapping, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import file_lock  # noqa: E402

ENCODING = "utf-8"
CSP_POLICY = "default-src 'none'; style-src 'unsafe-inline'"
_NO_DATA = "Sin hallazgos."
_CELL_TD = "</td><td>"
_BADGE_MAP: Mapping[str, str] = {
    "PASS": "ok", "OK": "ok", "FAIL": "high", "HIGH": "high",
    "MEDIUM": "med", "WARN": "med", "LOW": "low", "SKIP": "low",
}
_STYLE = (
    "body{font-family:system-ui,-apple-system,sans-serif;margin:1.5rem auto;max-width:72rem;"
    "padding:0 1rem;color:#111827;background:#f9fafb;line-height:1.45}"
    "h1{font-size:1.35rem;margin:0 0 .25rem}h2{font-size:1.05rem;margin:1.4rem 0 .5rem}"
    ".meta{color:#4b5563;margin:0 0 1rem;font-size:.9rem}"
    ".grid{display:flex;flex-wrap:wrap;gap:.6rem;margin:.8rem 0}"
    ".card{background:#fff;border:1px solid #e5e7eb;border-radius:.4rem;padding:.55rem .8rem;min-width:7rem}"
    ".card b{display:block;font-size:1.15rem}.card span{color:#6b7280;font-size:.78rem}"
    "table{width:100%;border-collapse:collapse;background:#fff;border:1px solid #e5e7eb;font-size:.86rem}"
    "th,td{text-align:left;padding:.45rem .6rem;border-bottom:1px solid #e5e7eb;vertical-align:top}"
    "th{background:#f3f4f6;font-weight:600}.empty{color:#6b7280;font-style:italic}"
    ".pill{display:inline-block;padding:.1rem .45rem;border-radius:999px;font-size:.75rem;font-weight:600}"
    ".ok{background:#dcfce7;color:#166534}.high{background:#fee2e2;color:#991b1b}"
    ".med{background:#fef3c7;color:#92400e}.low{background:#e0f2fe;color:#075985}"
    "@media(prefers-color-scheme:dark){body{color:#f3f4f6;background:#111827}"
    ".card,table{background:#1f2937;border-color:#374151}th{background:#111827}"
    "th,td{border-color:#374151}.meta,.card span,.empty{color:#9ca3af}}"
)


@dataclass(frozen=True)
class HtmlSection:
    """Tabla estática escapada dentro de un informe HTML."""

    title: str
    headers: Sequence[str]
    rows: Sequence[Sequence[Any]]
    empty_message: str = _NO_DATA


def esc(value: Any) -> str:
    """Escapa texto y atributos HTML para impedir XSS."""
    return html.escape(str(value), quote=True)


def _render_cell(value: Any) -> str:
    text = str(value)
    badge = _BADGE_MAP.get(text.strip().upper())
    escaped = esc(text)
    if badge:
        return f'<span class="pill {badge}">{escaped}</span>'
    return escaped


def _render_section(section: HtmlSection) -> str:
    parts = [f"<h2>{esc(section.title)}</h2>"]
    if not section.rows:
        parts.append(f'<p class="empty">{esc(section.empty_message)}</p>')
        return "".join(parts)
    head = "".join(f"<th>{esc(col)}</th>" for col in section.headers)
    body = "".join(
        "<tr><td>" + _CELL_TD.join(_render_cell(cell) for cell in row) + "</td></tr>"
        for row in section.rows
    )
    parts.append(f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>")
    return "".join(parts)


def render_report(
    title: str,
    *,
    summary: str = "",
    metrics: Sequence[Tuple[str, Any]] = (),
    sections: Sequence[HtmlSection] = (),
    ok: Optional[bool] = None,
) -> str:
    """Genera un documento HTML5 autocontenido y seguro frente a XSS."""
    status = ""
    if ok is not None:
        cls, label = ("ok", "PASS") if ok else ("high", "FAIL")
        status = f' <span class="pill {cls}">{label}</span>'
    summary_html = f'<p class="meta">{esc(summary)}</p>' if summary else ""
    cards = "".join(
        f'<div class="card"><b>{esc(val)}</b><span>{esc(lbl)}</span></div>'
        for lbl, val in metrics
    )
    metrics_html = f'<div class="grid">{cards}</div>' if cards else ""
    body_sections = "".join(_render_section(sec) for sec in sections)
    return (
        f'<!DOCTYPE html><html lang="es"><head><meta charset="{ENCODING}">'
        f'<meta http-equiv="Content-Security-Policy" content="{CSP_POLICY}">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{esc(title)}</title><style>{_STYLE}</style></head>"
        f"<body><h1>{esc(title)}{status}</h1>{summary_html}{metrics_html}{body_sections}</body></html>"
    )


def emit_html(html_text: str, output: Optional[str]) -> Optional[Path]:
    """Escribe HTML a stdout (``-`` o vacío) o de forma atómica en ``output``."""
    if not output or output == "-":
        sys.stdout.write(html_text + "\n")
        return None
    target = Path(output)
    file_lock.write_atomic(target, html_text + "\n", encoding=ENCODING)
    return target


def render_harness_report(report: Mapping[str, Any]) -> str:
    """Convierte el informe de ``harness_audit.audit_harness`` a HTML estático."""
    findings, recurring = report.get("findings") or (), report.get("recurring_env_issues") or ()
    metrics = (
        ("Total", report.get("total", 0)), ("HIGH", report.get("high", 0)),
        ("MEDIUM", report.get("medium", 0)), ("LOW", report.get("low", 0)),
        ("Env recurrentes", len(recurring)),
    )
    sections = (
        HtmlSection(
            "Hallazgos", ("Severidad", "Comprobación", "Ruta", "Mensaje"),
            [(f.get("severity", ""), f.get("check", ""), f.get("path", ""), f.get("message", "")) for f in findings],
        ),
        HtmlSection(
            "Incidencias recurrentes del entorno", ("Categoría", "Resumen", "Repeticiones"),
            [(r.get("category", ""), r.get("summary", ""), r.get("count", 0)) for r in recurring],
        ),
    )
    return render_report("Auditoría de harness (harness_audit)", metrics=metrics, sections=sections, ok=int(report.get("high", 0)) == 0)


def render_workspace_report(
    root: Path, hygiene: Any, budgets: Sequence[Tuple[str, Any]], checks: Mapping[str, Any], dead: Any, ok: bool,
) -> str:
    """Convierte el resultado de ``workspace_audit`` a HTML estático."""
    hygiene_rows: List[Tuple[str, str]] = (
        [("backup", str(p)) for p in hygiene.backups]
        + [("cache", str(p)) for p in hygiene.caches]
        + [("empty_dir", str(p)) for p in hygiene.empty_dirs]
    )
    dead_rows: List[Tuple[str, str]] = (
        [("orphan_skill", str(p)) for p in dead.orphan_skill_dirs]
        + [("invalid_agent", f"{p}: {reason}") for p, reason in dead.invalid_agents]
        + [("empty_rule", str(p)) for p in dead.empty_rules]
    )
    budget_rows = [
        (lbl, r.skill_count, r.agent_count, r.rules_tokens, f"{r.mcp_active_count}/{r.mcp_count}", r.estimated_tokens, len(r.violations))
        for lbl, r in budgets
    ]
    metrics = (
        ("Backups", len(hygiene.backups)), ("Cachés", len(hygiene.caches)),
        ("Dir. vacíos", len(hygiene.empty_dirs)), ("Artefactos muertos", dead.total_issues),
    )
    sections = (
        HtmlSection("Presupuesto y frontmatter", ("Objetivo", "Skills", "Agentes", "Reglas (t)", "MCP", "Tokens est.", "Violaciones"), budget_rows),
        HtmlSection("Higiene", ("Tipo", "Ruta"), hygiene_rows),
        HtmlSection("Comprobaciones", ("Check", "Hallazgos"), list(checks.items())),
        HtmlSection("Artefactos muertos o huérfanos", ("Tipo", "Detalle"), dead_rows),
    )
    return render_report("Auditoría de workspace (workspace_audit)", summary=str(root), metrics=metrics, sections=sections, ok=ok)


def render_eval_report(report: Mapping[str, Any], *, title: str = "Evaluación $0 (audit_eval)") -> str:
    """Convierte un informe de ``audit_eval`` (completo o regresiones) a HTML estático."""
    reg = report.get("regression_bank") if "regression_bank" in report else report
    cases = reg.get("cases") or ()
    metrics: List[Tuple[str, Any]] = []
    if "tokens" in report:
        metrics.append(("Tokens", report["tokens"].get("total", 0)))
    metrics.extend([("Regresiones OK", reg.get("passed", 0)), ("Regresiones total", reg.get("total", 0))])
    sections: List[HtmlSection] = []
    if "contracts" in report:
        sections.append(HtmlSection(
            "Contratos deterministas",
            ("Contrato", "Estado", "Detalle"),
            [(c.get("name", ""), c.get("status", ""), c.get("detail", "")) for c in report["contracts"]],
        ))
    audit_rows = [
        (name, report[name].get("fixture_findings", 0), report[name].get("repo_findings", 0), report[name].get("repo_high", 0))
        for name in ("prompt_audit", "harness_audit") if name in report
    ]
    if audit_rows:
        sections.append(HtmlSection("Auditorías en fixture y repo", ("Auditor", "Fixture", "Repo", "Repo HIGH"), audit_rows))
    sections.append(HtmlSection(
        "Banco de regresiones",
        ("Caso", "Tipo", "Split", "Estado", "Fallos"),
        [(c.get("id", ""), c.get("kind", ""), c.get("split", ""), c.get("status", ""), "; ".join(c.get("failures") or ())) for c in cases],
    ))
    return render_report(title, metrics=metrics, sections=sections, ok=bool(report.get("ok", True)))
