---
title: "**Automejora y autodescubrimiento orientado a balance coste/rendimiento desde historial de sesiones**"
status: COMPLETED
completed_at: "2026-12-04 02:09:09"
---

# TODO: **Automejora y autodescubrimiento orientado a balance coste/rendimiento desde historial de sesiones**

## 1. Descripción de la Tarea

- **Estado**: COMPLETED
- **Fecha de Finalización**: 2026-12-04 02:09:09

### Detalle Original

<!-- aecb-task: id=self-improve-cost-perf epic=plugin-autonomo-y-modos issue=174 -->
- **Motivación**: Analizar el historial de sesiones y observaciones para proponer e implementar nuevas skills, agentes o hooks optimizando el balance coste (tokens en catálogo/contexto) vs rendimiento (ahorro de tiempo/pasos repetidos).
- **Criterios de aceptación**: Scoring coste/rendimiento en `self_improve.py --discover`, filtro automático de `consumer_refs` y rutas absolutas locales, síntesis de artefactos pasando los 4 gates (`AgentShield`, `Budget Gate`, `Smoke-Test`, confirmación según modo).
- **Paridad**: Mismo motor Python en `aecb` y `claude`.
- **Artefactos**: `scripts/py/self_improve.py`, `scripts/py/tests/test_self_improve.py`, `skills/agent-self-evaluation/SKILL.md`.

## 2. Verificación y Criterios de Aceptación

- [x] Tarea implementada y verificada contra criterios de aceptación.

## 4. Metadatos de Integración y Commit

- **Rama / PR**: `feat/aecb/self-improve-cost-perf`
- **Commit SHA**: `d88e9a6`
- **Fecha**: `2026-12-04 02:09:09`
- **Gobernanza**: Quality Gate A / markdownlint OK
