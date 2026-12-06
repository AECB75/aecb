# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `feat/aecb/local-llm-governance-telemetry`
> **Fecha**: `2026-11-29` | **Autor/Rol**: `Antigravity / mantenedor`
> **Estado**: `LISTO PARA EJECUCIÓN`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_aecb_local_llm_governance_telemetry.md` (requisitos en [`REQ_aecb_local_llm_governance_telemetry.md`](REQ_aecb_local_llm_governance_telemetry.md))

---

## 0. Estado actual

- **Se reutiliza**:
  - [`scripts/py/aecb_config.py`](../../../scripts/py/aecb_config.py): lectura de capas `AECB_*` > `.governance/aecb.json` > `<AECB_ENV_DIR>/aecb/env.json`, fallback `HKCU\Environment` en Windows y detección de secretos (`secret_like_values`).
  - `scripts/py/local_model.py`: gestión de modos `auto|off|tool|only`, catálogo `DEFAULT_TASKS`, cliente stdlib a Ollama (`/api/tags`, `/api/chat` con `think=False`), `_git_common_dir`, `is_private`, `register_agy` y `setup`.
  - `scripts/py/local_model_mcp.py`: servidor JSON-RPC 2.0 por stdio sin dependencias externas.
  - `scripts/py/local_model_ops.py`, [`scripts/py/aecb_doctor.py`](../../../scripts/py/aecb_doctor.py) y [`claude/scripts/py/doctor_claude.py`](../../../aecb-cc/scripts/py/doctor_claude.py): framework `DOC-16` compartido.
  - `scripts/py/local_private_guard.py`: motor único de hook `PreToolUse` para Antigravity (`--format agy`) y Claude Code (`--format claude`).
  - [`scripts/py/sync_harness.py`](../../../scripts/py/sync_harness.py): espejado determinista y `MIRRORED_PY_MODULES` hacia `claude/`.
- **Se crea**:
  - Diagrama de arquitectura [`DGRM_aecb_local_llm_telemetry_flow.mmd`](../../01-architecture/dgrms/DGRM_aecb_local_llm_telemetry_flow.mmd).
  - Módulo `scripts/py/local_model_telemetry.py` (para mantener `local_model.py` bajo el límite ≤ 400/800 líneas de SonarQube Rating A) y su suite `scripts/py/tests/test_local_model_telemetry.py`.
  - Documento normativo `doc/00-governance/LLM_GOVERNANCE.md` (y opcionalmente `ADR-0007` en `doc/02-adr/`).

## 1. Contexto y objetivos

- **Problema**: Resumen de [`REQ_aecb_local_llm_governance_telemetry.md`](REQ_aecb_local_llm_governance_telemetry.md): `aecb-local` oculta `local_status` cuando `effective != "tool"`, fija el `cwd` del servidor MCP global al proceso padre, tiene matchers desalineados en `local_private_guard.py` (`read_file` en Antigravity y `NotebookEdit` en Claude Code), carece de registro `.json` de prompts/respuestas/analytics y de *session sink* HTTP fail-open, y no cuenta con documento formal de gobernanza ni documentación/`README.md`/postmortem `#137` al día.
- **Objetivo**: Consolidar `aecb-local` con activación MCP diagnosticable y resolución de workspace, guarda de privacidad efectiva con redacción, telemetría `.json` por sesión con *session sink* HTTP agnóstico fail-open, gobernanza normativa de LLM locales, paridad 100% `aecb` ↔ `claude` y documentación íntegra.
- **Alcance**: `RF-01`..`RF-08` dentro de `aecb` y su espejo `claude`, incluyendo código Python stdlib, hooks, doctores `DOC-16`/`DOC-17`, instaladores, gobernanza, documentación, cierre del postmortem `#137` y suites `pytest`/paridad.
- **Fuera de alcance**: Configuración concreta de proyectos consumidores o de servicios receptores externos, valores de máquina concretos en `<AECB_ENV_DIR>/aecb/env.json` y parseo completo de comandos arbitrarios de shell en `local_private_guard.py`.

## 2. Diseño

Diagrama completo en [`DGRM_aecb_local_llm_telemetry_flow.mmd`](../../01-architecture/dgrms/DGRM_aecb_local_llm_telemetry_flow.mmd):

