# DAFO de Propuesta y Plan de Acción: <título>

> **ID de Tarea**: `<id_tarea>`
> **Fecha**: `YYYY-MM-DD` | **Autor/Rol**: `<autor / rol>`
> **Estado**: `BORRADOR | EN REVISIÓN | APROBADO | DESCARTADO`
> **Ubicación en el repo**: `<carpeta de planes>/DAFO_PLAN_<id_tarea>.md`

---

## 0. Estado actual

Qué problema o decisión táctica se evalúa hoy, qué componentes afecta y con qué métricas o restricciones parte (presupuesto, latencia, compatibilidad, seguridad).

## 1. Contexto y objetivos

- **Problema**: necesidad concreta que motiva comparar alternativas de plan de acción.
- **Objetivo**: seleccionar la propuesta con mejor balance riesgo/beneficio alineada con el `DAFO.md` general del proyecto.
- **Alcance**: alternativas candidatas para esta iniciativa (`Opción A`, `Opción B`, mantener estado actual).
- **Fuera de alcance**: reescribir la estrategia global del proyecto.

## 2. Propuestas evaluadas

| Opción | Resumen técnico | Coste estimado | Reversibilidad |
| :--- | :--- | :--- | :--- |
| **Propuesta A (Recomendada)** | `<enfoque principal>` | `<horas / RAM / complejidad>` | `Alta / Media / Baja` |
| **Propuesta B (Alternativa)** | `<enfoque alternativo>` | `<horas / RAM / complejidad>` | `Alta / Media / Baja` |

## 3. Matriz DAFO comparativa por propuesta

| Opción | Fortalezas | Debilidades | Oportunidades | Amenazas |
| :--- | :--- | :--- | :--- | :--- |
| **Propuesta A** | `<ventaja interna>` | `<coste o límite>` | `<valor futuro>` | `<riesgo técnico/externo>` |
| **Propuesta B** | `<ventaja interna>` | `<coste o límite>` | `<valor futuro>` | `<riesgo técnico/externo>` |

## 4. Impacto sobre el DAFO general del proyecto

| Factor del `DAFO.md` general | Efecto de la opción elegida | Evidencia esperada |
| :--- | :--- | :--- |
| `D-xx` | `Mitiga / Resuelve` | `<test, ADR o métrica>` |
| `A-xx` | `Reduce exposición` | `<guardrail o rollback>` |
| `F-xx` | `Refuerza` | `<contrato o cobertura>` |
| `O-xx` | `Captura` | `<capacidad habilitada>` |

## 5. Veredicto y condiciones de paso

- **Decisión**: `GO (Propuesta A) | NO-GO | DEFER`
- **Justificación**: por qué supera a las alternativas bajo presupuesto `$0` y reglas de calidad vigentes.
- **Condición de reversión**: qué señal en ejecución o verificación obliga a revertir o reabrir el análisis.

<!-- aecb-extensions -->

## 6. Criterios de aceptación

- [ ] **CA-01**: Se han evaluado al menos dos opciones (o una opción frente al estado actual) con sus 4 cuadrantes DAFO.
- [ ] **CA-02**: El veredicto enlaza explícitamente con los IDs afectados en `doc/00-governance/DAFO.md` y pasa a `02_PLAN_ACCION_ARQUITECTURA.md`.

## 7. Paridad antigravity ↔ claude

Plantilla agnóstica instanciable con `new_lifecycle_task.py --phase DAFO_PLAN` en ambos harnesses.

## 8. Preguntas abiertas

- **P-01**: ¿Requiere ADR propio tras el `GO`? Por defecto: sí, si la decisión cambia contratos, persistencia o fronteras del sistema.

## 9. Referencias

- `doc/00-governance/DAFO.md`, `REQ_<id_tarea>.md`, `PLAN_<id_tarea>.md`
