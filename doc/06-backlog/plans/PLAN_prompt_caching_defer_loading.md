# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `feat-prompt-caching-defer-loading`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `LISTO PARA EJECUCIÓN`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_prompt_caching_defer_loading.md`

---

## 0. Estado actual

- `scripts/py/prompt_audit.py` audita cinco familias de defectos (`instruction_booster`, `reasoning_scaffold`, `mandatory_delegation`, `broken_reference`, `contradiction`), pero no detecta variables ni datos dinámicos (timestamps, fechas, rama git actual, telemetría) dentro del prefijo estático de `AGENTS.md`, `CLAUDE.md` o `aecb-cc/scripts/hooks/session_start_rules.py`.
- `aecb-cc/scripts/hooks/session_start_rules.py` añade contexto dinámico (`worktree_notice`, `backlog_brief`) al final de las reglas estáticas, pero sin envolverlo en `<system-reminder>`.
- `skills/strategic-compact/SKILL.md` no documenta ni aplica el patrón de *cache-safe forking* al compactar.
- `aecb-llm/scripts/py/mcp_search.py` y `aecb-llm/scripts/py/mcp_proxy_tools.py` mantienen 4 meta-tools fijas para preservar la caché, pero no exponen metadatos `defer_loading` para el descubrimiento bajo demanda.

## 1. Contexto y objetivos

- **Problema**: Cualquier dato dinámico en el prefijo estático del prompt rompe toda la caché de prefijo (*prompt caching*), y la ausencia de metadatos `defer_loading` y guía de *cache-safe forking* dificulta reutilizar caché en compactaciones y descubrimiento MCP.
- **Objetivo**: Añadir la regla `prompt_cache_hygiene` en `prompt_audit.py`, envolver el sufijo dinámico de `session_start_rules.py` en `<system-reminder>`, documentar y aplicar *cache-safe forking* en `skills/strategic-compact/SKILL.md`, y exponer metadatos compatibles con `defer_loading` en `mcp_search.py` y `mcp_proxy_tools.py`.
- **Alcance**: `CA-01`, `CA-02`, `CA-03`, `CA-04` de la GitHub Issue `#251`.
- **Fuera de alcance**: Cambios en `mcp_catalog_cache.py` (se mantiene `SCHEMA_VERSION = 1`), dependencias externas o ficheros fuera de Python 3.12+ stdlib.

## 2. Diseño

```mermaid
flowchart LR
    Prefix["AGENTS.md / CLAUDE.md / session_start_rules.py"] --> Audit["prompt_audit.py (prompt_cache_hygiene)"]
    Audit --> Advice["Mover al final o <system-reminder>"]
    SSR["session_start_rules.py"] --> Reminder["wrap_system_reminder(extra)"]
    Compact["strategic-compact/SKILL.md"] --> Fork["Cache-safe forking"]
    Proxy["mcp_proxy_tools.py"] --> Fixed["4 meta-tools (defer_loading: false)"]
    Search["mcp_search.py / describe_tool"] --> Deferred["Herramientas descubiertas (defer_loading: true)"]
```

- **Patrones**:
  - `scripts/py/prompt_audit.py`: nueva familia `FAM_CACHE_HYGIENE = "prompt_cache_hygiene"` (`SEV_HIGH`), `TARGET_PY_FILES = ("aecb-cc/scripts/hooks/session_start_rules.py",)`, detección en prefijo estático Markdown (`<= 30` líneas y antes de un encabezado dinámico/sufijo contextual o fuera de bloques `<system-reminder>`) y en el prefijo estático Python de `session_start_rules.py`. Excluye bloques `<system-reminder>` (soportando apertura/cierre en la misma línea o multilínea).
  - `aecb-cc/scripts/hooks/session_start_rules.py`: función `wrap_system_reminder(text)` que envuelve `extra` (en `build_response`) y `worktree_notice` (en `only_mode`) en `<system-reminder>...</system-reminder>`, manteniendo intacto el prefijo estático.
  - `skills/strategic-compact/SKILL.md`: sección `### Cache-Safe Forking (Prompt Caching Hygiene)` con guía operativa y lista de verificación para reutilizar el mismo system prompt y definiciones de herramientas al compactar, respetando `prompt_audit.py` (`0` boosters).
  - `aecb-llm/scripts/py/mcp_search.py`: `DEFER_LOADING_KEY = "defer_loading"`, campo `defer_loading: bool = True` en `ToolSearchHit` emitido en `to_dict()`.
  - `aecb-llm/scripts/py/mcp_proxy_tools.py`: `K_DEFER_LOADING = "defer_loading"`, parámetro `defer_loading: bool = False` en `_tool()` (las 4 meta-tools fijas declaran `defer_loading: False` para permanecer en el prefijo cacheado) y `describe_tool` añade `defer_loading: True` para indicar carga bajo demanda del esquema completo.

## 3. Pasos (TDD)

