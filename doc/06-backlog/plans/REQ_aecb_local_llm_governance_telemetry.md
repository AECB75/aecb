# Fase 1: Toma de requisitos e impacto

> **ID de Tarea**: `feat/aecb/local-llm-governance-telemetry`
> **Fecha**: `2026-11-29` | **Autor/Rol**: `Antigravity / mantenedor`
> **Estado**: `APROBADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/REQ_aecb_local_llm_governance_telemetry.md`

---

## 0. Estado actual

| Pieza | Dónde | Hoy | Problema |
| :--- | :--- | :--- | :--- |
| Skill y comandos de LLM local | `antigravity/skills/aecb-local/SKILL.md`, `claude/commands/aecb-local.md`, [`claude/commands/model-route.md`](../../../aecb-cc/commands/model-route.md) | Documentan `/aecb-local` y routing declarativo; `model-route` es solo de `claude` | Sin criterios operativos de umbral/fallback ni lectura de estado o bench real |
| Núcleo CLI/configuración | `scripts/py/local_model.py` | 685 líneas; lee 3 capas con `aecb_config`, ejecuta `DEFAULT_TASKS`, guarda `usage.jsonl` sin contenido | Cerca del límite de 800 líneas (SonarQube A); `run_task` no bloquea `mode=off` ni valida JSON de salida; sin registro de prompts/respuestas ni analytics completos |
| Servidor MCP | `scripts/py/local_model_mcp.py` | Expone `local_status` y `local_run` solo si `effective == "tool"`; fija `self.root = Path.cwd()` al arrancar | `tools/list` devuelve `[]` si falla config/Ollama (oculta incluso `local_status`); sin `roots/list` ni `root` opcional para MCP global; sin `listChanged`; `call_tool` no valida `mode=off` |
| Diagnóstico y bench | `scripts/py/local_model_ops.py`, [`scripts/py/aecb_doctor.py`](../../../scripts/py/aecb_doctor.py), [`claude/scripts/py/doctor_claude.py`](../../../aecb-cc/scripts/py/doctor_claude.py) | `DOC-16` comprueba Ollama, modelos, bench y si `"aecb-local"` aparece en `mcp_config.json` / `.mcp.json` | No valida ruta ejecutable del MCP, ni config de telemetría/.json ni *sink* HTTP; `local-model-bench.json` no alimenta al routing |
| Guarda de privacidad y hooks | `scripts/py/local_private_guard.py`, [`hooks.json`](../../../aecb-agy/hooks.json), [`claude/hooks/hooks.json`](../../../aecb-cc/hooks/hooks.json) | `ask` / `force_ask` en `private_globs` | Antigravity engancha `view_file` (falta `read_file`); Claude engancha `NotebookEdit` pero `CLAUDE_READ_TOOLS` lista `NotebookRead`; `fnmatch` débil con `**`; sin política `block` opcional |
| Configuración externa y presupuesto | [`scripts/py/aecb_config.py`](../../../scripts/py/aecb_config.py) | 3 capas + fallback `HKCU\Environment` en Windows; `paid_allowed()` (`AECB_BUDGET`) | Si `AECB_ENV_DIR` apunta a ruta inexistente, `auto` cae en silencio a `off` sin aviso en sesión; sin esquema para *session sink* |
| Instaladores | [`install.ps1`](../../../install.ps1), [`install.sh`](../../../install.sh) | Despliegan `aecb` y `claude` | No registran automáticamente `aecb-local` en Antigravity (`register-agy` usa `"python"` por defecto en vez de `sys.executable`) |
| Postmortem `#137` | [`PM_fix_aecb_local_model_env_fallback_20261125_220641.md`](../../05-post-mortems/PM_fix_aecb_local_model_env_fallback_20261125_220641.md) | Creado en `#137` con la plantilla base | Secciones 1–8 sin rellenar (conserva placeholders) |
| Gobernanza y docs del repo | [`README.md`](../../../README.md), [`doc/INDEX.md`](../../INDEX.md), [`MANUAL_aecb_llm.md`](../../04-operations/runbooks/MANUAL_aecb_llm.md) | Existen manual operativo y reglas Tier 1 resumidas | Falta documento normativo de gobernanza de LLM locales en `doc/00-governance/`; `README.md` y docs del repositorio están desactualizados respecto a `aecb-local` y telemetría |

