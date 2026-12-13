# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `feat/aecb/claude-best-practices-deterministic`
> **Fecha**: `2026-12-13` | **Autor/Rol**: `Antigravity / arquitecto`
> **Estado**: `COMPLETADO (BLOQUES A-C)`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_aecb_claude_best_practices_unhobbling_mods.md` (requisitos en [`REQ_aecb_claude_best_practices_unhobbling_mods.md`](REQ_aecb_claude_best_practices_unhobbling_mods.md))

---

## 0. Estado actual

- **Se reutiliza**:
  - [`rules/AGENTS.md`](../../../rules/AGENTS.md) y [`aecb-cc/scripts/hooks/session_start_rules.py`](../../../aecb-cc/scripts/hooks/session_start_rules.py): reglas globales Tier 1 e inyección condensada `<= 2048` bytes en `SessionStart`.
  - [`scripts/py/doctor_core.py`](../../../scripts/py/doctor_core.py), [`scripts/py/doctor_checks.py`](../../../scripts/py/doctor_checks.py), [`scripts/py/workspace_audit.py`](../../../scripts/py/workspace_audit.py) y [`scripts/py/optimize_catalog_tokens.py`](../../../scripts/py/optimize_catalog_tokens.py): catálogo `DOC-01..DOC-18` + `DOC-20` (`DOC-19` retirado en `#236`), presupuesto de tokens/frontmatter y auditoría SonarQube (`S104 <= 800` líneas)/seguridad.
  - [`scripts/py/session_gate.py`](../../../scripts/py/session_gate.py) y [`scripts/py/file_lock.py`](../../../scripts/py/file_lock.py): compuerta `Stop` y escritura atómica con bloqueo de archivo (`file_lock` + `write_atomic`).
  - [`scripts/py/hook_pretool.py`](../../../scripts/py/hook_pretool.py): despachador único `PreToolUse` con 6 guardas (`safety`, `supply`, `worktree`, `private`, `manifest`, `mode`) y normalización `force_ask` (`#225`).
  - [`scripts/py/sync_harness.py`](../../../scripts/py/sync_harness.py), [`install.sh`](../../../install.sh) e [`install.ps1`](../../../install.ps1): espejado `aecb-cc/` (y addons `aecb-llm/` / `aecb-secdev/`) y copia de `aecb-cc/project-template/`.
- **Implementado en Bloques A y B (PR 1 + PR 2)**:
  - `RF-01`..`RF-04` (Bloque A, PR 1): reglas scoped `paths:`, `disable-model-invocation: true`, `Stop` `exit 2` + cap, `--fail-closed-guards all`, `onFailure: "block"` y plantilla `.claude/settings.json`.
  - `RF-05` (Bloque B, PR 2): [`prompt_audit.py`](../../../scripts/py/prompt_audit.py) con 5 familias y exenciones sintácticas conectado a [`workspace_audit.py`](../../../scripts/py/workspace_audit.py) y [`doctor_core.py`](../../../scripts/py/doctor_core.py).
  - `RF-06` (Bloque B, PR 2): [`harness_audit.py`](../../../scripts/py/harness_audit.py), consolidación inmediata `P-04` de 4 pares solapados (`continuous-agent-loop`, `security-review`, `workspace-health-audit`, `prompt-optimizer`), alineación de `aecb-doctor.md` (`DOC-01..DOC-18, DOC-20`), poda de boosters/referencias rotas y calibración `effort:` en `agents/*.md`.
  - `RF-07` (Bloque B, PR 2): clave `autonomous_loop` en [`aecb_config.py`](../../../scripts/py/aecb_config.py), reloj monotónico transcurrido/restante en [`autonomous_loop.py`](../../../scripts/py/autonomous_loop.py) y umbral `60 %` (`120_000`) en [`session_token_monitor.py`](../../../scripts/py/session_token_monitor.py) + [`live_status_collect.py`](../../../scripts/py/live_status_collect.py).
  - `RF-08` (Bloque B, PR 2): registro estructurado `.agents/env-issues.jsonl` en [`env_issue_report.py`](../../../scripts/py/env_issue_report.py) con bloqueo atómico, redacción de secretos y tope `<= 1024` bytes.

