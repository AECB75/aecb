# Fase 1: Toma de requisitos e impacto — `REVIEW.md` por módulo, clasificador de riesgo de PR y bucle Incident -> Eval

> **ID de Tarea**: `feat/aecb/review-md-risk-incident-eval`
> **Fecha**: `2026-12-14` | **Autor/Rol**: `Antigravity / arquitecto`
> **Estado**: `APROBADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/REQ_aecb_review_md_risk_classifier_incident_eval.md`

---

## 0. Estado actual

Análisis de la línea base (`origin/main @ 8d38399`, issue [#247](https://github.com/AECB75/aecb/issues/247)) frente a las prácticas de revisión de código, clasificación de riesgo de PRs y conversión de incidentes en evaluaciones de regresión descritas en `claude.dev` y `code.claude.com/docs/en/`.

| Pieza | Dónde | Hoy | Problema |
| :--- | :--- | :--- | :--- |
| Contrato de revisión por módulo | [`aecb-cc/project-template/`](../../../aecb-cc/project-template/CLAUDE.md), [`doc_templates.py`](../../../scripts/py/doc_templates.py), [`workspace_audit.py`](../../../scripts/py/workspace_audit.py) | La plantilla de proyecto incluye `CLAUDE.md`, `.claude/rules/` y `.claude/settings.json`, pero carece de `REVIEW.md`. | Sin contrato por módulo que delimite hallazgos bloqueantes, *nits* ignorables (con tope) y evidencia mínima exigida. |
| Riesgo de PR | [`complete_task_pr.py`](../../../scripts/py/complete_task_pr.py) | `build_plan()` genera un cuerpo fijo (`default_body`) con `Closes #N` sin analizar rutas sensibles tocadas. | Todas las PR reciben el mismo texto de revisión; cambios en seguridad, auth, migraciones, infra o `hooks/` no destacan su nivel de riesgo ni la recomendación de revisión. |
| Bucle Incident -> Eval | [`generate_postmortem.py`](../../../scripts/py/generate_postmortem.py), [`audit_eval.py`](../../../scripts/py/audit_eval.py) | `generate_postmortem.py` crea plantillas 5W en ramas `fix/*` y `audit_eval.py` ejecuta fixtures estáticos sin banco persistente de casos de regresión. | Los incidentes y *reverts* documentados en postmortems no alimentan de forma automática el banco de evaluaciones `$0` para prevenir regresiones futuras. |

## 1. Contexto y objetivos

- **Problema**: Cuando los agentes multiplican la cadencia de PRs, el cuello de botella pasa de generar código a revisarlo de forma focalizada sin incrementar la tasa de *reverts*. Faltan contratos declarativos `REVIEW.md` por módulo, priorización determinista del riesgo de cada PR y un bucle cerrado que convierta cada incidente o *revert* en un caso de regresión reproducible a coste `0 $`.
- **Objetivo**: Incorporar (1) la plantilla y validador `REVIEW.md` por módulo, (2) el clasificador determinista de riesgo de PR (`bajo|medio|alto`) en `complete_task_pr.py`, y (3) la integración `generate_postmortem.py` + `audit_eval.py` para registrar incidentes o *reverts* en un banco versionado de evals (`$0`), manteniendo paridad entre `aecb-agy` y `aecb-cc`.
- **Alcance**:
  - Plantilla `aecb-cc/project-template/REVIEW.md` y copia no destructiva en `install.ps1` / `install.sh`.
  - Validación de secciones clave de `REVIEW.md` en `doc_templates.py` y `workspace_audit.py`.
  - Clasificador determinista de riesgo (`bajo|medio|alto`) y descubrimiento de `REVIEW.md` por módulo en `complete_task_pr.py`, volcando riesgo y recomendación en el cuerpo de la PR y vista `--review-only`.
  - Banco de regresión `.governance/eval-bank.json` y flujo `Incident -> Eval` en `audit_eval.py` y `generate_postmortem.py` (e invocación desde `complete_task_pr.py` en ramas `fix/*`).
  - Registro de capacidades en `harnesses.json`, espejado vía `sync_harness.py` y pruebas TDD (`pytest >= 80 %`).
- **Fuera de alcance**:
  - Servicios cloud de evaluación, jueces LLM de pago o ejecución remota en GitHub Actions (presupuesto `0 $`).
  - Split `train` / `held-out`, cálculo de *flip rate* del grader y `claude plugin eval` (alcance de `#250`).
  - Automatización post-PR (`/ship`, `aecb pr-steward`), que corresponde a `#248`.

## 2. Requisitos funcionales

- **RF-01 — Plantilla `REVIEW.md` y validación en `doc_templates.py` / `workspace_audit.py`**:
  - Crear `aecb-cc/project-template/REVIEW.md` con secciones claras y genéricas: `Bloqueantes`, `Nits ignorables` (incluyendo tope explícito de nits por revisión) y `Evidencia exigida`.
  - Añadir `check_review_md(text)`, `find_review_files(repo_root)` y `check_reviews(repo_root)` en `doc_templates.py`, integrados en `doc_templates.py check` y en `workspace_audit.py` (`audit_review_docs`).
  - Validar cualquier `REVIEW.md` del repositorio (plantilla y contratos por módulo) comprobando la presencia y contenido no vacío de las 3 secciones clave, y reportar error si falta `aecb-cc/project-template/REVIEW.md` en el repo `aecb`.
  - Copiar `REVIEW.md` en `install.ps1` / `install.sh` cuando se instale `aecb-cc` con `-Destination` sin sobrescribir un `REVIEW.md` ya existente.
- **RF-02 — Clasificador determinista de riesgo de PR en `complete_task_pr.py`**:
  - Recopilar las rutas tocadas desde `git diff --name-only <target>...HEAD` (con respaldo `origin/<target>...HEAD`) y `git status --short`.
  - Clasificar determinísticamente el riesgo como `bajo`, `medio` o `alto` mediante reglas de rutas sensibles:
    - `alto`: rutas de `seguridad`, `auth`, `migraciones`, `infra` y `hooks/` (excluyendo documentación pura y ficheros puramente de tests para evitar falsos positivos).
    - `medio`: código/configuración/gobernanza/plantillas (`REVIEW.md`, `AGENTS.md`, dependencias, scripts centrales) fuera de alto riesgo o cambios multi-fichero (`>= 4` ficheros de código no documentales).
    - `bajo`: cambios vacíos, solo documentación/tests o ediciones aisladas de bajo impacto (`<= 3` ficheros ordinarios sin sensibilidad).
  - Descubrir los contratos `REVIEW.md` aplicables a los módulos modificados e inyectar de forma idempotente la sección `## Riesgo de revisión` (nivel, señales, rutas sensibles, recomendación y contratos `REVIEW.md`) en el cuerpo de la PR (`build_plan`, `--review-only` y `gh pr create`).
- **RF-03 — Bucle Incident -> Eval (`generate_postmortem.py` + `audit_eval.py`)**:
  - Definir el banco versionado de evals en `.governance/eval-bank.json` (version `1`, casos con `id`, `kind` `incident|revert`, `source`, `postmortem`, `commit`, `affected_files`, `assertions`, `split` compatible con `#250`).
  - Soportar en `audit_eval.py` aserciones deterministas `0 $` sin ejecución de shell (`file_exists`, `pattern_present`, `pattern_absent`), validando estrictamente que todas las rutas resuelvan dentro de `repo_root`.
  - Exponer funciones y flags CLI en `audit_eval.py`: `register_regression_case`, `register_from_postmortem`, `register_from_git_revert`, `evaluate_regression_bank`, `--register-incident`, `--register-postmortem`, `--register-revert`, `--list-cases`, `--bank`, integrando `regression_bank` en `run_eval()` y `--check`.
  - Añadir `--register-eval` (y `--eval-kind`, `--eval-summary`, `--pattern-present`, `--pattern-absent`, `--eval-bank`) en `generate_postmortem.py` para registrar el incidente en el banco al crear el postmortem (respetando `--dry-run`), y activar `--register-eval` al generar postmortems en ramas `fix/*` desde `complete_task_pr.py`.

## 3. Requisitos no funcionales

- **Rendimiento**:
  - Descubrimiento de `REVIEW.md` y clasificación de riesgo de PR en `< 100 ms` por ejecución (`0` llamadas de red).
  - Evaluación de `.governance/eval-bank.json` en `< 500 ms` mediante lectura directa de ficheros en Python 3 stdlib.
- **Seguridad**:
  - Rechazo explícito de *path traversal* y rutas absolutas en aserciones de `.governance/eval-bank.json` y rutas de `REVIEW.md`.
  - Escrituras atómicas con bloqueo (`file_lock` + `write_atomic`) al actualizar `.governance/eval-bank.json`.
  - Sin ejecución de comandos arbitrarios desde los casos del banco de evals (`$0`, solo comprobaciones declarativas seguras) y sin `shell=True`.
- **Coste**:
  - `0 $` estricto: `100 %` Python 3 stdlib pura, sin dependencias externas ni llamadas a APIs de pago.
- **Calidad**:
  - Cobertura `pytest >= 80 %` en la lógica nueva/modificada, cumplimiento SonarQube Rating A (`S3776 <= 15`, `S107 <= 7`, `S1192`, `S104 <= 800`), `sync_harness.py --check` en `IN_SYNC`, `0` enlaces rotos en `map_docs.py` y `0` `consumer_refs`.

## 4. Impacto y retrocompatibilidad

- **Contratos afectados**:
  - `aecb-cc/project-template/REVIEW.md` (nuevo fichero de plantilla).
  - `scripts/py/doc_templates.py`, `scripts/py/workspace_audit.py`, `scripts/py/complete_task_pr.py`, `scripts/py/generate_postmortem.py`, `scripts/py/audit_eval.py` (y sus espejos en `aecb-cc/scripts/py/`).
  - `install.ps1` e `install.sh` (copia opcional no destructiva de `REVIEW.md`).
  - `harnesses.json` (declaración de nuevas capacidades y asimetrías) y `.governance/eval-bank.json` (banco inicial con caso histórico verificado).
- **¿Rompe algo?**: **`NO`**.
  - `doc_templates.py` mantiene intactos `check_template`, `check_work_item` y `check_github`.
  - `complete_task_pr.py` conserva todos los argumentos CLI existentes; añade sección de riesgo de forma aditiva e idempotente.
  - `generate_postmortem.py` sin `--register-eval` mantiene exactamente su comportamiento previo; `audit_eval.py` sin `.governance/eval-bank.json` devuelve `total=0, ok=True`.
- **Rollback**:
  - Reversión atómica con `git revert <sha-del-squash>` + `python scripts/py/sync_harness.py` en `< 2` minutos.

<!-- aecb-extensions -->

## 5. Criterios de aceptación

- [x] **CA-01**: Plantilla [`aecb-cc/project-template/REVIEW.md`](../../../aecb-cc/project-template/REVIEW.md) y check en `doc_templates.py` / `workspace_audit.py` para validar secciones clave (`Bloqueantes`, `Nits ignorables`, `Evidencia exigida`) con contenido no vacío.
- [x] **CA-02**: `complete_task_pr.py` incluye un clasificador de riesgo determinista (`bajo|medio|alto`) basado en rutas tocadas (`seguridad`, `auth`, `migraciones`, `infra`, `hooks/`), volcando la recomendación de revisión y los `REVIEW.md` aplicables en el cuerpo de la PR.
- [x] **CA-03**: `generate_postmortem.py` + `audit_eval.py` permiten registrar un incidente o *revert* como caso de regresión en el banco de evals ([`.governance/eval-bank.json`](../../../.governance/eval-bank.json), `$0`) y verificarlo con `--check`.
- [x] **CA-04**: Pruebas unitarias en verde (`pytest >= 80 %`), `sonar_audit.py` Rating A, `map_docs.py` sin rotos y `sync_harness.py --check` `IN_SYNC`.

## 6. Paridad antigravity ↔ claude

| Capacidad | `aecb-agy` | `aecb-cc` | Paridad / Asimetría |
| :--- | :--- | :--- | :--- |
| Contrato `REVIEW.md` y validadores (`doc_templates.py`, `workspace_audit.py`) | Motores en `scripts/py/` | Espejados en `aecb-cc/scripts/py/` + plantilla en `aecb-cc/project-template/REVIEW.md` | **Paridad en motores**: la plantilla de proyecto vive en `aecb-cc/project-template/` (igual que `CLAUDE.md` y `.claude/`), declarada en `harnesses.json`. |
| Clasificador de riesgo de PR (`complete_task_pr.py`) | `scripts/py/complete_task_pr.py` | Espejado en `aecb-cc/scripts/py/complete_task_pr.py` | **Paridad 100 %**. |
| Bucle Incident -> Eval (`generate_postmortem.py` + `audit_eval.py`) | `scripts/py/generate_postmortem.py` y `audit_eval.py` | Espejados en `aecb-cc/scripts/py/` | **Paridad 100 %**. |

## 7. Preguntas abiertas

- **P-01 (Ubicación del banco de evals)** — **RESUELTA**: `.governance/eval-bank.json` (versionado en el repo como `.governance/llm-bench.json` y `.governance/security-surface.json`, con campo `split` opcional compatible con `#250`).
- **P-02 (Activación de `--register-eval` en `generate_postmortem.py`)** — **RESUELTA**: opt-in mediante `--register-eval` en CLI y activado por defecto en la llamada de `complete_task_pr.py` para ramas `fix/*`.

## 8. Referencias

- Issue [#247](https://github.com/AECB75/aecb/issues/247)
- Fuentes: `https://claude.dev/blog/solving-code-review-at-anthropic.md`, `https://claude.dev/blog/our-prs-doubled-every-45-days.md`, `https://claude.dev/blog/the-work-after-you-open-a-pr.md`, `https://code.claude.com/docs/en/eval-builder.md`
- [`doc/00-governance/templates/01_TOMA_REQUISITOS_E_IMPACTO.md`](../../00-governance/templates/01_TOMA_REQUISITOS_E_IMPACTO.md)
- [`scripts/py/doc_templates.py`](../../../scripts/py/doc_templates.py) | [`scripts/py/workspace_audit.py`](../../../scripts/py/workspace_audit.py)
- [`scripts/py/complete_task_pr.py`](../../../scripts/py/complete_task_pr.py) | [`scripts/py/generate_postmortem.py`](../../../scripts/py/generate_postmortem.py) | [`scripts/py/audit_eval.py`](../../../scripts/py/audit_eval.py)
- [`harnesses.json`](../../../harnesses.json)