## 1. Contexto y objetivos

- **Problema**: El subsistema `aecb-local` presenta brechas operativas y de trazabilidad que impiden su uso fiable en sesiones reales de Antigravity y Claude Code:
  1. Cuando el entorno de máquina (`<AECB_ENV_DIR>/aecb/env.json`) falla o no define `local_model.tool`, el servidor MCP oculta incluso `local_status` (`tools: []`), impidiendo el autodiagnóstico sin shell, y el registro global en Antigravity depende del `cwd` de arranque del IDE.
  2. La guarda `local_private_guard.py` tiene desajustes de nombres de herramientas (`read_file` ausente en Antigravity, `NotebookEdit` ausente en `CLAUDE_READ_TOOLS`).
  3. Solo existe `usage.jsonl` sin contenido ni métricas de entrada/velocidad; falta un registro estructurado `.json` por sesión con prompts, respuestas y analytics, así como un *sink* HTTP agnóstico para auto-actualizar un colector externo de sesiones sin acoplar `aecb` a ningún proyecto consumidor.
  4. Falta un documento formal de gobernanza para LLM locales, el postmortem de `#137` quedó en borrador de plantilla y el `README.md` y la documentación del repositorio requieren actualización integral.
- **Objetivo**: Consolidar `aecb-local` con activación MCP diagnosticable y resolución de workspace, guarda de privacidad efectiva con redacción, telemetría `.json` por sesión (prompts + respuestas + analytics) con *session sink* HTTP agnóstico fail-open, gobernanza normativa de LLM locales, paridad `aecb` ↔ `claude` y documentación completa al día.
- **Alcance**:
  - Todo el código genérico en `aecb` y su espejo `claude`: `local_model.py`, nuevo módulo `scripts/py/local_model_telemetry.py`, `local_model_mcp.py`, `local_model_ops.py`, `local_private_guard.py`, [`hooks.json`](../../../aecb-agy/hooks.json), [`claude/hooks/hooks.json`](../../../aecb-cc/hooks/hooks.json), [`aecb_doctor.py`](../../../scripts/py/aecb_doctor.py), [`doctor_claude.py`](../../../aecb-cc/scripts/py/doctor_claude.py), [`sync_harness.py`](../../../scripts/py/sync_harness.py), [`install.ps1`](../../../install.ps1) e [`install.sh`](../../../install.sh).
  - Gobernanza y documentación: nuevo `doc/00-governance/LLM_GOVERNANCE.md`, actualización de [`README.md`](../../../README.md), [`claude/README.md`](../../../aecb-cc/README.md), [`doc/INDEX.md`](../../INDEX.md), [`.governance/docs-map.json`](../../../.governance/docs-map.json), [`doc/CONTEXT.md`](../../CONTEXT.md), [`doc/STATUS.md`](../../STATUS.md), [`doc/LOG.md`](../../LOG.md), [`MANUAL_aecb_llm.md`](../../04-operations/runbooks/MANUAL_aecb_llm.md), [`api-contracts/README.md`](../../01-architecture/api-contracts/README.md), [`rules/AGENTS.md`](../../../rules/AGENTS.md), `antigravity/skills/aecb-local/SKILL.md`, `claude/commands/aecb-local.md`, [`claude/commands/model-route.md`](../../../aecb-cc/commands/model-route.md), cierre de [`PM_fix_aecb_local_model_env_fallback_20261125_220641.md`](../../05-post-mortems/PM_fix_aecb_local_model_env_fallback_20261125_220641.md) y nuevo ADR en Fase 2/3 si procede.
  - Pruebas unitarias y de paridad (`pytest`, `sync_harness.py --check`, `audit_plugin_parity.py`, `consumer_refs.py`, `map-docs`, `lint-markdown`).
