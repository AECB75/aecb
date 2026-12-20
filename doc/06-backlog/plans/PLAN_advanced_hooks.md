# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `advanced_hooks`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `LISTO PARA EJECUCIÓN`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_advanced_hooks.md` (Issue `#254`)

---

## 0. Estado actual

Se parte de un repositorio **100 % Python 3.12+ stdlib** (`0` archivos `.ps1`/`.sh`/`.js`/`.ts` nuevos) con `doctor_claude.py` en `790` líneas (no se modifica para respetar `S104 <= 800`):

- [`aecb-cc/hooks/hooks.json`](../../../aecb-cc/hooks/hooks.json): ya cubre `SessionStart` (`matcher: "startup|clear|compact"`), `PreToolUse`, `PostToolUse`, `Stop`, `PreCompact`, `SessionEnd`, `Notification` y `UserPromptSubmit`. No incluye handler `ConfigChange`, ni marca `"async": true` en efectos secundarios no bloqueantes (`self_improve.py`, `aecb_notify.py`, `live_status.py`).
- [`scripts/py/session_gate.py`](../../../scripts/py/session_gate.py) (`423` L): solo soporta el flujo `Stop` (`--hook --format agy|claude`) y `handoff`. Carece de soporte `--event teammate_idle|task_completed` para Agent Teams (`CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`).
- [`harnesses.json`](../../../harnesses.json): `asymmetries.agy` declara `PreCompact`, `SessionEnd` y `Notification`, pero no los eventos avanzados exclusivos de Claude Code (`ConfigChange`, `CwdChanged`, `TeammateIdle`, `TaskCompleted`).
- [`scripts/py/audit_plugin_parity.py`](../../../scripts/py/audit_plugin_parity.py): `HOOK_ASYMMETRY_EVENTS` aún no incluye `ConfigChange`.
- [`aecb-cc/hooks/README.md`](../../../aecb-cc/hooks/README.md): no documenta `ConfigChange`, `CwdChanged`/`CLAUDE_ENV_FILE`, ejecución `async`, filtros `if` en `PreToolUse`, ni Agent Teams (`TeammateIdle`/`TaskCompleted`).

## 1. Contexto y objetivos

- **Problema**: Issue `#254` solicita aprovechar eventos y capacidades avanzadas de hooks de Claude Code (`ConfigChange`, `CwdChanged`/`CLAUDE_ENV_FILE`, `async`, filtros `if` en `PreToolUse`, y `TeammateIdle`/`TaskCompleted`) manteniendo paridad declarativa con `aecb-agy`, redacción de secretos y pureza 100 % Python 3.12+ stdlib.
- **Objetivo**: Añadir `scripts/py/hook_config_change.py` (`<= 220` L, espejado en `MIRRORED_PY_MODULES`), cablear `ConfigChange` y `"async": true` en `aecb-cc/hooks/hooks.json`, extender `session_gate.py` con `--event teammate_idle|task_completed`, crear plantilla opcional `aecb-cc/hooks/optional-hooks.template.json`, actualizar `harnesses.json`, `audit_plugin_parity.py` y `aecb-cc/hooks/README.md`, y cubrir con tests unitarios y gates en verde.
- **Alcance**: `scripts/py/hook_config_change.py`, `scripts/py/session_gate.py`, `scripts/py/sync_harness.py`, `scripts/py/audit_plugin_parity.py`, `aecb-cc/hooks/hooks.json`, `aecb-cc/hooks/optional-hooks.template.json`, `aecb-cc/hooks/README.md`, `harnesses.json`, `scripts/py/tests/test_hook_config_change.py`, `scripts/py/tests/test_session_gate.py`, `scripts/py/tests/test_hook_parity.py`.
- **Fuera de alcance**: Modificar `aecb-cc/scripts/py/doctor_claude.py` (`790` L); añadir `CwdChanged`/`TeammateIdle`/`TaskCompleted` activos por defecto en `hooks.json` (se entregan como plantilla opcional); cambios en `aecb-agy/hooks.json`.

## 2. Diseño

