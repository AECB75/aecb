# Fase 2: Plan de acción, diseño y TDD — `REVIEW.md` por módulo, clasificador de riesgo de PR y bucle Incident -> Eval

> **ID de Tarea**: `feat/aecb/review-md-risk-incident-eval`
> **Fecha**: `2026-12-14` | **Autor/Rol**: `Antigravity / arquitecto`
> **Estado**: `COMPLETADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_aecb_review_md_risk_classifier_incident_eval.md` (requisitos en [`REQ_aecb_review_md_risk_classifier_incident_eval.md`](REQ_aecb_review_md_risk_classifier_incident_eval.md))

---

## 0. Estado actual

- **Se reutiliza**:
  - [`scripts/py/doc_templates.py`](../../../scripts/py/doc_templates.py): parser de encabezados `_HEADING` y flujo `check` sobre plantillas y `.github/`.
  - [`scripts/py/workspace_audit.py`](../../../scripts/py/workspace_audit.py): auditoría de reglas scoped (`audit_scoped_rules`) y salida unificada de violaciones.
  - [`scripts/py/complete_task_pr.py`](../../../scripts/py/complete_task_pr.py): `build_plan()`, `with_closes()`, `review_lines()`, `prepare_tree()` y `publish()`.
  - [`scripts/py/generate_postmortem.py`](../../../scripts/py/generate_postmortem.py): extracción de metadatos Git (`extract_git_metadata`) y generación 5W (`generate_postmortem_file`).
  - [`scripts/py/audit_eval.py`](../../../scripts/py/audit_eval.py) y [`scripts/py/file_lock.py`](../../../scripts/py/file_lock.py): motor de evaluación `$0` y escritura atómica con bloqueo de fichero.
  - [`scripts/py/sync_harness.py`](../../../scripts/py/sync_harness.py): todos los módulos anteriores ya figuran en `MIRRORED_PY_MODULES`.