- **Fuera de alcance**:
  - Configuración específica de proyectos consumidores o de servicios receptores concretos (se configura en cada repositorio consumidor en su propia sesión).
  - Valores específicos de máquina (URLs, modelos instalados o rutas privadas; residen en `<AECB_ENV_DIR>/aecb/env.json` sin secretos).
  - Parseo completo de comandos arbitrarios de shell dentro de `local_private_guard.py`.

## 2. Requisitos funcionales

- **RF-01 — Activación MCP y visibilidad de `local_status`**:
  - En `local_model_mcp.py`, `local_status` se expone siempre en `tools/list` cuando `local_model.mode` es `auto`, `tool` u `only`, permitiendo diagnóstico sin shell incluso si Ollama no responde o falta `local_model.tool`.
  - Cuando `local_model.mode == "off"` explícito, `tools/list` devuelve `[]` (cero tokens en reposo) y `call_tool` rechaza `local_run` con error estructurado.
  - `local_run` se expone únicamente cuando `status.effective == "tool"`.
  - El servidor anuncia `capabilities.tools.listChanged = true` y emite `notifications/tools/list_changed` si el estado efectivo cambia entre consultas.
- **RF-02 — Resolución de workspace en servidor MCP global**:
  - `local_status` y `local_run` aceptan el parámetro opcional `root` (ruta al repositorio activo), y `Server` soporta `roots/list` del protocolo MCP si el cliente lo expone.
  - `root` se valida como directorio existente; `.governance/aecb.json` y la validación de `paths` dentro del proyecto (`_within`) usan la raíz resuelta en vez del `cwd` fijo de arranque del proceso MCP.
- **RF-03 — Routing de tareas simples, límites y resiliencia**:
  - `rules/AGENTS.md`, `antigravity/skills/aecb-local/SKILL.md`, `commands/aecb-local.md` y `commands/model-route.md` definen criterios claros de delegación: tareas de una llamada (`classify`, `summarize`, `extract`, `translate`, `complete` y extensiones del proyecto), umbrales de tamaño (`max_chars`/`num_ctx`) y fallback al modelo principal cuando `local_run` devuelve error o `truncated=True` insuficiente.
  - `local_model.chat_raw` conserva `think=False` para `local_run` y extrae métricas completas de Ollama (`prompt_eval_count`, `eval_count`, `eval_duration`, `load_duration`, `total_duration`).
  - Cuando `format == "json"`, `run_task` valida que la salida sea JSON parseable; si falla, ejecuta como máximo 1 reintento acotado y, si persiste, devuelve error estructurado.
- **RF-04 — Privacidad, `private_globs` y avisos de entorno**:
  - [`hooks.json`](../../../aecb-agy/hooks.json) añade matcher `read_file` junto a `view_file` para `local_private_guard.py --format agy`.
  - `local_private_guard.py` añade `NotebookEdit` a `CLAUDE_READ_TOOLS` para alinearse con [`claude/hooks/hooks.json`](../../../aecb-cc/hooks/hooks.json).
  - `local_model.is_private` soporta globs recursivos (`**`, p. ej. `secrets/**` o `**/*.env`) de forma consistente en rutas POSIX relativas.
  - Se soporta `local_model.private_policy` en `.governance/aecb.json` con valores `"ask"` (por defecto: `ask` en Claude / `force_ask` en Antigravity) o `"block"` (`deny` estricto).
  - Si `AECB_ENV_DIR` apunta a un directorio inexistente o `mode == "tool"` no alcanza Ollama/modelo, `local_model.py status` y `SessionStart` (`claude`) emiten aviso compacto en 1 línea.
