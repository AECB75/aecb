# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `diff_property_chaos_loop`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_diff_property_chaos_loop.md` (Issue `#257`)

---

## 0. Estado actual

Esta entrega incorpora guías y checklists de *differential tests* y *property-based testing* en skills de verificación/TDD, junto con el modo opcional acotado `--mode chaos` en `autonomous_loop.py` (helper `chaos_loop.py`) en **100 % Python 3.12+ stdlib** (`$0`, `0` dependencias nuevas).

## 1. Contexto y objetivos

- **Problema**: Faltaban guías concisas para verificar migraciones/refactors (*differential tests*) e invariantes (*property-based testing*), así como un modo de loop de caos acotado integrado con la sonda redactada `runtime_probe.py`.
- **Objetivo**: Documentar los cambios, el contrato CLI de `--mode chaos`, la política de seguridad de rollback y la compatibilidad hacia atrás.
- **Alcance**: Plan [`PLAN_diff_property_chaos_loop.md`](../06-backlog/plans/PLAN_diff_property_chaos_loop.md) y estas notas de versión.
- **Fuera de alcance**: Añadir librerías externas de property testing al repositorio o modificar `runtime_probe.py`.

## 2. Notas de versión (`#257`)

- **feat**:
  - `skills/tdd-workflow/SKILL.md`: añade subsecciones `Differential Tests (Migrations & Refactors)` y `Property-Based Testing (Optional Consumer Tools)` (mencionando `Hypothesis` y `fast-check` exclusivamente como referencia para proyectos consumidores) y `## Gotchas`.
  - `skills/verification-loop/SKILL.md`: añade `Phase 4b: Differential, Property-Based & Chaos Checks (When Applicable)` y `## Gotchas` manteniéndose bajo `250` líneas totales.
  - `scripts/py/chaos_loop.py` (nuevo, espejado en `MIRRORED_PY_MODULES`): helper stdlib que ejecuta el escenario opcional de estrés (`--chaos-cmd`), recolecta la sonda redactada vía `runtime_probe.probe` (respetando `ENV_ONLY_KEYS`), expone `probe_breach_evidence()`, construye `chaos_report` y evalúa/ejecuta rollback seguro validado por `hook_safety.deny_reason`.
  - `scripts/py/autonomous_loop.py`: añade `--mode {standard,chaos}` (`default="standard"`), `--chaos-cmd`, `--probe-url`, `--probe-log` y `--rollback-cmd`, preservando `LoopResult.chaos_report = None` y la ejecución intacta en modo `standard`.
  - `scripts/py/tests/test_chaos_loop.py`: pruebas TDD cubriendo modo `standard`, happy path con redacción de secretos, brecha SLO -> circuit breaker -> rollback seguro, hint seguro sin `--rollback-cmd`, bloqueo de rollback destructivo, omisión de auto-rollback tras `security_violation`, remediación por agente y CLI `--json`.
- **Retrocompatibilidad**: `100 % retrocompatible` con los invocadores CLI y programáticos existentes (`default="standard"` no llama a `runtime_probe`).

## 3. Espina documental

- [x] Sin ADR nuevo: extensión directa de `autonomous_loop.py` y skills existentes.
- [x] Docstrings de `chaos_loop.py` actualizados.
- [x] Diagrama Mermaid incluido en `PLAN_diff_property_chaos_loop.md`.
- [x] `TODO.md` y archivo en `doc/06-backlog/done/` actualizados con `archive_todo.py`.
- [x] Postmortem no requerido (rama `feat/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: ningún documento cita scripts, rutas o flujos inexistentes (validado con `map_docs.py` y `consumer_refs.py`).

## 5. Paridad aecb-agy ↔ aecb-cc

`autonomous_loop.py`, `chaos_loop.py`, `skills/tdd-workflow/SKILL.md` y `skills/verification-loop/SKILL.md` se sincronizan desde la raíz hacia `aecb-cc/` mediante `sync_harness.py`.

## 6. Preguntas abiertas

- **P-01**: Sin preguntas abiertas para `#257`.

## 7. Referencias

- [`PLAN_diff_property_chaos_loop.md`](../06-backlog/plans/PLAN_diff_property_chaos_loop.md)
- [`scripts/py/chaos_loop.py`](../../scripts/py/chaos_loop.py)
- Issue `#257`
