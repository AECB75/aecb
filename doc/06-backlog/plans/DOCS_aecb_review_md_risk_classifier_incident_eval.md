# Fase 3: Documentación y notas de versión — `REVIEW.md` por módulo, clasificador de riesgo de PR y bucle Incident -> Eval

> **ID de Tarea**: `feat/aecb/review-md-risk-incident-eval`
> **Fecha**: `2026-12-14` | **Autor/Rol**: `Antigravity / arquitecto`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/06-backlog/plans/DOCS_aecb_review_md_risk_classifier_incident_eval.md` (versión `v6.0.0`)

---

## 0. Estado actual

La implementación de la issue [#247](https://github.com/AECB75/aecb/issues/247) introduce la plantilla `REVIEW.md` por módulo, su validación en `doc_templates.py` y `workspace_audit.py`, el clasificador determinista de riesgo de PR en `complete_task_pr.py` y el bucle cerrado `Incident -> Eval` en `generate_postmortem.py` + `audit_eval.py`.

## 1. Contexto y objetivos

- **Problema**: Sin contrato `REVIEW.md` por módulo, sin clasificación de riesgo por rutas sensibles y sin conversión de incidentes/*reverts* a casos de regresión `$0`, las revisiones pierden foco y los defectos pasados carecen de barrera automática.
- **Objetivo**: Alinear la documentación (`doc/STATUS.md`, `doc/LOG.md`, `aecb-cc/README.md`, `REQ_` y `PLAN_`) con los artefactos implementados y espejados entre `aecb-agy` y `aecb-cc`.
- **Alcance**: `doc/STATUS.md`, `doc/LOG.md`, `aecb-cc/README.md`, `REQ_aecb_review_md_risk_classifier_incident_eval.md`, `PLAN_aecb_review_md_risk_classifier_incident_eval.md` y `DOCS_aecb_review_md_risk_classifier_incident_eval.md`.
- **Fuera de alcance**: Manuales de `#248` (`pr-steward`) y `#250` (`train`/`held-out` split), pendientes de sus respectivas issues.

## 2. Notas de versión (`v6.0.0`)

- **feat (`CA-01`)**: Nueva plantilla [`aecb-cc/project-template/REVIEW.md`](../../../aecb-cc/project-template/REVIEW.md) (copiada de forma no destructiva por [`install.ps1`](../../../install.ps1) e [`install.sh`](../../../install.sh)) y validación automática de secciones (`Bloqueantes`, `Nits ignorables`, `Evidencia exigida`) en [`doc_templates.py`](../../../scripts/py/doc_templates.py) y [`workspace_audit.py`](../../../scripts/py/workspace_audit.py).
- **feat (`CA-02`)**: Clasificador determinista de riesgo (`bajo|medio|alto`) en [`complete_task_pr.py`](../../../scripts/py/complete_task_pr.py) según rutas tocadas (`seguridad`, `auth`, `migraciones`, `infra`, `hooks/`), con detección de contratos `REVIEW.md` aplicables e inyección idempotente de `## Riesgo de revisión` en el cuerpo de la PR y `--review-only`.
- **feat (`CA-03`)**: Bucle `Incident -> Eval` en [`audit_eval.py`](../../../scripts/py/audit_eval.py) y [`generate_postmortem.py`](../../../scripts/py/generate_postmortem.py) con banco versionado [`.governance/eval-bank.json`](../../../.governance/eval-bank.json) (`$0`, escritura atómica con `file_lock`, confinamiento estricto de rutas, soporte `--register-eval`, `--register-postmortem`, `--register-revert` y `--regressions-only`).
- **Retrocompatibilidad**: `100 % retrocompatible`.

## 3. Espina documental

- [x] Sin ADR requerido (extensión retrocompatible sobre motores existentes; capacidades declaradas en [`harnesses.json`](../../../harnesses.json)).
- [x] [`aecb-cc/README.md`](../../../aecb-cc/README.md) actualizado con `REVIEW.md` en `project-template/`.
- [x] Diagrama Mermaid de flujo incluido en [`PLAN_aecb_review_md_risk_classifier_incident_eval.md`](PLAN_aecb_review_md_risk_classifier_incident_eval.md).
- [x] [`doc/STATUS.md`](../../STATUS.md) y [`doc/LOG.md`](../../LOG.md) actualizados con el hito `#247`.
- [x] Rama `feat/*` (no requiere postmortem propio; el flujo `fix/*` queda cubierto e integrado en `complete_task_pr.py`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: ningún documento cita scripts, rutas o flujos inexistentes (`map_docs.py` `0` enlaces rotos y `doc_templates.py check` `0`).

## 5. Paridad antigravity ↔ claude

[`sync_harness.py`](../../../scripts/py/sync_harness.py) mantiene sincronizados `doc_templates.py`, `workspace_audit.py`, `complete_task_pr.py`, `generate_postmortem.py` y `audit_eval.py` en `aecb-cc/scripts/py/`, y [`harnesses.json`](../../../harnesses.json) declara la asimetría de ubicación de [`aecb-cc/project-template/REVIEW.md`](../../../aecb-cc/project-template/REVIEW.md).

## 6. Preguntas abiertas

- Sin preguntas abiertas pendientes (`P-01` y `P-02` resueltas en el `REQ`).

## 7. Referencias

- [`REQ_aecb_review_md_risk_classifier_incident_eval.md`](REQ_aecb_review_md_risk_classifier_incident_eval.md), [`PLAN_aecb_review_md_risk_classifier_incident_eval.md`](PLAN_aecb_review_md_risk_classifier_incident_eval.md)
- [`doc/STATUS.md`](../../STATUS.md) | [`doc/LOG.md`](../../LOG.md) | [`aecb-cc/README.md`](../../../aecb-cc/README.md)