## 1. Contexto y objetivos

- **Problema**: [`REQ_aecb_claude_best_practices_unhobbling_mods.md`](REQ_aecb_claude_best_practices_unhobbling_mods.md) detecta ruido en instrucciones globales, boosters prescriptivos y enlaces rotos, solapamiento de 4 pares de skills, ausencia de reloj en loops desatendidos, umbral prematuro `45k` en `session_token_monitor.py` y falta de canal estructurado `.agents/env-issues.jsonl`.
- **Objetivo**: Completar **Bloque A (PR 1)** y **Bloque B (PR 2 — Auditorías `prompt_audit` / `harness_audit`, poda unhobbling, consolidación `P-04`, reloj en loops, umbral `60 %` y `env_issue_report.py`)** con Python 3 stdlib pura, presupuesto `0 $`, SonarQube Rating A (`S104 <= 800` líneas) y paridad `aecb-agy` ↔ `aecb-cc`.
- **Alcance**:
  - Bloque A (`RF-01`..`RF-04`, `CA-01`..`CA-03`) en `main` y Bloque B (`RF-05`..`RF-08`, `CA-04`..`CA-07`) en rama `feat/aecb/claude-unhobbling-audits-signals`.
  - Pruebas TDD en [`test_prompt_audit.py`](../../../scripts/py/tests/test_prompt_audit.py), [`test_harness_audit.py`](../../../scripts/py/tests/test_harness_audit.py), [`test_env_issue_report.py`](../../../scripts/py/tests/test_env_issue_report.py), [`test_autonomous_loop.py`](../../../scripts/py/tests/test_autonomous_loop.py) y [`test_session_token_monitor.py`](../../../scripts/py/tests/test_session_token_monitor.py).
- **Fuera de alcance**:
  - Bloques C (`aecb-cc/packs/mods/`, `aecb-mods@aecb` TypeScript) y D (`audit_eval.py`, registro final `harnesses.json`), pendientes en PRs secuenciales independientes.

## 2. Diseño

### Flujo determinista de Bloque A (Reglas, Invocación y Hooks Fail-Closed)

```mermaid
flowchart LR
    Start["SessionStart"] --> Rules["rules/AGENTS.md limpio + paths: en .claude/rules"]
    Rules --> Catalog["optimize_catalog_tokens + workspace_audit"]
    Catalog -->|"disable-model-invocation: true"| Eager["Excluido de eager_customization_tokens"]
    Tool["PreToolUse"] --> Dispatch["hook_pretool.py --fail-closed-guards all"]
    Dispatch -->|"Excepción en 6 guardas o onFailure block"| Deny["DENY determinista"]
    Stop["Stop hook"] --> Gate["session_gate.py --format claude"]
    Gate -->|"strict block y count < cap"| Exit2["exit 2 + stderr + .stop_block_count++"]
    Gate -->|"stop_hook_active y count >= cap"| Warn["exit 0 + stderr (warn)"]
    Gate -->|"allow"| Reset["reset .stop_block_count = 0 + exit 0"]
```

Hoja de ruta de los siguientes bloques (PRs 2–4):

- **PR 2 (Bloque B)**: `prompt_audit.py`, `harness_audit.py`, `env_issue_report.py`, fusión inmediata de skills solapadas, alineación `DOC-01..DOC-18, DOC-20` en `aecb-doctor.md` y umbral `60 %` de `ui.context_window_size`.
- **PR 3 (Bloque C)**: paquete opt-in `aecb-cc/packs/mods/` (`aecb-mods@aecb`) con `token-weather`, `blast-radius` y `replay-theater`.
- **PR 4 (Bloque D)**: `audit_eval.py`, capacidades en `harnesses.json`, paridad final y actualización de `/doc` v2.

