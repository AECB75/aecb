# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `dec2026_hooks_cli_doctor`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_dec2026_hooks_cli_doctor.md` (Issue `#271`)

---

## 0. Estado actual

Esta entrega actualiza el comportamiento de hooks, auditor de harness, modo `only` de `aecb-llm`, `doctor_claude.py`, plantilla `.claude/settings.json` y `ci_local.py` conforme a `RF-08`, `RF-04` (`v2.1.353`) y `CA-07` de [`REQ_aecb_antigravity_sdk_integration.md`](../06-backlog/plans/REQ_aecb_antigravity_sdk_integration.md). Los contratos de los módulos quedan documentados en sus docstrings y verificados por tests unitarios.

## 1. Contexto y objetivos

- **Problema**: Divergencias detectadas frente a Antigravity `v2.42.0` / CLI `1.6.0` y Claude Code `v2.1.352`–`v2.1.353` (bug `"block"` en `Stop` de Antigravity, crashes sin fail-closed global en `PreToolUse`, ausencia de `overwriteResult`, matchers MCP, niveles `effort` `xhigh`/`max`, compatibilidad `x-api-key` y checks de `doctor_claude.py` / `settings.json` / `ci_local.py`).
- **Objetivo**: Registrar los cambios funcionales, de seguridad y de retrocompatibilidad entregados en la rama `feat/aecb/dec2026-hooks-cli-doctor`.
- **Alcance**: Plan [`PLAN_dec2026_hooks_cli_doctor.md`](../06-backlog/plans/PLAN_dec2026_hooks_cli_doctor.md) y estas notas de versión.
- **Fuera de alcance**: Documentación del adaptador opcional SDK (`#272`), `AgentRunner` (`#273`) y `skill_router.py` (`#275`).

## 2. Notas de versión (`#271`)

- **feat**:
  - `scripts/py/harness_audit.py`: amplía `VALID_EFFORT_VALUES` a `{"low", "medium", "high", "xhigh", "max"}`.
  - `scripts/py/hook_post_write.py` + `aecb-agy/hooks.json`: añade redacción automática de secretos con `{"overwriteResult": "<redacted>"}` en `PostToolUse` (`--format agy`) reutilizando `instinct_manager.redact_secrets`, y matcher `call_mcp_tool|mcp_.*` en `PreToolUse`.
  - `aecb-cc/scripts/py/doctor_claude.py`: comprueba `CLAUDE_CONFIG_DIR` con `~` sin expandir, rutas de sandbox Windows en entornos macOS/Linux y claves admin `allowManagedHooksOnly`, `disableCommandPluginSources`, `pluginRedirects`.
  - `aecb-cc/project-template/.claude/settings.json`: endurece `permissions.deny` (`.env`, `.env.*`, `git * --hard*`, `git clean *`, `git checkout -- *`), añade `autoMode` con `"$defaults"` y retira `permissions.ask` de `git push *` para ejecuciones desatendidas.
  - `scripts/py/ci_local.py`: añade el paso opcional `plugin_validate` (`agy plugin validate` / `claude plugin validate`) con `SKIP` limpio cuando los binarios no están en `PATH`.
- **fix**:
  - `scripts/py/session_gate.py`: en `--format agy` emite `{"decision": "continue", "reason": "..."}` en lugar de `"block"`, evalúa `executionNum`, `continuationActive`, `fullyIdle`, `terminationReason` y `rootConversationId`, y permite parar inmediatamente en `ERROR`, `USER_CANCELED`, `MAX_TOKEN_BUDGET_EXCEEDED` o `fullyIdle is False`.
  - `aecb-llm/scripts/py/aecb_llm_only.py`: preserva compatibilidad `x-api-key` (`ANTHROPIC_API_KEY`) cuando se configura `token_env` o `AECB_LLM_SEND_API_KEY`, manteniendo el vaciado por defecto en sesiones locales sin `token_env`.
- **perf / sec**:
  - `scripts/py/hook_pretool.py`: añade wrapper superior `try...except BaseException` *fail-closed* cuando `--fail-closed-guards` está activo (`exit 0` + `decision: "deny"` en `--format agy`; `exit 2` + `permissionDecision: "deny"` en `--format claude`).
- **Retrocompatibilidad**: `100 % retrocompatible` con los contratos `stop_hook_active`, `claude_env` para Ollama local sin `token_env` y entornos sin CLIs `agy`/`claude`. En `aecb-cc/project-template/.claude/settings.json` se retira deliberadamente `permissions.ask` de `git push *` conforme a `RF-08`.

## 3. Espina documental

- [x] Sin ADR nuevo: la arquitectura sigue la decisión ya aprobada en `REQ_aecb_antigravity_sdk_integration.md`.
- [x] Docstrings de módulos y plantilla `.claude/settings.json` actualizados.
- [x] Diagrama Mermaid incluido en `PLAN_dec2026_hooks_cli_doctor.md`.
- [x] `TODO.md` y archivo en `doc/06-backlog/done/` actualizados con `archive_todo.py`.
- [x] Postmortem no requerido (rama `feat/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: ningún documento cita scripts, rutas o flujos que no existan (validado con `map_docs.py` y `consumer_refs.py`).

## 5. Paridad antigravity ↔ claude

Los cinco motores modificados de `scripts/py/` se espejan automáticamente en `aecb-cc/scripts/py/` mediante `sync_harness.py`. La cobertura de `PreToolUse` (`call_mcp_tool|mcp_.*` en `aecb-agy`, `Bash|PowerShell` en `aecb-cc`) y `PostToolUse` (`overwriteResult` en `aecb-agy`) queda verificada por `audit_plugin_parity.py` y la suite de tests.

## 6. Preguntas abiertas

- **P-01**: Sin preguntas bloqueantes abiertas para `#271`. Los siguientes pasos corresponden a `#272` (adaptador SDK), `#273` (`AgentRunner`) y `#275` (`skill_router.py`).

## 7. Referencias

- [`REQ_aecb_antigravity_sdk_integration.md`](../06-backlog/plans/REQ_aecb_antigravity_sdk_integration.md)
- [`PLAN_dec2026_hooks_cli_doctor.md`](../06-backlog/plans/PLAN_dec2026_hooks_cli_doctor.md)
