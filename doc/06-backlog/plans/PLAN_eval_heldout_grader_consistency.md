# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `feat-eval-heldout-grader-consistency`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `LISTO PARA EJECUCIÓN`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_eval_heldout_grader_consistency.md`

---

## 0. Estado actual

`scripts/py/audit_eval.py` (680 líneas) ejecuta la batería determinista `$0` sobre `prompt_audit.py`, `harness_audit.py`, contratos críticos y el banco `.governance/eval-bank.json` (con campo opcional `split`). Sin embargo:

- No separa los resultados de `train` frente a `held-out` ni detecta sobreajuste (`overfit_warning`) cuando `train` mejora y `held-out` empeora respecto a una línea base.
- No incluye comprobación de consistencia del evaluador (*grader consistency* / *flip rate*) ejecutándolo dos veces sobre la misma salida.
- `scripts/py/ci_local.py` ejecuta `plugin-validate`, pero no integra la comprobación opcional `claude plugin eval --threshold` con `SKIP` limpio cuando `claude` no existe o no soporta el subcomando.

## 1. Contexto y objetivos

- **Problema**: Sin split `train` / `held-out` ni métrica de *flip rate*, iterar prompts o skills (`self_improve.py` / `prompt_audit.py`) puede sobreajustarse al banco de evals o aceptar un grader no determinista.
- **Objetivo**: Añadir partición determinista `train` / `held-out` con alerta `overfit_warning`, verificación `--check-grader` de consistencia (tasa de discrepancia) e integración opcional de `claude plugin eval --threshold` en `scripts/py/ci_local.py`.
- **Alcance**: `CA-01`, `CA-02`, `CA-03`, `CA-04` de la GitHub Issue `#250`.
- **Fuera de alcance**: Llamadas de pago a APIs remotas, cambios en el comportamiento por defecto de `evaluate_regression_bank()` cuando el banco está vacío y ejecución obligatoria de `claude` en entornos sin CLI.

## 2. Diseño

```mermaid
flowchart LR
    Bank[".governance/eval-bank.json"] --> Split["eval_split.py"]
    Split --> Train["split: train"]
    Split --> HeldOut["split: held-out"]
    Train --> Overfit["detect_overfit()"]
    HeldOut --> Overfit
    Audit["audit_eval.py"] --> Split
    Audit --> Grader["check_grader_consistency()"]
    CI["ci_local.py"] --> PluginEval["claude plugin eval --threshold (SKIP limpio)"]
```

- **Patrones**:
  - Módulo auxiliar cohesivo `scripts/py/eval_split.py` (stdlib pura, registrado en `MIRRORED_PY_MODULES` de `scripts/py/sync_harness.py`) para mantener `scripts/py/audit_eval.py` por debajo del límite `S104 <= 800`.
  - Asignación de split determinista: respeta el campo explícito `split` (`train` | `held-out`); si falta o es inválido, calcula un hash SHA-256 estable sobre `id`/`source` respecto a `--held-out-ratio` (defecto `0.3`).
  - Detección de sobreajuste: compara puntajes `train` y `held-out` contra una línea base opcional (`--baseline` JSON); activa `overfit_warning = True` si `train_delta > 0` y `held_out_delta < 0`.
  - Consistencia de grader: `check_grader_consistency()` ejecuta el evaluador `runs` veces (defecto `2`) sobre cada salida, serializa de forma canónica y reporta `flips`, `consistent`, `flip_rate` y `ok = flip_rate <= max_flip_rate`. Por defecto reutiliza `self_improve.evaluate_agent_output`.
  - Paso opcional `plugin_eval` en `scripts/py/ci_local.py` (subcomando `plugin-eval --threshold`): comprueba disponibilidad de `claude`, existencia del manifiesto `aecb-cc/.claude-plugin/plugin.json` y soporte del subcomando mediante `claude plugin eval --help`, devolviendo `SKIP` (`exit 0`) si no aplica.

## 3. Pasos (TDD)