- **Patrones**:
  - *Fail-closed en seguridad, fail-open en telemetría*: `--fail-closed-guards all` cubre las 6 guardas (`safety`, `supply`, `worktree`, `private`, `manifest`, `mode`) y `onFailure: "block"` protege `PreToolUse` y `Stop` (`session_gate.py`), manteniendo *fail-open* en `live_status.py`, `self_improve.py`, `aecb_notify.py` y `backlog.py`.
  - *Bounded retry cap*: contador atómico `.agents/.stop_block_count` (`file_lock` + `write_atomic`) respetando `CLAUDE_CODE_STOP_HOOK_BLOCK_CAP` (`8` por defecto).
  - *Non-destructive template install*: copia idempotente de `aecb-cc/project-template/.claude/` sin sobrescribir `.claude/settings.json` existente.
  - *Modularización `S104 <= 800`*: `doctor_core.validate_scoped_rules` delega en `doctor_checks.py` para mantener `doctor_core.py` bajo el umbral `800` líneas de `sonar_audit.py`.
- **Tipado e inmutabilidad**:
  - Uso de `Tuple`, `Sequence`, `Mapping`, constantes inmutables para evitar `S1192` y funciones puras pequeñas (`S3776 <= 15`, `S107 <= 7`) manteniendo retrocompatibilidad en `BudgetReport` y `hook_pretool.decide(...)`.

## 3. Pasos (TDD)

- [x] **RED**: Ampliar [`test_session_gate.py`](../../../scripts/py/tests/test_session_gate.py) y [`test_hook_pretool.py`](../../../scripts/py/tests/test_hook_pretool.py), y crear [`test_best_practices_a.py`](../../../scripts/py/tests/test_best_practices_a.py) cubriendo `CA-01`, `CA-02` y `CA-03` (reglas `paths:`, `disable-model-invocation`, `Stop` exit `2` + cap, fail-closed en las 6 guardas, plantilla `.claude/settings.json` y `DOC-13`).
- [x] **GREEN**: Implementar cambios en [`rules/AGENTS.md`](../../../rules/AGENTS.md), `aecb-cc/project-template/.claude/`, [`doctor_core.py`](../../../scripts/py/doctor_core.py), [`doctor_checks.py`](../../../scripts/py/doctor_checks.py), [`workspace_audit.py`](../../../scripts/py/workspace_audit.py), [`optimize_catalog_tokens.py`](../../../scripts/py/optimize_catalog_tokens.py), `aecb-cc/commands/*.md`, `skills/*/SKILL.md`, [`session_gate.py`](../../../scripts/py/session_gate.py), [`hook_pretool.py`](../../../scripts/py/hook_pretool.py), [`aecb-cc/hooks/hooks.json`](../../../aecb-cc/hooks/hooks.json), [`aecb-agy/hooks.json`](../../../aecb-agy/hooks.json), [`install.sh`](../../../install.sh), [`install.ps1`](../../../install.ps1) y [`doctor_claude.py`](../../../aecb-cc/scripts/py/doctor_claude.py).
- [x] **REFACTOR**: Ejecutar [`sync_harness.py`](../../../scripts/py/sync_harness.py) y auditar tamaño `S104 <= 800` líneas, complejidad `<= 15` (`S3776`), literales `S1192`, `<= 7` params (`S107`) y finitud de `rules/AGENTS.md`/`CLAUDE.md`.
- [x] **VERIFY**: Pasar `pytest`, `doc_templates.py check`, `map_docs.py`, `workspace_audit.py`, `audit_plugin_parity.py`, `sync_harness.py --check` y `ci_local.py run --fast` con salida `0`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Refuerza las garantías deterministas sobre el núcleo stdlib ya existente (`doctor_core.py`, `doctor_checks.py`, `session_gate.py`, `hook_pretool.py`) y mantiene espejo único `aecb-cc/` vía `sync_harness.py`. | `F-01`, `F-02`, `F-03` |
| **Debilidades** | Introduce estado local adicional `.agents/.stop_block_count` y exige mayor disciplina en el frontmatter YAML de `.claude/rules/*.md`. | `D-01`, `D-03` |
| **Oportunidades** | Reduce tokens eager al inicio de sesión al excluir skills manuales (`disable-model-invocation: true`) y segmentar reglas con `paths:`. | `O-02` |
| **Amenazas** | Un error en una guarda bajo `--fail-closed-guards all` bloqueará herramientas hasta subsanarse, y un bucle `Stop` mal acotado bloquearía el cierre; mitigado con mensajes claros en `stderr` y cap `CLAUDE_CODE_STOP_HOOK_BLOCK_CAP`. | `A-01`, `A-02` |

