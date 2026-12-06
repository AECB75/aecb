---
name: comprehensive-project-audit
description: "Read-only 6-axis project audit: duplicates, dead code, doc drift, cross-OS/harness parity, static gates, and perf."
metadata:
  origin: AECB
---

# Comprehensive Project Audit

Auditoría integral en **modo solo lectura**, agnóstica de stack y de coste `$0` (`DOC-17`), para diagnosticar cualquier repositorio sobre 6 ejes complementarios y producir un plan accionable listo para `TODO.md` o PRs.

## Cuándo usarla

- Cuando se pide una auditoría completa de salud, deuda técnica, paridad o rendimiento de un repositorio o monorepo.
- Antes de una refactorización mayor, migración multi-SO/multi-harness o planificación de épicas en `TODO.md`.
- Cuando se necesita visión transversal que combine código, documentación, compuertas estáticas y rendimiento operativo.

### Complementariedad con otras skills de auditoría

| Skill | Cuándo delegar o complementar |
| --- | --- |
| `workspace-health-audit` | Higiene puntual de `.agents/` y limpieza (`--clean --optimize`) |
| `production-audit` | Veredicto de salida a producción (`0-100`, pagos, auth, rollback) |
| `workspace-surface-audit` | Inventario de capacidades locales, MCPs, `.env*` y conectores |
| `agent-architecture-audit` | Depuración de regresión en sistemas LLM/agentes de 12 capas |
| `repo-scan` | Clasificación de código C++/móvil embebido de terceros |

## Uso

Se carga por nombre (`comprehensive-project-audit`) o cuando la tarea encaja con su `description`.

- **Modo por defecto**: solo lectura estricta sobre el árbol de trabajo actual.
- **Alcance configurable**: auditoría completa (`6` ejes) o focalizada (`axis:1..6`, `path:<dir>`).
- **Sin dependencias externas de pago**: usa comandos locales del repositorio, CLI estándar y herramientas disponibles en `$0`.

## Qué hacer

### Fase 1: Reconocimiento de superficie (solo lectura)

1. Identificar stack(s), gestor(es) de paquetes, puntos de entrada, manifiestos CI/hooks y mapa documental si existe.
2. Registrar el estado base (`git status --short --branch`, rama actual y commits recientes) sin alterar el repositorio.

### Fase 2: Inspección sistemática de los 6 ejes

1. **Eje 1 — Duplicados**: detectar lógica repetida, utilidades paralelas, plantillas clonadas, reglas/skills/docs redundantes o sombreados.
2. **Eje 2 — Código muerto y legado**: localizar rutas o nombres previos, flags/constantes obsoletas, exclusiones inconsistentes, archivos huérfanos y dependencias sin uso.
3. **Eje 3 — Consistencia documental**: contrastar `README`, guías, ADRs, conteos/métricas y enlaces internos frente al código y tests reales.
4. **Eje 4 — Divergencias de funcionamiento**: revisar compatibilidad multi-SO (Windows/`pwsh` vs POSIX/`bash`, `CRLF`/`LF`, separadores de ruta), paridad multi-harness/adaptadores, hooks, instaladores y modos degradados.
5. **Eje 5 — Integridad y compuertas estáticas**: verificar calidad (complejidad, duplicación, tamaño), seguridad (secretos, inyección, permisos), cadena de suministro/lockfiles, paridad y validación de esquemas.
6. **Eje 6 — Rendimiento operativo y presupuesto**: medir tiempos de arranque/hooks/tests, detectar tests lentos, saltados o frágiles, cuellos de E/S y consumo de presupuesto de contexto/tokens.

### Fase 3: Entregable estandarizado

Presentar siempre el resultado con esta estructura exacta:

1. **Resumen ejecutivo**: alcance auditado, veredicto por eje (`OK` | `Riesgo` | `Bloqueante`) y 3 principales hallazgos.
2. **Hallazgos priorizados (`P0` a `P3`)**:
   - `P0` Bloqueante (rotura funcional, seguridad crítica o fallo de compuerta).
   - `P1` Alto (divergencia multi-SO/harness, deuda grave o test frágil/roto).
   - `P2` Medio (duplicación, deriva documental, código muerto).
   - `P3` Mejora (optimización menor, limpieza o ergonomía).
   - Cada hallazgo **debe** incluir: eje, evidencia verificable (`ruta:línea`), comando ejecutado y fragmento de salida real observada.
3. **Tabla de métricas observadas**: archivos inspeccionados, hallazgos por severidad, estado/duración de suites/linters y tamaño/presupuesto relevante.
4. **Plan accionable (impacto / esfuerzo)**: lista priorizada lista para trasladar a `TODO.md` o PRs, agrupada en `Quick Wins`, `Corto plazo` y `Estructural`.

## Reglas

- **Solo lectura estricta**: nunca editar archivos, crear commits, borrar temporales ni ejecutar `--fix`/`--clean` sin confirmación explícita del usuario.
- **Cero inferencias no verificadas**: no reportar rutas, símbolos, métricas ni resultados de comandos que no se hayan observado directamente en esta sesión.
- **Agnosticismo y coste `$0` (`DOC-17`)**: no incluir nombres de proyectos consumidores, rutas privadas de máquina ni credenciales; no invocar escáneres remotos de pago ni subir código a terceros.
- **Complementariedad**: si el repo tiene scripts canónicos de auditoría propios, ejecutarlos y citar su salida en lugar de reimplementarlos.
- Si algo de aquí choca con `rules/AGENTS.md`, manda `rules/AGENTS.md`.

## Paridad

Claude Code: el mismo skill `comprehensive-project-audit` en el paquete `aecb-extras`, espejado desde la raíz por `sync_harness.py`.
