# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `dec2026_hooks_cli_doctor`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `LISTO PARA EJECUCIÓN`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_dec2026_hooks_cli_doctor.md` (requisitos en `REQ_aecb_antigravity_sdk_integration.md`)

---

## 0. Estado actual

Se reutilizan los módulos existentes en Python 3.12+ stdlib pura sin dependencias externas ni scripts `.ps1`/`.sh`/`.js`/`.ts`:

- `scripts/py/session_gate.py`: emite `"block"` en `--format agy` (Antigravity ignora `"block"` y exige `"continue"`), sin evaluar `executionNum`, `continuationActive`, `fullyIdle`, `terminationReason` ni `rootConversationId`.
- `scripts/py/hook_pretool.py`: protege excepciones por guarda dentro de `decide()`, pero carece de envoltura superior `try...except BaseException` *fail-closed* en `main()`.
- `scripts/py/hook_post_write.py`: formatea Markdown *in-process* en `PostToolUse`, sin redacción de secretos con `overwriteResult` para `--format agy`.
- `aecb-agy/hooks.json`: no cubre herramientas MCP (`call_mcp_tool|mcp_.*`) en `PreToolUse` ni invoca `PostToolUse` sobre salidas con posibles secretos (`run_command`, MCP, lectura de ficheros).
- `aecb-cc/hooks/hooks.json`: ya incluye `Bash|PowerShell` en `PreToolUse`; falta test de regresión explícito.
- `scripts/py/harness_audit.py`: `VALID_EFFORT_VALUES` solo admite `low`, `medium` y `high` (faltan `xhigh` y `max`).
- `aecb-llm/scripts/py/aecb_llm_only.py`: vacía `ANTHROPIC_API_KEY` incondicionalmente incluso cuando el usuario configura `token_env` o un proxy que exige `x-api-key` (`Claude Code v2.1.353`).
- `aecb-cc/scripts/py/doctor_claude.py`: no advierte sobre `CLAUDE_CONFIG_DIR` con `~` sin expandir, rutas de sandbox Windows en entornos POSIX ni recomendaciones sobre claves admin (`allowManagedHooksOnly`, `disableCommandPluginSources`, `pluginRedirects`).
- `aecb-cc/project-template/.claude/settings.json`: falta denegación determinista para `.env.*`, `git * --hard*`, `git clean *` y `git checkout -- *`, `autoMode` con `"$defaults"`, y mantiene `permissions.ask` sobre `git push *` bloqueando flujos desatendidos.
- `scripts/py/ci_local.py`: no incluye un paso opcional `plugin_validate` para `agy plugin validate` / `claude plugin validate`.

## 1. Contexto y objetivos

- **Problema**: El análisis de Antigravity `v2.42.0` / CLI `1.6.0` y Claude Code `v2.1.352`–`v2.1.353` (REQ `RF-08`, `RF-04`, `CA-07`, Issue `#271`) detectó un bug real en `Stop` para `aecb-agy`, riesgos *fail-open* ante fallos de arranque en `PreToolUse`, ausencia de redacción `overwriteResult`, falta de niveles `effort` `xhigh`/`max`, incompatibilidad `x-api-key` en proxies Anthropic y comprobaciones pendientes en `doctor_claude.py`, `settings.json` y `ci_local.py`.
- **Objetivo**: Alinear hooks, auditor de harness, conector LLM `only`, `doctor_claude.py`, plantilla `.claude/settings.json` y `ci_local.py` con las especificaciones de diciembre 2026 manteniendo 100 % stdlib Python y paridad entre `aecb-agy` y `aecb-cc`.
- **Alcance**: `scripts/py/session_gate.py`, `scripts/py/hook_pretool.py`, `scripts/py/hook_post_write.py`, `scripts/py/harness_audit.py`, `scripts/py/ci_local.py`, `aecb-cc/scripts/py/doctor_claude.py`, `aecb-llm/scripts/py/aecb_llm_only.py`, `aecb-agy/hooks.json`, `aecb-cc/hooks/hooks.json` (solo verificación y test), `aecb-cc/project-template/.claude/settings.json` y sus tests unitarios.
- **Fuera de alcance**: Integración del adaptador `google-antigravity` SDK (`#272`), `AgentRunner` (`#273`) y `skill_router.py` (`#275`).

