# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `skill_gotchas_relevance`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `LISTO PARA EJECUCIÓN`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_skill_gotchas_relevance.md` (Issue `#256`)

---

## 0. Estado actual

Se parte de un repositorio **100 % Python 3.12+ stdlib** (`0` dependencias externas, `0` archivos `.ps1`/`.sh`/`.js`/`.ts` nuevos):

- [`scripts/py/workflow_skeleton.py`](../../../scripts/py/workflow_skeleton.py) (`182` L): exige las 5 secciones comunes (`Cuándo usarlo`, `Uso`, `Qué hacer`, `Reglas`, `Paridad`), sin comprobar ni recomendar `## Gotchas`.
- [`scripts/py/self_improve.py`](../../../scripts/py/self_improve.py) (`313` L): captura errores repetidos vía `capture_stop_event()` y los descubre en `discover_candidates()`, pero carece de sugerencia específica de candidatos para `## Gotchas`.
- [`scripts/py/optimize_catalog_tokens.py`](../../../scripts/py/optimize_catalog_tokens.py) (`314` L): audita longitudes de `description` (`MAX_DESCRIPTION = 200`), sin aviso informativo de *progressive disclosure* para `SKILL.md > 250` líneas sin `references/`.
- [`scripts/py/stack_profiles.py`](../../../scripts/py/stack_profiles.py) (`265` L) y [`scripts/py/sync_harness.py`](../../../scripts/py/sync_harness.py) (`547` L): generan los manifiestos de packs `aecb-<perfil>` y `marketplace.json` sin bloque `relevance.signals`.
- [`harnesses.json`](../../../harnesses.json): aún no declara la asimetría `plugin_relevance_signals` bajo `asymmetries.agy`.

## 1. Contexto y objetivos

- **Problema**: Issue `#256` solicita añadir la recomendación opcional `## Gotchas` en skills, sugerencia de gotchas tras fallos repetidos en `self_improve.py`, aviso informativo no bloqueante en `optimize_catalog_tokens.py` cuando un `SKILL.md` supera `250` líneas sin `references/`, y `relevance.signals` (`filesRead`, `manifestDeps`) en los 5 packs `aecb-<perfil>`.
- **Objetivo**: Cumplir CA-01..CA-04 en Python 3.12+ stdlib puro, sin editar espejos en `aecb-cc/` a mano (todo regenerado vía `sync_harness.py`), manteniendo SonarQube Rating A y compatibilidad total con skills y tests existentes.
- **Alcance**: `scripts/py/workflow_skeleton.py`, `scripts/py/self_improve.py`, `scripts/py/optimize_catalog_tokens.py`, `scripts/py/stack_profiles.py`, `scripts/py/sync_harness.py`, `harnesses.json`, sus espejos y packs regenerados, y los tests unitarios asociados.
- **Fuera de alcance**: Modificar `doctor_claude.py` o `workspace_audit.py`; refactorizar masivamente skills existentes para añadir `## Gotchas` o carpetas `references/`.

## 2. Diseño

```mermaid
flowchart LR
    WS["scripts/py/workflow_skeleton.py"] -->|"has_gotchas_section + recommended_findings (WARN)"| SK["skills/*/SKILL.md"]
    SI["scripts/py/self_improve.py"] -->|"suggest_gotcha_candidates (solo lectura)"| SK
    OCT["scripts/py/optimize_catalog_tokens.py"] -->|"WARN >250L sin references/"| SK
    SD["scripts/py/stack_detect.py (MARKERS)"] -.->|"alineado"| SP["scripts/py/stack_profiles.py (PACK_RELEVANCE)"]
    SP -->|"pack_relevance(pack)"| SH["scripts/py/sync_harness.py"]
    SH -->|"regenera"| PACKS["aecb-cc/packs/<perfil>/.claude-plugin/plugin.json + marketplace.json"]
```

- **CA-01 (`workflow_skeleton.py` y `self_improve.py`)**:
  - `workflow_skeleton.py`: añade `SECTION_GOTCHAS`, `OPTIONAL_ALIASES` (`Common Pitfalls`, `Known Issues`, `Trampas conocidas`), `has_gotchas_section()`, `recommended_findings()` (solo para skills, nivel `WARN`, no bloqueante) y flag `--include-recommended`. `audit()` conserva únicamente hallazgos `FAIL` para no romper `audit_plugin_parity.py` ni tests existentes.
  - `self_improve.py`: añade `GotchaCandidate`, `suggest_gotcha_candidates()` (reutiliza `discover_candidates()` y filtra fallos repetidos por prefijo `err-`, dominio de error/debugging o términos de fallo) y flag CLI `--suggest-gotchas` (solo lectura, con `--json`).
- **CA-02 (`optimize_catalog_tokens.py`)**:
  - Añade `MAX_SKILL_LINES = 250`, `REFERENCES_DIR = "references"`, `SKILL_SOURCE_GLOBS` (fuentes sin duplicar espejos de `aecb-cc/packs/`) y `progressive_disclosure_warnings()`. En `--check`, emite `[WARN]` informativo y mantiene código de salida `0` si solo hay avisos.