```mermaid
flowchart LR
    CC["Claude Code"] -->|"ConfigChange"| HCC["scripts/py/hook_config_change.py"]
    HCC -->|"instinct_manager.redact_secrets"| JSONL[".agents/config-changes.jsonl"]
    CC -->|"CwdChanged (opcional)"| HCC
    HCC -->|"shlex.quote + allowlist"| ENV["$CLAUDE_ENV_FILE"]
    CC -->|"TeammateIdle / TaskCompleted (opcional)"| SG["scripts/py/session_gate.py"]
    SG -->|"exit 2 + stderr/JSON"| CC
    CC -->|"Stop / SessionStart / Notification (async: true)"| ASYNC["self_improve / aecb_notify / live_status"]
```

- **Seguridad `ConfigChange` / `CwdChanged`**:
  - Solo registra cambios cuya ruta coincida con `.claude/settings*` o `skills/` (o `source` en fuentes rastreadas).
  - Redacta todos los campos textuales con `instinct_manager.redact_secrets` antes de escribir en `.agents/config-changes.jsonl` bajo `file_lock`.
  - Para `CwdChanged`, valida el nombre de variable (`^[A-Za-z_][A-Za-z0-9_]*$`), rechaza `\x00`/`\r`/`\n`, y escapa los valores exclusivamente con `shlex.quote` (cero `eval`, cero `shell=True`, cero `os.system`).
- **Hooks `async` y filtros `if`**:
  - Marca `"async": true` en `self_improve.py --capture-stop`, `aecb_notify.py` y `live_status.py` (efectos secundarios no bloqueantes), manteniendo `session_gate.py`, `backlog.py` y `hook_pretool.py` síncronos.
  - Documenta los filtros `if` de `PreToolUse` en `aecb-cc/hooks/README.md` explicando por qué `aecb-cc` mantiene el despachador unificado fail-closed por defecto.
- **Agent Teams en `session_gate.py`**:
  - Nuevo flag `--event stop|teammate_idle|task_completed` (por defecto `stop`, 100 % retrocompatible).
  - En `teammate_idle` y `task_completed`, devuelve `exit 2` con feedback claro a stderr (y JSON opcional si se pasa `--json`) cuando falla `stop_check_cmd`, `feature_list.json` es inválido, el `task_id` sigue pendiente o existen criterios pendientes con modo estricto / `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`.

## 3. Pasos (TDD)

- [x] **RED**: Inspeccionar contratos y tests existentes (`hooks.json`, `session_gate.py`, `test_session_gate.py`, `test_hook_parity.py`, `harnesses.json`, `sync_harness.py`, `audit_plugin_parity.py`).
- [x] **GREEN**: Implementar `hook_config_change.py`, extender `session_gate.py`, actualizar `hooks.json`, `optional-hooks.template.json`, `README.md`, `harnesses.json`, `sync_harness.py`, `audit_plugin_parity.py` y tests.
- [x] **REFACTOR**: Ejecutar `sync_harness.py --repo-root .` y verificar SonarQube Rating A (`S104 <= 800`, `hook_config_change.py <= 220` L, `S3776 <= 15`, `S107 <= 7`, `S1192 = 0`, `S108 = 0`).
- [x] **VERIFY**: Ejecutar `pytest`, `language_purity.py`, `markdown_lint.py`, `sonar_audit.py`, `prompt_audit.py --check`, `harness_audit.py --check`, `map_docs.py`, `consumer_refs.py`, `doc_templates.py check`, `sync_harness.py --check`, `audit_plugin_parity.py` y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Reutiliza `instinct_manager.redact_secrets`, `file_lock` y `session_gate.py` sin añadir dependencias ni engordar `doctor_claude.py` | `F-01` |
| **Debilidades** | Los eventos `ConfigChange`, `CwdChanged`, `TeammateIdle` y `TaskCompleted` son exclusivos de Claude Code y requieren asimetría declarada | `D-01` |
| **Oportunidades** | La ejecución `async: true` reduce latencia en `Stop`, `SessionStart` y `Notification` sin debilitar las guardas síncronas | `O-01` |
| **Amenazas** | Posible inyección shell al escribir `$CLAUDE_ENV_FILE` o fuga de secretos en logs de configuración; mitigado con `shlex.quote`, rechazo de saltos de línea y `redact_secrets` | `A-01` |

