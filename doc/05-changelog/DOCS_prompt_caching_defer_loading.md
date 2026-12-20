# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `feat-prompt-caching-defer-loading`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_prompt_caching_defer_loading.md`

---

## 0. Estado actual

Antes de esta entrega, `prompt_audit.py` no auditaba datos dinámicos en el prefijo estático de `AGENTS.md`, `CLAUDE.md` ni `aecb-cc/scripts/hooks/session_start_rules.py`, `session_start_rules.py` no envolvía el contexto dinámico en `<system-reminder>`, `skills/strategic-compact/SKILL.md` no documentaba *cache-safe forking* y el proxy MCP de `aecb-llm` no declaraba `defer_loading`.

## 1. Contexto y objetivos

- **Problema**: Los datos dinámicos en el prefijo estático invalidan *prompt caching* y las herramientas descubiertas bajo demanda no declaraban `defer_loading`.
- **Objetivo**: Documentar los cambios de higiene de caché, `<system-reminder>`, *cache-safe forking* y `defer_loading` MCP para la GitHub Issue `#251`.
- **Alcance**: `CA-01`, `CA-02`, `CA-03`, `CA-04` (`PLAN_prompt_caching_defer_loading.md`).
- **Fuera de alcance**: Cambios en `mcp_catalog_cache.py` o nuevas dependencias externas.

## 2. Notas de versión

- **feat**:
  - `scripts/py/prompt_audit.py`: añade `FAM_CACHE_HYGIENE = "prompt_cache_hygiene"`, `TARGET_PY_FILES = ("aecb-cc/scripts/hooks/session_start_rules.py",)`, detección de timestamps/fechas/rama git/telemetría en el prefijo estático con exención de `<system-reminder>` y sufijo contextual, y recomendación explícita de moverlos al final o a `<system-reminder>`.
  - `aecb-cc/scripts/hooks/session_start_rules.py`: añade `wrap_system_reminder()` y envuelve el contexto dinámico (`extra` en `build_response()` y `worktree_notice` en `only_mode()`) en `<system-reminder>`.
  - `skills/strategic-compact/SKILL.md`: documenta y aplica el patrón *cache-safe forking* (mismo system prompt, mismas definiciones de herramientas, instrucción de compactación y `<system-reminder>` al final).
  - `aecb-llm/scripts/py/mcp_search.py`: añade `DEFER_LOADING_KEY = "defer_loading"` y `defer_loading: bool = True` en `ToolSearchHit` / `to_dict()`.
  - `aecb-llm/scripts/py/mcp_proxy_tools.py`: añade `K_DEFER_LOADING = "defer_loading"`, marca las 4 meta-tools fijas con `defer_loading: False` en `definitions()` y añade `defer_loading: True` a las respuestas de `describe_tool`.
- **fix**: Ninguno.
- **perf / sec**: Cero dependencias nuevas (Python 3.12+ stdlib pura); preserva la caché de prefijo en sesiones largas y compactaciones sin alterar el control RBAC ni las marcas `untrusted: true`.
- **Retrocompatibilidad**: `100 % retrocompatible`. `ToolSearchHit(..., defer_loading=True)` tiene valor por defecto; `session_start_rules.build_response()` mantiene intactos los presupuestos de bytes cuando `extra=""`.

## 3. Espina documental

- [x] Plan y documentación de entrega creados (`PLAN_prompt_caching_defer_loading.md` y `DOCS_prompt_caching_defer_loading.md`).
- [x] Espejos de `aecb-cc/` regenerados con `python3 scripts/py/sync_harness.py --repo-root .`.
- [x] `doc/06-backlog/TODO.md` y archivo en `doc/06-backlog/done/` actualizados al cierre de la tarea.
- [x] No aplica postmortem (rama `feat/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: Regla `prompt_cache_hygiene` en `scripts/py/prompt_audit.py` cubriendo `AGENTS.md`, `CLAUDE.md` y `aecb-cc/scripts/hooks/session_start_rules.py`, con `0` hallazgos `HIGH` en el repositorio actual.
- [x] **CA-02**: Patrón *cache-safe forking* documentado y aplicado en `skills/strategic-compact/SKILL.md`.
- [x] **CA-03**: Metadatos `defer_loading` añadidos en `aecb-llm/scripts/py/mcp_search.py` y `aecb-llm/scripts/py/mcp_proxy_tools.py`.
- [x] **CA-04**: Pruebas unitarias, SonarQube Rating A y `sync_harness.py --check` `IN_SYNC` verificados.

## 5. Paridad aecb-agy ↔ aecb-cc

- `scripts/py/prompt_audit.py` y `skills/strategic-compact/SKILL.md` se espejan en `aecb-cc/` vía `sync_harness.py`.
- `aecb-llm` es común a ambos harness con paridad total de `defer_loading`.
- Asimetría declarada existente: `aecb-cc/scripts/hooks/session_start_rules.py` solo aplica a Claude Code.

## 6. Preguntas abiertas

- Ninguna pendiente para el alcance de la Issue `#251`.

## 7. Referencias

- GitHub Issue `#251`
- `doc/06-backlog/plans/PLAN_prompt_caching_defer_loading.md`
- `scripts/py/prompt_audit.py`
- `aecb-cc/scripts/hooks/session_start_rules.py`
- `skills/strategic-compact/SKILL.md`
- `aecb-llm/scripts/py/mcp_search.py`
- `aecb-llm/scripts/py/mcp_proxy_tools.py`
