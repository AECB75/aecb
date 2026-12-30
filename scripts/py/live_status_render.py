#!/usr/bin/env python3
"""
Modelos inmutables, sanitización y renderizado Markdown para live_status.py.

Mantiene las estructuras de telemetría de sesiones (Antigravity / Claude Code),
catálogo vivo (antigravity <-> claude) y trazabilidad arquitectónica Two-Tier
(ADR-0001 -> ADR-0004) separadas del I/O y dentro del umbral SonarQube A.

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
import re
from typing import Any
from collections.abc import Iterable, Sequence

ORIGIN_DATE = "2026-10-24"
ORIGIN_LINEAGE = "`affaan-m/ecc` → `ecc-agy` → `aecb`"

MARKER_CATALOG_START = "<!-- aecb-live-catalog:start -->"
MARKER_CATALOG_END = "<!-- aecb-live-catalog:end -->"
MARKER_TELEMETRY_START = "<!-- aecb-live-telemetry:start -->"
MARKER_TELEMETRY_END = "<!-- aecb-live-telemetry:end -->"
MARKER_TRACE_START = "<!-- aecb-live-traceability:start -->"
MARKER_TRACE_END = "<!-- aecb-live-traceability:end -->"

WORKSPACE_AECB = "aecb"
WORKSPACE_EXTERNAL = "external"
REDACTED_TOKEN = "[redacted]"
STATUS_COMPACT = "COMPACT"
STATUS_OK = "OK"
NONE_LABEL = "ninguno"

_VERSION_LINE_RE = re.compile(r"^(>\s*\*\*Versión\*\*:\s*`[^`]+`\s*\(`/doc` v2\))(?:\s*\|\s*\*\*Fecha de Auditoría\*\*:\s*[^\n]+)?$", re.MULTILINE)
_SECTION_HEADING_FMT = "## {heading}"


@dataclass(frozen=True)
class CatalogStats:
    agy_skills: int
    agy_agents: int
    rules_bytes: int
    rules_tokens: int
    ecc_skills: int
    ecc_agents: int
    ecc_commands: int
    ecc_packs: tuple[str, ...]
    agy_hook_events: tuple[str, ...]
    ecc_hook_events: tuple[str, ...]


@dataclass(frozen=True)
class BacklogStats:
    open_tasks: int
    active_claims: int
    done_tasks: int


@dataclass(frozen=True)
class AgySessionRow:
    session_id: str
    updated_at: str
    steps: int
    estimated_tokens: int
    compact_recommended: bool


@dataclass(frozen=True)
class AgyTelemetry:
    total_sessions: int
    total_steps: int
    total_estimated_tokens: int
    over_threshold: int
    threshold: int
    recent: tuple[AgySessionRow, ...]


@dataclass(frozen=True)
class ClaudeSessionRow:
    session_id: str
    workspace: str
    updated_at: str
    model: str
    context_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class ClaudeTelemetry:
    total_sessions: int
    total_context_tokens: int
    total_output_tokens: int
    recent: tuple[ClaudeSessionRow, ...]


@dataclass(frozen=True)
class LiveSnapshot:
    generated_at: str
    version: str
    ecc_version: str
    branch: str
    head: str
    worktree_active: bool
    catalog: CatalogStats
    backlog: BacklogStats
    antigravity: AgyTelemetry
    claude: ClaudeTelemetry

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _norm(text: str) -> str:
    return text.lower().replace("\\", "/")


def sanitize_workspace_label(folder_name: str, forbidden_terms: Sequence[str]) -> str:
    """Normaliza el nombre de carpeta de Claude Projects sin filtrar proyectos consumidores."""
    lowered = _norm(folder_name)
    for term in forbidden_terms:
        clean = _norm(term).strip()
        if clean and clean in lowered:
            return WORKSPACE_EXTERNAL
    if lowered.endswith(("-projects-aecb", "-antigravity", "-claude")) or lowered == WORKSPACE_AECB:
        return WORKSPACE_AECB
    return WORKSPACE_EXTERNAL


def sanitize_text(text: str, forbidden_terms: Iterable[str]) -> str:
    """Enmascara cualquier término declarado en consumer_refs antes de escribir en el repo."""
    result = text
    for term in forbidden_terms:
        clean = str(term).strip()
        if not clean:
            continue
        variants = {clean, clean.replace("\\", "/"), clean.replace("/", "\\")}
        for variant in variants:
            result = re.sub(re.escape(variant), REDACTED_TOKEN, result, flags=re.IGNORECASE)
    return result


def render_catalog_block(snap: LiveSnapshot) -> str:
    """Bloque vivo del catálogo aecb-agy <-> aecb-cc calculado desde disco."""
    cat = snap.catalog
    packs_label = ", ".join(f"`{p}`" for p in cat.ecc_packs) if cat.ecc_packs else NONE_LABEL
    agy_hooks = ", ".join(f"`{e}`" for e in cat.agy_hook_events) or NONE_LABEL
    ecc_hooks = ", ".join(f"`{e}`" for e in cat.ecc_hook_events) or NONE_LABEL
    lines = [
        MARKER_CATALOG_START,
        f"> Última sincronización de catálogo: `{snap.generated_at}` | `aecb-agy` `{snap.version}` ↔ `aecb-cc` `{snap.ecc_version}` (+ addons `aecb-llm`, `aecb-secdev`, `aecb-factory`)",
        "",
        "| Pieza | `aecb-agy` (Antigravity) | `aecb-cc` (Claude Code) |",
        "| :--- | :--- | :--- |",
        f"| Skills | {cat.agy_skills} en `skills/` | {cat.ecc_skills} en núcleo (`generic`); packs opcionales `aecb-<perfil>`: {packs_label} |",
        f"| Subagentes | {cat.agy_agents} en `agents/` | {cat.ecc_agents} en núcleo (`generic`); resto distribuido en `packs/` |",
        "| Comandos slash | Equivalentes por skill (sin `commands/`) | " + f"{cat.ecc_commands} en `aecb-cc/commands/` |",
        f"| Reglas Tier 1 | `rules/AGENTS.md` ({cat.rules_bytes:,} bytes, ~{cat.rules_tokens:,} tokens) | Inyección condensada en `SessionStart` (≤ 2 KB) |",
        f"| Hooks activos | {agy_hooks} | {ecc_hooks} |",
        MARKER_CATALOG_END,
    ]
    return "\n".join(lines)


def render_traceability_block() -> str:
    """Tabla de trazabilidad arquitectónica desde Two-Tier (ADR-0001) hasta ADR-0009 y v6.0.0."""
    lines = [
        MARKER_TRACE_START,
        f"Origen documentado ({ORIGIN_DATE}: {ORIGIN_LINEAGE}):",
        "",
        "| Hito / ADR | Fecha | Evolución arquitectónica desde Two-Tier |",
        "| :--- | :---: | :--- |",
        "| [**ADR-0001**](02-adr/ADR_aecb_0001_two_tier_global_plugin_and_project_scaffolding.md) | 2026-10-24 | **Two-Tier original**: Nivel 1 plugin global (`rules/AGENTS.md` + core) y Nivel 2 scaffolding `.agents/` por proyecto. |",
        "| [**ADR-0002**](02-adr/ADR_aecb_0002_multi_harness_architecture_and_agent_runtime_design.md) | 2026-11-01 | **Multi-Harness**: distribución simétrica `aecb` (Antigravity) ↔ `claude` (Claude Code) con espejo único. |",
        "| [**ADR-0003**](02-adr/ADR_aecb_0003_doc_structure_v2_and_manual_parity.md) | 2026-11-20 | **Gobernanza `/doc` v2**: `.governance/docs-map.json`, esqueleto común y paridad manual CLI 1-a-1. |",
        "| [**ADR-0004**](02-adr/ADR_aecb_0004_stack_profiles_declared_by_consumer_repo.md) | 2026-11-21 | **Supera Nivel 2 de ADR-0001**: perfiles de stack declarados por el repo consumidor; plugin 100 % agnóstico. |",
        "| [**ADR-0005**](02-adr/ADR_aecb_0005_shared_backlog_multi_harness.md) | 2026-11-21 | **Backlog compartido**: `TODO.md` + estado en `.git/aecb-backlog/` y relevo entre agentes. |",
        "| [**ADR-0006**](02-adr/ADR_aecb_0006_agent_worktrees.md) | 2026-11-22 | **Worktrees fijos**: `<repo>-antigravity` y `<repo>-claude` con guarda PreToolUse y reciclado post-merge. |",
        "| `v5.0.0`–`v5.2.0` | 2026-11-25 | Motor único de hooks, LLM local (hoy addon `aecb-llm`), telemetría [`session_token_monitor`](04-operations/runbooks/MANUAL_session_token_telemetry.md) y [`aecb_ui`](04-operations/runbooks/MANUAL_ui.md). |",
        "| [**ADR-0007**](02-adr/ADR_aecb_0007_rename_and_harness_registry.md) · `v6.0.0` | 2026-12-03 | **Rename a `aecb`**: raíz genérica, `aecb-<harness>` por harness, registro `harnesses.json`, `/aecb-doctor --harness` y migración `aecb_migrate.py`. |",
        "| [**ADR-0008**](02-adr/ADR_aecb_0008_aecb_llm_connector.md) | 2026-12-04 | **Conector LLM `aecb-llm`**: addon opcional con endpoint `/v1`, conector local y remoto y proxy MCP apagado por defecto. |",
        "| `v6.0.0` (`#198`–`#200`) | 2026-12-04 | **Autonomía y coste**: auto-escaneo de stack (`stack_detect.py`), automejora orientada a coste/rendimiento y modos de operación `auto`/`manual`. |",
        "| `v6.0.0` (`#205`–`#207` + Bloque D) | 2026-12-06 | **Madurez Harness Engineering (12/12)** ([`PLAN_aecb_harness_engineering_maturity.md`](06-backlog/plans/PLAN_aecb_harness_engineering_maturity.md)): Bloques A (`feature_list`, `session_init`, `session_gate`), B (`mutation_gate`, `arch_fitness`, E2E y fixtures), C (`codemod_gate`, `runtime_probe`, `drift_gc`) y D (`autonomous_loop`, `task_graph`). |",
        "| [**ADR-0009**](02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md) · `v6.0.0` | 2026-12-06 | **Renombrado canónico `aecb-*` + `aecb-secdev`** ([`PLAN_aecb_req_secure_dev_plugin.md`](06-backlog/plans/PLAN_aecb_req_secure_dev_plugin.md)): `aecb-agy`, `aecb-cc` (+ 7 packs `aecb-<perfil>`), `aecb-llm` (MCP `aecb-llm`), nuevo addon autónomo `aecb-secdev/` (6 skills, 3 agentes RO, 6 módulos stdlib `$0`, 5 plantillas), `DOC-20`, OWASP 2025 y cierre de Idea 4. |",
        MARKER_TRACE_END,
    ]
    return "\n".join(lines)


def _session_label(session_id: str, index: int, redact_ids: bool) -> str:
    """En ficheros versionados (``doc/STATUS.md``) el ID local de sesión no se publica (DOC-17)."""
    return f"#{index}" if redact_ids else f"`{session_id}`"


def _format_agy_rows(rows: Sequence[AgySessionRow], redact_ids: bool = False) -> tuple[str, ...]:
    if not rows:
        return ("| _(sin sesiones)_ | - | 0 | 0 | - |",)
    out = []
    for index, row in enumerate(rows, 1):
        state = f"⚠️ `{STATUS_COMPACT}`" if row.compact_recommended else f"✅ `{STATUS_OK}`"
        out.append(f"| {_session_label(row.session_id, index, redact_ids)} | `{row.updated_at}` | {row.steps} | ~{row.estimated_tokens:,} | {state} |")
    return tuple(out)


def _format_claude_rows(rows: Sequence[ClaudeSessionRow], redact_ids: bool = False) -> tuple[str, ...]:
    if not rows:
        return ("| _(sin sesiones)_ | - | - | - | 0 | 0 |",)
    out = []
    for index, row in enumerate(rows, 1):
        out.append(
            f"| {_session_label(row.session_id, index, redact_ids)} | `{row.workspace}` | `{row.updated_at}` | `{row.model}` | {row.context_tokens:,} | {row.output_tokens:,} |"
        )
    return tuple(out)


def render_telemetry_block(snap: LiveSnapshot, redact_ids: bool = False) -> str:
    """Bloque vivo de telemetría de sesiones para doc/STATUS.md y .agents/LIVE_TELEMETRY.md.

    ``redact_ids`` sustituye los IDs locales de sesión por un ordinal: se usa en
    ``doc/STATUS.md``, que está versionado; ``.agents/LIVE_TELEMETRY.md`` (ignorado
    por git) conserva los IDs completos.
    """
    agy = snap.antigravity
    claude = snap.claude
    lines = [
        MARKER_TELEMETRY_START,
        f"> Actualizado: `{snap.generated_at}` | Rama: `{snap.branch}` (`{snap.head}`) | Worktrees activos: `{'sí' if snap.worktree_active else 'no'}`",
        "",
        "### Antigravity (`session_token_monitor` / `aecb_ui usage --harness agy`)",
        "",
        f"- **Sesiones en `~/.gemini/antigravity/brain/`**: `{agy.total_sessions}` ({agy.total_steps:,} pasos, ~{agy.total_estimated_tokens:,} tokens estimados).",
        f"- **Sobre umbral `/compact` (`{agy.threshold:,}` tokens)**: `{agy.over_threshold}` sesión(es).",
        "",
        "| Sesión (`brain/<id>`) | Última actividad | Pasos | Tokens (est.) | Estado |",
        "| :--- | :---: | :---: | :---: | :---: |",
        *_format_agy_rows(agy.recent, redact_ids),
        "",
        "### Claude Code (`~/.claude/projects/` / `aecb_statusline`)",
        "",
        f"- **Sesiones detectadas**: `{claude.total_sessions}` (contexto último turno acumulado: {claude.total_context_tokens:,} tokens; salida: {claude.total_output_tokens:,}).",
        "",
        "| Sesión (`sessionId`) | Entorno | Última actividad | Modelo | Contexto | Salida |",
        "| :--- | :---: | :---: | :--- | :---: | :---: |",
        *_format_claude_rows(claude.recent, redact_ids),
        "",
        "Los hooks `SessionStart` y `Stop` refrescan automáticamente `.agents/LIVE_TELEMETRY.md` en el worktree del agente sin ensuciar git; ejecuta `python scripts/py/live_status.py sync` para volcar métricas en `doc/STATUS.md`.",
        MARKER_TELEMETRY_END,
    ]
    return "\n".join(lines)


def render_live_telemetry_page(snap: LiveSnapshot, forbidden_terms: Sequence[str] = ()) -> str:
    """Página autónoma .agents/LIVE_TELEMETRY.md generada por los hooks SessionStart / Stop."""
    lines = [
        "# Telemetría Viva y Memoria de Sesiones | `aecb`",
        "",
        f"> **Versión**: `{snap.version}` (`aecb-cc` `{snap.ecc_version}`) | **Backlog activo**: {snap.backlog.open_tasks} abiertas, {snap.backlog.active_claims} reclamadas",
        "",
        "## 1. Catálogo en vivo (`aecb-agy` ↔ `aecb-cc`)",
        "",
        render_catalog_block(snap),
        "",
        "## 2. Telemetría de sesiones y memoria",
        "",
        render_telemetry_block(snap),
        "",
        "## 3. Trazabilidad Two-Tier (`ADR-0001` → `ADR-0004`)",
        "",
        f"- Origen: {ORIGIN_DATE} ({ORIGIN_LINEAGE}).",
        "- Evolución: `ADR-0001` (Two-Tier) → `ADR-0002` (Multi-Harness) → `ADR-0003` (`/doc` v2) → `ADR-0004` (perfiles declarados por consumidor) → `ADR-0005` (backlog compartido) → `ADR-0006` (worktrees por agente).",
        "- Fuente de estado versionada: `doc/STATUS.md`.",
        "",
    ]
    return sanitize_text("\n".join(lines), forbidden_terms)


def _replace_or_insert_block(text: str, start_marker: str, end_marker: str, block: str, heading: str) -> str:
    pattern = re.compile(re.escape(start_marker) + r".*?" + re.escape(end_marker), re.DOTALL)
    if pattern.search(text):
        return pattern.sub(lambda _m: block, text, count=1)

    heading_re = re.compile(rf"^##\s+\d*\.?\s*{re.escape(heading)}\b[^\n]*$", re.MULTILINE)
    match = heading_re.search(text)
    if match:
        next_h2 = re.search(r"^##\s+", text[match.end():], re.MULTILINE)
        end_idx = match.end() + next_h2.start() if next_h2 else len(text)
        prefix = text[:match.end()].rstrip()
        suffix = text[end_idx:].lstrip("\n")
        return f"{prefix}\n\n{block}\n\n{suffix}" if suffix else f"{prefix}\n\n{block}\n"

    section = f"{_SECTION_HEADING_FMT.format(heading=heading)}\n\n{block}"
    backlog_match = re.search(r"^(?:---\n+)?##\s+\d+\.\s+Backlog\b", text, re.MULTILINE)
    if backlog_match:
        before = text[:backlog_match.start()].rstrip()
        after = text[backlog_match.start():].lstrip("-\n")
        return f"{before}\n\n---\n\n{section}\n\n---\n\n{after}"

    return f"{text.rstrip()}\n\n---\n\n{section}\n"


def update_status_markdown(existing: str, snap: LiveSnapshot, forbidden_terms: Sequence[str] = ()) -> str:
    """Actualiza de forma idempotente doc/STATUS.md manteniendo sus secciones y enlaces válidos."""
    text = existing.strip() or "# Estado de Salud y Métricas Operacionales | AECB / `aecb` Ecosystem\n"
    audit_date = snap.generated_at.split("T", 1)[0]
    header_line = f"> **Versión**: `{snap.version}` (`/doc` v2) | **Fecha de Auditoría**: {audit_date}"
    if _VERSION_LINE_RE.search(text):
        text = _VERSION_LINE_RE.sub(header_line, text, count=1)

    text = _replace_or_insert_block(text, MARKER_CATALOG_START, MARKER_CATALOG_END, render_catalog_block(snap), "3. Catálogo")
    # La tabla de trazabilidad se amplía a mano con cada ADR: solo se siembra si falta, nunca se pisa.
    if MARKER_TRACE_START not in text:
        text = _replace_or_insert_block(
            text, MARKER_TRACE_START, MARKER_TRACE_END, render_traceability_block(), "4. Trazabilidad Two-Tier (ADR-0001 -> ADR-0004)"
        )
    text = _replace_or_insert_block(
        text,
        MARKER_TELEMETRY_START,
        MARKER_TELEMETRY_END,
        render_telemetry_block(snap, redact_ids=True),
        "5. Telemetría y memoria de sesiones (Antigravity / Claude Code)",
    )
    backlog_heading = re.compile(r"^##\s+\d+\.\s+Backlog\b", re.MULTILINE)
    if backlog_heading.search(text):
        text = backlog_heading.sub("## 6. Backlog", text, count=1)
    else:
        text = text.rstrip() + (
            f"\n\n---\n\n## 6. Backlog\n\n[`doc/06-backlog/TODO.md`](06-backlog/TODO.md) ({snap.backlog.open_tasks} tareas abiertas). "
            "Historial en [`LOG.md`](LOG.md).\n"
        )
    return sanitize_text(text.rstrip() + "\n", forbidden_terms)