```mermaid
flowchart LR
    Cfg["aecb_config (3 capas)"] --> Mcp["local_model_mcp.py (root / roots/list)"]
    Mcp -->|"local_status / local_run"| Core["local_model.py (think=False, JSON retry)"]
    Core -->|"HTTP /api/chat"| Ollama["Ollama local"]
    Core --> Tel["local_model_telemetry.py (redaccion)"]
    Tel --> Json[".git/aecb-local/sessions/*.json + usage.jsonl"]
    Tel -->|"POST fail-open 2-5s"| Sink["Session Sink HTTP (SessionImportRequest)"]
```

### Patrones y decisiones estructurales

- **Separación por cohesión (SonarQube Rating A)**: `local_model.py` ya mide 685 líneas; toda la persistencia `.json` por sesión, redacción, rotación y cliente HTTP del *session sink* se aíslan en `scripts/py/local_model_telemetry.py` (≤ 350 líneas, complejidad ≤ 15).
- **Escritura atómica y rotación**: Los ficheros `.git/aecb-local/sessions/<session_id>.json` se escriben mediante fichero temporal + `os.replace`, con retención acotada (`session_log_max_files = 50` por defecto).
- **Fail-open en red y hooks**: El *session sink* HTTP usa `urllib.request` con `timeout_s` acotado (`2.0..5.0`, defecto `3.0`) sin reintentos bloqueantes; un fallo de red se registra sin romper `local_run` ni el hook `Stop`.
- **Configuración externa en 3 capas y paridad**: Toda configuración nueva entra vía `aecb_config.py` (`local_model.*`) y todos los módulos Python se espejan a `claude/scripts/py/` mediante `sync_harness.py`.

### Tipado e inmutabilidad

- Estructuras inmutables `@dataclass(frozen=True)` en `local_model_telemetry.py` y `local_model.py`:
  - `SessionSinkConfig(enabled: bool, url: str, token_env: str, timeout_s: float, source: str)`
  - `PromptAnalytics(duration_ms: int, load_ms: int, prompt_tokens: int, completion_tokens: int, tokens_per_s: float, chars_in: int, chars_out: int, truncated: bool, ok: bool, error: str)`
  - `PromptEntry(id: int, timestamp: str, role: str, task: str, model: str, prompt: str, response: str, private_redacted: bool, analytics: PromptAnalytics)`
  - `SessionRecord(schema_version: int, session_id: str, title: str, source: str, updated_at: str, prompts: Tuple[PromptEntry, ...], analytics: Mapping[str, Any])`
- Constantes dedicadas para evitar literales repetidos (S1192) y funciones pequeñas con retornos tempranos.

### Diseño detallado por componente

1. **`scripts/py/local_model_telemetry.py` (nuevo)**:
   - `load_telemetry_config(cfg: aecb_config.Config) -> TelemetryConfig`: lee `local_model.log_redact_private` (`True`), `local_model.session_log_max_files` (`50`) y `local_model.session_sink.{enabled,url,token_env,timeout_s,source}` (con clamping de `timeout_s` a `[2.0, 5.0]`).
   - `resolve_session_id(root: Path, environ: Mapping[str, str]) -> str`: deriva `<repo>-<YYYYMMDD>-<id>` estable por día/rama o `AECB_LOCAL_SESSION_ID`.
   - `record_call(root: Path, settings: Any, event: CallEvent) -> Optional[Path]`: aplica redacción `"[REDACTED: private_glob]"` si `private_redacted=True` y `log_redact_private=True`, añade `PromptEntry` al `.json` de sesión, recalcula agregados `analytics`, escribe atómicamente, ejecuta `rotate_sessions()` y, si `session_sink.enabled`, invoca `push_session_sink()`.
   - `build_import_payload(record_path: Path, source_override: str = "") -> Dict[str, Any]`: genera `{"sessionId": ..., "title": ..., "source": ..., "rawJson": ...}` compatible con `SessionImportRequest`.
   - `push_session_sink(record_path: Path, sink: SessionSinkConfig, environ: Mapping[str, str]) -> bool`: ejecuta `POST` JSON con cabecera `Authorization: Bearer <os.environ[token_env]>` si `token_env` está configurada; retorna `False` silenciosamente (o en debug) si falla o expira el timeout.
   - `sync_latest_session(root: Path, environ: Optional[Mapping[str, str]] = None) -> int` y CLI `--flush` para respaldo en hook `Stop`.