- **RF-05 — Registro `.json` de prompts + respuestas + analytics**:
  - Se extrae un nuevo módulo `scripts/py/local_model_telemetry.py` (para mantener `local_model.py` bajo el umbral SonarQube A) espejado en `claude` mediante `sync_harness.py`.
  - Cada invocación a `run_task` actualiza un fichero `.json` por sesión en `.git/aecb-local/sessions/<session_id>.json` (ruta siempre fuera de Git), con rotación automática configurable (`local_model.session_log_max_files`, por defecto `50`).
  - El `.json` sigue un esquema compatible con contratos externos de importación de sesiones (`SessionImportRequest`: `sessionId`, `title`, `source`, `rawJson`), conteniendo: `schema_version`, `session_id`, `title`, `source` (`"aecb-local"`), `updated_at`, lista `prompts[]` (`id`, `timestamp`, `role`, `task`, `model`, `prompt`, `response`, `private_redacted`, `analytics`) y resumen agregado `analytics` (`calls`, `ok`, `errors`, `total_duration_ms`, `total_prompt_tokens`, `total_completion_tokens`, `avg_tokens_per_s`).
  - Cuando la entrada proviene de `paths` que casan con `local_model.private_globs` y `local_model.log_redact_private` es `true` (valor por defecto), el campo `prompt` (y `response` si aplica la política) se redacta como `"[REDACTED: private_glob]"` con `private_redacted: true`, conservando todas las métricas `analytics`.
  - Se mantiene `.git/aecb-local/usage.jsonl` (sin contenido) y `local_model.py usage` resumiendo también sesiones `.json`.
- **RF-06 — Auto-update agnóstico a *session sink* HTTP**:
  - Se añade soporte opcional en `aecb_config` para `local_model.session_sink`:
    - `enabled` (`bool`, defecto `false`), `url` (`str`), `token_env` (`str`, solo nombre de variable de entorno), `timeout_s` (`2.0..5.0`, defecto `3.0`), `source` (`str`, defecto `"aecb-local"`).
  - Cuando `enabled == true` y `url` está definida, `local_model_telemetry.py` envía `POST` JSON (`{"sessionId", "title", "source", "rawJson"}`) tras cada `local_run` y como respaldo en hook `Stop`, de forma **fail-open** (errores de red o timeouts no bloquean ni hacen fallar `local_run` o el hook) y sin depender de terceros (solo `urllib.request`).
  - Si `token_env` está presente, lee el token únicamente desde `os.environ` y envía cabecera `Authorization: Bearer <token>`; `aecb_config.py` verifica que no existan secretos literales en `env.json` ni `aecb.json`.
- **RF-07 — Instalación, registro y diagnóstico `DOC-16`**:
  - `local_model.py register-agy` usa `sys.executable or "python"` como intérprete por defecto.
  - `install.ps1` e `install.sh` (`-Target agy`) registran `aecb-local` de forma idempotente en `mcp_config.json` salvo que se deshabilite explícitamente.
  - `DOC-16` (`local_model_ops.py`, `aecb_doctor.py`, `doctor_claude.py`) verifica que el script registrado en `mcp_config.json` / `.mcp.json` exista en disco, que `session_sink` (si está activo) tenga `url` válida y sin secretos literales, y reporta estado del registro `.json`.
- **RF-08 — Nuevo documento de gobernanza y actualización documental completa**:
  - Crear `doc/00-governance/LLM_GOVERNANCE.md` con reglas normativas de uso, arquitectura en 3 capas, privacidad, presupuesto `$0`, routing, esquema `.json`, contrato del *session sink*, retención y paridad `aecb` ↔ `claude`.
  - Registrarlo en [`.governance/docs-map.json`](../../../.governance/docs-map.json), [`doc/INDEX.md`](../../INDEX.md) y [`README.md`](../../../README.md).
  - Actualizar [`README.md`](../../../README.md), [`claude/README.md`](../../../aecb-cc/README.md), [`doc/CONTEXT.md`](../../CONTEXT.md), [`doc/STATUS.md`](../../STATUS.md), [`doc/LOG.md`](../../LOG.md), [`MANUAL_aecb_llm.md`](../../04-operations/runbooks/MANUAL_aecb_llm.md), [`doc/01-architecture/api-contracts/README.md`](../../01-architecture/api-contracts/README.md) y completar [`PM_fix_aecb_local_model_env_fallback_20261125_220641.md`](../../05-post-mortems/PM_fix_aecb_local_model_env_fallback_20261125_220641.md).