- **Veredicto**: `GO` (entrega en PR 1 dedicado exclusivamente al Bloque A).

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| `P-01`: 4 PRs secuenciales (1 PR por sesión, empezando por Bloque A) | Combinar Bloques A y B en un solo PR | Revisión acotada por bloque y rollback `< 2` min | Requiere 3 sesiones sucesivas para B–D |
| `P-02`: `--fail-closed-guards all` en todas las 6 guardas + `onFailure: "block"` en `PreToolUse` y `Stop` estricto | Fail-closed solo en 4 guardas críticas bajo `enforce` | Cero fallos silenciosos de seguridad en `PreToolUse` | Si falla una guarda auxiliar como `mode`, requiere revisar el error antes de continuar |
| `P-03`: `disable-model-invocation: true` en comandos mutadores Y 6 skills con efectos externos | Aplicarlo solo a `aecb-cc/commands/*.md` | Menor carga base de tokens eager y sin invocación accidental | El usuario debe invocar explícitamente `/pr`, `/prp-commit` o la skill |
| `validate_scoped_rules` delegada en `doctor_checks.py` | Añadir 160+ líneas directamente a `doctor_core.py` | Cumple holgadamente `S104 <= 800` líneas | Requiere mantener sincronizado `doctor_checks.py` junto a `doctor_core.py` |
| `BudgetReport` con `eager_skills_desc_chars` opcional | Cambiar la firma de `audit_skills()` | Retrocompatibilidad 100 % con tests existentes | Requiere mantener actualizado el cálculo en `audit_target_budget` |

## 6. Riesgos y rollback

