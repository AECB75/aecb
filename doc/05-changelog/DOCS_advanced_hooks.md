# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `advanced_hooks`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_advanced_hooks.md` (Issue `#254`)

---

## 0. Estado actual

Esta entrega implementa los hooks avanzados de Claude Code (**100 % Python 3.12+ stdlib**) conforme a la Issue `#254`, preservando la paridad declarativa con `aecb-agy`, la seguridad fail-closed de `PreToolUse` y el tamaño de `doctor_claude.py` (`790` líneas, sin cambios).

## 1. Contexto y objetivos

- **Problema**: `aecb-cc` no auditaba `ConfigChange`, no ofrecía soporte seguro para `CwdChanged`/`CLAUDE_ENV_FILE`, no aprovechaba `"async": true` en efectos secundarios no bloqueantes y `session_gate.py` carecía de gates para Agent Teams (`TeammateIdle`/`TaskCompleted`).
- **Objetivo**: Documentar los nuevos contratos, plantillas opcionales, ejecución asíncrona, filtros `if` en `PreToolUse` y asimetrías declaradas en `harnesses.json`.
- **Alcance**: Plan [`PLAN_advanced_hooks.md`](../06-backlog/plans/PLAN_advanced_hooks.md) y estas notas de versión.
- **Fuera de alcance**: Cambios en `doctor_claude.py` o en políticas declarativas de seguridad (`#255`).

## 2. Notas de versión (`#254`)

- **feat**:
  - `scripts/py/hook_config_change.py` (`<= 220` L, espejado en `MIRRORED_PY_MODULES`):
    - `--event config_change`: registra cambios en `.claude/settings*` o `skills/` (o `source` rastreado) en `.agents/config-changes.jsonl` usando `file_lock` y redacción de secretos con `instinct_manager.redact_secrets`.
    - `--event cwd_changed`: exporta `AECB_CWD` de forma segura en `$CLAUDE_ENV_FILE` mediante validación de clave (`^[A-Za-z_][A-Za-z0-9_]*$`), rechazo de `\x00`/`\r`/`\n` y escape POSIX `shlex.quote` (sin `eval` ni `shell=True`).
  - `aecb-cc/hooks/hooks.json`:
    - Añade el evento `ConfigChange` respaldado por `hook_config_change.py --event config_change`.
    - Añade `"async": true` en hooks no bloqueantes (`self_improve.py --capture-stop`, `aecb_notify.py` en `Stop`/`Notification`, y `live_status.py` en `SessionStart`/`Stop`). `session_gate.py`, `backlog.py` y `hook_pretool.py` permanecen síncronos.
  - `scripts/py/session_gate.py`:
    - Nuevo flag `--event stop|teammate_idle|task_completed` (default `stop`). En `teammate_idle` y `task_completed`, devuelve `exit 2` con feedback claro a stderr (y JSON opcional con `--json`) cuando falla `stop_check_cmd`, `feature_list.json` es inválido, el `task_id` sigue pendiente o hay pendientes con modo estricto / `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`.
  - `aecb-cc/hooks/optional-hooks.template.json`: plantilla opt-in para `CwdChanged`, `TeammateIdle` y `TaskCompleted`.
  - `aecb-cc/hooks/README.md`: documenta `ConfigChange`, `CwdChanged`/`CLAUDE_ENV_FILE`, hooks `async`, filtros `if` en `PreToolUse` y Agent Teams.
  - `harnesses.json` y `scripts/py/audit_plugin_parity.py`: declaran asimetrías de Antigravity para `ConfigChange`, `CwdChanged`, `TeammateIdle` y `TaskCompleted` (`HOOK_ASYMMETRY_EVENTS` incluye `ConfigChange`).
- **Retrocompatibilidad**: `100 % retrocompatible`. El comportamiento por defecto de `session_gate.py` (`--event stop`) no cambia y los hooks experimentales (`CwdChanged`, `TeammateIdle`, `TaskCompleted`) se entregan como plantilla opcional.

## 3. Espina documental

- [x] Sin ADR nuevo: extensión directa del sistema de hooks documentado en `aecb-cc/hooks/README.md`.
- [x] Docstrings de `hook_config_change.py` y `session_gate.py` actualizados.
- [x] Diagrama Mermaid incluido en `PLAN_advanced_hooks.md`.
- [x] `TODO.md` y archivo en `doc/06-backlog/done/` actualizados con `archive_todo.py`.
- [x] Postmortem no requerido (rama `feat/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: ningún documento cita scripts, rutas o flujos inexistentes (validado con `map_docs.py` y `consumer_refs.py`).

## 5. Paridad aecb-agy ↔ aecb-cc

`scripts/py/hook_config_change.py` y `scripts/py/session_gate.py` se espejan en `aecb-cc/scripts/py/` mediante `sync_harness.py`. Los eventos `ConfigChange`, `CwdChanged`, `TeammateIdle` y `TaskCompleted` quedan declarados en `harnesses.json` bajo `asymmetries.agy`.

## 6. Preguntas abiertas

- **P-01**: Sin preguntas abiertas para `#254`.

## 7. Referencias

- [`PLAN_advanced_hooks.md`](../06-backlog/plans/PLAN_advanced_hooks.md)
- [`aecb-cc/hooks/README.md`](../../aecb-cc/hooks/README.md)
- Issue `#254`