## 2. Diseño

```mermaid
flowchart LR
    AgyStop["Antigravity Stop payload"] --> SG["session_gate.py (--format agy)"]
    SG -->|"continue / exit 0"| AgyOut["decision: continue + reason"]
    Pre["PreToolUse"] --> HP["hook_pretool.py (try/except BaseException)"]
    HP -->|"agy: exit 0 deny / claude: exit 2 deny"| GuardOut["Fail-closed"]
    Post["PostToolUse (agy)"] --> PW["hook_post_write.py + redact_secrets"]
    PW --> RedactOut["overwriteResult redactado"]
    CI["ci_local.py"] --> PV["plugin_validate (SKIP limpio sin CLI)"]
```

- **Patrones**: Reutilización de `instinct_manager.redact_secrets` (carga perezosa para evitar acoplar el smoke test mínimo de `doctor_claude.py`), helpers pequeños y puros para mantener `S3776 <= 15`, constantes compartidas (`S1192 = 0`), validación de `rootConversationId` para evitar *path traversal* y degradación limpia (`SKIP`) cuando no existen los CLIs `agy`/`claude`.
- **Tipado e inmutabilidad**: `frozenset` para conjuntos de motivos terminales, valores `effort` y claves admin; anotaciones de tipo completas (`from __future__ import annotations`).

## 3. Pasos (TDD)

- [x] **RED**: Identificar y ampliar las suites unitarias existentes (`test_session_gate.py`, `test_hook_pretool.py`, `test_harness_audit.py`, `test_doctor_claude.py`, `test_aecb_llm_ops.py`, `test_ci_local.py`, `test_best_practices_a.py`, `test_hook_parity.py`).
- [ ] **GREEN**: Implementar los cambios mínimos en los módulos fuente y configuraciones.
- [ ] **REFACTOR**: Sincronizar espejos con `sync_harness.py`, comprobar `sonar_audit.py` Rating A (`S104 <= 800`, `S3776 <= 15`, `S107 <= 7`, `S1192 = 0`, `S108 = 0`).
- [ ] **VERIFY**: Ejecutar `pytest`, `language_purity.py`, `markdown_lint.py`, `sonar_audit.py`, `prompt_audit.py --check`, `harness_audit.py --check`, `map_docs.py`, `consumer_refs.py`, `doc_templates.py check`, `sync_harness.py --check`, `audit_plugin_parity.py` y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Corrige un bug real en `Stop` de Antigravity y endurece `PreToolUse`/`PostToolUse` sin dependencias nuevas ni asimetría de scripts de hook | `F-01` |
| **Debilidades** | Mayor cobertura de `PostToolUse` en `aecb-agy` añade una llamada Python ligera por comando/MCP/lectura (acotada y stdlib pura) | `D-01` |
| **Oportunidades** | Deja la base alineada para el adaptador opcional del Antigravity SDK (`#272`) y `AgentRunner` (`#273`) | `O-01` |
| **Amenazas** | Cambios en `claude_env` o `doctor_claude.py` podrían introducir regresiones en entornos locales sin `token_env` o sin claves admin; se mitiga preservando el comportamiento por defecto | `A-01` |

- **Veredicto**: `GO`

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Integrar `overwriteResult` en `hook_post_write.py` con importación perezosa de `instinct_manager` | Crear `hook_post_redact.py` solo en `aecb-agy` | Un solo motor espejado, ~30 líneas extra | Ninguna asimetría nueva en `audit_plugin_parity.py` |
| Mantener `ANTHROPIC_API_KEY=""` cuando no hay `token_env` ni `AECB_LLM_SEND_API_KEY` | Preservar siempre `ANTHROPIC_API_KEY` del shell | Cero riesgo de fuga de clave cloud hacia Ollama local | Proxies sin `token_env` deben activar `AECB_LLM_SEND_API_KEY=1` |
| Reportar claves admin ausentes como notas/recomendaciones en `DOC-13` (y `WARN` solo si tienen tipo inválido) | Emitir `WARN` incondicional si falta alguna clave admin | Evita falsos positivos en proyectos normales y plantillas | Visibilidad clara en `evidence` de `DOC-13` |
| Subcomando `plugin-validate` en `ci_local.py` | Inline `python -c` en `default_steps` | Legible, testeable y `SKIP` limpio sin CLIs | Ninguno |

