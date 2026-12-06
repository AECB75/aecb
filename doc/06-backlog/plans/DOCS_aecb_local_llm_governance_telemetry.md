# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `feat/aecb/local-llm-governance-telemetry`
> **Fecha**: `2026-11-29` | **Autor/Rol**: `Antigravity / mantenedor`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/06-backlog/plans/DOCS_aecb_local_llm_governance_telemetry.md` (siguiente versión sugerida: `v5.3.0`)

---

## 0. Estado actual

- **Documentos nuevos creados**:
  - [`doc/00-governance/LLM_GOVERNANCE.md`](../../00-governance/LLM_GOVERNANCE.md): norma única de gobernanza para modelos locales, privacidad, routing, `.json` de sesiones y *session sink* HTTP.
  - [`doc/01-architecture/dgrms/DGRM_aecb_local_llm_telemetry_flow.mmd`](../../01-architecture/dgrms/DGRM_aecb_local_llm_telemetry_flow.mmd): diagrama de flujo completo de configuración, privacidad, MCP y telemetría.
- **Documentos actualizados**:
  - [`README.md`](../../../README.md), [`claude/README.md`](../../../aecb-cc/README.md), [`.governance/docs-map.json`](../../../.governance/docs-map.json), [`doc/INDEX.md`](../../INDEX.md), [`doc/CONTEXT.md`](../../CONTEXT.md), [`doc/LOG.md`](../../LOG.md).
  - [`doc/04-operations/runbooks/MANUAL_aecb_llm.md`](../../04-operations/runbooks/MANUAL_aecb_llm.md) y [`doc/01-architecture/api-contracts/README.md`](../../01-architecture/api-contracts/README.md).
  - [`rules/AGENTS.md`](../../../rules/AGENTS.md), `antigravity/skills/aecb-local/SKILL.md`, `claude/commands/aecb-local.md`, [`claude/commands/model-route.md`](../../../aecb-cc/commands/model-route.md).
  - [`doc/05-post-mortems/PM_fix_aecb_local_model_env_fallback_20261125_220641.md`](../../05-post-mortems/PM_fix_aecb_local_model_env_fallback_20261125_220641.md) (completado y marcado `REVISADO`).

## 1. Contexto y objetivos

- **Problema**: Las mejoras de activación MCP (`local_status`, `root`, `listChanged`), guarda `private_globs`, registro `.json` de prompts + respuestas + analytics, *session sink* fail-open y el cierre del postmortem `#137` requerían gobernanza formal y sincronización documental completa.
- **Objetivo**: Que toda la documentación, contratos, reglas y manuales reflejen fielmente el comportamiento real en ambos plugins (`aecb` y `claude`) sin referencias a proyectos consumidores (`consumer_refs` = 0).
- **Alcance**: Gobernanza, `README.md`, índices, contratos, runbook, skills/comandos, postmortem `#137` y espejo `claude/`.
- **Fuera de alcance**: Documentación propia de proyectos consumidores (se gestiona en cada repositorio consumidor).

## 2. Notas de versión (`v5.3.0` propuesta)

- **feat**: Telemetría `.json` por sesión en `.git/aecb-local/sessions/<session_id>.json` (`local_model_telemetry.py`) con prompts, respuestas y `analytics`; *session sink* HTTP fail-open compatible con `SessionImportRequest`; `local_status` visible en `auto`/`tool`/`only` con `root` / `roots/list` y `listChanged`; registro automático de `aecb-local` en `install.ps1` / `install.sh`; nuevo documento [`LLM_GOVERNANCE.md`](../../00-governance/LLM_GOVERNANCE.md).
- **fix**: Matchers `read_file` (Antigravity) y `NotebookEdit` (Claude Code) en `local_private_guard.py`; globs recursivos `**` en `is_private`; validación JSON con 1 reintento en `run_task`; bloqueo estricto de `local_run` en `mode=off`; aviso compacto en `SessionStart` cuando `AECB_ENV_DIR` apunta a ruta inexistente; cierre de [`PM_fix_aecb_local_model_env_fallback_20261125_220641.md`](../../05-post-mortems/PM_fix_aecb_local_model_env_fallback_20261125_220641.md).
- **sec**: Redacción automática `[REDACTED: private_glob]` en `.json` y *session sink*; política opcional `local_model.private_policy: "block"`; validación de credenciales exclusivamente por variable de entorno (`token_env`) y URL en `DOC-16`.
- **Retrocompatibilidad**: `100 % retrocompatible`. Se conserva `.git/aecb-local/usage.jsonl` sin contenido; las nuevas claves de `local_model` son opcionales.

## 3. Espina documental

- [x] Gobernanza normativa en `doc/00-governance/LLM_GOVERNANCE.md` y `.governance/docs-map.json`.
- [x] Manual, contratos, `README.md`, `claude/README.md`, `INDEX.md`, `CONTEXT.md` y skills/comandos actualizados.
- [x] Diagrama [`DGRM_aecb_local_llm_telemetry_flow.mmd`](../../01-architecture/dgrms/DGRM_aecb_local_llm_telemetry_flow.mmd) creado y enlazado.
- [x] `LOG.md` actualizado (`STATUS.md` se sincroniza al cierre de rama con `live_status.py sync`).
- [x] Postmortem `#137` (`PM_fix_aecb_local_model_env_fallback_20261125_220641.md`) completado.

## 4. Criterios de aceptación

- [x] **CA-01**: Todo enlace relativo y ruta citada en la documentación existe en el repo (`map_docs.py` y `lint-markdown.ps1` en verde).

## 5. Paridad antigravity ↔ claude

- `rules/AGENTS.md` y `scripts/py/local_model_telemetry.py` sincronizados en `claude/` mediante `sync_harness.py`.
- `antigravity/skills/aecb-local/SKILL.md` alineada con `claude/commands/aecb-local.md` y `claude/commands/model-route.md`.
- `README.md` alineado con `claude/README.md`.

## 6. Preguntas abiertas

- Ninguna abierta.

## 7. Referencias

- [`REQ_aecb_local_llm_governance_telemetry.md`](REQ_aecb_local_llm_governance_telemetry.md)
- [`PLAN_aecb_local_llm_governance_telemetry.md`](PLAN_aecb_local_llm_governance_telemetry.md)
- [`REVIEW_aecb_local_llm_governance_telemetry.md`](REVIEW_aecb_local_llm_governance_telemetry.md)
