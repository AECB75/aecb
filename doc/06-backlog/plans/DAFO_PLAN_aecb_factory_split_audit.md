# DAFO de Plan: Split de workflow hacia `aecb-factory` y refocus de `aecb-agy`/`aecb-cc`

> **ID de Tarea**: `refactor/aecb/factory-split-docs-scraping-self-improve`
> **Fecha**: `2026-12-30` | **Autor/Rol**: `Antigravity / Arquitecto de Harness`
> **Estado**: `EN_REVISION`
> **Ubicación en el repo**: `doc/06-backlog/plans/DAFO_PLAN_aecb_factory_split_audit.md`

---

## 0. Estado actual

Se evalúan tres estrategias para separar el workflow de implementación hacia `aecb-factory` manteniendo paridad dual, presupuesto `$0` y cero ruptura en hooks/tests.

## 1. Contexto y objetivos

Comparar el split total inmediato (`Big Bang`), el no-split (estado actual) y el split pragmático desacoplado con kernel puente mínimo (propuesto en `PLAN_aecb_factory_split_audit.md`).

## 2. Comparativa de alternativas

| Alternativa | Fortalezas (F) | Debilidades (D) | Oportunidades (O) | Amenazas (A) |
| :--- | :--- | :--- | :--- | :--- |
| **A. Sin split** | Cero esfuerzo inmediato | Mantiene inflados `aecb-agy`/`aecb-cc` y `rules/AGENTS.md` | Ninguna | Deriva continua y coste de contexto en cada sesión |
| **B. Split Big Bang (mover también hooks/puentes)** | Separación física 100 % | Obliga a reescribir `hook_safety`, `hook_pretool`, `doctor_checks`, `aecb_statusline`, `pre-push` y ~35 suites de test a la vez | Independencia máxima | Alto riesgo de bloquear sesiones en `PreToolUse` o romper `DOC-15`/`DOC-22` |
| **C. Split pragmático (Elegida)** | Mueve 13 skills, 11 comandos, 11 plantillas, `WORKFLOW_RULES.md` y 26 scripts desacoplados; conserva kernel puente mínimo y usa `ADDON_MIRRORS` | Quedan ~13 módulos puente en `scripts/py/` documentados como P-01 para iteración futura | Despliegue seguro, `$0`, reducción de `rules/AGENTS.md` y tests/gates verdes desde el día 1 | Olvidar actualizar rutas en tests o `audit_plugin_parity.py` (mitigado por CI local) |

<!-- aecb-extensions -->

## 3. Criterios de aceptación

- [ ] La Opción C mantiene `0` regresiones en hooks `PreToolUse`/`PostToolUse`/`Stop` y `ci_local.py`.
- [ ] `sync_harness.py --check` y `audit_plugin_parity.py` aprueban la distribución post-split.

## 4. Paridad antigravity ↔ claude

La Opción C aplica la misma separación en ambos harnesses sin asimetrías no declaradas.

## 5. Preguntas abiertas

- Evaluar la iteración P-01 (mover `backlog.py` y `agent_worktree.py` detrás de contratos puros) solo después de validar esta rama en producción local.

## 6. Referencias

- `doc/06-backlog/plans/REQ_aecb_factory_split_audit.md`
- `doc/06-backlog/plans/PLAN_aecb_factory_split_audit.md`
- `doc/02-adr/ADR_aecb_0013_factory_workflow_split_and_harness_refocus.md`
