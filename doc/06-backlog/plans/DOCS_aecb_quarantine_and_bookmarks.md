# Fase 3: Documentación y notas de versión — Arquitectura Quarantine-then-Act y bookmarks atómicos

> **ID de Tarea**: `feat/aecb/issue-249`
> **Fecha**: `2026-12-14` | **Autor/Rol**: `Antigravity / arquitecto`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/06-backlog/plans/DOCS_aecb_quarantine_and_bookmarks.md`

---

## 0. Estado actual

La implementación de la issue [#249](https://github.com/AECB75/aecb/issues/249) formaliza la arquitectura **Quarantine-then-Act** con perfiles lectores en cuarentena (`agents/quarantine-reader.md` y `aecb-secdev/agents/secdev-quarantine-reader.md`), el módulo stdlib [`scripts/py/bookmarks.py`](../../../scripts/py/bookmarks.py) sobre `.agents/bookmarks.json` con escritura atómica e idempotente (`file_lock` + `write_atomic`), su integración en [`drift_gc.py`](../../../scripts/py/drift_gc.py) y [`backlog_gh.py`](../../../aecb-factory/scripts/py/backlog_gh.py) (`--incremental`), y la documentación y pruebas de concurrencia/corrupción con paridad `aecb-agy` ↔ `aecb-cc`.

## 1. Contexto y objetivos

- **Problema**: Las automatizaciones y tareas de triaje sobre contenido externo no confiable (issues, comentarios, feeds, logs de terceros) corren riesgo de *prompt injection* si el lector conserva permisos de escritura/shell, y las rutinas recurrentes reprocesan elementos ya vistos sin cursores persistentes.
- **Objetivo**: Separar estrictamente la lectura en cuarentena (devolviendo resúmenes marcados como `untrusted`) de la actuación con privilegios, persistir cursores atómicos por fuente en `.agents/bookmarks.json` y mantener documentación y paridad verificables en `doc/STATUS.md`, `doc/LOG.md` y `doc/00-governance/MANUAL_WORKFLOW.md`.
- **Alcance**: `scripts/py/bookmarks.py`, `drift_gc.py`, `backlog_gh.py`, `backlog.py`, `workspace_audit.py`, `workflow_skeleton.py`, `sync_harness.py`, `agents/quarantine-reader.md`, `aecb-secdev/`, `rules/AGENTS.md`, `harnesses.json`, `doc/STATUS.md`, `doc/LOG.md`, `doc/00-governance/MANUAL_WORKFLOW.md` y `doc/06-backlog/plans/`.
- **Fuera de alcance**: Cambios ajenos a `#249` en `AGENTS.md` raíz o `aecb-cc/packs/mods/`.

## 2. Notas de versión