- **Riesgo — Regresión en tests existentes de `hook_pretool` o `session_gate`**: `test_dispatcher_is_fail_open_per_guard` espera comportamiento *fail-open* cuando no se especifica `--fail-closed-guards`. **Mitigación**: mantener `fail_closed_guards=()` por defecto en `decide(...)` y activar `all` desde los `hooks.json` y CLI.
- **Riesgo — Sobrescribir configuración de usuario en `install.sh` / `install.ps1`**: copiar `.claude/` con `-rf` destruiría `.claude/settings.json` personalizado. **Mitigación**: preservar `.claude/settings.json` si ya existe en el destino.
- **Riesgo — Paridad entre `hooks.json` y `test_sync_harness.py`**: alterar la subcadena `"scripts/py/hook_pretool.py\" --format ..."` rompería la aserción de paridad. **Mitigación**: añadir `--fail-closed-guards all` al final de la línea de comando.
- **Rollback**: `git revert <sha-del-merge>` + `python scripts/py/sync_harness.py --repo-root .` en `< 2` minutos.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [x] **CA-01 (Reglas `paths:` y plantilla `.claude/settings.json`)**: `rules/AGENTS.md` limpio `<= 12 KB`, `SessionStart` index `<= 2048` bytes, `aecb-cc/project-template/CLAUDE.md` `< 200` líneas con `@AGENTS.md`, `validate_scoped_rules` detecta YAML malformado/listas vacías y acepta globs válidos, `aecb-cc/project-template/.claude/settings.json` deniega `.env`/`.env.local`/`secrets/**`, e `install.sh`/`install.ps1` preservan `.claude/settings.json` existente.
- [x] **CA-02 (`disable-model-invocation: true` y presupuesto eager)**: comandos slash mutadores/publicadores en `aecb-cc/commands/*.md` y las 6 skills con efectos externos declaran `disable-model-invocation: true`, y `optimize_catalog_tokens.py` + `workspace_audit.py` validan `description <= 140` en todas excluyéndolas de `eager_customization_tokens`.
- [x] **CA-03 (`Stop` exit `2`, cap `8`, `onFailure: "block"` y fail-closed en 6 guardas)**: `session_gate.py --hook --format claude` devuelve `2` + `stderr` hasta `CLAUDE_CODE_STOP_HOOK_BLOCK_CAP` (`8` por defecto, configurable, fallback `8` ante inválido) con contador atómico `.agents/.stop_block_count` y reset a `0` al permitir; `--format agy` conserva JSON + `exit 0`; `hook_pretool.py --fail-closed-guards all` devuelve `DENY` ante excepción en cualquiera de las 6 guardas; `aecb-cc/hooks/hooks.json` declara `onFailure: "block"` en `PreToolUse` y `Stop` (`session_gate.py`).
- [x] **CA-04 (`prompt_audit.py` y limpieza del repo)**: [`prompt_audit.py`](../../../scripts/py/prompt_audit.py) (`<= 380` líneas, stdlib pura, SonarQube A) detecta las 5 familias de defectos sin falsos positivos en cabeceras/etiquetas de severidad ni ejemplos `PASS`/`FAIL`, queda conectado en [`workspace_audit.py`](../../../scripts/py/workspace_audit.py) y [`doctor_core.py`](../../../scripts/py/doctor_core.py) (`DOC-14`), y `prompt_audit.py --check` sale `0` sobre el repo limpio (`test_prompt_audit.py`).
- [x] **CA-05 (`harness_audit.py` y consolidación `P-04`)**: [`harness_audit.py`](../../../scripts/py/harness_audit.py) (`<= 350` líneas, stdlib pura, SonarQube A) audita hooks críticos, presupuestos `< 80_000`, señales de reloj en `autonomous_loop.py`, pares solapados, `effort:` en `agents/*.md` e incidencias `.agents/env-issues.jsonl`; se consolidan los 4 pares (`continuous-agent-loop`, `security-review`, `workspace-health-audit`, `prompt-optimizer`) eliminando duplicados sin enlaces rotos (`map_docs.py` `0`), y `harness_audit.py --check` sale `0` (`test_harness_audit.py`).
- [x] **CA-06 (Señales de tiempo en `autonomous_loop.py` y umbral `60 %` en `session_token_monitor.py`)**: [`aecb_config.py`](../../../scripts/py/aecb_config.py) registra `autonomous_loop` en `PROJECT_KEYS`/`ENV_KEYS`; [`autonomous_loop.py`](../../../scripts/py/autonomous_loop.py) inyecta `{elapsed_s}`, `{remaining_s}`, `{remaining_min}`, `{iter}`, `{max_iters}` y `AECB_LOOP_*` por iteración con valores por defecto desde `.governance/aecb.json`; [`session_token_monitor.py`](../../../scripts/py/session_token_monitor.py) (`resolve_threshold`) y [`live_status_collect.py`](../../../scripts/py/live_status_collect.py) calibran `DEFAULT_THRESHOLD = 120_000` (`60 %` de `200_000`) con fallback seguro y respeto a `--threshold` (`test_autonomous_loop.py`, `test_session_token_monitor.py`).
- [x] **CA-07 (`env_issue_report.py` y registro `.agents/env-issues.jsonl`)**: [`env_issue_report.py`](../../../scripts/py/env_issue_report.py) (`<= 240` líneas, stdlib pura, SonarQube A) expone `report|list|clear` y `record_issue`/`load_issues`/`clear_issues`, valida las 5 categorías y rechaza categoría inválida o resumen vacío con `exit 1` sin corromper el log, redacta secretos/PII, usa `file_lock` + `write_atomic` y acota entradas `<= 1024` bytes integrado con `harness_audit.py` (`test_env_issue_report.py`).
- [x] **CA-08 (Bloque C — Mods TS opt-in y fail-closed)**: paquete opt-in `aecb-cc/packs/mods/` (`aecb-mods@aecb`, registrado en `marketplace.json`) con `token-weather`, `blast-radius` (`.catch()` *fail-closed* devolviendo `{ deny }`, dry-run `<= 2 s`, `<= 50` entradas) y `replay-theater` (`<= 25` ediciones, `/replay`), además de `types.d.ts`, `register.test.ts`, `tsconfig.json`, `package.json` y `README.md` (`test_mods_governance.py`).
- [x] **CA-09 (Bloque C — `SKIP` limpio sin Node/TS ni `claude`)**: [`mods_check.py`](../../../scripts/py/mods_check.py) (espejado en `aecb-cc/scripts/py/`) valida gobernanza estática (`.catch()` *fail-closed*, sin `import()` dinámico, sin sombrear `on`, sin lectura de secretos), queda cableado en [`harness_audit.py`](../../../scripts/py/harness_audit.py), [`ci_local.py`](../../../scripts/py/ci_local.py) (paso `mods`) y [`doctor_claude.py`](../../../aecb-cc/scripts/py/doctor_claude.py) (`DOC-18`: `cc-plugin-sec-default` y `allowManagedModsOnly`), y devuelve `SKIP` limpio con `exit 0` cuando faltan `tsc` o `claude >= v2.1.287`.
- [ ] **CA-10 (Bloque D — Evals y puertas transversales)**: puertas de Bloques A–C (`pytest`, `mods_check.py`, `prompt_audit.py --check`, `harness_audit.py --check`, `doc_templates.py`, `map_docs.py`, `workspace_audit.py`, `audit_plugin_parity.py`, `sync_harness.py --check`, `ci_local.py run --fast`) en verde con salida `0`; `audit_eval.py` y cierre global pendientes del Bloque D.