- **Falta**:
  - Plantilla `aecb-cc/project-template/REVIEW.md` y validadores `check_review_md` / `check_reviews` / `audit_review_docs`.
  - Clasificador determinista de riesgo (`bajo|medio|alto`) y detección de `REVIEW.md` aplicables en `complete_task_pr.py`.
  - Banco `.governance/eval-bank.json`, evaluador de regresión y registro de incidentes/*reverts* en `audit_eval.py` + `generate_postmortem.py`.

## 1. Contexto y objetivos

- **Problema**: Sin contrato `REVIEW.md` por módulo, sin clasificación de riesgo por rutas sensibles y sin bucle automatizado que convierta incidentes o *reverts* en evals `$0`, la revisión de PRs escala mal y los fallos resueltos pueden reintroducirse.
- **Objetivo**: Implementar los 3 pilares de la issue [#247](https://github.com/AECB75/aecb/issues/247) con Python 3 stdlib pura, SonarQube Rating A, TDD estricto (`RED -> GREEN -> REFACTOR`) y paridad `aecb-agy` ↔ `aecb-cc`.
- **Alcance**:
  - `aecb-cc/project-template/REVIEW.md`, `install.ps1`, `install.sh`.
  - `scripts/py/doc_templates.py`, `scripts/py/workspace_audit.py`, `scripts/py/complete_task_pr.py`, `scripts/py/generate_postmortem.py`, `scripts/py/audit_eval.py`.
  - `harnesses.json`, `.governance/eval-bank.json`, pruebas unitarias y documentación de fase 3 (`doc/STATUS.md`, `doc/LOG.md`, `aecb-cc/README.md`).
- **Fuera de alcance**:
  - Split `train` / `held-out` y *grader consistency* (`#250`), automatización post-PR (`#248`) y cambios en `AGENTS.md` raíz o referencias preexistentes de `#242`/`sync_labels.py`.

## 2. Diseño

```mermaid
flowchart LR
    Tpl["aecb-cc/project-template/REVIEW.md"] --> DocVal["doc_templates.check_reviews + workspace_audit"]
    Diff["git diff + git status"] --> Risk["complete_task_pr.classify_pr_risk"]
    DocVal --> Risk
    Risk --> PRBody["Cuerpo PR: nivel, recomendación y REVIEW.md"]
    Fix["Rama fix/* o git revert"] --> PM["generate_postmortem.py --register-eval"]
    PM --> Bank[".governance/eval-bank.json"]
    Bank --> Eval["audit_eval.py --check ($0)"]
```

- **Patrones**:
  - *Validación basada en secciones canónicas*: `doc_templates.check_review_md` reutiliza `_HEADING` y comprueba presencia y cuerpo no vacío de `Bloqueantes`, `Nits ignorables` y `Evidencia exigida` sin acoplarse a numeración fija.
  - *Clasificador puro y determinista*: `classify_pr_risk(paths, review_docs)` normaliza separadores POSIX, excluye documentación/tests puros de la escalada a `alto` y evalúa reglas ordenadas de sensibilidad (`seguridad`, `auth`, `migraciones`, `infra`, `hooks/`).
  - *Inyección idempotente en PR*: `with_risk_assessment(body, assessment)` replica el patrón de `with_closes()` para funcionar tanto sobre `default_body` como sobre `--body` personalizado.
  - *Banco declarativo `$0` con confinamiento de rutas*: `.governance/eval-bank.json` admite aserciones `file_exists`, `pattern_present` y `pattern_absent` verificando estrictamente `relative_to(repo_root.resolve())` y escritura vía `file_lock` + `write_atomic`.
- **Tipado e inmutabilidad**:
  - `@dataclass(frozen=True)` para `RiskAssessment` y `RegressionCaseResult`; constantes de nivel de módulo para evitar duplicados `S1192`; funciones cortas con complejidad `<= 15` (`S3776`) y `<= 7` parámetros (`S107`), manteniendo ficheros `<= 800` líneas (`S104`).

## 3. Pasos (TDD)

- [x] **RED**: Crear `scripts/py/tests/test_review_contract.py` y ampliar `test_complete_task_pr.py`, `test_generate_postmortem.py` y `test_audit_eval.py` cubriendo `CA-01`, `CA-02` y `CA-03`; ejecutar `pytest` confirmando fallo esperado antes de editar producción.
- [x] **GREEN**: Implementar `aecb-cc/project-template/REVIEW.md`, `doc_templates.py`, `workspace_audit.py`, `install.ps1`/`install.sh`, `complete_task_pr.py`, `audit_eval.py`, `generate_postmortem.py`, `.governance/eval-bank.json` y `harnesses.json`.
- [x] **REFACTOR**: Revisar complejidad, literales repetidos y longitud (`sonar_audit.py`), ejecutar `sync_harness.py` y confirmar todos los tests en verde.
- [x] **VERIFY**: Completar fase 3 (`doc/STATUS.md`, `doc/LOG.md`, `aecb-cc/README.md`, `DOCS_...md`), pasar `lint-markdown.ps1 -Fix`, `map_docs.py`, `doc_templates.py check`, `audit_plugin_parity.py`, `sync_harness.py --check`, `pytest` (cobertura `>= 80 %`) y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Extiende motores ya probados (`doc_templates.py`, `complete_task_pr.py`, `generate_postmortem.py`, `audit_eval.py`) manteniendo 100 % stdlib y `$0`. | `F-01`, `F-02`, `F-03` |
| **Debilidades** | Las heurísticas de rutas sensibles requieren mantener limpia la lista de patrones para evitar falsos positivos en docs/tests. | `D-01`, `D-03` |
| **Oportunidades** | Prepara el banco `.governance/eval-bank.json` con campo `split` compatible con `#250` y refuerza revisiones futuras guiadas por `REVIEW.md`. | `O-01`, `O-02` |
| **Amenazas** | Casos de eval malformados o con rutas externas podrían romper CI o escapar del repo; mitigado validando confinamiento en `repo_root` y fallando de forma explícita. | `A-01`, `A-02` |

- **Veredicto**: `GO` (entrega unificada en la rama `feat/aecb/review-md-risk-incident-eval`).

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Banco `.governance/eval-bank.json` con aserciones declarativas (`file_exists`, `pattern_present`, `pattern_absent`) | Ejecutar comandos shell arbitrarios desde el JSON de evals | Lectura directa de ficheros (`< 10 ms` por caso), `0 $` y sin superficie RCE | Aserciones complejas basadas en ejecución siguen yendo en `pytest` |
| Excluir rutas puras de docs/tests de la escalada a riesgo `alto` en `complete_task_pr.py` | Marcar cualquier ruta con `auth` o `security` en `doc/` o `tests/` como `alto` | Cero falsos positivos en PRs documentales o de pruebas | Un cambio en `SECURITY.md` se trata explícitamente aparte para no perder cobertura |
| `--register-eval` opt-in en `generate_postmortem.py` y activado por defecto en `complete_task_pr.py` (`fix/*`) | Escribir siempre `.governance/eval-bank.json` en cada llamada a `generate_postmortem.py` | Retrocompatibilidad `100 %` con tests y flujos existentes | Requiere pasar `--register-eval` al invocar `generate_postmortem.py` manualmente |

## 6. Riesgos y rollback

- **Riesgo — Límite de líneas `S104 <= 800` en `workspace_audit.py` (actualmente 744 líneas)**: Añadir demasiadas líneas dispararía `sonar_audit.py`. **Mitigación**: delegar el núcleo de validación en `doc_templates.py` y añadir solo un wrapper conciso (`<= 18` líneas) en `workspace_audit.py`.
- **Riesgo — Regresión en `test_audit_eval.py` sobre `REPO_ROOT`**: `AGENTS.md:15` (`#242`) produce actualmente 1 hallazgo en `prompt_audit` sobre `REPO_ROOT`. **Mitigación**: no alterar `AGENTS.md` (fuera de alcance) ni relajar aserciones; aislar las pruebas del nuevo banco de regresión en tests dedicados y comprobar `evaluate_regression_bank(REPO_ROOT)` en verde.
- **Rollback**: `git revert <sha-del-squash>` + `python scripts/py/sync_harness.py` en `< 2` minutos.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [x] **CA-01**: [`aecb-cc/project-template/REVIEW.md`](../../../aecb-cc/project-template/REVIEW.md) existe y supera `doc_templates.py check` y `workspace_audit.py`; `test_review_contract.py` valida detección de secciones faltantes o vacías.
- [x] **CA-02**: `complete_task_pr.py` clasifica rutas `seguridad`, `auth`, `migraciones`, `infra` y `hooks/` como `alto`, cambios medios como `medio` y docs/tests/cambios menores como `bajo`, volcando la recomendación en el cuerpo de la PR.
- [x] **CA-03**: `generate_postmortem.py --register-eval` y `audit_eval.py` (`--register-incident`, `--register-postmortem`, `--register-revert`, `--check`) registran y validan incidentes/*reverts* en [`.governance/eval-bank.json`](../../../.governance/eval-bank.json) a coste `0 $`.
- [x] **CA-04**: `pytest` (`>= 80 %` en módulos nuevos/tocados), `sonar_audit.py` Rating A, `map_docs.py` (`0` rotos) y `sync_harness.py --check` (`IN_SYNC`) en verde.

## 8. Paridad antigravity ↔ claude

- **Espejados vía `sync_harness.py`**: `doc_templates.py`, `workspace_audit.py`, `complete_task_pr.py`, `generate_postmortem.py`, `audit_eval.py`.
- **Plantilla**: `aecb-cc/project-template/REVIEW.md`, copiada de forma no destructiva por `install.ps1` e `install.sh`.
- **Asimetría declarada en `harnesses.json`**: la plantilla `project-template/REVIEW.md` reside en `aecb-cc/` (junto a `CLAUDE.md` y `.claude/`), mientras que ambos harnesses comparten el 100 % de los motores Python de validación, clasificación y evaluación.

## 9. Preguntas abiertas

- Todas resueltas en [`REQ_aecb_review_md_risk_classifier_incident_eval.md`](REQ_aecb_review_md_risk_classifier_incident_eval.md) (`P-01`..`P-02`).

## 10. Referencias

- [`REQ_aecb_review_md_risk_classifier_incident_eval.md`](REQ_aecb_review_md_risk_classifier_incident_eval.md)
- [`doc/00-governance/DAFO.md`](../../00-governance/DAFO.md)
- [`doc/00-governance/templates/02_PLAN_ACCION_ARQUITECTURA.md`](../../00-governance/templates/02_PLAN_ACCION_ARQUITECTURA.md)
- [`scripts/py/doc_templates.py`](../../../scripts/py/doc_templates.py) | [`scripts/py/workspace_audit.py`](../../../scripts/py/workspace_audit.py)
- [`scripts/py/complete_task_pr.py`](../../../scripts/py/complete_task_pr.py) | [`scripts/py/generate_postmortem.py`](../../../scripts/py/generate_postmortem.py) | [`scripts/py/audit_eval.py`](../../../scripts/py/audit_eval.py)
