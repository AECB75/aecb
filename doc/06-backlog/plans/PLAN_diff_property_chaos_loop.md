# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `diff_property_chaos_loop`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_diff_property_chaos_loop.md` (Issue `#257`)

---

## 0. Estado actual

Se parte de un repositorio **100 % Python 3.12+ stdlib** (`0` dependencias externas, `0` archivos `.ps1`/`.sh`/`.js`/`.ts` nuevos):

- [`skills/tdd-workflow/SKILL.md`](../../../aecb-factory/skills/tdd-workflow/SKILL.md) (`627` L): cubre TDD RED-GREEN-REFACTOR, unit, integration y E2E, pero carece de guías y checklists de *differential tests* y *property-based testing*.
- [`skills/verification-loop/SKILL.md`](../../../aecb-factory/skills/verification-loop/SKILL.md) (`185` L): define Fases 0–6 y `Approved Fixtures`, sin checklist breve de tests diferenciales, property-based ni verificación con `--mode chaos`.
- [`scripts/py/autonomous_loop.py`](../../../scripts/py/autonomous_loop.py) (`451` L): ejecuta el loop estándar sobre `feature_list.json` sin modo chaos acotado ni integración con [`scripts/py/runtime_probe.py`](../../../scripts/py/runtime_probe.py) (`227` L).
- [`scripts/py/runtime_probe.py`](../../../scripts/py/runtime_probe.py) ya lee `runtime.health_urls`, `runtime.log_paths` y `runtime.slo_budget` exclusivamente desde `ENV_ONLY_KEYS`, redacta secretos con `redact_secrets` y acota la salida a `<= 4 KB`.

## 1. Contexto y objetivos

- **Problema**: La Issue `#257` pide reforzar los verificadores de agentes con guías de *differential tests* y *property-based testing* (`Hypothesis`/`fast-check` solo como referencia documental para proyectos consumidores) y añadir un modo opcional `--mode chaos` acotado e integrado con `runtime_probe.py` y `hook_safety.deny_reason`.
- **Objetivo**: Cumplir CA-01..CA-04 en Python 3.12+ stdlib puro, manteniendo presupuesto `$0`, `default="standard"` sin cambios de comportamiento, SonarQube Rating A y paridad 100 % vía `sync_harness.py`.
- **Alcance**: `skills/tdd-workflow/SKILL.md`, `skills/verification-loop/SKILL.md`, `scripts/py/chaos_loop.py` (nuevo helper `<= 400` L), `scripts/py/autonomous_loop.py`, `scripts/py/sync_harness.py`, `scripts/py/tests/test_chaos_loop.py` y espejos regenerados en `aecb-cc/`.
- **Fuera de alcance**: Añadir `hypothesis` o `fast-check` como dependencias del repositorio; modificar `runtime_probe.py` o `hook_safety.py`; alterar el comportamiento de `--mode standard`.

## 2. Diseño

```mermaid
flowchart LR
    AL["scripts/py/autonomous_loop.py (--mode chaos)"] -->|"1. stress opcional"| CL["scripts/py/chaos_loop.py"]
    CL -->|"valida"| HS["hook_safety.deny_reason"]
    CL -->|"2. sonda redactada"| RP["scripts/py/runtime_probe.py"]
    RP -->|"ENV_ONLY_KEYS"| CFG["aecb_config (slo_budget)"]
    AL -->|"3. agent opcional + verify"| FL["feature_list.py"]
    AL -->|"4. parada/rollback seguro"| CL
```

- **CA-01 (Skills)**:
  - `skills/tdd-workflow/SKILL.md`: añade subsecciones `### Differential Tests (Migrations & Refactors)` y `### Property-Based Testing (Optional Consumer Tools)` con checklists concretos y aclaración explícita de que `Hypothesis` (Python) y `fast-check` (TS) son referencias documentales opcionales para consumidores (`$0`, `0` deps en `aecb`), además de `## Gotchas` antes de `## Paridad`.
  - `skills/verification-loop/SKILL.md`: añade `### Phase 4b: Differential, Property-Based & Chaos Checks (When Applicable)` y `## Gotchas` manteniéndose bajo `250` líneas.
- **CA-02 (`chaos_loop.py` + `autonomous_loop.py`)**:
  - Como `autonomous_loop.py` ya superaba `420` líneas (`451` L), se extrae `scripts/py/chaos_loop.py` (registrado en `MIRRORED_PY_MODULES` de `sync_harness.py`).
  - `autonomous_loop.py` añade `--mode {standard,chaos}` (`default="standard"`), `--chaos-cmd`, `--probe-url`, `--probe-log` y `--rollback-cmd`, junto con `LoopConfig.mode`, `LoopConfig.chaos` y `LoopResult.chaos_report` (`None` en modo `standard`).
  - Ciclo por iteración en `--mode chaos`: `run_stress_step` (validado con `hook_safety.deny_reason`, sin `shell=True`) -> `collect_probe` vía `runtime_probe.probe` (con redacción y respeto estricto de `ENV_ONLY_KEYS`) -> paso opcional de agente (si hubo brecha y corrió agente, re-sonda) -> bloqueo de `verify_feature` si persiste `STATUS_BREACHED` -> `evaluate_rollback` al finalizar por `max_iters`, `max_minutes`, `circuit_breaker` o `security_violation`.
  - Seguridad en rollback: si no hay `--rollback-cmd`, recomienda el hint seguro `git diff --stat` sin ejecutarlo; si `--rollback-cmd` es peligroso, `hook_safety.deny_reason` lo bloquea (`rc=126`, `executed=False`); ante `security_violation`, nunca auto-ejecuta rollback.

