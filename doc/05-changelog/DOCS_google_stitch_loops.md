# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `feat/aecb/google-stitch-loops` (#332)
> **Fecha**: `2026-12-27` | **Autor/Rol**: `Claude / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_google_stitch_loops.md`

---

## 0. Estado actual

Antes de esta entrega el bucle de Stitch solo estaba descrito, el filtro de pago no cubría los perfiles con nombre y AgentShield no miraba las cabeceras MCP.

## 1. Contexto y objetivos

- **Problema**: ver `REQ_google_stitch_loops.md`.
- **Objetivo**: documentar la entrega de `#332`.
- **Alcance**: skills, filtro de pago y escáner de cabeceras.
- **Fuera de alcance**: el alta en los servicios de Google.

## 2. Notas de versión (`v6.0.0`)

- **feat**: skills `stitch-loop`, `design-md`, `enhance-prompt` (`free`) y `stitch-loop-optimize` (`paid`), con plantillas `.stitch/`.
- **fix**: `generic`, `angular` y `skill_router.py` respetan `AECB_BUDGET=0`; los doctores esperan el mismo catálogo que se instala.
- **fix**: `live_status.py sync` ya no borra las filas escritas a mano en la trazabilidad de `STATUS.md`.
- **sec**: `SEC-AGENTSHIELD-MCP-SECRET` cubre `headers`.
- **Retrocompatibilidad**: completa; no había skills de pago instaladas.

## 3. Espina documental

- [x] Sin ADR nuevo: amplía `ADR-0011`.
- [x] `MANUAL_ui.md`, `LOG.md`, `STATUS.md` y `TODO.md` actualizados.
- [x] No aplica postmortem (rama `feat/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: La documentación coincide con los módulos, skills y tests entregados.

## 5. Paridad aecb-agy ↔ aecb-cc

- Mismos motores y skills; la de pago va en `extras` en `aecb-cc`.

## 6. Preguntas abiertas

- **P-01**: Ninguna.

## 7. Referencias

- `doc/06-backlog/plans/REQ_google_stitch_loops.md`
- `doc/06-backlog/plans/PLAN_google_stitch_loops.md`