## 3. Requisitos no funcionales

- **Rendimiento**:
  - Sonda `get_status` ≤ `0.8 s` (`PROBE_TIMEOUT_S`); `session_sink` acotado a `2 s–5 s` sin reintentos bloqueantes.
  - Rotación de `.git/aecb-local/sessions/*.json` para evitar crecimiento ilimitado en disco.
  - Mantener `rules/AGENTS.md` ≤ `12 KB` y descripciones de skills ≤ `140` caracteres.
- **Seguridad**:
  - Cero referencias a proyectos consumidores, máquinas o rutas locales personales (`consumer_refs.py` = 0 hits).
  - Cero secretos en ficheros de configuración (`aecb_config.secret_like_values` = 0); tokens solo por nombre de variable de entorno.
  - Redacción automática de prompts/respuestas procedentes de `private_globs` antes de escribir el `.json` o enviar al *sink* HTTP.
  - Validación estricta anti path-traversal en `paths` y `root` en `local_model.py` / `local_model_mcp.py`.
  - Ficheros `.json` de prompts almacenados exclusivamente dentro de `.git/aecb-local/` (nunca trackeados).
- **Coste**:
  - Presupuesto `$0` por defecto (`AECB_BUDGET` = 0); solo Python 3 stdlib; ningún servicio cloud de pago habilitado.
- **Calidad**:
  - Cumplir SonarQube Quality Gate A: módulos ≤ `400` líneas objetivo (`800` máx.), complejidad ciclomática ≤ `15`, anidamiento `< 4`, cobertura `pytest` ≥ `80%` en los módulos nuevos/modificados.

## 4. Impacto y retrocompatibilidad

- **Contratos afectados**:
  - Configuración `local_model.*` en `.governance/aecb.json` y `<AECB_ENV_DIR>/aecb/env.json` (nuevas claves opcionales: `private_policy`, `log_redact_private`, `session_log_max_files`, `session_sink.*`).
  - Esquema MCP en `local_model_mcp.py`: parámetro opcional `root` en `local_status` y `local_run`, y `capabilities.tools.listChanged`.
  - Hooks: [`hooks.json`](../../../aecb-agy/hooks.json) (`read_file` en `aecb-private-guard`, respaldo `Stop` opcional si `session_sink` activo) y [`claude/hooks/hooks.json`](../../../aecb-cc/hooks/hooks.json).
  - Telemetría: nuevo directorio `.git/aecb-local/sessions/*.json` y mantenimiento de `.git/aecb-local/usage.jsonl`.
  - Gobernanza: [`.governance/docs-map.json`](../../../.governance/docs-map.json) y `doc/00-governance/LLM_GOVERNANCE.md`.
- **¿Rompe algo?**: `NO`. Todas las claves y parámetros son aditivos y opcionales; sin configurar `session_sink`, el comportamiento por defecto sigue siendo local; `usage.jsonl` se conserva intacto para retrocompatibilidad.
- **Rollback**: `< 2` minutos: desactivar envío con `local_model.session_sink.enabled = false` o `local_model.mode = "off"`, o revertir el commit de la rama sin migraciones destructivas.

## 5. Criterios de aceptación

