# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `dynamic_workflows_sqlite`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_dynamic_workflows_sqlite.md` (Issue `#258`)

---

## 0. Estado actual

Se parte de un repositorio **100 % Python 3.12+ stdlib** (`0` dependencias externas, `0` archivos `.ps1`/`.sh`/`.js`/`.ts`):

- [`scripts/py/task_graph.py`](../../../aecb-factory/scripts/py/task_graph.py) (`436` L): valida DAGs en `.agents/task_graph.json`, orden topológico, fan-out/fan-in sobre worktrees y ejecución opcional con `agent_runner.select_runner`, pero carece de plantillas para los 6 patrones de *Dynamic Workflows* y de presupuesto de tokens (`token_budget`).
- [`skills/dynamic-workflow-mode/SKILL.md`](../../../skills/dynamic-workflow-mode/SKILL.md) (`137` L): define el contrato general de harnesses efímeros sin catálogo de los 6 patrones ni carpeta `references/`.
- [`scripts/py/backlog_store.py`](../../../scripts/py/backlog_store.py) (`383` L): persiste el estado compartido en `.git/aecb-backlog/state.json` con `file_lock` + `write_atomic`, sin respaldo opcional SQLite (`sqlite3` stdlib).
- [`scripts/py/aecb_config.py`](../../../scripts/py/aecb_config.py): resuelve configuración en 3 capas (`AECB_*` > `.governance/aecb.json` > `<AECB_ENV_DIR>/aecb/env.json`); aún no declara `backlog` en `PROJECT_KEYS`/`ENV_KEYS`.

## 1. Contexto y objetivos

- **Problema**: La Issue `#258` solicita catalogar y generar los 6 patrones reutilizables de *Dynamic Workflows*, acotar el consumo de tokens con `token_budget` opcional en `task_graph.json` y ofrecer un adaptador opt-in `sqlite3` stdlib para `.git/aecb-backlog/state.db` manteniendo `state.json` como valor por defecto.
- **Objetivo**: Cumplir CA-01..CA-04 en Python 3.12+ stdlib puro (`$0`), SonarQube Rating A (`S104 <= 800`, helpers nuevos compactos, `S3776 <= 15`, `S107 <= 7`, `S1192 = 0`, `S108 = 0`) y paridad 100 % vía `sync_harness.py`.
- **Alcance**: `scripts/py/workflow_patterns.py`, `scripts/py/task_graph.py`, `skills/dynamic-workflow-mode/SKILL.md`, `skills/dynamic-workflow-mode/references/patterns.md`, `scripts/py/backlog_sqlite.py`, `scripts/py/backlog_store.py`, `scripts/py/backlog.py`, `scripts/py/aecb_config.py`, `scripts/py/sync_harness.py`, tests unitarios/integración y espejos regenerados en `aecb-cc/`.
- **Fuera de alcance**: Migrar `state.json` a `state.db` automáticamente sin opt-in; introducir dependencias externas; modificar `agent_runner.py` o `file_lock.py`.

## 2. Diseño

```mermaid
flowchart LR
    SK["skills/dynamic-workflow-mode/"] -->|"doc + references"| WP["scripts/py/workflow_patterns.py"]
    WP -->|"plan + validate"| TG["scripts/py/task_graph.py"]
    TG -->|"validate_workflow_source"| AR["scripts/py/agent_runner.py"]
    BL["scripts/py/backlog.py"] --> BS["scripts/py/backlog_store.py"]
    BS -->|"defecto"| JSON["state.json (write_atomic)"]
    BS -->|"opt-in sqlite"| SQ["scripts/py/backlog_sqlite.py (state.db)"]
```

- **CA-01 (6 patrones)**:
  - Nuevo helper [`scripts/py/workflow_patterns.py`](../../../aecb-factory/scripts/py/workflow_patterns.py) (`<= 260` L, espejado en `MIRRORED_PY_MODULES`) con `VALID_PATTERNS` (`classify-and-act`, `fan-out-and-synthesize`, `adversarial-verification`, `generate-and-filter`, `tournament`, `loop-until-done`), normalización de alias con espacios (`"adversarial verification"`, `"loop until done"`), `build_pattern_graph`, `build_workflow_source` y `validate_pattern_workflow` (compatible con `agent_runner.validate_workflow_source`).
  - `skills/dynamic-workflow-mode/SKILL.md` (`<= 250` L, con `## Gotchas` antes de `## Paridad`) resume los 6 patrones y delega las plantillas detalladas a `skills/dynamic-workflow-mode/references/patterns.md` (*progressive disclosure*).
- **CA-02 (`token_budget`)**:
  - `TaskGraph` incorpora `pattern: str = ""` y `token_budget: Optional[int] = None`; `TaskNode` incorpora `estimated_tokens: int = 0` y `tokens_used: int = 0` (omitidos al serializar si valen `0`/`None` para preservar compatibilidad byte-a-byte con grafos heredados).
  - `validate`, `plan`, `status`, `verify` y `run_node_with_runner` validan el presupuesto antes y después de ejecutar nodos (extrayendo consumo tanto de `last_turn_usage` del SDK como de `total_tokens`/`input_tokens`/`output_tokens` de CLI), lanzando `TokenBudgetExceededError(TaskGraphError)`.