- **Veredicto**: `GO`

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Crear `scripts/py/hook_config_change.py` (`<= 220` L) espejado en `MIRRORED_PY_MODULES` | Añadir lógica de auditoría a `hook_post_write.py` | Un módulo pequeño cohesivo | Ninguno |
| Activar `ConfigChange` en `hooks.json` y ofrecer `CwdChanged`/`TeammateIdle`/`TaskCompleted` en `optional-hooks.template.json` | Activar hooks experimentales de Agent Teams para todos los usuarios | Plantilla opt-in sin ruido en sesiones normales | Ninguno |
| Mantener `PreToolUse` sin filtro `if` restrictivo por defecto | Restringir `hook_pretool.py` a comandos concretos en el plugin base | Máxima cobertura fail-closed de las 6 guardas | Arranque Python por llamada tool |

## 6. Riesgos y rollback

- **Riesgo**: Desalineación en `test_hook_parity.py` al añadir `ConfigChange` a `aecb-cc/hooks/hooks.json`. **Mitigación**: declarar `ConfigChange` en `HOOK_ASYMMETRY_EVENTS` de `audit_plugin_parity.py` y en `harnesses.json`.
- **Riesgo**: Fuga de secretos o inyección shell en `hook_config_change.py`. **Mitigación**: tests unitarios dedicados con tokens sintéticos y payloads maliciosos (`$(id)`, `\n`, `; rm`).
- **Rollback**: `git revert <sha-del-squash>` seguido de `python3 scripts/py/sync_harness.py --repo-root .`.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [x] **CA-01**: Handler `ConfigChange` en `aecb-cc/hooks/hooks.json` respaldado por `scripts/py/hook_config_change.py` (`<= 220` L, espejado en `MIRRORED_PY_MODULES`) que registra cambios en `.claude/settings*` o `skills/` en `.agents/config-changes.jsonl` con `instinct_manager.redact_secrets`, y soporte seguro/opcional `CwdChanged` (`CLAUDE_ENV_FILE`) sin inyección shell.
- [x] **CA-02**: `aecb-cc/hooks/README.md` documenta hooks `async`, filtros `if` en `PreToolUse`, `ConfigChange`, `CwdChanged`/`CLAUDE_ENV_FILE` y Agent Teams; `aecb-cc/hooks/hooks.json` activa `"async": true` en efectos secundarios no bloqueantes sin romper tests existentes.
- [x] **CA-03**: `scripts/py/session_gate.py` soporta `--event teammate_idle|task_completed` (`exit 2` con feedback claro a stderr/JSON cuando la tarea/gate falla y `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1` o en CLI) más plantilla opcional `aecb-cc/hooks/optional-hooks.template.json`.
- [x] **CA-04**: Tests unitarios (`test_hook_config_change.py`, `test_session_gate.py`, `test_hook_parity.py`) y `harnesses.json` actualizado con asimetrías de Antigravity para `ConfigChange`, `CwdChanged`, `TeammateIdle` y `TaskCompleted`.

## 8. Paridad aecb-agy ↔ aecb-cc

Los motores (`scripts/py/hook_config_change.py` y `scripts/py/session_gate.py`) viven en la raíz genérica y se espejan en `aecb-cc/scripts/py/` con `sync_harness.py`. Los eventos `ConfigChange`, `CwdChanged`, `TeammateIdle` y `TaskCompleted` son exclusivos de Claude Code y quedan declarados explícitamente en `harnesses.json` bajo `asymmetries.agy`.

## 9. Preguntas abiertas

- **P-01**: Sin preguntas abiertas bloqueantes para `#254`.

## 10. Referencias

- [`DOCS_advanced_hooks.md`](../../05-changelog/DOCS_advanced_hooks.md)
- [`aecb-cc/hooks/README.md`](../../../aecb-cc/hooks/README.md)
- Issue `#254`