2. **`scripts/py/local_model.py`**:
   - Ampliar `Settings` con `private_policy: str` (`"ask"|"block"`), `log_redact_private: bool`, `session_log_max_files: int` y `session_sink` (delegado a `local_model_telemetry`).
   - En `chat_raw`, extraer y devolver también métricas Ollama (`prompt_eval_count`, `eval_count`, `eval_duration`, `load_duration`, `total_duration`).
   - En `run_task`: rechazar ejecución con `LocalModelError` si `settings.mode == MODE_OFF`; si `spec.get(K_FORMAT) == FORMAT_JSON`, validar con `json.loads()` y permitir **1 reintento acotado** con recordatorio estricto de formato JSON antes de fallar de forma estructurada; registrar en `usage.jsonl` (sin contenido) y delegar el `.json` completo + sink a `local_model_telemetry.record_call()`.
   - Mejorar `is_private()` para soportar globs `**` de forma consistente (p. ej. `secrets/**`, `**/*.env` usando `PurePosixPath` / regex compilado sin dependencias externas).
   - En `register-agy`: cambiar el valor por defecto de `--python` a `sys.executable or "python"`.
   - En `_cmd_status` / `get_status`: incluir diagnóstico claro si `aecb_config` reporta `AECB_ENV_DIR` inexistente.

3. **`scripts/py/local_model_mcp.py`**:
   - `_tools(settings, include_run: bool)`: siempre incluye `local_status`; incluye `local_run` solo si `include_run` es `True`. Añade parámetro opcional `"root": {"type": "string"}` en ambos `inputSchema`.
   - `list_tools()`: devuelve `{"tools": []}` solo cuando `settings.mode == lm.MODE_OFF`; para `auto|tool|only` devuelve `local_status` y, si `status.effective == lm.MODE_TOOL`, también `local_run`. Emite notificación `notifications/tools/list_changed` cuando cambie el conjunto efectivo de herramientas.
   - `initialize`: declara `"capabilities": {"tools": {"listChanged": True}}`.
   - Resolución de raíz `_resolve_root(args)`: usa `args.get("root")` validado (directorio existente), o `roots/list` si se inicializó, o `self.root` por defecto.
   - `call_tool()`: si `name == TOOL_RUN` y `settings.mode == lm.MODE_OFF`, devuelve `{"error": "Modelo local desactivado (mode=off)."}` con `isError=True`.

4. **`scripts/py/local_private_guard.py`, [`hooks.json`](../../../aecb-agy/hooks.json) y [`claude/hooks/hooks.json`](../../../aecb-cc/hooks/hooks.json)**:
   - En [`hooks.json`](../../../aecb-agy/hooks.json): añadir matcher `read_file` junto a `view_file` dentro de `aecb-private-guard`.
   - En `local_private_guard.py`: incluir `"NotebookEdit"` en `CLAUDE_READ_TOOLS`; leer `settings.private_policy` y devolver `"deny"` (`permissionDecision="deny"` en Claude / `"decision": "deny"` en Antigravity) cuando sea `"block"`.
   - Añadir llamada ligera fail-open en `Stop` (`local_model_telemetry.py --flush --quiet`) en ambos `hooks.json` para respaldar el envío del último `.json` si `session_sink.enabled` está activo.

5. **`scripts/py/local_model_ops.py`, [`scripts/py/aecb_doctor.py`](../../../scripts/py/aecb_doctor.py), [`claude/scripts/py/doctor_claude.py`](../../../aecb-cc/scripts/py/doctor_claude.py) y [`claude/scripts/hooks/session_start_rules.py`](../../../aecb-cc/scripts/hooks/session_start_rules.py)**:
   - Ampliar `DOC-16` para comprobar que el comando/script registrado en `mcp_config.json` / `.mcp.json` existe en disco, validar configuración de `session_sink` (URL válida si `enabled=true`, cero secretos literales) y reportar en evidencias las sesiones `.json` registradas.
   - En `session_start_rules.py`: añadir aviso compacto de 1 línea si `AECB_ENV_DIR` no existe o `mode == "tool"` no alcanza Ollama/modelo.