- **feat (`CA-01`)**: Creados [`agents/quarantine-reader.md`](../../../agents/quarantine-reader.md) y [`aecb-secdev/agents/secdev-quarantine-reader.md`](../../../aecb-secdev/agents/secdev-quarantine-reader.md) con `tools: Read, Grep, Glob`, `disallowedTools` explícito para escritura/shell/red, `model: flash`, `effort: low` y contrato de salida `untrusted: true`. Reforzado [`workspace_audit.py`](../../../scripts/py/workspace_audit.py) para auditar `_tools_block(frontmatter)` sin falsos positivos sobre `disallowedTools`.
- **feat (`CA-02`)**: Añadido [`scripts/py/bookmarks.py`](../../../scripts/py/bookmarks.py) (stdlib `0 $`, `file_lock` + mutex intra-proceso + reintentos Windows NTFS + `write_atomic` + `redact_secrets` + recuperación ante JSON corrupto) e integrado en [`drift_gc.py`](../../../scripts/py/drift_gc.py) (`drift_gc`, además de incluir `bookmarks.json` en `AGENT_JSON_NAMES`) y [`backlog_gh.py`](../../../aecb-factory/scripts/py/backlog_gh.py) / [`backlog.py`](../../../scripts/py/backlog.py) (`backlog_gh_sync` y flag `--incremental`), más fuente `triage`.
- **docs (`CA-03`)**: Documentado Quarantine-then-Act y `.agents/bookmarks.json` en [`rules/AGENTS.md`](../../../rules/AGENTS.md) (dentro del límite `<= 2048 B` en `SessionStart`), [`secdev-appsec-controls`](../../../aecb-secdev/skills/secdev-appsec-controls/SKILL.md), [`quarantine-then-act.md`](../../../aecb-secdev/skills/secdev-appsec-controls/references/quarantine-then-act.md) y [`secdev-triage.md`](../../../aecb-secdev/commands/secdev-triage.md). Tests TDD de concurrencia, corrupción e integración en [`test_bookmarks.py`](../../../scripts/py/tests/test_bookmarks.py) y [`test_quarantine_and_bookmarks.py`](../../../scripts/py/tests/test_quarantine_and_bookmarks.py).
- **parity (`CA-04`)**: Capacidades `quarantine_reader` y `atomic_bookmarks` declaradas en [`harnesses.json`](../../../harnesses.json), espejado completo en `aecb-cc/` vía [`sync_harness.py`](../../../scripts/py/sync_harness.py), inclusión en perfil `generic` de `aecb-sync.{sh,ps1}` y validación `sonar_audit.py` Rating A.
- **Retrocompatibilidad**: `100 % retrocompatible`.

## 3. Espina documental

- [x] Sin ADR requerido (extensión aditiva sobre `file_lock.py`, `drift_gc.py`, `backlog_gh.py`, `workspace_audit.py` y `aecb-secdev`).
- [x] [`rules/AGENTS.md`](../../../rules/AGENTS.md) y [`secdev-appsec-controls`](../../../aecb-secdev/skills/secdev-appsec-controls/SKILL.md) actualizados.
- [x] [`doc/00-governance/MANUAL_WORKFLOW.md`](../../00-governance/MANUAL_WORKFLOW.md) actualizado con `aecb bookmarks`.
- [x] Diagrama Mermaid incluido en [`PLAN_aecb_quarantine_and_bookmarks.md`](PLAN_aecb_quarantine_and_bookmarks.md).
- [x] [`doc/STATUS.md`](../../STATUS.md) y [`doc/LOG.md`](../../LOG.md) actualizados con el hito `#249`.
- [x] Rama `feat/*` (sin postmortem requerido).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: ningún documento cita rutas inexistentes (`map_docs.py` `0` enlaces rotos y `doc_templates.py check` `0`).
- [x] **CA-02**: módulos, subagentes, tests unitarios y documentación verificados con paridad `aecb-agy` ↔ `aecb-cc`.

## 5. Paridad antigravity ↔ claude

[`sync_harness.py`](../../../scripts/py/sync_harness.py) mantiene espejados `bookmarks.py`, `drift_gc.py`, `backlog.py`, `backlog_gh.py`, `workspace_audit.py`, `workflow_skeleton.py`, `agents/quarantine-reader.md` y `rules/AGENTS.md` en `aecb-cc/`. [`harnesses.json`](../../../harnesses.json) registra `quarantine_reader` y `atomic_bookmarks`, y el addon autónomo `aecb-secdev/` comparte `secdev-quarantine-reader.md` y `secdev-appsec-controls` en ambos manifiestos.

## 6. Preguntas abiertas

- Sin preguntas abiertas pendientes (`P-01` resuelta en el `REQ`).

## 7. Referencias

- [`REQ_aecb_quarantine_and_bookmarks.md`](REQ_aecb_quarantine_and_bookmarks.md), [`PLAN_aecb_quarantine_and_bookmarks.md`](PLAN_aecb_quarantine_and_bookmarks.md)
- [`doc/STATUS.md`](../../STATUS.md) | [`doc/LOG.md`](../../LOG.md) | [`doc/00-governance/MANUAL_WORKFLOW.md`](../../00-governance/MANUAL_WORKFLOW.md)