## 6. Riesgos y rollback

- **Riesgo**: Falso positivo en `doctor_claude.py` por rutas Windows dentro de textos descriptivos. **Mitigación**: comprobar rutas `[A-Za-z]:\\` y `powershell.exe` / `powershell` en valores string cuando `sys.platform != "win32"`.
- **Riesgo**: Bloqueo infinito en `Stop` de Antigravity. **Mitigación**: salida inmediata en `terminationReason` terminal o `fullyIdle is False`, más tope por `executionNum < cap` (default `8`) y retrocompatibilidad con `stop_hook_active`.
- **Rollback**: `git revert <sha-del-squash>` seguido de `python3 scripts/py/sync_harness.py --repo-root .`.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [ ] **CA-01**: `session_gate.py --format agy` emite `{"decision": "continue", "reason": ...}`, respeta `executionNum`, `continuationActive`, `fullyIdle`, `rootConversationId` y permite parar inmediatamente en `ERROR`, `USER_CANCELED`, `MAX_TOKEN_BUDGET_EXCEEDED` o `fullyIdle is False`.
- [ ] **CA-02**: `hook_pretool.py` captura `BaseException` en `main()` en modo *fail-closed* (`exit 0` + `deny` en `agy`; `exit 2` + `deny` en `claude`); `aecb-cc/hooks/hooks.json` incluye `Bash|PowerShell`; `aecb-agy/hooks.json` incluye `call_mcp_tool|mcp_.*` y `PostToolUse` redacta secretos devolviendo `{"overwriteResult": ...}`.
- [ ] **CA-03**: `VALID_EFFORT_VALUES` en `harness_audit.py` incluye `low`, `medium`, `high`, `xhigh`, `max`.
- [ ] **CA-04**: `aecb_llm_only.py` preserva compatibilidad `x-api-key` con `token_env` / `AECB_LLM_SEND_API_KEY` sin filtrar claves en sesiones Ollama por defecto.
- [ ] **CA-05**: `doctor_claude.py` advierte sobre `CLAUDE_CONFIG_DIR` con `~` sin expandir, rutas sandbox Windows en macOS/Linux y revisa `allowManagedHooksOnly`, `disableCommandPluginSources`, `pluginRedirects`; `aecb-cc/project-template/.claude/settings.json` endurece `permissions.deny`, mantiene `"$defaults"` en `autoMode` y elimina `permissions.ask` sobre `git push`; `ci_local.py` añade `plugin_validate` con `SKIP` limpio.

## 8. Paridad antigravity ↔ claude

Se espejan automáticamente mediante `scripts/py/sync_harness.py` los módulos modificados en `scripts/py/`: `session_gate.py`, `hook_pretool.py`, `hook_post_write.py`, `harness_audit.py` y `ci_local.py`. `aecb-cc/scripts/py/doctor_claude.py` y `aecb-llm/scripts/py/aecb_llm_only.py` son fuentes propias. Asimetría nativa de contrato: `Stop` usa `decision: "continue"` en `aecb-agy` y `exit 2` en `aecb-cc`; `PreToolUse` fail-closed usa `exit 0` + `decision: "deny"` en `aecb-agy` y `exit 2` en `aecb-cc`; `PostToolUse` usa `overwriteResult` en `aecb-agy`.

## 9. Preguntas abiertas

- **P-01**: ¿Incluir `llm.send_api_key` en `aecb_config.py`? Por defecto: no se modifica `aecb_config.py` porque su regex `_SECRET_NAME_RE` (`api[_-]?key`) marcaría la clave booleana como secreto en `env.json`; se soporta `settings.token_env`, el atributo opcional `send_api_key`, el parámetro `send_api_key` de `claude_env()` y la variable `AECB_LLM_SEND_API_KEY`.

## 10. Referencias

- [`REQ_aecb_antigravity_sdk_integration.md`](REQ_aecb_antigravity_sdk_integration.md)
- [`DOCS_dec2026_hooks_cli_doctor.md`](../../05-changelog/DOCS_dec2026_hooks_cli_doctor.md)
- Issue `#271`