6. **[`scripts/py/sync_harness.py`](../../../scripts/py/sync_harness.py), [`install.ps1`](../../../install.ps1) e [`install.sh`](../../../install.sh)**:
   - Añadir `"local_model_telemetry.py"` a `MIRRORED_PY_MODULES` en `sync_harness.py`.
   - En `install.ps1` / `install.sh` (`target agy`): invocar de forma idempotente `local_model.py register-agy` (con parámetro opt-out `-NoRegisterMcp` / `AECB_NO_REGISTER_MCP=1`).

7. **Gobernanza y documentación (Fase 3)**:
   - Crear `doc/00-governance/LLM_GOVERNANCE.md` y registrarlo en [`.governance/docs-map.json`](../../../.governance/docs-map.json) y [`doc/INDEX.md`](../../INDEX.md).
   - Actualizar [`README.md`](../../../README.md), [`claude/README.md`](../../../aecb-cc/README.md), [`doc/CONTEXT.md`](../../CONTEXT.md), [`doc/STATUS.md`](../../STATUS.md), [`doc/LOG.md`](../../LOG.md), [`MANUAL_aecb_llm.md`](../../04-operations/runbooks/MANUAL_aecb_llm.md), [`doc/01-architecture/api-contracts/README.md`](../../01-architecture/api-contracts/README.md), [`rules/AGENTS.md`](../../../rules/AGENTS.md) (≤ 12 KB), `antigravity/skills/aecb-local/SKILL.md`, `claude/commands/aecb-local.md`, [`claude/commands/model-route.md`](../../../aecb-cc/commands/model-route.md) y completar [`PM_fix_aecb_local_model_env_fallback_20261125_220641.md`](../../05-post-mortems/PM_fix_aecb_local_model_env_fallback_20261125_220641.md). Evaluar `ADR-0007` para fijar el contrato del `.json` y del *session sink*.

## 3. Pasos (TDD)

- [ ] **RED**: Crear y ampliar pruebas que fallen antes de implementar:
  - Nuevo `scripts/py/tests/test_local_model_telemetry.py`: esquema `.json` de sesión (`prompts[]`, `response`, `analytics`), redacción de `private_globs`, rotación `session_log_max_files`, envío HTTP mock al *session sink* con cabecera `Authorization` vía variable de entorno y comportamiento fail-open ante timeout/error 500.
  - Ampliar `scripts/py/tests/test_local_model.py`: `local_status` visible en `auto` sin Ollama, `[]` solo en `mode=off`, bloqueo `call_tool("local_run")` en `mode=off`, resolución `root` en `local_status`/`local_run`, validación + 1 reintento en `format="json"`, `is_private` con globs `**`, `register-agy` usando `sys.executable`.
  - Ampliar `scripts/py/tests/test_local_model_ops.py`: matchers `read_file` (`agy`) y `NotebookEdit` (`claude`), política `private_policy="block"`, `DOC-16` validando ruta MCP y `session_sink`, aviso `SessionStart` con `AECB_ENV_DIR` roto.
- [ ] **GREEN**: Implementar cambios mínimos cohesivos:
  - Crear `scripts/py/local_model_telemetry.py` y conectarlo desde `local_model.py` y hooks `Stop`.
  - Actualizar `local_model.py`, `local_model_mcp.py`, `local_private_guard.py`, `local_model_ops.py`, `aecb_doctor.py`, `doctor_claude.py`, `session_start_rules.py`, `hooks.json`, `claude/hooks/hooks.json`, `sync_harness.py`, `install.ps1` e `install.sh`.
  - Ejecutar `python scripts/py/sync_harness.py` para regenerar el espejo en `claude/`.