- [ ] **RED**: Añadir pruebas unitarias en `scripts/py/tests/test_prompt_audit.py`, `aecb-llm/scripts/py/tests/test_mcp_search.py` y `aecb-llm/scripts/py/tests/test_mcp_proxy_tools.py` para `prompt_cache_hygiene`, `wrap_system_reminder` y `defer_loading`.
- [ ] **GREEN**: Implementar `CA-01`, `CA-02` y `CA-03` en `scripts/py/prompt_audit.py`, `aecb-cc/scripts/hooks/session_start_rules.py`, `skills/strategic-compact/SKILL.md`, `aecb-llm/scripts/py/mcp_search.py` y `aecb-llm/scripts/py/mcp_proxy_tools.py`.
- [ ] **REFACTOR**: Comprobar métricas SonarQube Rating A (`S104 <= 800`, `S3776 <= 15`, `S107 <= 7`, `S1192 = 0`, `S108 = 0`) y pureza Python 3.12+ stdlib.
- [ ] **VERIFY**: Ejecutar `sync_harness.py`, `archive_todo.py`, `pytest`, `language_purity.py`, `markdown_lint.py`, `sonar_audit.py`, `prompt_audit.py --check`, `harness_audit.py --check`, `map_docs.py`, `consumer_refs.py`, `doc_templates.py`, `audit_plugin_parity.py` y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Python 3.12+ stdlib pura, `0` dependencias externas, `100 %` retrocompatible y verificación determinista `$0`. | `F-01` |
| **Debilidades** | La heurística regex de `prompt_cache_hygiene` solo inspecciona `AGENTS.md`, `CLAUDE.md` y `session_start_rules.py`. | `D-02` |
| **Oportunidades** | Base reutilizable para auditar higiene de caché en otros hooks y skills futuros. | `O-01` |
| **Amenazas** | Falsos positivos en fechas o menciones dentro de documentación estática o sufijos contextuales. Mitigado limitando al prefijo estático y excluyendo `<system-reminder>` y sufijos dinámicos. | `A-01` |

- **Veredicto**: `GO`.

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Emitir `defer_loading` en `ToolSearchHit`, `definitions()` y `describe_tool` sin tocar `mcp_catalog_cache.py` | Cambiar `SCHEMA_VERSION` en `mcp_catalog_cache.py` | Ninguna migración de caché en disco | Los metadatos `defer_loading` no se persisten por herramienta individual en la caché |
| Envolver `extra` en `<system-reminder>` solo cuando no está vacío | Envolver el bloque completo de reglas | Mínimo cambio en `session_start_rules.py` | Ninguno relevante; preserva todos los presupuestos de bytes cuando `extra=""` |
| Marcar las 4 meta-tools fijas con `defer_loading: false` | Marcar `describe_tool`/`call_tool` como `defer_loading: true` | La superficie fija de 4 herramientas permanece estable en caché | Si un cliente desea diferir meta-tools, deberá configurarlo externamente |

## 6. Riesgos y rollback

- **Riesgo**: Un patrón regex demasiado amplio en `prompt_audit.py` genera `HIGH` falsos en el repositorio actual. **Mitigación**: verificar `prompt_audit.py --check` (`0` `HIGH`) y cubrir exenciones `<system-reminder>` / sufijo contextual con tests.
- **Riesgo**: Desincronización entre la raíz y `aecb-cc/` tras editar `prompt_audit.py` o `skills/strategic-compact/SKILL.md`. **Mitigación**: ejecutar `python3 scripts/py/sync_harness.py --repo-root .` y comprobar `--check`.
- **Rollback**: `git revert <sha-del-squash>` seguido de `python3 scripts/py/sync_harness.py --repo-root .`.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [ ] **CA-01**: Nueva regla `prompt_cache_hygiene` en `scripts/py/prompt_audit.py` que detecta datos dinámicos (timestamps, fechas, rama git, telemetría) en el prefijo estático de `AGENTS.md`, `CLAUDE.md` o `aecb-cc/scripts/hooks/session_start_rules.py`, recomendando moverlos al final o como `<system-reminder>`, y pasando el repo actual con `0` `HIGH`.
- [ ] **CA-02**: Documentar y aplicar en `skills/strategic-compact/SKILL.md` el patrón de *cache-safe forking*.
- [ ] **CA-03**: Añadir metadatos compatibles con `defer_loading` en `aecb-llm/scripts/py/mcp_search.py` y `aecb-llm/scripts/py/mcp_proxy_tools.py` para descubrimiento bajo demanda sin invalidar la caché de prefijo.
- [ ] **CA-04**: Tests unitarios en `scripts/py/tests/test_prompt_audit.py` y `aecb-llm/scripts/py/tests/`, SonarQube Rating A y `sync_harness.py --check` `IN_SYNC`.

## 8. Paridad aecb-agy ↔ aecb-cc

- `scripts/py/prompt_audit.py` y `skills/strategic-compact/SKILL.md` se espejan automáticamente en `aecb-cc/` mediante `sync_harness.py`.
- `aecb-llm` es compartido por ambos harness y expone exactamente el mismo contrato `defer_loading`.
- Asimetría declarada existente: `aecb-cc/scripts/hooks/session_start_rules.py` es exclusivo de Claude Code (Antigravity carga `rules/AGENTS.md` de forma nativa).

## 9. Preguntas abiertas

- **P-01**: Número máximo de líneas consideradas prefijo estático en `AGENTS.md`/`CLAUDE.md`. Por defecto: `30` líneas (`STATIC_PREFIX_MAX_LINES = 30`).
- **P-02**: Valor de `defer_loading` para las 4 meta-tools fijas del proxy MCP. Por defecto: `False` en las 4 meta-tools fijas y `True` en herramientas descubiertas vía `search_tools` / `describe_tool`.

## 10. Referencias

- GitHub Issue `#251`
- `scripts/py/prompt_audit.py`
- `aecb-cc/scripts/hooks/session_start_rules.py`
- `skills/strategic-compact/SKILL.md`
- `aecb-llm/scripts/py/mcp_search.py`
- `aecb-llm/scripts/py/mcp_proxy_tools.py`
- `doc/05-changelog/DOCS_prompt_caching_defer_loading.md`
