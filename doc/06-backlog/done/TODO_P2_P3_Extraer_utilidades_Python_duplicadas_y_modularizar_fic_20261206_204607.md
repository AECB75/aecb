---
title: "**[P2/P3] Extraer utilidades Python duplicadas y modularizar ficheros >400/800 líneas (`backlog.py`, `self_improve.py`, `audit-docs.py`)**"
status: COMPLETED
completed_at: "2026-12-06 20:46:07"
---

# TODO: **[P2/P3] Extraer utilidades Python duplicadas y modularizar ficheros >400/800 líneas (`backlog.py`, `self_improve.py`, `audit-docs.py`)**

## 1. Descripción de la Tarea

- **Estado**: COMPLETED
- **Fecha de Finalización**: 2026-12-06 20:46:07

### Detalle Original

  <!-- aecb-task: id=audit-p2-dedup-split-oversized deps=audit-p2-parity-exclusions-dead-code epic=auditoria-integral-2026-12-06 issue=221 -->
- **Motivación**: `backlog.py` (1,435 L), `self_improve.py` (933 L) y `audit-docs.py` (814 L) superan el límite máximo de 800 líneas (`rules/AGENTS.md:16`) y otros 15 módulos superan 400 líneas; además existen 10 `repo_root()`, 16 helpers JSON, 6 parsers de frontmatter, 4 regex de secretos, duplicados directos en `aecb-llm` respecto a módulos ya espejados (`aecb_config.py`, `aecb_private.py`) y duplicidad de perfiles entre `.ps1`/`.sh`.
- **Criterios de aceptación**: Rama sugerida `refactor/py/dedup-and-split-oversized`; cero módulos por encima de 800 L (objetivo <=400 L), `sonar_audit.py` verificando tamaño de fichero, utilidades compartidas consolidadas (incluyendo reuso en `aecb-llm` y `doctor_core.py`) y suite completa en verde.
- **Paridad**: Módulos divididos declarados en `MIRRORED_PY_MODULES` de `sync_harness.py` y verificados en `aecb-cc`.
- **Artefactos**: `scripts/py/backlog.py`, `scripts/py/self_improve.py`, `skills/docs-governance/scripts/audit-docs.py`, `scripts/py/doctor_core.py`, `scripts/py/doctor_agy.py`, `aecb-cc/scripts/py/doctor_claude.py`, `aecb-llm/scripts/py/aecb_llm_env.py`, `aecb-llm/scripts/py/aecb_llm_tools.py`, `scripts/py/sync_harness.py`.

## 2. Verificación y Criterios de Aceptación

- [x] Tarea implementada y verificada contra criterios de aceptación.

## 3. Entregables y Notas de Cierre

Modularizados backlog.py, self_improve.py y audit-docs.py (<=400 L/modulo, 0 ficheros >800 L); anadido check S104 <=800 L en sonar_audit.py; consolidados doctor_checks.py y aecb_llm_env/tools.

## 4. Metadatos de Integración y Commit

- **Rama / PR**: `refactor/py/dedup-and-split-oversized`
- **Commit SHA**: `a0174a0`
- **Fecha**: `2026-12-06 20:46:07`
- **Gobernanza**: Quality Gate A / markdownlint OK
