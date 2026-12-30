# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `<id_tarea>`
> **Fecha**: `YYYY-MM-DD` | **Autor/Rol**: `<autor / rol>`
> **Estado**: `BORRADOR | LISTO PARA EJECUCIÓN`
> **Ubicación en el repo**: `<carpeta de planes>/PLAN_<id_tarea>.md` (requisitos en `REQ_<id_tarea>.md`)

---

## 0. Estado actual

Qué se reutiliza (módulos, utilidades, esquemas) y qué falta. Nada nuevo si ya existe algo equivalente.

## 1. Contexto y objetivos

- **Problema**: resumen del REQ.
- **Objetivo**: resultado observable en una o dos líneas.
- **Alcance**: qué entra.
- **Fuera de alcance**: qué no entra.

## 2. Diseño

```mermaid
flowchart LR
    Entrada["Entrada"] --> Logica["Lógica de dominio"]
    Logica --> Salida["Persistencia o salida"]
```

- **Patrones**: los que se aplican y por qué.
- **Tipado e inmutabilidad**: estructuras inmutables y sin tipos abiertos (`any`).

## 3. Pasos (TDD)

- [ ] **RED**: tests que fallan y cubren los RF, los CA y los casos límite.
- [ ] **GREEN**: la solución mínima que los pasa.
- [ ] **REFACTOR**: complejidad ≤ 15, sin literales repetidos, funciones pequeñas.
- [ ] **VERIFY**: tests, linters, auditoría de seguridad y CI local en verde.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | `<qué capacidad aporta o reutiliza>` | `F-xx` |
| **Debilidades** | `<complejidad, deuda o coste introducido>` | `D-xx` |
| **Oportunidades** | `<extensibilidad o mejora habilitada>` | `O-xx` |
| **Amenazas** | `<riesgo operativo, seguridad o dependencia>` | `A-xx` |

- **Veredicto**: `GO | DEFER | REVISAR EN DAFO_PLAN` (si compiten varias alternativas, detallar en `DAFO_PLAN_<id_tarea>.md`).

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| `<decisión>` | `<alternativa>` | `<tiempo, CPU, RAM>` | `<mantenimiento, acoplamiento>` |

## 6. Riesgos y rollback

- **Riesgo**: `<escenario>`. **Mitigación**: `<contramedida>`.
- **Rollback**: `git revert <sha-del-squash>` y, si hay datos, la migración inversa probada.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [ ] **CA-01**: los CA del REQ tienen un test que los cubre.

## 8. Paridad antigravity ↔ claude

Qué ficheros se espejan (`sync_harness.py`) y qué asimetrías hay.

## 9. Preguntas abiertas

- **P-01**: `<pregunta>`. Por defecto: `<valor>`.

## 10. Referencias

- `REQ_<id_tarea>.md`, `doc/00-governance/DAFO.md`, `<rutas, ADR, issues>`
