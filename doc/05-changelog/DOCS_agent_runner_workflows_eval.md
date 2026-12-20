# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `feat-agent-runner-workflows-eval`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_agent_runner_workflows_eval.md` (versión `v6.0.0`)

---

## 0. Estado actual

Antes de esta entrega, `autonomous_loop.py` y `task_graph.py` carecían de contrato común `AgentRunner`, `aecb_llm_only.py` solo funcionaba en modo interactivo y `audit_eval.py` no disponía de correlación Kendall tau ni del flag opcional `--with-agy-sdk`.

## 1. Contexto y objetivos

- **Problema**: Unificar los runners de `aecb-agy` (`agy-sdk`, `agy -p stream-json`) y `aecb-cc` (`claude -p json`), habilitar consultas *headless* con trazabilidad redactada en `aecb-llm` y añadir verificación de deriva del proxy estilo DuoDiscover.
- **Objetivo**: Documentar las piezas entregadas para la Issue `#273` (`PLAN_agent_runner_workflows_eval.md`).
- **Alcance**: `RF-03`, `RF-04`, `RF-05`, `CA-04`, `CA-05`, `CA-06` de `REQ_aecb_antigravity_sdk_integration.md`.
- **Fuera de alcance**: Auto-routing de skills (`Issue #275`).

## 2. Notas de versión (`v6.0.0`)

- **feat**:
  - `scripts/py/agent_runner.py`: contrato `AgentRunner` / `RunnerResult`, backends `AgySdkRunner` (*in-process* reutilizando `agy_sdk_adapter` y `agy_sdk_hooks`), `AgyCliRunner` (`json` y `stream-json` multi-turno, `--json-schema`, `--effort`, `--sandbox`, `--print-timeout`), `ClaudeCliRunner` (`claude -p --output-format json` con `earlier_results`), factory `select_runner(mode="cli|agy-sdk|auto")`, validador AST `validate_workflow_source` para `beta.workflows` y helper `run_periodic_trigger` acoplado a `bookmarks.py`.
  - `scripts/py/autonomous_loop.py`: selector `--runner cli|agy-sdk|auto` (clave `autonomous_loop.runner`, por defecto `"cli"`), degradación limpia sin SDK y registro de `total_usage` / `last_turn_usage` en `.agents/progress.md`.
  - `scripts/py/task_graph.py`: soporte opcional `--runner cli|agy-sdk|auto` reutilizando `agent_runner.py`.
  - `aecb-llm/scripts/py/aecb_llm_only.py`: integración perezosa con `agy_sdk_adapter.py`, modo *headless*/*one-shot* (`--prompt`, `--json`, `--backend openai|litert`), soporte nativo `gemma4:12b` y log local redactado en `.agents/llm-calls/` compatible con verificación triple.
  - `scripts/py/aecb_config.py`: clave opcional `llm.delegate_script` registrada en `ENV_ONLY_KEYS` (sin rutas locales hardcodeadas, `DOC-17`).
  - `scripts/py/audit_eval.py`: flag opcional `--with-agy-sdk` (`SKIP` limpio y `exit 0` sin `google-antigravity`), `kendall_tau(rank_a, rank_b)` y `check_proxy_fidelity(proxy_scores, eval_scores, min_tau=0.5)`.
- **fix**:
  - `aecb-llm/scripts/py/tests/test_aecb_llm_ops.py`: aislamiento de `test_cli_setup_writes_env_layer` con `monkeypatch.chdir(tmp_path)` para evitar interferencia con `.governance/aecb.json`.
- **perf / sec**: Cero `shell=True` ni `os.system`; `llm.delegate_script` restringida a la capa de entorno; redacción automática de secretos antes de persistir en `.agents/llm-calls/`; degradación segura sin SDK ni dependencias externas.
- **Retrocompatibilidad**: `100 % retrocompatible`. El runner por defecto permanece en `"cli"`.

## 3. Espina documental

- [x] Sin ADR nuevo requerido (decisión cubierta en `REQ_aecb_antigravity_sdk_integration.md`).
- [x] Plan y notas de entrega creados (`PLAN_agent_runner_workflows_eval.md` y `DOCS_agent_runner_workflows_eval.md`).
- [x] `TODO.md` y archivo en `doc/06-backlog/done/` actualizados al cierre de `#273`.
- [x] No aplica postmortem (rama `feat/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: Toda referencia documental coincide con los módulos, flags y tests implementados en `#273`.

## 5. Paridad antigravity ↔ claude

- `scripts/py/agent_runner.py` se espeja en `aecb-cc/scripts/py/` mediante `sync_harness.py`.
- `scripts/py/aecb_config.py` se espeja en `aecb-cc/scripts/py/` y `aecb-llm/scripts/py/`.
- `AgyCliRunner`, `AgySdkRunner` y `ClaudeCliRunner` comparten el mismo contrato `AgentRunner`.

## 6. Preguntas abiertas

- **P-01**: Integración de `skill_router.py` con `agent_runner.py` y `aecb_llm_only.py`. Por defecto: diferida a la Issue `#275`.

## 7. Referencias

- `doc/06-backlog/plans/REQ_aecb_antigravity_sdk_integration.md`
- `doc/06-backlog/plans/PLAN_agent_runner_workflows_eval.md`
- `scripts/py/agent_runner.py`
- `scripts/py/autonomous_loop.py`
- `scripts/py/task_graph.py`
- `scripts/py/audit_eval.py`
- `aecb-llm/scripts/py/aecb_llm_only.py`