- [ ] **RED**: Añadir tests en `scripts/py/tests/test_audit_eval.py` (split determinista, `overfit_warning`, `--check-grader` estable e inestable, CLI `--held-out-ratio` / `--baseline` / `--check-grader`) y en `scripts/py/tests/test_ci_local.py` (`plugin-eval` con CLI ausente, subcomando no soportado, fallo y éxito).
- [ ] **GREEN**: Crear `scripts/py/eval_split.py`, actualizar `scripts/py/audit_eval.py`, `scripts/py/ci_local.py` y `scripts/py/sync_harness.py` (`MIRRORED_PY_MODULES`).
- [ ] **REFACTOR**: Verificar complejidad (`S3776 <= 15`), tamaño (`S104 <= 800`), parámetros (`S107 <= 7`), duplicación (`S1192 = 0`) y bloques vacíos (`S108 = 0`).
- [ ] **VERIFY**: Ejecutar `sync_harness.py`, `archive_todo.py`, `pytest`, `language_purity.py`, `markdown_lint.py`, `sonar_audit.py`, `prompt_audit.py`, `harness_audit.py`, `map_docs.py`, `consumer_refs.py`, `doc_templates.py`, `audit_plugin_parity.py` y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Python 3.12+ stdlib pura, coste `$0`, retrocompatibilidad total con `audit_eval.py` y `ci_local.py`. | `F-01` |
| **Debilidades** | Con un único caso en `.governance/eval-bank.json`, uno de los dos splits queda vacío (`score: None`) hasta poblar más regresiones. | `D-02` |
| **Oportunidades** | Base reutilizable para hillclimbing automatizado de prompts/skills y auditoría de jueces LLM locales (`gemma4:12b`). | `O-01` |
| **Amenazas** | Falsos fallos en CI donde `claude` no está instalado o no soporta `plugin eval`. Mitigado con sonda previa y `SKIP` limpio (`exit 0`). | `A-01` |

- **Veredicto**: `GO`.

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Extraer `scripts/py/eval_split.py` | Meter todo en `scripts/py/audit_eval.py` | 1 módulo nuevo en `MIRRORED_PY_MODULES` | Ninguno relevante (evita `S104 > 800`) |
| Integrar `plugin_eval` solo en `ci_local.py` | Duplicar lógica en `mods_check.py` | Fuente única de verdad en CI | `mods_check.py` sigue centrado en mods TS |
| Reutilizar `self_improve.evaluate_agent_output` como grader por defecto | Crear otro grader ad-hoc | Eval `$0` determinista lista para CLI | Grader LLM requiere pasar callable explícito |

## 6. Riesgos y rollback

- **Riesgo**: `claude plugin eval --help` se cuelga o devuelve salida inesperada. **Mitigación**: timeout de `5 s` y captura de `OSError`/`SubprocessError` → `SKIP` limpio (`exit 0`).
- **Riesgo**: Romper el contrato exacto de `evaluate_regression_bank(tmp_path)` cuando el banco no existe. **Mitigación**: mantener intacta la estructura de `regression_bank` y reportar `splits` en campo separado de `run_eval()` / helper dedicado.
- **Rollback**: `git revert <sha-del-squash>` seguido de `python3 scripts/py/sync_harness.py --repo-root .`.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [ ] **CA-01**: `audit_eval.py` + `eval_split.py` dividen fixtures en `train` / `held-out` (campo `split` o hash SHA-256 estable con `--held-out-ratio`) y reportan ambos puntajes con `overfit_warning` si mejora `train` mientras cae `held-out`.
- [ ] **CA-02**: Modo `--check-grader` ejecuta el evaluador dos veces sobre la misma salida y reporta `flip_rate` (exit `1` con `--check` si supera `--max-flip-rate`).
- [ ] **CA-03**: `ci_local.py` integra el paso opcional `plugin_eval` (`claude plugin eval --threshold`) con `SKIP` limpio (`exit 0`) si falta `claude` o no soporta el subcomando.
- [ ] **CA-04**: Tests unitarios en `test_audit_eval.py` y `test_ci_local.py`, SonarQube Rating A y `sync_harness.py --check` `IN_SYNC`.

## 8. Paridad antigravity ↔ claude

- `scripts/py/eval_split.py` se registra en `MIRRORED_PY_MODULES` en `scripts/py/sync_harness.py` y se espeja automáticamente en `aecb-cc/scripts/py/` junto a `audit_eval.py` y `ci_local.py`.
- Asimetría declarada: `claude plugin eval` es exclusivo de Claude Code; en Antigravity o entornos sin soporte devuelve `SKIP` limpio (`exit 0`).

## 9. Preguntas abiertas

- **P-01**: Ratio por defecto de `held-out`. Por defecto: `0.3` (`--held-out-ratio 0.3`).
- **P-02**: Umbral por defecto de `claude plugin eval --threshold`. Por defecto: `0.8` (configurable con `ci.plugin_eval_threshold` en `.governance/aecb.json` o `--threshold`).

## 10. Referencias

- GitHub Issue `#250`
- `scripts/py/audit_eval.py`
- `scripts/py/ci_local.py`
- `scripts/py/self_improve.py`
- `doc/05-changelog/DOCS_eval_heldout_grader_consistency.md`