- [ ] **REFACTOR**: Revisar límites SonarQube A (todos los módulos nuevos/editados ≤ 400 líneas objetivo y complejidad ≤ 15, sin literales duplicados S1192, sin código muerto, funciones pequeñas).
- [ ] **VERIFY**:
  - `python -m pytest scripts/py/tests scripts/ps1/tests scripts/sh/tests -q` (100% PASS).
  - `python scripts/py/sync_harness.py --check --json` (`IN_SYNC`).
  - `python scripts/py/audit_plugin_parity.py` y `python scripts/py/consumer_refs.py` (0 hits).
  - `pwsh -NoProfile -File scripts/ps1/aecb.ps1 workspace-audit --clean`, `map-docs` y `lint-markdown.ps1 -CheckOnly` (todos exit `0`).
  - `python scripts/py/ci_local.py run` en verde antes de pasar a Fase 3/4.

## 4. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Extraer `local_model_telemetry.py` | Meter todo en `local_model.py` (685 líneas) | Un módulo Python adicional a espejar | Evita superar las 800 líneas de SonarQube A y facilita pruebas unitarias aisladas |
| Un `.json` por sesión compatible con `SessionImportRequest` | Modificar `usage.jsonl` rompiendo formato | Más bytes en `.git/aecb-local/sessions/` (acotado por rotación) | Cero ruptura con `local_model.py usage`; integración directa con colectores HTTP externos |
| `local_status` visible en `auto` + `notifications/tools/list_changed` | Ocultar todo salvo `effective == "tool"` | ~60 tokens en `tools/list` cuando `mode != "off"` | Elimina sesiones ciegas sin diagnóstico; en `mode=off` sigue costando 0 tokens |
| *Session sink* HTTP con `urllib` + timeout 2–5 s fail-open | Cliente externo (`requests`/`httpx`) o cola daemon | Cero dependencias nuevas; posible pérdida puntual si el colector está caído | Respaldo en `Stop` mitiga pérdidas; cumple presupuesto $0 y portabilidad stdlib |
| Redacción `[REDACTED: private_glob]` en `.json` y sink | Enviar/guardar prompts privados en claro | No se audita texto literal de ficheros privados | Preserva la garantía de privacidad sin perder métricas `analytics` |

## 5. Riesgos y rollback

- **Riesgo — Fuga de datos privados en `.json` o *session sink***: si `paths` incluye ficheros de `private_globs`, podría filtrarse contenido. **Mitigación**: redacción obligatoria (`log_redact_private=True` por defecto) aplicada antes de persistir o transmitir, cubierta por `CA-05`.
- **Riesgo — Latencia en `local_run` o hook `Stop` por sink caído**: una URL inalcanzable podría frenar al agente. **Mitigación**: timeout estricto `2 s–5 s` (defecto `3 s`), ejecución fail-open sin excepciones hacia el agente ni bloqueos de hook.
- **Riesgo — Deriva `aecb` ↔ `claude` o incumplimiento `consumer_refs`**: cambios en `scripts/py/` o nueva documentación podrían romper paridad o mencionar repositorios consumidores. **Mitigación**: ejecutar `sync_harness.py`, `test_hook_parity.py`, `audit_plugin_parity.py` y `consumer_refs.py` en `VERIFY`.
- **Riesgo — Contaminación de rama previa en el worktree**: `aecb-aecb` tiene actualmente cambios sin commitear en `feat/aecb/devsecops-supply-chain-guardrails`. **Mitigación**: no editar código Python/hooks hasta cerrar esa rama previa y crear `feat/aecb/local-llm-governance-telemetry` limpia desde `main`.
- **Rollback**: `< 2` minutos: `git revert <sha-del-squash>` en `aecb`; en caliente basta fijar `local_model.session_sink.enabled = false` o `local_model.mode = "off"` en `.governance/aecb.json` y volver a ejecutar `sync_harness.py` / `install.ps1`.

## 6. Criterios de aceptación