- [ ] **CA-01**: Dado `local_model.mode="auto"` sin `tool_model` o sin Ollama accesible, cuando el cliente consulta `tools/list` en `local_model_mcp.py`, entonces recibe `local_status` disponible (y no `local_run`); cuando `mode="off"`, recibe `[]` y `call_tool("local_run")` devuelve error controlado.
- [ ] **CA-02**: Dado un servidor `aecb-local` iniciado con `cwd` fuera del repositorio, cuando se invoca `local_status` o `local_run` con `root=<repo>`, entonces carga `.governance/aecb.json` de `<repo>`, resuelve `paths` relativos a `<repo>` y rechaza rutas fuera de `<repo>`.
- [ ] **CA-03**: Dado un fichero que casa con `local_model.private_globs` (incluyendo globs `**`), cuando se dispara `PreToolUse` con `read_file` en Antigravity o `NotebookEdit` en Claude Code, entonces `local_private_guard.py` devuelve `force_ask`/`ask` (o `deny` si `private_policy == "block"`).
- [ ] **CA-04**: Dado un `local_run` válido, cuando finaliza la ejecución, entonces se crea/actualiza `.git/aecb-local/sessions/<session_id>.json` con el prompt, la respuesta y `analytics` (`duration_ms`, `prompt_tokens`, `completion_tokens`, `tokens_per_s`, `ok`), y se mantiene actualizada la línea sin contenido en `.git/aecb-local/usage.jsonl`.
- [ ] **CA-05**: Dado un `local_run` con `paths` que casan con `private_globs` y `log_redact_private=true`, cuando se escribe el `.json` de sesión o se envía al *sink*, entonces el texto del prompt/respuesta aparece redactado (`[REDACTED: private_glob]`), `private_redacted` es `true` y las métricas `analytics` permanecen intactas.
- [ ] **CA-06**: Dado `local_model.session_sink.enabled=true` con una URL HTTP local simulada y `token_env` apuntando a una variable de entorno, cuando termina `local_run` o el hook `Stop`, entonces se envía `POST` con `{"sessionId", "title", "source", "rawJson"}` y cabecera `Authorization`; si el endpoint falla o excede `timeout_s`, el error no bloquea ni rompe `local_run`.
- [ ] **CA-07**: Dado `format="json"` en una tarea del catálogo y una respuesta malformada inicial de Ollama, cuando ejecuta `run_task`, entonces reintenta una vez y, si vuelve a fallar, retorna error estructurado en lugar de texto inválido.
- [ ] **CA-08**: Dado `doc/00-governance/LLM_GOVERNANCE.md` creado y documentación/postmortem actualizados, cuando se ejecutan `lint-markdown.ps1 -CheckOnly`, `map-docs` y `audit-docs.py`, entonces todos terminan con salida `0`.
- [ ] **CA-09**: Dado todo el repositorio modificado, cuando se ejecutan `consumer_refs.py`, `sync_harness.py --check`, `audit_plugin_parity.py` y `pytest` sobre las suites afectadas, entonces `consumer_refs` reporta `0` apariciones, `sync_harness` reporta `IN_SYNC` y todos los tests pasan.

## 6. Paridad antigravity ↔ claude

| Capacidad | `aecb` (Antigravity) | `claude` (Claude Code) | Paridad / Asimetría |
| :--- | :--- | :--- | :--- |
| Motor Python (`local_model*.py`, `local_private_guard.py`) | Fuente en `scripts/py/` | Espejado en `claude/scripts/py/` vía `sync_harness.py` | Paridad 100% (incluye `local_model_telemetry.py`) |
| Registro MCP `aecb-local` | `~/.gemini/antigravity/mcp_config.json` (`register-agy` / instaladores) | `claude/.mcp.json` del plugin | Asimetría de mecanismo de registro, mismo servidor `local_model_mcp.py` |
| Guarda `private_globs` | `hooks.json`: `read_file`, `view_file`, `edit_file`, `write_file` (`force_ask`/`deny`) | `claude/hooks/hooks.json`: `Read`, `Edit`, `MultiEdit`, `Write`, `NotebookEdit` (`ask`/`deny`) | Paridad de comportamiento mediante motor único `local_private_guard.py` |
| Auto-update *session sink* | Tras `local_run` y respaldo en hook `Stop` (`hooks.json`) | Tras `local_run` y respaldo en hook `Stop` (`claude/hooks/hooks.json`) | Paridad 100% |
| Aviso de entorno en arranque | `local_model.py status` / `DOC-16` / `DOC-17` | `SessionStart` (`session_start_rules.py`) + `/aecb-doctor` | Asimetría declarada: Antigravity no tiene `additionalContext` equivalente en `SessionStart` |
| Routing `/model-route` y modo `only` | Skill `aecb-local` + REPL `only --harness agy` | Comandos `/aecb-local`, `/model-route` + `only --harness claude` | Asimetría declarada: Antigravity no tiene comandos slash ni Ollama nativo en el editor gráfico |