## 3. Pasos (TDD)

- [x] **RED**: Crear `scripts/py/tests/test_chaos_loop.py` y confirmar `8 failed` antes de implementar.
- [x] **GREEN**: Implementar `scripts/py/chaos_loop.py`, integrar `--mode chaos` en `scripts/py/autonomous_loop.py`, registrar `chaos_loop.py` en `scripts/py/sync_harness.py` y ampliar ambas skills.
- [x] **REFACTOR**: Ajustar test helper para `ENV_ONLY_KEYS` (`AECB_ENV_DIR/aecb/env.json`), limpiar constantes sin uso y regenerar espejos con `python3 scripts/py/sync_harness.py --repo-root .`.
- [x] **VERIFY**: Validar suite `pytest`, `language_purity.py`, `markdown_lint.py`, `sonar_audit.py`, `prompt_audit.py --check`, `harness_audit.py --check`, `map_docs.py`, `consumer_refs.py`, `doc_templates.py`, `sync_harness.py --check`, `audit_plugin_parity.py` y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Reutiliza `runtime_probe.py`, `hook_safety.deny_reason` y `redact_secrets` con helper modular `<= 400` L | `F-01` |
| **Debilidades** | `autonomous_loop.py` crece ~60 L (queda lejos de `800` L gracias a la extracción de `chaos_loop.py`) | `D-01` |
| **Oportunidades** | Detecta regresiones silenciosas de SLO y evita marcar `passes: true` cuando `runtime_probe` detecta brechas | `O-01` |
| **Amenazas** | Comandos de estrés o rollback destructivos; mitigado validando ambos con `hook_safety.deny_reason` y sin auto-ejecutar tras `security_violation` | `A-01` |

- **Veredicto**: `GO`

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Extraer `scripts/py/chaos_loop.py` y espejarlo en `MIRRORED_PY_MODULES` | Meter toda la lógica de chaos en `autonomous_loop.py` | Un archivo nuevo (`~200` L) | Ninguno |
| Bloquear `verify_feature` si `runtime_probe` persiste en `breached` | Ejecutar `verify_feature` e ignorar el fallo en disco | Re-sonda solo cuando corre un agente tras brecha inicial | Ninguno |
| Documentar `Hypothesis`/`fast-check` solo para consumidores | Instalar `hypothesis` en el repo | Ninguna dependencia nueva (`$0`) | Ninguno |

## 6. Riesgos y rollback

- **Riesgo**: Confundir `.governance/aecb.json` con `ENV_ONLY_KEYS` al configurar `runtime.slo_budget`. **Mitigación**: respetado y cubierto por test explícito en `test_chaos_loop.py`.
- **Riesgo**: Romper `harness_audit._audit_autonomous_loop` al refactorizar `_expand_agent_cmd`. **Mitigación**: conservados los literales `{elapsed_s}`, `{remaining_s}` y `AECB_LOOP_ELAPSED_S` en `autonomous_loop.py`.
- **Rollback**: `git revert <sha-del-squash>` seguido de `python3 scripts/py/sync_harness.py --repo-root .`.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [x] **CA-01**: `skills/tdd-workflow/SKILL.md` y `skills/verification-loop/SKILL.md` ampliados con guías concisas, checklists y `## Gotchas` de *differential tests*, *property-based testing* (`Hypothesis`/`fast-check` solo referencia documental) y verificación `--mode chaos`.
- [x] **CA-02**: Modo opcional `--mode chaos` acotado en `scripts/py/autonomous_loop.py` + helper `scripts/py/chaos_loop.py` integrado con `runtime_probe.py` y `hook_safety.deny_reason`, manteniendo `default="standard"`.
- [x] **CA-03**: Presupuesto `$0` y cero dependencias nuevas obligatorias.
- [x] **CA-04**: Pruebas unitarias en `scripts/py/tests/test_chaos_loop.py`, SonarQube Rating A y `sync_harness.py --check` `IN_SYNC`.

## 8. Paridad aecb-agy ↔ aecb-cc

`autonomous_loop.py`, `chaos_loop.py`, `skills/tdd-workflow/SKILL.md` y `skills/verification-loop/SKILL.md` son fuentes canónicas en la raíz espejadas hacia `aecb-cc/` mediante `sync_harness.py` (sin ediciones manuales en espejos).

## 9. Preguntas abiertas

- **P-01**: Sin preguntas abiertas bloqueantes para `#257`.

## 10. Referencias

- [`DOCS_diff_property_chaos_loop.md`](../../05-changelog/DOCS_diff_property_chaos_loop.md)
- [`scripts/py/chaos_loop.py`](../../../scripts/py/chaos_loop.py)
- [`scripts/py/autonomous_loop.py`](../../../scripts/py/autonomous_loop.py)
- Issue `#257`
