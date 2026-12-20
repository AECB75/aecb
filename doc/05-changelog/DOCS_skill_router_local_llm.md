# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `feat-skill-router-local-llm-delegation`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_skill_router_local_llm.md` (versión `v6.0.0`)

---

## 0. Estado actual

Antes de esta entrega, `aecb` carecía de auto-routing automático de skills/agentes/hooks por tarea, los manifiestos `hooks.json` no incluían `UserPromptSubmit`, y `aecb-llm/scripts/py/aecb_llm_only.py` no disponía de ejecución delegada de skills (`--skill`) con bloqueo de seguridad y pasada validadora.

## 1. Contexto y objetivos

- **Problema**: Selección manual de skills/subagentes/guardas y ausencia de barrera unificada para delegar skills al LLM local `gemma4:12b` (`$0`).
- **Objetivo**: Documentar la implementación de la Issue `#275` (`PLAN_skill_router_local_llm.md`).
- **Alcance**: `RF-09` y `CA-09` de `REQ_aecb_antigravity_sdk_integration.md`.
- **Fuera de alcance**: Cambios al prefijo estático Tier 1 o dependencias externas obligatorias.

## 2. Notas de versión (`v6.0.0`)

- **feat**:
  - `scripts/py/skill_router.py`: indexador de frontmatter de `skills/*/SKILL.md` y `agents/*.md` con caché ligera por `mtime`, ranking en dos fases (`< 15 ms` determinista + `--use-local-llm` opcional con timeout `<= 3 s` y fail-open), `RoutingDecision.to_dict()`, política `delegate_local` y modo `--hook --format claude|agy` (`exit 0`, sin mutar Tier 1).
  - `aecb-agy/hooks.json` y `aecb-cc/hooks/hooks.json`: nuevo evento `UserPromptSubmit` (`timeout: 5`) invocando `skill_router.py` en ambos harnesses con paridad completa.
  - `scripts/py/agy_sdk_hooks.py`: `pre_turn` enriquece `TurnContext.routing` respetando `aecb_private`.
  - `scripts/py/autonomous_loop.py` y `scripts/py/task_graph.py`: cada paso/verificación incorpora decisión de `skill_router` en su registro (`IterationLog.routing`, `NodeVerifyResult.routing`) sin romper contratos previos.
  - `aecb-llm/scripts/py/aecb_llm_skill.py` y `aecb-llm/scripts/py/aecb_llm_only.py`: soporte `--skill <nombre>`, `--validate-pass` y `--file <ruta>`, validación anti path traversal en `skills/`, bloqueo `exit 2` para tareas sensibles/destructivas/arquitectónicas, filtrado `aecb_private` + `redact_secrets` y traza redactada en `.agents/llm-calls/` con `triple_check_required: true`.
  - `scripts/py/sync_harness.py`: `skill_router.py` registrado en `MIRRORED_PY_MODULES`.
- **sec / perf**: Cero `shell=True`/`os.system`, latencia determinista `< 15 ms`, redacción obligatoria de secretos antes de persistir trazas y fail-closed en `delegate_local`.
- **Retrocompatibilidad**: `100 % retrocompatible`. El hook `UserPromptSubmit` opera *fail-open* (`exit 0`) y los nuevos campos en dataclasses son opcionales con valor por defecto `None`.

## 3. Espina documental

- [x] Sin ADR nuevo requerido (decisión cubierta en `REQ_aecb_antigravity_sdk_integration.md`).
- [x] Plan y notas de entrega creados (`PLAN_skill_router_local_llm.md` y `DOCS_skill_router_local_llm.md`).
- [x] `TODO.md` y archivo en `doc/06-backlog/done/` actualizados al cierre de `#275`.
- [x] No aplica postmortem (rama `feat/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: Toda referencia documental coincide con los módulos, hooks, flags y tests entregados en `#275`.

## 5. Paridad aecb-agy ↔ aecb-cc

- `scripts/py/skill_router.py` se espeja en `aecb-cc/scripts/py/` mediante `sync_harness.py`.
- `UserPromptSubmit` está activo en `aecb-agy/hooks.json` (grupo `aecb-skill-router`) y en `aecb-cc/hooks/hooks.json`.
- `audit_plugin_parity.py` mantiene paridad de eventos y scripts sin nuevas asimetrías.

## 6. Preguntas abiertas

- **P-01**: Ninguna abierta tras el cierre de la Issue `#275`.

## 7. Referencias

- `doc/06-backlog/plans/REQ_aecb_antigravity_sdk_integration.md`
- `doc/06-backlog/plans/PLAN_skill_router_local_llm.md`
- `scripts/py/skill_router.py`
- `scripts/py/agy_sdk_hooks.py`
- `scripts/py/autonomous_loop.py`
- `scripts/py/task_graph.py`
- `aecb-llm/scripts/py/aecb_llm_skill.py`
- `aecb-llm/scripts/py/aecb_llm_only.py`
- `aecb-agy/hooks.json`
- `aecb-cc/hooks/hooks.json`
