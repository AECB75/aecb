---
title: "**Integrar dos modos de operación: `auto` (commit + PR + auto-merge en verde) y `manual` (guardrails por acción)**"
status: COMPLETED
completed_at: "2026-12-04 02:12:50"
---

# TODO: **Integrar dos modos de operación: `auto` (commit + PR + auto-merge en verde) y `manual` (guardrails por acción)**

## 1. Descripción de la Tarea

- **Estado**: COMPLETED
- **Fecha de Finalización**: 2026-12-04 02:12:50

### Detalle Original

<!-- aecb-task: id=operation-modes-auto-manual epic=plugin-autonomo-y-modos issue=175 -->
- **Motivación**: Permitir alternar por configuración (`aecb_config.py`: `workflow.mode` / `AECB_WORKFLOW_MODE`) entre flujo totalmente autónomo y flujo supervisado.
- **Criterios de aceptación**:
  - **Modo `auto`**: los flujos de TODO/issues ejecutan commit, creación de PR y auto-merge automáticamente **solo** si todos los tests y quality gates pasan en verde (`exit 0`).
  - **Modo `manual`** (por defecto): salta un guardrail explícito de confirmación ante cada commit, PR, push o acción destructiva.
- **Paridad**: Misma configuración y hooks en `aecb` y `claude`.
- **Artefactos**: `scripts/py/aecb_config.py`, `scripts/py/complete_task_pr.py`, `scripts/py/hook_safety.py`, `rules/AGENTS.md`, tests unitarios. Al implementarlo, alinear los textos que aún dicen "sin auto-merge" sin matizar (`skills/engineering-lifecycle/SKILL.md`, `agents/lifecycle-coordinator.md`, plantilla y `REVIEW` de fase 4, `MANUAL_WORKFLOW.md`, `complete_task_pr.py`).

## 2. Verificación y Criterios de Aceptación

- [x] Tarea implementada y verificada contra criterios de aceptación.

## 4. Metadatos de Integración y Commit

- **Rama / PR**: `feat/aecb/operation-modes`
- **Commit SHA**: `c40d372`
- **Fecha**: `2026-12-04 02:12:50`
- **Gobernanza**: Quality Gate A / markdownlint OK