## 8. Paridad aecb-agy ↔ aecb-cc

- **Espejados vía [`scripts/py/sync_harness.py`](../../../scripts/py/sync_harness.py)**: [`rules/AGENTS.md`](../../../rules/AGENTS.md), [`doctor_core.py`](../../../scripts/py/doctor_core.py), [`doctor_checks.py`](../../../scripts/py/doctor_checks.py), [`workspace_audit.py`](../../../scripts/py/workspace_audit.py), [`session_gate.py`](../../../scripts/py/session_gate.py), [`hook_pretool.py`](../../../scripts/py/hook_pretool.py), [`aecb_config.py`](../../../scripts/py/aecb_config.py) (incl. espejo en [`aecb-llm/`](../../../aecb-llm/plugin.json)), [`autonomous_loop.py`](../../../scripts/py/autonomous_loop.py), [`session_token_monitor.py`](../../../scripts/py/session_token_monitor.py), [`live_status_collect.py`](../../../scripts/py/live_status_collect.py), [`prompt_audit.py`](../../../scripts/py/prompt_audit.py), [`harness_audit.py`](../../../scripts/py/harness_audit.py), [`env_issue_report.py`](../../../scripts/py/env_issue_report.py), los 47 agentes con `effort:` calibrado en `agents/*.md` y las 161 skills consolidadas en `skills/*/SKILL.md` (retiradas `autonomous-loops`, `security-scan`, `workspace-surface-audit` y `rules-distill`, además de las copias huérfanas en `aecb-cc/`).
- **Hooks y diagnóstico en paridad**:
  - `PreToolUse`: `--fail-closed-guards all` al final de todos los handlers `hook_pretool.py` en [`aecb-agy/hooks.json`](../../../aecb-agy/hooks.json) (`timeout: 5`, `--format agy`, matchers ampliados de `#225`) y [`aecb-cc/hooks/hooks.json`](../../../aecb-cc/hooks/hooks.json) (`--format claude`, `"onFailure": "block"`).
  - `Stop`: `session_gate.py` en [`aecb-cc/hooks/hooks.json`](../../../aecb-cc/hooks/hooks.json) usa `"onFailure": "block"`, `exit 2` + `stderr` y cap `CLAUDE_CODE_STOP_HOOK_BLOCK_CAP`; [`aecb-agy/hooks.json`](../../../aecb-agy/hooks.json) mantiene JSON `{"decision": "block"}` + `exit 0`.
  - `Doctor` (`DOC-14` y documentación): [`doctor_agy.py`](../../../scripts/py/doctor_agy.py) y [`doctor_claude.py`](../../../aecb-cc/scripts/py/doctor_claude.py) invocan `core.audit_prompts(ctx.repo_root)`; [`aecb-doctor.md`](../../../aecb-cc/commands/aecb-doctor.md) y [`aecb-doctor/SKILL.md`](../../../aecb-agy/skills/aecb-doctor/SKILL.md) alineados al catálogo `DOC-01..DOC-18, DOC-20`.
