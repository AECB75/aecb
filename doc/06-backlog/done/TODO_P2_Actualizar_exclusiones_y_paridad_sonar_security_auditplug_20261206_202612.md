---
title: "**[P2] Actualizar exclusiones y paridad (`sonar`/`security`/`audit_plugin_parity`), eliminar código muerto y reparar `live_status_render.py`**"
status: COMPLETED
completed_at: "2026-12-06 20:26:12"
---

# TODO: **[P2] Actualizar exclusiones y paridad (`sonar`/`security`/`audit_plugin_parity`), eliminar código muerto y reparar `live_status_render.py`**

## 1. Descripción de la Tarea

- **Estado**: COMPLETED
- **Fecha de Finalización**: 2026-12-06 20:26:12

### Detalle Original

  <!-- aecb-task: id=audit-p2-parity-exclusions-dead-code deps=audit-p0-pretool-ask-bypasses,audit-p1-wrappers-install-wsl-tests,audit-p1-doctor-llm-latency epic=auditoria-integral-2026-12-06 issue=220 -->
- **Motivación**: `sonar_audit.py` y `security_audit.py` excluyen carpetas antiguas (`claude`, `aecb`) en vez de `aecb-cc`; `audit_plugin_parity.py` no invoca `addon_compare()`, ignora `scripts/hooks/`, omite packs en conteos y solo vigila los nombres heredados del proyecto y del conector LLM anteriores en legado; `format_commit.py:32,278`, `backlog_issue_body.py:41`, `toggle_gemini_mcp.py:107`, `self_improve.py:816`, `gemini_deep_ops.py` y `workspace_audit.py:550` tienen bugs/código muerto; `aecb-cc/package.json` conserva `"name": "claude"` y `live_status_render.py` genera etiquetas antiguas en `STATUS.md`.
- **Criterios de aceptación**: Rama sugerida `chore/scripts/parity-exclusions-and-dead-code`; exclusiones y guardas actualizadas a `aecb-*`, `live_status.py sync --check` al día sin degradar `STATUS.md`, `aecb-cc/package.json` y prefijos `[aecb-llm]` alineados, código muerto retirado y todos los gates en verde.
- **Paridad**: Espejo en `aecb-cc/scripts/py/` y addons sincronizados por `sync_harness.py`.
- **Artefactos**: `scripts/py/sonar_audit.py`, `scripts/py/security_audit.py`, `scripts/py/supply_chain_audit.py`, `scripts/py/audit_plugin_parity.py`, `scripts/py/sync_harness.py`, `scripts/py/format_commit.py`, `scripts/py/backlog_issue_body.py`, `scripts/py/toggle_gemini_mcp.py`, `scripts/py/workspace_audit.py`, `scripts/py/live_status_render.py`, `scripts/py/self_improve.py`, `scripts/py/gemini_deep_ops.py`, `scripts/py/optimize_catalog_tokens.py`, `aecb-cc/package.json`, `aecb-llm/scripts/py/`.

## 2. Verificación y Criterios de Aceptación

- [x] Tarea implementada y verificada contra criterios de aceptación.

## 4. Metadatos de Integración y Commit

- **Rama / PR**: `chore/scripts/parity-exclusions-and-dead-code`
- **Commit SHA**: `f60f57e`
- **Fecha**: `2026-12-06 20:26:12`
- **Gobernanza**: Quality Gate A / markdownlint OK
