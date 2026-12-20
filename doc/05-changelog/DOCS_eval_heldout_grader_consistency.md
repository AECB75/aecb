# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `feat-eval-heldout-grader-consistency`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_eval_heldout_grader_consistency.md`

---

## 0. Estado actual

Antes de esta entrega, `scripts/py/audit_eval.py` evaluaba `.governance/eval-bank.json` como un único agregado sin separar `train` de `held-out`, no verificaba la consistencia del grader (*flip rate*) y `scripts/py/ci_local.py` no ejecutaba `claude plugin eval --threshold` de forma opcional.

## 1. Contexto y objetivos

- **Problema**: Riesgo de sobreajuste al iterar prompts/skills y falta de validación de estabilidad del evaluador y de integración opcional con `claude plugin eval`.
- **Objetivo**: Documentar los cambios de `scripts/py/eval_split.py`, `scripts/py/audit_eval.py`, `scripts/py/ci_local.py` y su cobertura de pruebas para la GitHub Issue `#250`.
- **Alcance**: `CA-01`, `CA-02`, `CA-03`, `CA-04` (`PLAN_eval_heldout_grader_consistency.md`).
- **Fuera de alcance**: Evaluaciones de pago o ejecución remota obligatoria de `claude`.

## 2. Notas de versión

- **feat**:
  - `scripts/py/eval_split.py`: nuevo helper stdlib pura con `assign_split()`, `partition_cases()`, `summarize_split_scores()`, `detect_overfit()`, `check_grader_consistency()` y `default_eval_grader()`.
  - `scripts/py/audit_eval.py`: reporta `splits` (`train` / `held-out`) y `overfit_warning` en `run_eval()`, incorpora flags CLI `--held-out-ratio`, `--baseline`, `--check-grader`, `--grader-sample`, `--grader-file` y `--max-flip-rate`.
  - `scripts/py/ci_local.py`: añade subcomando `plugin-eval [--threshold]` y paso opcional `plugin_eval` en `default_steps()` con sonda `claude plugin eval --help` y `SKIP` limpio (`exit 0`) si no existe `claude` o no soporta el subcomando.
  - `scripts/py/sync_harness.py`: registra `eval_split.py` en `MIRRORED_PY_MODULES`.
- **fix**: Ninguno.
- **perf / sec**: Cero dependencias nuevas (Python 3.12+ stdlib pura), coste `$0`, timeouts explícitos (`5 s` sonda / `60 s` eval) en subprocesos de `claude plugin eval`.
- **Retrocompatibilidad**: `100 % retrocompatible`. `evaluate_regression_bank()` mantiene su salida exacta cuando el banco está vacío; `plugin_eval` omite con `SKIP` (`exit 0`) cuando no hay CLI compatible.

## 3. Espina documental

- [x] Plan y documentación de entrega creados (`PLAN_eval_heldout_grader_consistency.md` y `DOCS_eval_heldout_grader_consistency.md`).
- [x] `scripts/py/sync_harness.py` actualizado y espejado en `aecb-cc/scripts/py/`.
- [x] `doc/06-backlog/TODO.md` y archivo en `doc/06-backlog/done/` actualizados al cierre de la tarea.
- [x] No aplica postmortem (rama `feat/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: Split determinista `train` / `held-out` y alerta `overfit_warning` implementados y cubiertos por tests.
- [x] **CA-02**: Modo `--check-grader` reporta `flip_rate` con dos pasadas por salida y falla con `--check` si supera `--max-flip-rate`.
- [x] **CA-03**: `ci_local.py` integra `claude plugin eval --threshold` con `SKIP` limpio (`exit 0`) cuando `claude` falta o no soporta `eval`.
- [x] **CA-04**: Suites `pytest`, `sonar_audit.py` y `sync_harness.py --check` verificadas en verde.

## 5. Paridad antigravity ↔ claude

- `scripts/py/eval_split.py`, `scripts/py/audit_eval.py` y `scripts/py/ci_local.py` quedan espejados automáticamente en `aecb-cc/scripts/py/` mediante `sync_harness.py`.
- Asimetría declarada: `claude plugin eval` es exclusivo de Claude Code (`SKIP` limpio en Antigravity).

## 6. Preguntas abiertas

- Ninguna pendiente para el alcance de la Issue `#250`.

## 7. Referencias

- GitHub Issue `#250`
- `doc/06-backlog/plans/PLAN_eval_heldout_grader_consistency.md`
- `scripts/py/eval_split.py`
- `scripts/py/audit_eval.py`
- `scripts/py/ci_local.py`