- **Asimetrías declaradas**: `.claude/rules/` (`paths:`), `disable-model-invocation: true`, `.claude/settings.json` (`permissions`), `onFailure: "block"` y los comandos slash de [`aecb-cc/commands/`](../../../aecb-cc/commands/prp-commit.md) (incluidos `prp-commit.md` alineado a `rules/AGENTS.md` y `plan.md` sin `/prp-pr`) son propios de Claude Code; Antigravity (`aecb-agy`) usa skills equivalentes (`security-review`, `aecb-doctor`), [`hook_pretool.py`](../../../scripts/py/hook_pretool.py) y [`hook_mode_guard.py`](../../../scripts/py/hook_mode_guard.py).

## 9. Preguntas abiertas

- Todas resueltas en [`REQ_aecb_claude_best_practices_unhobbling_mods.md`](REQ_aecb_claude_best_practices_unhobbling_mods.md) (`P-01`..`P-06`).

## 10. Referencias

- [`REQ_aecb_claude_best_practices_unhobbling_mods.md`](REQ_aecb_claude_best_practices_unhobbling_mods.md)
- [`doc/00-governance/DAFO.md`](../../00-governance/DAFO.md)
- [`doc/00-governance/templates/02_PLAN_ACCION_ARQUITECTURA.md`](../../00-governance/templates/02_PLAN_ACCION_ARQUITECTURA.md)
- [`rules/AGENTS.md`](../../../rules/AGENTS.md)
- [`scripts/py/doctor_core.py`](../../../scripts/py/doctor_core.py) | [`scripts/py/doctor_checks.py`](../../../scripts/py/doctor_checks.py) | [`aecb-cc/scripts/py/doctor_claude.py`](../../../aecb-cc/scripts/py/doctor_claude.py)
- [`scripts/py/workspace_audit.py`](../../../scripts/py/workspace_audit.py) | [`scripts/py/optimize_catalog_tokens.py`](../../../scripts/py/optimize_catalog_tokens.py)
- [`scripts/py/prompt_audit.py`](../../../scripts/py/prompt_audit.py) | [`scripts/py/harness_audit.py`](../../../scripts/py/harness_audit.py) | [`scripts/py/env_issue_report.py`](../../../scripts/py/env_issue_report.py)
- [`scripts/py/autonomous_loop.py`](../../../scripts/py/autonomous_loop.py) | [`scripts/py/session_token_monitor.py`](../../../scripts/py/session_token_monitor.py) | [`scripts/py/aecb_config.py`](../../../scripts/py/aecb_config.py)
- [`scripts/py/session_gate.py`](../../../scripts/py/session_gate.py) | [`scripts/py/hook_pretool.py`](../../../scripts/py/hook_pretool.py)
- [`aecb-cc/hooks/hooks.json`](../../../aecb-cc/hooks/hooks.json) | [`aecb-agy/hooks.json`](../../../aecb-agy/hooks.json)
- [`install.sh`](../../../install.sh) | [`install.ps1`](../../../install.ps1)