- **CA-03 (SQLite opt-in)**:
  - Nuevo helper [`scripts/py/backlog_sqlite.py`](../../../aecb-factory/scripts/py/backlog_sqlite.py) (`<= 220` L, espejado en `MIRRORED_PY_MODULES`) usando `sqlite3` stdlib en `.git/aecb-backlog/state.db` con `BEGIN IMMEDIATE`, `timeout`/`busy_timeout` acotado, `PRAGMA journal_mode=WAL` opcional seguro con fallback si el FS lo rechaza, `migrate_json_to_sqlite` y `export_sqlite_to_json`.
  - Activación estrictamente opt-in vía `AECB_BACKLOG_STORE=sqlite`, `--store sqlite` en `backlog.py` o `backlog.store = "sqlite"` en `aecb_config` (clave `"backlog"` registrada en `PROJECT_KEYS`/`ENV_KEYS`); por defecto sigue usando `state.json`.

## 3. Pasos (TDD)

- [x] **RED**: Crear `test_workflow_patterns.py`, `test_backlog_sqlite.py` y ampliar `test_task_graph.py` y `test_backlog.py`.
- [x] **GREEN**: Implementar `workflow_patterns.py`, `backlog_sqlite.py`, integración en `task_graph.py`, `backlog_store.py`, `backlog.py`, `aecb_config.py`, `sync_harness.py` y documentación en `skills/dynamic-workflow-mode/`.
- [x] **REFACTOR**: Verificar límites de líneas (`<= 260` L / `<= 220` L), complejidad cognitiva `<= 15`, sin literales duplicados y regenerar espejos con `sync_harness.py`.
- [x] **VERIFY**: Ejecutar `pytest`, `language_purity.py`, `markdown_lint.py`, `sonar_audit.py`, `prompt_audit.py --check`, `harness_audit.py --check`, `map_docs.py`, `consumer_refs.py`, `doc_templates.py`, `sync_harness.py --check`, `audit_plugin_parity.py` y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Modulariza patrones y SQLite en dos helpers stdlib compactos y reutiliza `agent_runner`, `aecb_config` y `file_lock` | `F-01` |
| **Debilidades** | Dos motores espejados más en `MIRRORED_PY_MODULES` | `D-01` |
| **Oportunidades** | Workflows dinámicos acotados en tokens y coordinación transaccional multi-agente sin dependencias externas | `O-01` |
| **Amenazas** | Migraciones accidentales o corrupción bajo contención; mitigado con opt-in estricto, `BEGIN IMMEDIATE`, `busy_timeout` y WAL opcional seguro | `A-01` |

- **Veredicto**: `GO`

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Desenrollar `loop-until-done` en DAG acotado (`iter-1..n -> check-1..n -> done-gate`) | Permitir ciclos en `task_graph.json` | Nodos acotados por `max_iters` | Ninguno |
| Mantener `state.json` por defecto y SQLite solo con opt-in explícito | Migrar automáticamente a `state.db` | Coexistencia de dos adaptadores | Ninguno |
| Guardar `references/patterns.md` junto a `SKILL.md` | Volcar plantillas JSON extensas en `SKILL.md` | Ninguno (mejor token budgeting) | Ninguno |

## 6. Riesgos y rollback

- **Riesgo**: Un filesystem sin soporte WAL falla al activar `PRAGMA journal_mode=WAL`. **Mitigación**: captura `sqlite3.OperationalError` y degrada al modo diario estándar, además de respetar `AECB_BACKLOG_SQLITE_WAL=0`.
- **Riesgo**: Grafos heredados sin `token_budget` cambian de comportamiento o formato JSON. **Mitigación**: campos opcionales omitidos al serializar cuando valen `None`/`0` y checks solo activos cuando `token_budget is not None`.
- **Rollback**: `git revert <sha-del-squash>` seguido de `python3 scripts/py/sync_harness.py --repo-root .`.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [x] **CA-01**: 6 patrones documentados en `skills/dynamic-workflow-mode/` y soportados por `scripts/py/workflow_patterns.py` + `task_graph.py`.
- [x] **CA-02**: `token_budget` opcional soportado en `validate`, `plan`, `status`, `verify` y `run_node_with_runner` sin romper grafos heredados.
- [x] **CA-03**: Adaptador opcional `sqlite3` stdlib en `scripts/py/backlog_sqlite.py` e integrado en `backlog_store.py` bajo opt-in estricto.
- [x] **CA-04**: Pruebas unitarias en verde, SonarQube Rating A y paridad `sync_harness.py --check` `IN_SYNC`.

## 8. Paridad aecb-agy ↔ aecb-cc

`workflow_patterns.py`, `backlog_sqlite.py`, `task_graph.py`, `backlog_store.py`, `backlog.py`, `aecb_config.py` y `skills/dynamic-workflow-mode/` se mantienen en la raíz y se espejan en `aecb-cc/` vía `sync_harness.py` (sin ediciones manuales en espejos).

## 9. Preguntas abiertas

- **P-01**: Sin preguntas abiertas bloqueantes para `#258`.

## 10. Referencias

- [`DOCS_dynamic_workflows_sqlite.md`](../../05-changelog/DOCS_dynamic_workflows_sqlite.md)
- [`scripts/py/workflow_patterns.py`](../../../aecb-factory/scripts/py/workflow_patterns.py)
- [`scripts/py/backlog_sqlite.py`](../../../aecb-factory/scripts/py/backlog_sqlite.py)
- Issue `#258`
