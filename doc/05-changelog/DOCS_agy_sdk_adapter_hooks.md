# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `feat-agy-sdk-adapter-hooks`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_agy_sdk_adapter_hooks.md` (versión `v6.0.0`)

---

## 0. Estado actual

Antes de esta entrega no existían módulos compartidos en `scripts/py/` para consumir `google-antigravity` de forma segura ni para ejecutar los 10 hooks del SDK *in-process*. `harnesses.json` tampoco declaraba la capacidad `programmatic_sdk_runner`, y `doctor_agy.py` no reportaba la disponibilidad opcional del SDK.

## 1. Contexto y objetivos

- **Problema**: Unificar el uso opcional del Google Antigravity SDK con las guardas de seguridad, el presupuesto `0 $` y el diagnóstico de `aecb`.
- **Objetivo**: Documentar los módulos `scripts/py/agy_sdk_adapter.py` y `scripts/py/agy_sdk_hooks.py`, la sonda de `doctor_agy.py`, la asimetría en `harnesses.json` y la verificación hermética.
- **Alcance**: Cambios de la Issue `#272` (`PLAN_agy_sdk_adapter_hooks.md`).
- **Fuera de alcance**: Runners CLI/SDK en `autonomous_loop.py` y `task_graph.py` (Issue `#273`).

## 2. Notas de versión (`v6.0.0`)

- **feat**:
  - `scripts/py/agy_sdk_adapter.py`: importación perezosa de `google.antigravity`, `sdk_status()`, constructores `build_openai_config`, `build_litert_config`, `build_local_agent_config` (con bloqueo `BudgetBlockedError` si `paid_allowed()` es `False`), `build_security_policies`, `build_capabilities_config`, `build_quarantine_subagent_config`, `read_sandbox_status` y `extract_usage` (sin `Step.usage_metadata`).
  - `scripts/py/agy_sdk_hooks.py`: `HookContext` jerárquico (`SessionContext` → `TurnContext` → `OperationContext`), mapeo completo de los 10 hooks de `google.antigravity.hooks` (`on_session_start`, `on_session_end`, `pre_turn`, `post_turn`, `pre_tool_call_decide`, `post_tool_call`, `on_tool_error`, `on_interaction`, `on_compaction`, `stop`) y helper `build_hooks`.
  - `scripts/py/doctor_agy.py`: evidencia informativa del SDK en `DOC-01` (`PASS` / `SKIP` limpio sin alterar la paridad `DOC-*`).
  - `harnesses.json`: capacidad `programmatic_sdk_runner` registrada con asimetría declarada para `aecb-cc`.
- **fix**: Ninguno.
- **perf / sec**: Guardas `pre_tool_call_decide` ejecutadas *in-process* en modo *fail-closed*; políticas `workspace_only` + `deny(RUN_COMMAND BypassSandbox)` + `enable_sandbox=True`; subagentes `quarantine*` restringidos a `BuiltinTools.VIEW_FILE` con etiqueta `untrusted: True`; redacción de secretos en `on_tool_error` y `post_turn`.
- **Retrocompatibilidad**: `100 % retrocompatible`. Cero dependencias externas añadidas; sin `google-antigravity` instalado, el sistema continúa operando en Python 3.12+ stdlib pura.

## 3. Espina documental

- [x] Sin ADR nuevo requerido (la decisión arquitectónica ya quedó aprobada en `REQ_aecb_antigravity_sdk_integration.md`).
- [x] Plan y documentación de entrega creados (`PLAN_agy_sdk_adapter_hooks.md` y `DOCS_agy_sdk_adapter_hooks.md`).
- [x] `harnesses.json` actualizado con `programmatic_sdk_runner`.
- [x] `TODO.md` y archivo en `doc/06-backlog/done/` actualizados al cierre de la tarea.
- [x] No aplica postmortem (rama `feat/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: Todos los documentos referencian exclusivamente scripts, funciones y rutas reales creados o actualizados en `#272`.

## 5. Paridad antigravity ↔ claude

- `scripts/py/agy_sdk_adapter.py` y `scripts/py/agy_sdk_hooks.py` están incluidos en `MIRRORED_PY_MODULES` y espejados automáticamente en `aecb-cc/scripts/py/` mediante `sync_harness.py`.
- `programmatic_sdk_runner` se documenta como asimetría esperada en `harnesses.json` (`aecb-cc` mantiene hooks declarativos en `aecb-cc/hooks/hooks.json`).

## 6. Preguntas abiertas

- **P-01**: Integración en `autonomous_loop.py` y `task_graph.py`. Por defecto: diferida a la Issue `#273`.

## 7. Referencias

- `doc/06-backlog/plans/REQ_aecb_antigravity_sdk_integration.md`
- `doc/06-backlog/plans/PLAN_agy_sdk_adapter_hooks.md`
- `scripts/py/agy_sdk_adapter.py`
- `scripts/py/agy_sdk_hooks.py`
- `scripts/py/tests/agy_sdk_fakes.py`