## 7. Preguntas abiertas

Todas las preguntas abiertas de Fase 1 han sido resueltas con el usuario (`2026-11-29`):

- **P-01 (Redacción de `private_globs` en `.json` y *sink*)**: **RESUELTA**. Redacción automática (`[REDACTED: private_glob]`, `private_redacted: true`) tanto en `.git/aecb-local/sessions/*.json` como en el envío al *sink* remoto, conservando métricas `analytics`. Por defecto: `local_model.log_redact_private: true`.
- **P-02 (Estructura del `.json` de prompts + respuestas + analytics)**: **RESUELTA**. Un fichero `.json` por sesión en `.git/aecb-local/sessions/<session_id>.json` (gitignored, con rotación configurable), compatible con `SessionImportRequest` (`sessionId`, `title`, `source`, `rawJson`) y retrocompatible con `.git/aecb-local/usage.jsonl`.
- **P-03 (Disparador del auto-update HTTP / *session sink*)**: **RESUELTA**. Disparar el `POST` fail-open (timeout ≤ `3 s`) tras cada `local_run` y como respaldo en hook `Stop`, gobernado por `local_model.session_sink.*` en `aecb_config`. La activación concreta en repositorios consumidores queda en tareas separadas de cada repositorio.
- **P-04 (Ubicación del nuevo documento de gobernanza)**: **RESUELTA**. Crear `doc/00-governance/LLM_GOVERNANCE.md` y registrarlo en `doc/INDEX.md`, `.governance/docs-map.json` y `README.md`.
- **P-05 (Exposición MCP, `root`, matchers y postmortem `#137`)**: **RESUELTA**. Exponer `local_status` en `auto`/`tool`/`only` (`[]` solo en `mode=off`), añadir soporte `root`/`roots/list`, corregir matchers `read_file`/`NotebookEdit` y completar el postmortem de `#137`.
- **P-06 (Rama dedicada de trabajo)**: **RESUELTA**. El worktree `aecb-antigravity` tiene cambios pendientes en `feat/aecb/devsecops-supply-chain-guardrails`; la rama dedicada `feat/aecb/local-llm-governance-telemetry` desde `main` se creará al iniciar la Fase 2 tras cerrar o limpiar dicha rama previa.

## 8. Referencias

- [`PLAN_aecb_local_llm_governance_telemetry.md`](PLAN_aecb_local_llm_governance_telemetry.md)
- [`DOCS_aecb_local_llm_governance_telemetry.md`](DOCS_aecb_local_llm_governance_telemetry.md)
- [`REVIEW_aecb_local_llm_governance_telemetry.md`](REVIEW_aecb_local_llm_governance_telemetry.md)
- `scripts/py/local_model.py`
- `scripts/py/local_model_mcp.py`
- `scripts/py/local_model_ops.py`
- `scripts/py/local_private_guard.py`
- [`scripts/py/aecb_config.py`](../../../scripts/py/aecb_config.py)
- [`scripts/py/sync_harness.py`](../../../scripts/py/sync_harness.py)
- [`doc/04-operations/runbooks/MANUAL_aecb_llm.md`](../../04-operations/runbooks/MANUAL_aecb_llm.md)
- [`doc/05-post-mortems/PM_fix_aecb_local_model_env_fallback_20261125_220641.md`](../../05-post-mortems/PM_fix_aecb_local_model_env_fallback_20261125_220641.md)
- [`doc/00-governance/DOC_STANDARDS.md`](../../00-governance/DOC_STANDARDS.md)
- [`README.md`](../../../README.md)