- [ ] **CA-01** (`test_local_model.py`): `local_status` presente en `tools/list` para `auto`/`tool`/`only`; `[]` en `mode=off` y rechazo en `call_tool("local_run")`.
- [ ] **CA-02** (`test_local_model.py`): resolución de `.governance/aecb.json` y `paths` usando `root` explícito o `roots/list`, rechazando traversal fuera del proyecto.
- [ ] **CA-03** (`test_local_model_ops.py`): hook `PreToolUse` cubre `read_file` (`agy`) y `NotebookEdit` (`claude`), soporta globs `**` y política `block`.
- [ ] **CA-04** (`test_local_model_telemetry.py`): creación/actualización atómica de `.git/aecb-local/sessions/<session_id>.json` con prompts, respuestas y `analytics` completos, manteniendo `usage.jsonl`.
- [ ] **CA-05** (`test_local_model_telemetry.py`): redacción `[REDACTED: private_glob]` cuando intervienen `private_globs`, manteniendo intactos los contadores `analytics`.
- [ ] **CA-06** (`test_local_model_telemetry.py`): `POST` fail-open al *session sink* con `SessionImportRequest` y cabecera `Authorization` leída de variable de entorno, sin fallos si el servidor remoto cae o agota timeout.
- [ ] **CA-07** (`test_local_model.py`): validación JSON + 1 reintento acotado para tareas con `format="json"`.
- [ ] **CA-08** (`lint-markdown.ps1`, `map-docs`, `audit-docs.py`): `doc/00-governance/LLM_GOVERNANCE.md`, `README.md`, `MANUAL_aecb_llm.md` y postmortem `#137` completos y en verde.
- [ ] **CA-09** (`pytest`, `sync_harness.py --check`, `audit_plugin_parity.py`, `consumer_refs.py`): cero hits de proyectos consumidores, espejo en `IN_SYNC` y toda la suite en verde.

## 7. Paridad antigravity ↔ claude

- **Módulos espejados vía [`sync_harness.py`](../../../scripts/py/sync_harness.py)**: `local_model.py`, `local_model_mcp.py`, `local_model_ops.py`, `local_model_only.py`, `local_private_guard.py`, `local_model_telemetry.py` (nuevo), `aecb_config.py`.
- **Hooks en paridad**: [`hooks.json`](../../../aecb-agy/hooks.json) y [`claude/hooks/hooks.json`](../../../aecb-cc/hooks/hooks.json) ejecutan los mismos motores (`local_private_guard.py` y respaldo `Stop` en `local_model_telemetry.py`).
- **Asimetrías declaradas**:
  - Registro MCP: automático en `claude/.mcp.json` vs `mcp_config.json` en Antigravity (`register-agy` e instaladores).
  - Avisos `SessionStart`: `session_start_rules.py` inyecta `additionalContext` en Claude Code; Antigravity lo reporta vía `local_model.py status`, `local_status` MCP y `DOC-16`/`DOC-17`.
  - `/model-route` y modo `only`: comando slash exclusivo de `claude`; REPL SDK en Antigravity (`local_model.py only --harness agy`).

## 8. Preguntas abiertas

- Ninguna bloqueante: `P-01`..`P-06` quedaron resueltas y aprobadas en [`REQ_aecb_local_llm_governance_telemetry.md`](REQ_aecb_local_llm_governance_telemetry.md).

## 9. Referencias

- [`REQ_aecb_local_llm_governance_telemetry.md`](REQ_aecb_local_llm_governance_telemetry.md)
- [`DGRM_aecb_local_llm_telemetry_flow.mmd`](../../01-architecture/dgrms/DGRM_aecb_local_llm_telemetry_flow.mmd)
- [`DOCS_aecb_local_llm_governance_telemetry.md`](DOCS_aecb_local_llm_governance_telemetry.md)
- [`REVIEW_aecb_local_llm_governance_telemetry.md`](REVIEW_aecb_local_llm_governance_telemetry.md)
- `scripts/py/local_model.py`
- `scripts/py/local_model_mcp.py`
- `scripts/py/local_model_ops.py`
- `scripts/py/local_private_guard.py`
- [`scripts/py/aecb_config.py`](../../../scripts/py/aecb_config.py)
- [`scripts/py/sync_harness.py`](../../../scripts/py/sync_harness.py)
- [`MANUAL_aecb_llm.md`](../../04-operations/runbooks/MANUAL_aecb_llm.md)
- [`PM_fix_aecb_local_model_env_fallback_20261125_220641.md`](../../05-post-mortems/PM_fix_aecb_local_model_env_fallback_20261125_220641.md)
- [`README.md`](../../../README.md)
