# Fase 1: Toma de requisitos e impacto — Google Stitch Loops

> **ID de Tarea**: `feat/aecb/google-stitch-loops` (#332)
> **Fecha**: `2026-12-27` | **Autor/Rol**: `Claude / implementador`
> **Estado**: `APROBADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/REQ_google_stitch_loops.md`

---

## 0. Estado actual

| Pieza | Dónde | Hoy | Problema |
| :--- | :--- | :--- | :--- |
| Skills de Stitch | `skills/` | Solo el bucle descrito en `engineering-lifecycle` (`ADR-0011`) | Sin skill que lo ejecute ni plantillas `.stitch/` |
| Filtro de pago | `aecb_sync.py`, `stack_profiles.py`, `skill_router.py` | Solo actúa en el perfil `all` | `generic` y `angular` instalarían y sugerirían skills de pago con presupuesto 0 $ |
| Secretos MCP | `security_audit.py` | Solo mira `env` | Una clave escrita en `headers` pasa sin aviso |

## 1. Contexto y objetivos

- **Problema**: hay dos productos llamados casi igual, uno gratuito (skill `stitch-loop`) y otro sin precio publicado (*Stitch Loop*).
- **Objetivo**: separarlos por coste y cerrar las dos brechas de la tabla.
- **Alcance**: 4 skills, plantillas, filtro de pago, cabeceras MCP, tests y docs.
- **Fuera de alcance**: conectar un proyecto real, dar de alta en la lista de espera y llamadas de red en tests.

## 2. Requisitos funcionales

- **RF-01**: skill `stitch-loop` (`cost: free`) con el testigo `.stitch/next-prompt.md`.
- **RF-02**: skill `stitch-loop-optimize` (`cost: paid`) que gobierna el agente externo.
- **RF-03**: skills `design-md` y `enhance-prompt` (`cost: free`).
- **RF-04**: plantillas con placeholders y MCP `https://stitch.googleapis.com/mcp` sin herramientas de borrado.
- **RF-05**: filtrar `cost: paid` en perfiles con nombre y en el router; ambas skills del bucle bloqueadas para el modelo local.
- **RF-06**: detectar credenciales literales en `headers` (`SEC-AGENTSHIELD-MCP-SECRET`).

## 3. Requisitos no funcionales

- **Rendimiento**: Python `3.12+` stdlib; el router sigue usando caché por `mtime`.
- **Seguridad**: clave solo como `${STITCH_API_KEY}`; salidas externas `untrusted`.
- **Coste**: `0 $` por defecto.

## 4. Impacto y retrocompatibilidad

- **Contratos afectados**: `expected_catalog()` y el reparto de paquetes excluyen skills de pago.
- **¿Rompe algo?**: `NO`. Antes de este cambio no había ninguna skill `cost: paid`.
- **Rollback**: `git revert <sha-del-squash>` y `python scripts/py/sync_harness.py`.

## 5. Criterios de aceptación

- [x] **CA-01**: Dadas las 4 skills, cuando corren los gates, entonces cumplen esqueleto, longitud y paridad.
- [x] **CA-02**: Dadas las plantillas, cuando se validan, entonces no hay secretos y `mcp_registry` las acepta.
- [x] **CA-03**: Dado `AECB_BUDGET=0`, cuando se instala `generic` o `angular` o se consulta el router, entonces no aparece `stitch-loop-optimize`.
- [x] **CA-04**: Dada una cabecera con credencial literal, cuando corre `security_audit.py`, entonces falla; `${VAR}`, placeholders y `Accept` pasan.
- [x] **CA-05**: Dado el repo, cuando corre `ci_local.py run`, entonces los gates quedan en verde.

## 6. Paridad antigravity ↔ claude

Mismas skills y motores, espejados con `sync_harness.py`. En `aecb-cc` la skill de pago viaja en `extras`.

## 7. Preguntas abiertas

- **P-01**: ¿Cambiar a `free` si Google publica un plan gratuito del agente? Por defecto: no hasta que haya precio oficial.

## 8. Referencias

- `doc/06-backlog/plans/PLAN_google_stitch_loops.md`
- `doc/02-adr/ADR_aecb_0011_tracker_abstraction_stitch_loop_and_design_md.md`
- `https://github.com/google-labs-code/stitch-skills`
