# Fase 1: Toma de requisitos e impacto — Integración opcional del Google Antigravity SDK en `aecb`

> **ID de Tarea**: `feat/aecb/antigravity-sdk-integration`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / arquitecto`
> **Estado**: `APROBADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/REQ_aecb_antigravity_sdk_integration.md`

---

## 0. Estado actual

Auditoría en solo lectura de `aecb` `v6.0.0` (`main @ c3a3808`) frente al ecosistema oficial de diciembre 2026: **Google Antigravity App `v2.42.0`** (Gemini Helium 18-dic-2026), **CLI `v1.6.0`** (17-dic-2026), **SDK `google-antigravity` `v0.1.24`** (Python `3.10+`, Apache-2.0, Alpha `0.1.x`, compatible con `3.10..3.15.3`), **DuoDiscover** (3-dic-2026) y **Claude Code `v2.1.352`–`v2.1.353`** (17–18 dic-2026, junto con *Rethinking Claude Code best practices*, 16-dic-2026). Esta toma de requisitos se apoya en la migración definida en [`REQ_aecb_pure_python_engine.md`](REQ_aecb_pure_python_engine.md) para construirse íntegramente en Python sin introducir nuevos wrappers `.ps1` ni `.sh`.

| Pieza | Dónde | Hoy | Problema |
| :--- | :--- | :--- | :--- |
| Uso actual del SDK en `aecb-llm` | [`aecb-llm/scripts/py/aecb_llm_only.py`](../../../aecb-llm/scripts/py/aecb_llm_only.py) | Solo abre un REPL interactivo (`LocalOpenAIAgentConfig` + `REDUCED_RULES`) como dependencia blanda | Carece de modo *headless*/*one-shot*, `skills_paths`, `LiteRTAgentConfig` / `LocalAgentConfig`, hooks de seguridad de `aecb` y trazabilidad compatible con `gemma4:12b` ([`.governance/aecb.json`](../../../.governance/aecb.json)) |
| Loops autónomos y grafos DAG por subproceso | [`scripts/py/autonomous_loop.py`](../../../scripts/py/autonomous_loop.py), [`scripts/py/task_graph.py`](../../../aecb-factory/scripts/py/task_graph.py) | Lanza un subproceso CLI por iteración y un proceso Python por herramienta | Sin acceso tipado a `Conversation`, `Step`, `UsageMetadata`, persistencia `save_dir`/`conversation_id` ni `SubagentConfig` |
| Asimetrías de hooks en `aecb-agy` | [`aecb-agy/hooks.json`](../../../aecb-agy/hooks.json), [`scripts/py/hook_pretool.py`](../../../scripts/py/hook_pretool.py), [`scripts/py/session_gate.py`](../../../scripts/py/session_gate.py), [`harnesses.json`](../../../harnesses.json) | `hooks.json` no expone `PreCompact`, `SessionEnd`, reescritura `modified_args`, `ToolExecutionError` ni respuesta desatendida a `ask_question` | Las guardas no pueden interceptar compactación, errores de herramienta ni preguntas interactivas *in-process* cuando se orquesta desde Python |
| Evaluación y diagnóstico | [`scripts/py/audit_eval.py`](../../../scripts/py/audit_eval.py), [`scripts/py/doctor_agy.py`](../../../scripts/py/doctor_agy.py) | Sin sonda de disponibilidad/versión de `google-antigravity` ni integración opcional `.eval()` | Falta visibilidad operativa del SDK y de sus evals dentro de `/aecb-doctor` y `audit_eval.py` |

## 1. Contexto y objetivos

- **Problema**: `aecb` ya utiliza `google-antigravity` de forma puntual en `aecb_llm_only.py`, pero sus loops desatendidos (`autonomous_loop.py`, `task_graph.py`), sus guardas (`hook_pretool.py`, `session_gate.py`) y sus evaluaciones no aprovechan la API *in-process* de `google.antigravity` (10 hooks de ciclo de vida, `HookContext` jerárquico, `policies`, `triggers`, `SubagentConfig`, compactación y `UsageMetadata`).
- **Objetivo**: Integrar el Google Antigravity SDK como **adaptador Python 100 % opcional (*soft dependency*)** para ejecución programática *headless* de loops, grafos DAG, modo solo-local y evaluación, preservando el núcleo de `aecb` en Python stdlib pura y con presupuesto `0 $`.
- **Alcance**:
  - **PR 1 (Base SDK y hooks)**: `scripts/py/agy_sdk_adapter.py`, `scripts/py/agy_sdk_hooks.py` (mapeo completo de los 10 hooks de `google.antigravity.hooks`), aislamiento Quarantine-then-Act en `SubagentConfig`, sonda en `doctor_agy.py`, declaración en `harnesses.json` y suite TDD hermética con doble/fake completo del SDK.
  - **PR 2 (Runners, `aecb-llm`, triggers y evals)**: integración `--runner cli|agy-sdk|auto` en `autonomous_loop.py` y `task_graph.py` (contrato común `AgentRunner` con backend `claude -p --output-format json` para paridad con `aecb-cc`), evolución de `aecb_llm_only.py` (modo *one-shot*, `--backend openai|litert`, trazabilidad redactada), `triggers.every` acoplado a `bookmarks.py` y flag opcional `--with-agy-sdk` en `audit_eval.py`.
  - Ejecución secuencial **después** de [`REQ_aecb_pure_python_engine.md`](REQ_aecb_pure_python_engine.md).
- **Fuera de alcance**:
  - Convertir `google-antigravity` (que incluye un binario Go `localharness` compilado por plataforma) en dependencia obligatoria del núcleo.
  - Reemplazar los hooks declarativos de `aecb-agy/hooks.json` para sesiones interactivas del IDE/CLI.
  - Acoplar `aecb-cc` al binario Go `localharness` de Antigravity o añadir dependencias de pago.

## 2. Requisitos funcionales

- **RF-01 — Adaptador desacoplado `scripts/py/agy_sdk_adapter.py`**:
  - Módulo stdlib pura con importación perezosa de `google.antigravity` dentro de funciones (cero errores si el paquete no está instalado).
  - Exponer `sdk_status()` (disponibilidad, versión detectada, compatibilidad Python `>= 3.10`, backends soportados) y constructores tipados para `LocalOpenAIAgentConfig`, `LiteRTAgentConfig` y `LocalAgentConfig`.
  - Respetar `AECB_BUDGET=0` / `aecb_config.paid_allowed()`: con presupuesto `0`, impedir backends cloud de pago (`P-03`) y habilitar únicamente endpoints locales `$0` (p. ej. Ollama/`gemma4:12b` o LiteRT-LM).
  - Cargar `rules/AGENTS.md` y las rutas `skills_paths` correspondientes al perfil activo resuelto por `repo_profiles.py` / `stack_profiles.py`.
- **RF-02 — Puente *in-process* sobre los 10 hooks (`scripts/py/agy_sdk_hooks.py`)**:
  - Mapear los 10 hooks públicos de `google.antigravity.hooks` compartiendo estado mediante `HookContext` jerárquico (`SessionContext` → `TurnContext` → `OperationContext`):
    1. `on_session_start` / `on_session_end`: `session_init`, registro/cierre en `backlog` y actualización de `live_status`.
    2. `pre_turn` / `post_turn`: filtrado de material sensible vía `aecb_private` e inyección de señales de reloj (`elapsed_s`, `remaining_s`) coherentes con `autonomous_loop.py`.
    3. `pre_tool_call_decide`: ejecución *in-process* de las 6 guardas *fail-closed* de [`scripts/py/hook_pretool.py`](../../../scripts/py/hook_pretool.py) (`safety`, `supply`, `worktree`, `private`, `manifest`, `mode`) con capacidad opcional de reescritura segura vía `modified_args` antes de las `policies` declarativas.
    4. `post_tool_call`: ejecución de `hook_post_write.py` (o `markdown_lint.py` tras completar el motor 100 % Python) y actualización de `live_status`.
    5. `on_tool_error`: captura de `ToolExecutionError` y registro atómico redactado en `.agents/env-issues.jsonl` vía [`scripts/py/env_issue_report.py`](../../../scripts/py/env_issue_report.py), devolviendo mensaje de recuperación conciso al modelo (evitando devolver `""`).
    6. `on_interaction`: respuesta automática no bloqueante (`QuestionResponse(skipped=True)`) en ejecuciones desatendidas para evitar bloqueos esperando entrada humana.
    7. `on_compaction`: configuración de `CompactionConfig(token_threshold=120_000)` alineada con `session_token_monitor.py` y `backlog checkpoint` automático al compactar.
    8. `stop`: evaluación de [`scripts/py/session_gate.py`](../../../scripts/py/session_gate.py) devolviendo `StopDecision.CONTINUE` con motivo no vacío acotado por `args.continuation_count < cap` (por defecto `8`), más captura pasiva `self_improve.py --capture-stop`.
- **RF-03 — Runner opcional en `autonomous_loop.py` y `task_graph.py`**:
  - Definir un contrato común `AgentRunner` (`scripts/py/agent_runner.py`, backends `agy-sdk`, `agy-cli` y `claude-cli`) y añadir el selector `--runner cli|agy-sdk|auto` (clave `autonomous_loop.runner` en `.governance/aecb.json`, valor por defecto `"cli"`).
  - En `agy-cli`, soportar `agy -p --output-format text|json|stream-json`, sesiones persistentes multi-turno `--input-format stream-json --output-format stream-json` (eventos `init`, `step_update`, `result` con `usage` acumulado), `--json-schema` (`structured_output`), `--effort low|medium|high|xhigh|max`, `--sandbox` y `--print-timeout`. En `claude-cli`, soportar `claude -p --output-format json` incluyendo lectura de `earlier_results` (`v2.1.352+`).
  - En modo `auto`, seleccionar `agy-sdk` solo cuando `sdk_status()` indique disponibilidad y exista backend permitido por `AECB_BUDGET`; en caso contrario degradar limpiamente al runner `cli`.
  - Activar confinamiento de workspace combinando `[policy.workspace_only(workspaces), policy.deny(BuiltinTools.RUN_COMMAND.value, when=lambda a: bool(a.get("BypassSandbox")), ...), policy.allow_all()]` (nunca `policy.allow_all()` en solitario) junto con `CapabilitiesConfig(run_command_config=RunCommandConfig(enable_sandbox=True, enable_daemons=False, timeout_seconds=...))` y comprobación de `agent.sandbox_status`.
  - Persistir sesiones opcionalmente en `.agents/sessions/` (`save_dir`, `conversation_id` de `>= 32` caracteres) y volcar métricas reales desde `response.usage_metadata`, `conversation.last_turn_usage`, `conversation.total_usage` y `conversation.trajectory_usages` (evitando `Step.usage_metadata`, deprecado en SDK `v0.1.24`).
  - Incluir validador/generador AST opcional para `google.antigravity.beta.workflows` (`@workflows.define`, `workflows.phase`, `workflows.log`, `workflows.parallel`, `workflows.pipeline`, `workflows.agent(..., schema=..., workspace=...)`, `workflows.validate_workflow_source`), garantizando cero `print()`, cero parámetros en `@workflows.define`, cero `return` de nivel superior y cero `yield`.
- **RF-04 — Evolución de `aecb-llm/scripts/py/aecb_llm_only.py`**:
  - Refactorizar `aecb_llm_only.py` para reutilizar `agy_sdk_adapter.py` preservando su compatibilidad actual.
  - Añadir modo *headless*/*one-shot* (`--prompt`, `--json`, `--backend openai|litert`), soporte nativo de `gemma4:12b` y registro local redactado compatible con la verificación triple (`llm.delegate_script` configurable en `aecb_config.py`, sin rutas hardcodeadas conforme a `DOC-17` y `P-04`).
  - Preservar compatibilidad de autenticación con Claude Code `v2.1.353`: cuando se configura `ANTHROPIC_BASE_URL` + `ANTHROPIC_AUTH_TOKEN`, permitir configurar/preservar `ANTHROPIC_API_KEY` (`x-api-key`) o `apiKeyHelper` en lugar de forzar `""` incondicionalmente (evitando HTTP `401` frente a proxies que esperan `x-api-key`).
- **RF-05 — Triggers periódicos, evaluación `.eval()` y métrica DuoDiscover**:
  - Soportar `triggers.every` opcional para tareas de vigilancia periódica acopladas a los cursores idempotentes de [`scripts/py/bookmarks.py`](../../../scripts/py/bookmarks.py) (sin exigir la dependencia extra `watchfiles`).
  - Añadir flag `--with-agy-sdk` en [`scripts/py/audit_eval.py`](../../../scripts/py/audit_eval.py) para ejecutar baterías usando el preset `.eval()` del SDK cuando esté instalado; sin él, devolver `SKIP` limpio (`exit 0`).
  - Incorporar un helper de fidelidad de ranking **Kendall $\tau$** inspirado en DuoDiscover (3-dic-2026: bucle rápido proxy + Evaluador en *clean room*, exigiendo $\tau \ge 0.5$ para detectar deriva del proxy).
- **RF-06 — Aislamiento Quarantine-then-Act, `doctor_agy.py` y `harnesses.json`**:
  - Construir `SubagentConfig` para `quarantine-reader` y `secdev-quarantine-reader` fijando explícitamente `SubagentCapabilities(enabled_tools=[BuiltinTools.VIEW_FILE])` (nunca `SubagentCapabilities()` vacío, que habilita `BuiltinTools.default()` con escritura y shell) y etiquetando sus salidas como `untrusted: true`.
  - Añadir sonda informativa en [`scripts/py/doctor_agy.py`](../../../scripts/py/doctor_agy.py) (`DOC-01`/`DOC-16`) que reporte versión y estado de `google-antigravity` o `SKIP` limpio si no está instalado.
  - Declarar la capacidad `programmatic_sdk_runner` en [`harnesses.json`](../../../harnesses.json) junto con la asimetría correspondiente de los 10 hooks *in-process* del SDK.
- **RF-07 — Suite TDD hermética sin red ni wheel binario**:
  - Crear un doble/fake completo en memoria de `google.antigravity` dentro de `scripts/py/tests/` (`agy_sdk_fakes.py` y suites `test_agy_sdk_adapter.py`, `test_agy_sdk_hooks.py`, `test_autonomous_loop_sdk.py`, `test_agent_runner.py`) que verifique los 10 hooks, degradación sin SDK, política `AECB_BUDGET=0`, `Quarantine-then-Act`, `sandbox_status` y `AgentRunner` sin conexión ni binario `localharness`.
- **RF-08 — Alineación de hooks, CLI, effort y doctor (diciembre 2026)**:
  - **Fix crítico `Stop` en `aecb-agy`**: actualizar [`scripts/py/session_gate.py`](../../../scripts/py/session_gate.py) (`--format agy`) para emitir `{"decision": "continue", "reason": "..."}` (actualmente emite `"block"`, que Antigravity ignora porque exige `"continue"`), permitir parada inmediata cuando `terminationReason` sea `"ERROR"`, `"USER_CANCELED"` o `"MAX_TOKEN_BUDGET_EXCEEDED"` o `fullyIdle is False`, y acotar continuaciones por `executionNum < cap` respetando `continuationActive` y `rootConversationId`.
  - **`PreToolUse` fail-closed y `PostToolUse` `overwriteResult`**: envolver `main()` de [`scripts/py/hook_pretool.py`](../../../scripts/py/hook_pretool.py) en `try...except BaseException` para devolver `exit 0` + `{"decision": "deny", "reason": ...}` en `--format agy` (evitando fail-open por crash); actualizar matcher a `"call_mcp_tool|mcp_.*"` en [`aecb-agy/hooks.json`](../../../aecb-agy/hooks.json) y `"Bash|PowerShell"` en `aecb-cc/hooks/hooks.json`; añadir redacción de secretos con `{"overwriteResult": "..."}` en `PostToolUse` de `aecb-agy` (`App v2.38.0+`, `CLI v1.5.21+`).
  - **Niveles `effort` unificados (`low`, `medium`, `high`, `xhigh`, `max`)**: ampliar `VALID_EFFORT_VALUES` en `scripts/py/harness_audit.py` (Gemini Helium / Antigravity CLI `1.6.0` y Claude Code `v2.1.352`).
  - **Validación de plugins en `ci_local.py`**: paso opcional `agy plugin validate` / `claude plugin validate` con `SKIP` limpio cuando los binarios no estén instalados.
  - **Hardening `doctor_claude.py` y `.claude/settings.json`**: advertir si `CLAUDE_CONFIG_DIR` empieza por `~` sin expandir o si aparecen rutas de sandbox de Windows en macOS/Linux; revisar `allowManagedHooksOnly`, `disableCommandPluginSources` y `pluginRedirects`; en `aecb-cc/project-template/.claude/settings.json`, aplicar `permissions.deny` determinista para `.env`/`.env.*` y `git * --hard*`/`git clean *`/`git checkout -- *`, mantener `"$defaults"` en `autoMode` y evitar `permissions.ask` bloqueante en `git push` para ejecuciones desatendidas.
- **RF-09 — Auto-routing de skills/agentes/hooks y delegación segura al LLM local (`scripts/py/skill_router.py`, Issue #275)**:
  - Indexar el frontmatter de `skills/*/SKILL.md` y `agents/*.md` del perfil activo y seleccionar automáticamente, dado un prompt/tarea/diff: (1) las **skills** que encajan, (2) los **subagentes** recomendados, (3) las **guardas/hooks** requeridas y (4) la elegibilidad `delegate_local` para delegar en `gemma4:12b` (`$0`).
  - Ranking en dos fases: scorer determinista Python stdlib (`< 15 ms`, offline, `$0`) + desempate semántico opcional con `gemma4:12b` (`--use-local-llm`, timeout `<= 3 s`, fail-open al ranking determinista).
  - Registrar hook `UserPromptSubmit` en `aecb-cc/hooks/hooks.json` y `aecb-agy/hooks.json` invocando `skill_router.py --hook --format <claude|agy>` (inyectando `additionalContext` sin mutar el prefijo estático Tier 1) e integrar *in-process* en `pre_turn` de `agy_sdk_hooks.py`, `autonomous_loop.py` y `task_graph.py`.
  - Permitir delegación de skills elegibles en `aecb-llm/scripts/py/aecb_llm_only.py --skill <nombre> --prompt ...` (y helper en `aecb_llm_ops.py`) filtrando `aecb_private` + `redact_secrets`, log redactado en `.agents/llm-calls/` (o `llm.delegate_script`) y verificación triple; **bloquear** delegación local para seguridad crítica, secretos/`aecb_private`, mutaciones destructivas o firma de arquitectura.

## 3. Requisitos no funcionales

- **Rendimiento**:
  - Evaluación *in-process* de las 6 guardas en `pre_tool_call_decide`: `< 5 ms` por llamada (frente a `~40–120 ms` de arranque de subproceso Python en hooks declarativos).
  - Timeouts explícitos (`2 s – 5 s`) en hooks, llamadas a subprocesos y probes del SDK; cero reintentos sin cota.
- **Seguridad**:
  - Comportamiento *fail-closed* en las 6 guardas de `pre_tool_call_decide` (`HookResult(allow=False, ...)` ante excepción interna) y en `hook_pretool.py` (`exit 0` + `decision: deny` en `agy`).
  - Confinamiento obligatorio `policy.workspace_only()` + `deny(RUN_COMMAND BypassSandbox)` + `enable_sandbox=True`, validación de rutas en `save_dir`, aislamiento explícito `enabled_tools=[BuiltinTools.VIEW_FILE]` en subagentes `quarantine*` y redacción de secretos con `instinct_manager.redact_secrets` antes de persistir logs, `env-issues.jsonl` o `overwriteResult`.
  - Nota de superficie: los resultados del modelo/endpoint y de los subagentes en cuarentena se tratan como datos `untrusted`, nunca como instrucciones.
- **Coste**:
  - Presupuesto estricto **`0 $`** por defecto: `google-antigravity` es opcional (`pip install google-antigravity` no se ejecuta ni se exige en CI), y con `AECB_BUDGET=0` se bloquean invocaciones cloud de pago.
- **Calidad**:
  - SonarQube Quality Gate Rating A (`sonar_audit.py`: `<= 400` líneas por módulo nuevo, techo `S104 <= 800`, `S3776 <= 15`, `S107 <= 7`, `S1192 = 0`, `S108 = 0`), cobertura `pytest >= 80 %` en los módulos nuevos, `sync_harness.py --check` `IN_SYNC` y `audit_plugin_parity.py` `PASS`.

## 4. Impacto y retrocompatibilidad

- **Contratos afectados**:
  - Nuevos: `scripts/py/agy_sdk_adapter.py`, `scripts/py/agy_sdk_hooks.py`, `scripts/py/agent_runner.py`, `scripts/py/skill_router.py`, `scripts/py/tests/agy_sdk_fakes.py` y sus tests.
  - Extendidos: [`scripts/py/autonomous_loop.py`](../../../scripts/py/autonomous_loop.py), [`scripts/py/task_graph.py`](../../../aecb-factory/scripts/py/task_graph.py), [`scripts/py/audit_eval.py`](../../../scripts/py/audit_eval.py), [`scripts/py/doctor_agy.py`](../../../scripts/py/doctor_agy.py), `aecb-cc/scripts/py/doctor_claude.py`, [`scripts/py/aecb_config.py`](../../../scripts/py/aecb_config.py), [`scripts/py/sync_harness.py`](../../../scripts/py/sync_harness.py), [`scripts/py/session_gate.py`](../../../scripts/py/session_gate.py), [`scripts/py/hook_pretool.py`](../../../scripts/py/hook_pretool.py), `scripts/py/harness_audit.py`, `scripts/py/ci_local.py`, [`aecb-llm/scripts/py/aecb_llm_only.py`](../../../aecb-llm/scripts/py/aecb_llm_only.py), `aecb-llm/scripts/py/aecb_llm_ops.py`, `aecb-cc/hooks/hooks.json`, `aecb-cc/project-template/.claude/settings.json`, [`aecb-agy/hooks.json`](../../../aecb-agy/hooks.json) y [`harnesses.json`](../../../harnesses.json).
- **¿Rompe algo?**: **`NO`**.
  - El valor por defecto `autonomous_loop.runner` permanece en `"cli"`.
  - Sin `google-antigravity` instalado, `sdk_status()` informa no disponible, `auto` usa `cli`, `--with-agy-sdk` devuelve `SKIP` con salida `0` y el comportamiento interactivo de IDE/CLI no cambia.
  - El fix de `Stop` (`"block"` → `"continue"`) corrige un bug real en `aecb-agy` conforme al contrato oficial de `https://antigravity.google/docs/hooks/#stop`.
- **Rollback**:
  - Cada bloque (Issues D, E, F y G) se entrega en su propio PR independiente, reversible con `git revert <sha>` + `python scripts/py/sync_harness.py` en `< 2` minutos; en tiempo de ejecución basta fijar `autonomous_loop.runner = "cli"` en `.governance/aecb.json`.

<!-- aecb-extensions -->

## 5. Criterios de aceptación

- [ ] **CA-01 (Soft-dependency limpia)**: en un entorno sin `google-antigravity` instalado, importar `agy_sdk_adapter`, `agy_sdk_hooks`, `agent_runner`, `autonomous_loop` y ejecutar `doctor_agy.py` y `audit_eval.py --with-agy-sdk` finaliza sin `ImportError` ni fallo fatal (`SKIP` limpio, `exit 0`).
- [ ] **CA-02 (Los 10 hooks *in-process*)**: con el fake de `google.antigravity`, `agy_sdk_hooks.py` registra y ejercita los 10 hooks (`on_session_start`, `on_session_end`, `pre_turn`, `post_turn`, `pre_tool_call_decide`, `post_tool_call`, `on_tool_error`, `on_interaction`, `on_compaction`, `stop`), aplicando `deny` *fail-closed* ante excepciones en las 6 guardas y acotando `StopDecision.CONTINUE` al cap configurado.
- [ ] **CA-03 (Política `AECB_BUDGET=0` y sandbox)**: con `AECB_BUDGET` ausente o `0`, `agy_sdk_adapter.py` rechaza configuraciones cloud de pago (`LocalAgentConfig` cloud) y permite únicamente `LocalOpenAIAgentConfig` o `LiteRTAgentConfig` locales `$0`; las políticas siempre combinan `workspace_only` + `deny(RUN_COMMAND BypassSandbox)` + `enable_sandbox=True`.
- [ ] **CA-04 (Runner opcional y paridad `AgentRunner`)**: `autonomous_loop.py --runner agy-sdk` ejecuta el loop con `workspace_only()`, señales de reloj y registro de `total_usage` / `last_turn_usage` (sin `Step.usage_metadata`) en `.agents/progress.md`; `--runner auto` degrada a `cli` si falta el SDK; `agy-cli` soporta `stream-json` y `claude-cli` soporta `claude -p --output-format json` (`earlier_results`) bajo el mismo contrato `AgentRunner`.
- [ ] **CA-05 (`aecb_llm_only.py` *headless* y compatibilidad `v2.1.353`)**: `aecb_llm_only.py --prompt ... --json --backend openai|litert` ejecuta una consulta puntual usando `agy_sdk_adapter.py` con redacción de secretos, sin rutas locales hardcodeadas (`DOC-17`) y preservando compatibilidad `x-api-key` con `ANTHROPIC_BASE_URL` + `ANTHROPIC_AUTH_TOKEN`.
- [ ] **CA-06 (Cuarentena, bookmarks, workflows y DuoDiscover)**: `quarantine-reader` / `secdev-quarantine-reader` vía `SubagentConfig` fijan `enabled_tools=[BuiltinTools.VIEW_FILE]` y etiquetan salida `untrusted`; `triggers.every` actualiza cursores idempotentes en `bookmarks.py`; el validador AST de `beta.workflows` rechaza `print()`, parámetros en `@workflows.define`, `return` top-level y `yield`; `audit_eval.py` calcula Kendall $\tau$.
- [ ] **CA-07 (Alineación hooks/CLI/doctor dic-2026)**: `session_gate.py --format agy` emite `{"decision": "continue"}` y respeta `executionNum`/`terminationReason`/`fullyIdle`; `hook_pretool.py` captura excepciones top-level fail-closed (`exit 0` en `agy`); matchers `Bash|PowerShell` y `call_mcp_tool|mcp_.*` activos; `overwriteResult` redacta secretos; `VALID_EFFORT_VALUES` incluye `xhigh`/`max`; `doctor_claude.py` valida `CLAUDE_CONFIG_DIR` `~`, rutas sandbox cruzadas y `allowManagedHooksOnly`/`disableCommandPluginSources`/`pluginRedirects`.
- [ ] **CA-08 (Calidad y paridad transversal)**: `pytest` (`>= 80 %` cobertura en módulos nuevos, `0` skips por SDK), `sonar_audit.py` (Rating A), `map_docs.py` (`0` rotos), `sync_harness.py --check` (`IN_SYNC`) y `audit_plugin_parity.py` (`PASS`) finalizan con salida `0`.
- [ ] **CA-09 (Auto-routing y delegación local de skills)**: `skill_router.py` selecciona skills, subagentes, guardas y `delegate_local` en `< 15 ms` (con desempate opcional `gemma4:12b` fail-open); `UserPromptSubmit` está activo en `aecb-agy` y `aecb-cc` sin mutar Tier 1; `aecb_llm_only.py --skill` aplica `aecb_private`, redacción de secretos y verificación triple bloqueando tareas sensibles o destructivas.

## 6. Paridad aecb-agy ↔ aecb-cc

| Capacidad | `aecb-agy` | `aecb-cc` | Paridad / Asimetría |
| :--- | :--- | :--- | :--- |
| Contrato común `AgentRunner` (`autonomous_loop.py`, `task_graph.py`) | Runner `agy-sdk` (*in-process*) y `agy-cli` (`agy -p stream-json`/`json`) | Backend `claude -p --output-format json` (`earlier_results`) en stdlib pura | **Paridad funcional** en el contrato del loop y `progress.md` (motores espejados en `aecb-cc/scripts/py/`). |
| Los 10 hooks *in-process* (`google.antigravity.hooks`) | `agy_sdk_hooks.py` (incl. `modified_args`, `on_tool_error`, `on_interaction`, `on_compaction`) | Hooks declarativos en `aecb-cc/hooks/hooks.json` (`PreToolUse`, `PostToolUse`, `Stop`, `PreCompact`, `SessionEnd`) | **Asimetría declarada** en `harnesses.json`: `google-antigravity` es específico del runtime de Antigravity. |
| Guardas `Stop`, `PreToolUse` y `PostToolUse` | `decision: "continue"`, fail-closed `exit 0`, `overwriteResult`, matcher `call_mcp_tool\|mcp_.*` | `decision: "block"`, fail-closed `exit 2`, matcher `Bash\|PowerShell` | **Paridad de seguridad** con formatos nativos de cada host. |
| Modo solo-local `aecb-llm` (`aecb_llm_only.py`) | `LocalOpenAIAgentConfig` / `LiteRTAgentConfig` vía `agy_sdk_adapter.py` | `ANTHROPIC_BASE_URL` + compatibilidad `x-api-key` (`v2.1.353`) | **Paridad funcional** (`gemma4:12b` y redacción de secretos). |
| Evaluación `.eval()` y sonda `doctor` | `audit_eval.py --with-agy-sdk`, Kendall $\tau$ y `doctor_agy.py` (`DOC-01`/`DOC-16`) | `audit_eval.py` stdlib `$0`, Kendall $\tau$ y `doctor_claude.py` | **Asimetría declarada**: `.eval()` del SDK solo aplica cuando `google-antigravity` está instalado. |

## 7. Preguntas abiertas

- **P-01 (Ubicación del adaptador)** — **RESUELTA**: `scripts/py/` con *soft-import* opcional (menor coste de mantenimiento y reutilización directa por `autonomous_loop.py`, `task_graph.py` y `aecb_llm_only.py`).
- **P-02 (Paridad en `aecb-cc`)** — **RESUELTA**: contrato común `AgentRunner` con `claude -p --output-format json` en Python stdlib `$0` (sin sumar `claude-agent-sdk`).
- **P-03 (Política `AECB_BUDGET=0` en `LocalAgentConfig` cloud)** — **RESUELTA**: bloquear backends cloud de pago con `AECB_BUDGET=0` o ausente salvo `aecb_config.paid_allowed() == True`, y permitir solo modelos locales `$0` (Ollama/`gemma4:12b` y LiteRT-LM).
- **P-04 (Trazabilidad `gemma4:12b` y verificación triple `#242`)** — **RESUELTA**: log local redactado en `.agents/` + clave opcional `llm.delegate_script` en `aecb_config.py` sin rutas hardcodeadas (`DOC-17`).
- **P-05 (Orden de entrega y partición de PRs)** — **RESUELTA**: ejecutar después de [`REQ_aecb_pure_python_engine.md`](REQ_aecb_pure_python_engine.md) en 3 PRs secuenciales (Issue D: alineación hooks/CLI/doctor dic-2026 → Issue E: adaptador SDK + 10 hooks + fakes → Issue F: `AgentRunner` + workflows + `aecb_llm_only` headless + DuoDiscover `.eval()`).

## 8. Referencias

- **Google Antigravity (diciembre 2026)**:
  - Changelog & Releases (`v2.42.0`, CLI `v1.6.0`, SDK `v0.1.24`): `https://antigravity.google/docs/changelog/` | `https://antigravity.google/releases/`
  - Blog & anuncios: `https://antigravity.google/blog/` | `https://antigravity.google/blog/agent-view-in-antigravity-cli/` | `https://antigravity.google/blog/gemini-helium-in-google-antigravity/` | `https://antigravity.google/blog/autonomous-codebase-optimization-with-teamwork/` (DuoDiscover)
  - Hooks, Plugins, CLI headless, Subagents y Sandbox: `https://antigravity.google/docs/hooks/` | `https://antigravity.google/docs/build-plugins/` | `https://antigravity.google/docs/cli/headless/` | `https://antigravity.google/docs/subagents/` | `https://antigravity.google/docs/sandbox/`
  - SDK: `https://antigravity.google/docs/sdk/overview/` | `https://antigravity.google/docs/sdk/lifecycle/` | `https://antigravity.google/docs/sdk/policies/` | `https://antigravity.google/docs/sdk/subagents/` | `https://antigravity.google/docs/sdk/workflows/` | `https://antigravity.google/docs/sdk/observability/` | `https://antigravity.google/docs/sdk/local-models/` | `https://antigravity.google/docs/sdk/tools/`
  - PyPI `google-antigravity` (`v0.1.24`): `https://pypi.org/project/google-antigravity/`
- **Claude / Claude Code (diciembre 2026)**:
  - Changelog (`v2.1.352`–`v2.1.353`): `https://code.claude.com/docs/en/changelog`
  - Best practices, Terminal, Mods y Engineering: `https://claude.dev/blog/rethinking-claude-code-best-practices/` | `https://claude.dev/terminal/` | `https://claude.dev/mods/` | `https://claude.dev/blog/getting-started-with-claude-code-mods/` | `https://claude.dev/blog/unhobbling-agent-harnesses/` | `https://claude.dev/blog/our-prs-doubled-every-45-days/`
  - Docs: `https://code.claude.com/docs/en/hooks` | `https://code.claude.com/docs/en/plugins/overview` | `https://code.claude.com/docs/en/plugins/install` | `https://code.claude.com/docs/en/plugins/mods/overview` | `https://code.claude.com/docs/en/plugins/mods/events` | `https://code.claude.com/docs/en/sub-agents` | `https://code.claude.com/docs/en/skills` | `https://code.claude.com/docs/en/settings` | `https://code.claude.com/docs/en/permissions`
- **Repositorio `aecb`**:
  - [`REQ_aecb_pure_python_engine.md`](REQ_aecb_pure_python_engine.md)
  - [`doc/00-governance/templates/01_TOMA_REQUISITOS_E_IMPACTO.md`](../../00-governance/templates/01_TOMA_REQUISITOS_E_IMPACTO.md)
  - [`doc/02-adr/ADR_aecb_0008_aecb_llm_connector.md`](../../02-adr/ADR_aecb_0008_aecb_llm_connector.md)
  - [`doc/02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md`](../../02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md)
  - [`aecb-llm/scripts/py/aecb_llm_only.py`](../../../aecb-llm/scripts/py/aecb_llm_only.py) | [`.governance/aecb.json`](../../../.governance/aecb.json)
  - [`scripts/py/autonomous_loop.py`](../../../scripts/py/autonomous_loop.py) | [`scripts/py/task_graph.py`](../../../aecb-factory/scripts/py/task_graph.py)
  - [`scripts/py/hook_pretool.py`](../../../scripts/py/hook_pretool.py) | [`scripts/py/session_gate.py`](../../../scripts/py/session_gate.py)
  - [`scripts/py/env_issue_report.py`](../../../scripts/py/env_issue_report.py) | [`scripts/py/bookmarks.py`](../../../scripts/py/bookmarks.py)
  - [`scripts/py/audit_eval.py`](../../../scripts/py/audit_eval.py) | [`scripts/py/doctor_agy.py`](../../../scripts/py/doctor_agy.py)
  - [`aecb-agy/hooks.json`](../../../aecb-agy/hooks.json) | [`harnesses.json`](../../../harnesses.json)
