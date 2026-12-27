# ADR-0011: Abstracción opcional de tracker (`$0`), bucle Stitch `untrusted` y gobernanza `DESIGN.md`

> **ID de Tarea**: `feat/aecb/tracker-stitch-design-system`
> **Fecha**: `2026-12-27` | **Autor/Rol**: `Antigravity / Arquitecto de Harness`
> **Estado**: `Aceptado`
> **Ubicación en el repo**: `doc/02-adr/ADR_aecb_0011_tracker_abstraction_stitch_loop_and_design_md.md`

---

## 0. Estado actual

El motor `aecb` gestiona el backlog con GitHub Issues y Projects v2 (`gh` CLI), protege el presupuesto `$0` (`AECB_BUDGET=0`) y no tenía interfaz para referenciar issues de Linear, ni reglas del bucle diseño ↔ código para Stitch / Stitch Loop, ni plantilla/validador agnóstico de `DESIGN.md`.

## 1. Contexto y objetivos

- **Problema**: Integrar Linear (plan gratuito: `250` issues activas y `2` equipos), Google Stitch / Stitch Loop y `DESIGN.md` sin romper consumidores, sin acoplar el motor a un SaaS y sin debilitar los límites Zero Trust.
- **Objetivo**: Definir un puerto `tracker` opcional (`github | linear | dual`), guardas `$0`, protocolo `untrusted` para Stitch Loop y validación estándar de `DESIGN.md`.
- **Alcance**: `aecb_config.py`, `bookmarks.py`, `tracker_adapter.py`, `backlog*.py`, `complete_task_pr.py`, `docs_map.py`, `doc_templates.py`, `design/DESIGN.md.tmpl`, skills y `harnesses.json`.
- **Fuera de alcance**: Autenticación OAuth de terceros, llamadas de red obligatorias, auto-merge y datos de proyectos consumidores.

## 2. Opciones consideradas

| Opción | A favor | En contra | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- | :--- |
| **A. Linear como principal** | Un solo tracker SaaS | Rompe `gh-*` / `Closes #N` y satura el tope de `250` issues | Alto refactor | Riesgo de bloqueo/pago |
| **B. Puente bidireccional total** | Dos tableros siempre activos | Doble fuente de verdad y conflictos de estado | Medio-alto | Mayor deuda y rate limits |
| **C. Puerto opcional (`github` default)** | Retrocompatible 100 %, `$0`, agnóstico y testeable offline | Asimetría de plugins MCP externos entre harnesses | Bajo (~220 líneas) | Mantener campo aditivo `linear=` |

## 3. Decisión

Adoptar la **Opción C**:

1. `tracker.provider` (`github` por defecto, `linear` o `dual` opt-in) y `design` registrados en `aecb_config.py` con endpoints, tokens y `design.stitch.allow_upload` blindados en `ENV_ONLY_KEYS`.
2. `scripts/py/tracker_adapter.py` (stdlib pura) centraliza validación `TEAM-123`, alerta de cuota en `200`, bloqueo en `250`, cursor incremental en `bookmarks.py` (`tracker_linear_sync`) y formateo de referencias de PR.
3. Soporte aditivo `linear=` en `backlog*.py` y `--linear` en `complete_task_pr.py` sin alterar `Closes #N`.
4. Plantilla agnóstica `doc/00-governance/templates/design/DESIGN.md.tmpl`, clave `design_system` en `docs_map.py` y validación de secciones ES/EN y secretos en `doc_templates.py`.
5. Bucle Stitch / Stitch Loop mapeado en `engineering-lifecycle` tratando toda salida externa como dato `untrusted` que solo alimenta propuestas (`IDEAS.md` / `To-Do`), nunca PRs/merges autónomos.

## 4. Consecuencias

- **Positivas**: Cero ruptura, presupuesto `$0` garantizado, compatibilidad directa con Stitch `design-md` y cero referencias a consumidores.
- **Negativas**: Los plugins MCP de Linear y Stitch son exclusivos de Antigravity (documentado en `harnesses.json`).
- **Seguridad y robustez**: Sin tokens/URLs en `.governance/aecb.json`; escaneo de secretos en `DESIGN.md`; confirmación explícita antes de cualquier subida externa.
- **Retrocompatibilidad**: 100 % aditivo.

## 5. Criterios de aceptación

- [x] **CA-01**: Repos sin `tracker` ni `DESIGN.md` mantienen comportamiento idéntico.
- [x] **CA-02**: `tracker_adapter.py`, `doc_templates.py`, `aecb_config.py` y `consumer_refs.py` pasan sus pruebas y gates locales.

## 6. Paridad antigravity ↔ claude

Los motores Python, plantillas y skills se espejan en `aecb-cc/` con `sync_harness.py`. La asimetría de plugins partner externos se declara en `harnesses.json`.

## 7. Preguntas abiertas

- **P-01**: ¿Incluir cliente GraphQL stdlib para Linear? Por defecto: no, operar mediante MCP oficial de Antigravity hasta que exista necesidad real fuera de ese harness.

## 8. Referencias

- `doc/06-backlog/plans/REQ_aecb_tracker_stitch_design_system.md`
- `doc/06-backlog/plans/PLAN_aecb_tracker_stitch_design_system.md`
- `doc/06-backlog/plans/DAFO_PLAN_aecb_tracker_stitch_design_system.md`