- **CA-03 (`stack_profiles.py`, `sync_harness.py`, `harnesses.json`)**:
  - `stack_profiles.py`: define `PACK_RELEVANCE` para `network-infra`, `java-spring`, `angular`, `go` y `python` (`topic` <= 64, `filesRead` <= 10 globs alineados con `stack_detect.MARKERS`, `manifestDeps` <= 10 objetos `{file, pattern}` con regex compatibles con JS/Python <= 256), más `pack_relevance()` (copia defensiva) y `validate_relevance()` invocada desde `validate_profiles()`.
  - `sync_harness.py`: `pack_manifest()` incluye `relevance` en los `plugin.json` y entradas de `marketplace.json` de los 5 packs de stack (no en `extras` ni `shared`).
  - `harnesses.json`: declara `asymmetries.agy.plugin_relevance_signals`.

## 3. Pasos (TDD)

- [x] **RED**: Inspeccionar `workflow_skeleton.py`, `optimize_catalog_tokens.py`, `self_improve.py`, `stack_profiles.py`, `stack_detect.py`, `sync_harness.py`, `harnesses.json` y sus tests existentes.
- [x] **GREEN**: Implementar CA-01, CA-02, CA-03 y añadir tests unitarios en `test_workflow_skeleton.py`, `test_self_improve.py`, `test_token_caps.py`, `test_stack_profiles.py` y `test_sync_harness.py`.
- [x] **REFACTOR**: Regenerar espejos y manifiestos con `python3 scripts/py/sync_harness.py --repo-root .` y validar SonarQube Rating A (`S104 <= 800`, `S3776 <= 15`, `S107 <= 7`, `S1192 = 0`, `S108 = 0`).
- [x] **VERIFY**: Ejecutar `pytest`, `optimize_catalog_tokens.py --check`, `language_purity.py`, `markdown_lint.py`, `sonar_audit.py`, `prompt_audit.py --check`, `harness_audit.py --check`, `map_docs.py`, `consumer_refs.py`, `doc_templates.py check`, `sync_harness.py --check`, `audit_plugin_parity.py` y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Fuente única de verdad en `stack_profiles.py` propagada por `sync_harness.py` a `plugin.json` y `marketplace.json` | `F-01` |
| **Debilidades** | `relevance.signals` solo lo consume el marketplace de Claude Code; requiere asimetría declarada respecto a Antigravity | `D-01` |
| **Oportunidades** | Avisa de skills extensas y acumula candidatos `## Gotchas` tras fallos reales sin coste adicional ni bloqueo | `O-01` |
| **Amenazas** | Regex incompatibles con JS o falsos bloqueos en skills heredadas; mitigado con `validate_relevance()` y avisos no bloqueantes | `A-01` |

- **Veredicto**: `GO`

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Avisos `## Gotchas` en `recommended_findings()` separados de `audit()` | Mezclar `WARN` dentro de `audit()` | Un helper adicional y flag `--include-recommended` | Ninguno |
| `suggest_gotcha_candidates()` en `self_improve.py` (solo lectura) | Auto-editar `SKILL.md` desde el hook `Stop` | Invocación manual `--suggest-gotchas` | Ninguno |
| `PACK_RELEVANCE` en `stack_profiles.py` propagado por `pack_manifest()` | Editar a mano los 5 `aecb-cc/packs/*/.claude-plugin/plugin.json` | Validación en `validate_relevance()` | Ninguno |

## 6. Riesgos y rollback

- **Riesgo**: Expresión regular en `manifestDeps` con anclas multilínea `^` incompatibles con JS sin flag `m`. **Mitigación**: usar `(?:^|\n)` y probar compilación con `re.compile()`.
- **Riesgo**: Romper `audit_plugin_parity.py` o `test_workflow_skeleton.py` al introducir `## Gotchas`. **Mitigación**: `audit()` solo devuelve `LEVEL_FAIL`.
- **Rollback**: `git revert <sha-del-squash>` seguido de `python3 scripts/py/sync_harness.py --repo-root .`.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [x] **CA-01**: Sección opcional recomendada `## Gotchas` (no bloqueante) añadida en `scripts/py/workflow_skeleton.py` y sugerencia de candidatos gotcha tras fallos repetidos añadida en `scripts/py/self_improve.py`.
- [x] **CA-02**: Aviso informativo `WARN` no bloqueante añadido en `scripts/py/optimize_catalog_tokens.py` cuando un `SKILL.md` supera `250` líneas sin carpeta `references/`.
- [x] **CA-03**: `relevance` (`signals`: `filesRead`, `manifestDeps` alineado con `stack_detect.py` / `stack_profiles.py`) añadido en los manifiestos de `aecb-go`, `aecb-python`, `aecb-java-spring`, `aecb-angular` y `aecb-network-infra` vía `sync_harness.py`, con asimetría declarada en `harnesses.json`.
- [x] **CA-04**: `optimize_catalog_tokens.py --check`, `audit_plugin_parity.py`, `prompt_audit.py --check`, `harness_audit.py --check`, `map_docs.py` y `pytest` en verde, más tests unitarios cubriendo CA-01, CA-02 y CA-03.

## 8. Paridad aecb-agy ↔ aecb-cc

`workflow_skeleton.py`, `self_improve.py` y `optimize_catalog_tokens.py` son motores agnósticos compartidos por ambos harnesses (los dos primeros espejados en `aecb-cc/scripts/py/` por `sync_harness.py`). La clave `relevance.signals` de los manifiestos de packs de Claude Code queda declarada en `harnesses.json` bajo `asymmetries.agy.plugin_relevance_signals`.

## 9. Preguntas abiertas

- **P-01**: Sin preguntas abiertas bloqueantes para `#256`.

## 10. Referencias

- [`DOCS_skill_gotchas_relevance.md`](../../05-changelog/DOCS_skill_gotchas_relevance.md)
- [`harnesses.json`](../../../harnesses.json)
- Issue `#256`
