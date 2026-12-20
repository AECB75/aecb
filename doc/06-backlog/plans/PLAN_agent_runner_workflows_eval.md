# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `feat-agent-runner-workflows-eval`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `LISTO PARA EJECUCIÓN`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_agent_runner_workflows_eval.md` (requisitos en `REQ_aecb_antigravity_sdk_integration.md`)

---

## 0. Estado actual

Tras la Issue `#272` (`PLAN_agy_sdk_adapter_hooks.md`), el repositorio ya cuenta con `scripts/py/agy_sdk_adapter.py`, `scripts/py/agy_sdk_hooks.py` y el doble hermético `scripts/py/tests/agy_sdk_fakes.py`. Sin embargo:

- `scripts/py/autonomous_loop.py` y `scripts/py/task_graph.py` solo lanzan subprocesos CLI mediante `agent_cmd` / `verify_cmd`, sin contrato común `AgentRunner`, sin soporte `agy-sdk` / `auto`, sin `stream-json` ni lectura de `earlier_results` de Claude Code (`v2.1.352+`).
- No existe validador AST para `google.antigravity.beta.workflows` ni helper de triggers periódicos (`triggers.every`) acoplado a `scripts/py/bookmarks.py`.
- `aecb-llm/scripts/py/aecb_llm_only.py` solo soporta sesión interactiva con `LocalOpenAIAgentConfig`, sin modo *headless*/*one-shot* (`--prompt`, `--json`, `--backend openai|litert`), sin registro local redactado en `.agents/llm-calls/` ni clave configurable `llm.delegate_script`.
- `scripts/py/audit_eval.py` no expone `--with-agy-sdk` ni el cálculo de fidelidad de ranking **Kendall tau** (DuoDiscover).

## 1. Contexto y objetivos

- **Problema**: Unificar la ejecución multi-harness (`agy-sdk`, `agy -p stream-json`/`json`, `claude -p json`) bajo un contrato único `AgentRunner`, completar la evolución *headless* de `aecb_llm_only.py` y añadir métricas de fidelidad DuoDiscover y `.eval()` opcional.
- **Objetivo**: Implementar `RF-03`, `RF-04`, `RF-05`, `CA-04`, `CA-05` y `CA-06` en Python `3.12+` stdlib pura, `0` dependencias obligatorias y `0` archivos `.ps1`/`.sh`/`.js`/`.ts`.
- **Alcance**: `scripts/py/agent_runner.py`, extensiones en `autonomous_loop.py`, `task_graph.py`, `audit_eval.py`, `aecb_config.py`, `sync_harness.py`, `aecb-llm/scripts/py/aecb_llm_only.py`, aislamiento de `test_cli_setup_writes_env_layer` y suites TDD herméticas.
- **Fuera de alcance**: `skill_router.py` (`Issue #275`), nuevos wrappers shell o dependencias de pago.

## 2. Diseño

```mermaid
flowchart LR
    Loop["autonomous_loop.py / task_graph.py"] --> Select["agent_runner.select_runner(mode)"]
    Select -->|"agy-sdk"| SdkRunner["AgySdkRunner (in-process)"]
    Select -->|"agy-cli"| AgyCli["AgyCliRunner (json / stream-json)"]
    Select -->|"claude-cli"| ClaudeCli["ClaudeCliRunner (json + earlier_results)"]
    SdkRunner --> Adapter["agy_sdk_adapter + agy_sdk_hooks"]
    Workflow["validate_workflow_source (AST)"] --> Safety["Cero print / params / top-return / yield"]
    Trigger["run_periodic_trigger"] --> Bookmarks["bookmarks.py (cursores idempotentes)"]
    Only["aecb_llm_only.py (headless)"] --> Logs[".agents/llm-calls/ (redactado)"]
    Eval["audit_eval.py"] --> Tau["kendall_tau + check_proxy_fidelity + --with-agy-sdk"]
```

- **Contrato `AgentRunner`**: protocolo común con `run_turn(prompt, ...) -> RunnerResult` (`backend`, `output`, `usage`, `session_id`, `sandbox_status`, `earlier_results`, `stop_reason`, `returncode`, `structured_output`, `error`).
- **Degradación segura**: `select_runner(mode="auto")` usa `agy-sdk` únicamente si `sdk_status()["available"]` y hay backend permitido por `AECB_BUDGET`; en caso contrario degrada limpiamente a `cli`.
- **Validador AST `beta.workflows`**: rechaza `print()`, parámetros en `@workflows.define`/`@define`, `return` de nivel superior y `yield`/`yield from` en funciones de workflow.
- **DuoDiscover eval**: `kendall_tau(rank_a, rank_b)` y `check_proxy_fidelity(proxy_scores, eval_scores, min_tau=0.5)`; `--with-agy-sdk` devuelve `SKIP` limpio (`exit 0`) si falta `google-antigravity`.

## 3. Pasos (TDD)

- [x] **RED**: Inspeccionar adaptador, hooks, loop, DAG, bookmarks, `audit_eval`, `aecb_config`, `sync_harness`, `aecb_llm_only` y tests existentes.
- [ ] **GREEN**: Implementar `scripts/py/agent_runner.py`, actualizar `sync_harness.py`, `aecb_config.py`, `autonomous_loop.py`, `task_graph.py`, `aecb_llm_only.py`, `audit_eval.py` y suites de tests.
- [ ] **REFACTOR**: Confirmar módulos nuevos `<= 380` líneas y SonarQube Rating A (`S3776 <= 15`, `S107 <= 7`, `S1192 = 0`, `S108 = 0`, cero `shell=True`/`os.system`).
- [ ] **VERIFY**: Ejecutar `sync_harness.py`, `archive_todo.py`, `pytest`, `language_purity.py`, `markdown_lint.py`, `sonar_audit.py`, `prompt_audit.py`, `harness_audit.py`, `map_docs.py`, `consumer_refs.py`, `doc_templates.py`, `audit_plugin_parity.py` y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Reutiliza `agy_sdk_adapter`, `agy_sdk_hooks`, `bookmarks` y `instinct_manager.redact_secrets` con stdlib pura. | `F-01` |
| **Debilidades** | Los formatos CLI `stream-json` de `agy` y `json` de `claude` pueden evolucionar entre versiones menores. | `D-02` |
| **Oportunidades** | Prepara una base unificada para ejecutar loops autónomos y evals en ambos harnesses a coste `$0`. | `O-01` |
| **Amenazas** | Ejecución accidental de scripts delegados desde un repo no confiable. Mitigado declarando `llm.delegate_script` en `ENV_ONLY_KEYS`. | `A-01` |

- **Veredicto**: `GO`.

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| `autonomous_loop.runner` por defecto `"cli"` | Cambiar el default a `"agy-sdk"` | Cero regresiones en repos sin SDK | Opt-in explícito para SDK |
| `llm.delegate_script` en `ENV_ONLY_KEYS` | Permitir ruta de script en `.governance/aecb.json` | Protege `DOC-17` y evita ejecución arbitraria | Debe definirse en entorno o `AECB_LLM_DELEGATE_SCRIPT` |
| Trigger periódico sobre `bookmarks.py` | Añadir dependencia `watchfiles` | `0` dependencias externas | Sondeo por intervalo en lugar de FS events |

## 6. Riesgos y rollback

- **Riesgo**: Salida malformada de `stream-json` o `json` en CLI. **Mitigación**: parseo tolerante con retorno estructurado (`returncode` / `error`) sin excepciones no controladas.
- **Riesgo**: Falta de `google-antigravity` en runtime. **Mitigación**: `auto` degrada a `cli` y `--with-agy-sdk` devuelve `SKIP` (`exit 0`).
- **Rollback**: `git revert <sha-del-squash>` seguido de `python3 scripts/py/sync_harness.py --repo-root .`.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [ ] **CA-01**: `scripts/py/agent_runner.py` (`<= 380` l.) con `AgySdkRunner`, `AgyCliRunner` (`json` y `stream-json`), `ClaudeCliRunner` (`earlier_results`), `select_runner`, `validate_workflow_source` y `run_periodic_trigger`.
- [ ] **CA-02**: `autonomous_loop.py` y `task_graph.py` aceptan `--runner cli|agy-sdk|auto`, mantienen `"cli"` por defecto y vuelcan métricas `total_usage`/`last_turn_usage` en `.agents/progress.md`.
- [ ] **CA-03**: `aecb_llm_only.py` ofrece modo *headless* (`--prompt`, `--json`, `--backend openai|litert`), soporte `gemma4:12b`, log redactado en `.agents/llm-calls/` y `llm.delegate_script` en `aecb_config.py`.
- [ ] **CA-04**: `audit_eval.py` expone `--with-agy-sdk` (`SKIP` limpio sin SDK), `kendall_tau` y `check_proxy_fidelity`.
- [ ] **CA-05**: Todas las pruebas, linters, auditorías y `ci_local.py run --fast` en verde (`exit 0`).

## 8. Paridad antigravity ↔ claude

- `scripts/py/agent_runner.py` se registra en `MIRRORED_PY_MODULES` en `scripts/py/sync_harness.py` y se espeja automáticamente en `aecb-cc/scripts/py/`.
- `aecb_config.py` se espeja automáticamente en `aecb-cc/scripts/py/` y `aecb-llm/scripts/py/`.
- `ClaudeCliRunner` aporta paridad funcional para `claude -p --output-format json` (`earlier_results`) bajo el mismo contrato `AgentRunner` que `AgyCliRunner` y `AgySdkRunner`.

## 9. Preguntas abiertas

- **P-01**: Ninguna bloqueante; `skill_router.py` y `UserPromptSubmit` se abordan en la Issue `#275`.

## 10. Referencias

- `doc/06-backlog/plans/REQ_aecb_antigravity_sdk_integration.md`
- `doc/05-changelog/DOCS_agent_runner_workflows_eval.md`
- GitHub Issue `#273`
