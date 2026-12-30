# DAFO de Proyecto: <proyecto>

> **ID de Tarea**: `<id_tarea>`
> **Fecha**: `YYYY-MM-DD` | **Autor/Rol**: `<autor / rol>`
> **Estado**: `BORRADOR | EN REVISIÓN | APROBADO`
> **Ubicación en el repo**: `doc/00-governance/DAFO.md`

---

## 0. Estado actual

Resumen ejecutivo del momento actual del proyecto: arquitectura vigente, hitos completados, restricciones operativas y señales de calidad o deuda técnica observadas. Cita rutas y métricas verificadas.

## 1. Contexto y objetivos

- **Problema**: qué decisiones estratégicas o riesgos estructurales requiere evaluar este análisis DAFO.
- **Objetivo**: orientar la hoja de ruta, los planes de acción y la priorización del backlog con trazabilidad explícita (`F/D/O/A -> CAME`).
- **Alcance**: arquitectura, seguridad, operación, experiencia de usuario y gobernanza del proyecto completo.
- **Fuera de alcance**: evaluación táctica de una sola PR o cambio menor (usar `TEMPLATE_DAFO_PLAN.md`).

## 2. Matriz DAFO del proyecto

| Cuadrante | ID | Factor | Impacto | Evidencia / Ruta |
| :--- | :--- | :--- | :---: | :--- |
| **Fortalezas (Interno +)** | `F-01` | `<capacidad técnica o ventaja probada>` | `Alto` | `<ruta o métrica>` |
| **Debilidades (Interno -)** | `D-01` | `<brecha, deuda técnica o cuello de botella>` | `Alto` | `<ruta o métrica>` |
| **Oportunidades (Externo +)** | `O-01` | `<mejora de ecosistema, tooling o adopción>` | `Medio` | `<referencia o tendencia>` |
| **Amenazas (Externo -)** | `A-01` | `<riesgo externo, cuota, obsolescencia o seguridad>` | `Alto` | `<referencia o incidente>` |

## 3. Mapa visual de vectores

```mermaid
flowchart TB
    subgraph Interno["Factores Internos"]
        direction LR
        F["Fortalezas<br/>F-01: ..."]
        D["Debilidades<br/>D-01: ..."]
    end
    subgraph Externo["Factores Externos"]
        direction LR
        O["Oportunidades<br/>O-01: ..."]
        A["Amenazas<br/>A-01: ..."]
    end
    F -->|"Apalancar"| O
    D -->|"Corregir"| A
```

## 4. Matriz CAME (Plan de acción estratégico)

| Estrategia CAME | IDs origen | Acción concreta | Destino (`TODO` / `PLAN` / `ADR` / `Issue`) |
| :--- | :--- | :--- | :--- |
| **Corregir** (Debilidades) | `D-01` | `<iniciativa para eliminar la brecha>` | `<issue o plan>` |
| **Afrontar** (Amenazas) | `A-01` | `<contramedida o guardia preventiva>` | `<issue o ADR>` |
| **Mantener** (Fortalezas) | `F-01` | `<guardrail, test o contrato que la protege>` | `<test o CI local>` |
| **Explotar** (Oportunidades) | `O-01` | `<propuesta de valor o automatización>` | `<issue o idea>` |

## 5. Cadencia de revisión

- **Periodicidad**: por cada release mayor o cada trimestre (lo que ocurra antes).
- **Disparadores extraordinarios**: incidente grave (`fix/*` con post-mortem), cambio de stack o agotamiento de presupuesto/cuota.
- **Responsable**: propietario del repositorio y revisión en sesión dedicada de gobernanza.

<!-- aecb-extensions -->

## 6. Criterios de aceptación

- [ ] **CA-01**: Cada factor (`F-*`, `D-*`, `O-*`, `A-*`) incluye evidencia verificable en el repositorio o entorno.
- [ ] **CA-02**: Todo factor de impacto `Alto` en `D-*` o `A-*` tiene al menos una acción trazada en la matriz CAME hacia `TODO.md`, un ADR o una issue.

## 7. Paridad antigravity ↔ claude

Plantilla agnóstica distribuida en `doc/00-governance/templates/` y espejada en `claude/templates/lifecycle/` mediante `sync_harness.py`.

## 8. Preguntas abiertas

- **P-01**: ¿Qué factores requieren sub-DAFO específico por módulo? Por defecto: mantener un único `DAFO.md` en la raíz de gobernanza salvo módulos con ciclo independiente.

## 9. Referencias

- `doc/STATUS.md`, `doc/06-backlog/TODO.md`, `doc/02-adr/README.md`
