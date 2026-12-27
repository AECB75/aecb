# DAFO de Propuesta y Plan de Acción: Abstracción de tracker (`$0`), bucle Stitch y gobernanza `DESIGN.md`

> **ID de Tarea**: `feat/aecb/tracker-stitch-design-system`
> **Fecha**: `2026-12-27` | **Autor/Rol**: `Antigravity / Arquitecto de Harness`
> **Estado**: `APROBADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/DAFO_PLAN_aecb_tracker_stitch_design_system.md`

---

## 0. Estado actual

El motor `aecb` usa GitHub Issues y Projects v2 (`gh` CLI) como único tracker, opera con presupuesto `$0` (`AECB_BUDGET=0`) y carece de plantilla o validador agnóstico para `DESIGN.md` y de reglas explícitas para integrar Stitch / Stitch Loop en el ciclo de 6 etapas.

## 1. Contexto y objetivos

- **Problema**: Elegir la arquitectura de fuente de verdad para Linear (`$0`, límite 250 issues / 2 equipos) y el mecanismo de gobernanza `DESIGN.md` sin romper consumidores ni asumir costes.
- **Objetivo**: Comparar las alternativas A, B y C para tracker y la gobernanza de `DESIGN.md`, emitiendo un veredicto `GO` trazable.
- **Alcance**: Modelos de tracker (A/B/C) y ubicación/validación de la plantilla `DESIGN.md.tmpl`.
- **Fuera de alcance**: Cambios específicos de un repositorio consumidor.

## 2. Propuestas evaluadas

| Opción | Resumen técnico | Coste estimado | Reversibilidad |
| :--- | :--- | :--- | :--- |
| **Propuesta C (Recomendada)** | Abstracción opcional `tracker.provider: github | linear | dual` en `aecb_config.py`, `github` por defecto, guardas `$0` en `tracker_adapter.py` + `design/DESIGN.md.tmpl`. | `$0` · Bajo esfuerzo (~220 líneas) | `Alta` |
| **Propuesta A** | Sustituir GitHub por Linear como tracker principal acoplado a `TODO.md` y PRs. | `$0` (riesgo de pasar a pago) · Alto esfuerzo | `Baja` |
| **Propuesta B** | Puente bidireccional completo Linear ↔ GH Issues ↔ Projects v2 siempre activo. | `$0` · Esfuerzo medio-alto | `Media` |

## 3. Matriz DAFO comparativa por propuesta

| Opción | Fortalezas | Debilidades | Oportunidades | Amenazas |
| :--- | :--- | :--- | :--- | :--- |
| **Propuesta C** | Retrocompatible 100 %; una sola verdad primaria por repo; agnóstica y testeable offline. | Asimetría de plugins MCP externos entre harnesses (declarada en `harnesses.json`). | Adopción gradual de Linear y Stitch reutilizando `bookmarks.py` y `doc_templates.py`. | Límite de 250 issues en Linear si se activa sin archivo automático (mitigado por alerta en 200). |
| **Propuesta A** | Interfaz unificada de Linear para equipos pequeños. | Rompe `gh-sync`, `gh-<N>`, `Closes #N` y acopla el motor a un SaaS. | Flujo nativo Linear-GitHub en proyectos pequeños. | Bloqueo duro al superar 250 issues activas o 2 equipos en plan gratuito. |
| **Propuesta B** | Visibilidad simultánea en dos tableros. | Dos fuentes de verdad, resolución compleja de conflictos y mayor consumo de API. | Convivencia durante migraciones temporales. | Bucles de sincronización o pérdida silenciosa de estados. |

## 4. Impacto sobre el DAFO general del proyecto

| Factor del `DAFO.md` general | Efecto de la opción elegida | Evidencia esperada |
| :--- | :--- | :--- |
| `D-01` | `Mitiga` | Documenta explícitamente asimetría de plugins externos y mantiene paridad Python stdlib. |
| `A-01` | `Reduce exposición` | `ENV_ONLY_KEYS`, guarda de cuota 200/250 y escaneo de secretos en `DESIGN.md`. |
| `F-01` | `Refuerza` | Reutilización directa de `aecb_config.py`, `bookmarks.py`, `docs_map.py` y `doc_templates.py`. |
| `O-01` | `Captura` | Habilita flujos Stitch y Linear opt-in sin costes fijos ni ruptura. |

## 5. Veredicto y condiciones de paso

- **Decisión**: `GO (Propuesta C)`
- **Justificación**: Cumple presupuesto `$0`, preserva el principio de agnosticismo del motor (`consumer_refs.py`), evita rupturas y protege límites gratuitos de Linear y privacidad en Stitch.
- **Condición de reversión**: Si `ci_local.py run` o `audit_plugin_parity.py` detectan regresión no resoluble o deriva de contratos, revertir el PR y reabrir Fase 2.

## 6. Criterios de aceptación

- [ ] **CA-01**: Se han evaluado las tres alternativas (A, B, C) con sus 4 cuadrantes DAFO.
- [ ] **CA-02**: El veredicto `GO (Propuesta C)` guía `PLAN_aecb_tracker_stitch_design_system.md` y `ADR-0011`.

## 7. Paridad antigravity ↔ claude

Documento agnóstico instanciado bajo el estándar `TEMPLATE_DAFO_PLAN.md` y válido en ambos harnesses.

## 8. Preguntas abiertas

- **P-01**: ¿Documentar esta decisión en un ADR propio? Por defecto: sí (`ADR_aecb_0011_tracker_abstraction_stitch_loop_and_design_md.md`).

## 9. Referencias

- `doc/00-governance/DAFO.md`
- `doc/06-backlog/plans/REQ_aecb_tracker_stitch_design_system.md`
- `doc/06-backlog/plans/PLAN_aecb_tracker_stitch_design_system.md`
