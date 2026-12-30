# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `dynamic_workflows_sqlite`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_dynamic_workflows_sqlite.md` (Issue `#258`)

---

## 0. Estado actual

Esta entrega añade los 6 patrones reutilizables de *Dynamic Workflows*, soporte opcional de `token_budget` en `task_graph.py` y un adaptador opcional `sqlite3` stdlib para el estado compartido de `backlog.py` (`.git/aecb-backlog/state.db`), manteniendo **100 % Python 3.12+ stdlib** (`$0`, `0` dependencias nuevas).

## 1. Contexto y objetivos

- **Problema**: Faltaban plantillas estándar para los 6 patrones de workflows dinámicos, límites de presupuesto de tokens en DAGs multi-agente y un almacenamiento transaccional SQLite opcional cuando varios agentes compiten por estado.
- **Objetivo**: Documentar los módulos nuevos, la configuración opt-in de SQLite, la compatibilidad retroactiva y las pruebas aplicadas.
- **Alcance**: Plan [`PLAN_dynamic_workflows_sqlite.md`](../06-backlog/plans/PLAN_dynamic_workflows_sqlite.md), estas notas de versión y `skills/dynamic-workflow-mode/`.
- **Fuera de alcance**: Cambiar el backend por defecto de `backlog.py` o añadir dependencias de terceros.

## 2. Notas de versión (`#258`)

- **feat**:
  - `scripts/py/workflow_patterns.py` (nuevo, espejado en `MIRRORED_PY_MODULES`): catálogo de los 6 patrones (`classify-and-act`, `fan-out-and-synthesize`, `adversarial-verification`, `generate-and-filter`, `tournament`, `loop-until-done`), normalización de alias, constructor DAG compatible con `task_graph.py`, generador `@workflows.define` y validador compatible con `agent_runner.validate_workflow_source`.
  - `scripts/py/task_graph.py`: incorpora `pattern`, `token_budget`, `estimated_tokens`, `tokens_used`, `TokenBudgetExceededError`, `token_budget_status`, `check_token_budget`, subcomando CLI `plan` y enforcement en `validate`, `verify`, `status` y `run_node_with_runner` (soportando `last_turn_usage` del SDK y contadores planos CLI).
  - `skills/dynamic-workflow-mode/SKILL.md` y `skills/dynamic-workflow-mode/references/patterns.md`: catálogo conciso de los 6 patrones con *progressive disclosure* y `## Gotchas`, cumpliendo `workflow_skeleton.py` y `optimize_catalog_tokens.py`.
  - `scripts/py/backlog_sqlite.py` (nuevo, espejado en `MIRRORED_PY_MODULES`): adaptador `sqlite3` stdlib para `.git/aecb-backlog/state.db` con `BEGIN IMMEDIATE`, `timeout`/`busy_timeout` acotado, `PRAGMA journal_mode=WAL` opcional seguro y helpers `migrate_json_to_sqlite` / `export_sqlite_to_json`.
  - `scripts/py/backlog_store.py`, `scripts/py/backlog.py` y `scripts/py/aecb_config.py`: opt-in explícito mediante `AECB_BACKLOG_STORE=sqlite`, `--store sqlite` o `backlog.store = "sqlite"` (`AECB_BACKLOG_SQLITE_WAL=0` para desactivar WAL).
  - Tests: `scripts/py/tests/test_workflow_patterns.py`, `scripts/py/tests/test_backlog_sqlite.py`, más ampliaciones en `test_task_graph.py` y `test_backlog.py`.
- **Retrocompatibilidad**: `100 % retrocompatible` (`state.json` sigue siendo el backend por defecto sin migración automática; grafos sin `token_budget` mantienen el mismo comportamiento y serialización).

## 3. Espina documental

- [x] Sin ADR nuevo: extensión modular compatible con `ADR-0005` y `task_graph.py`.
- [x] Skill `dynamic-workflow-mode` y `references/patterns.md` actualizados.
- [x] Diagrama Mermaid incluido en `PLAN_dynamic_workflows_sqlite.md`.
- [x] `TODO.md` y archivo en `doc/06-backlog/done/` actualizados con `archive_todo.py`.
- [x] Postmortem no requerido (rama `feat/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: ningún documento cita scripts, rutas o flujos inexistentes (validado con `map_docs.py` y `consumer_refs.py`).

## 5. Paridad aecb-agy ↔ aecb-cc

Todos los módulos Python y `skills/dynamic-workflow-mode/` se editan en la raíz y se espejan en `aecb-cc/` mediante `sync_harness.py`.

## 6. Preguntas abiertas

- **P-01**: Sin preguntas abiertas para `#258`.

## 7. Referencias

- [`PLAN_dynamic_workflows_sqlite.md`](../06-backlog/plans/PLAN_dynamic_workflows_sqlite.md)
- [`scripts/py/workflow_patterns.py`](../../aecb-factory/scripts/py/workflow_patterns.py)
- [`scripts/py/backlog_sqlite.py`](../../aecb-factory/scripts/py/backlog_sqlite.py)
- Issue `#258`
