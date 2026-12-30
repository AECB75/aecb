# Fase 1: Toma de requisitos e impacto — Arquitectura Quarantine-then-Act y bookmarks atómicos

> **ID de Tarea**: `feat/aecb/issue-249`
> **Fecha**: `2026-12-14` | **Autor/Rol**: `Antigravity / arquitecto`
> **Estado**: `APROBADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/REQ_aecb_quarantine_and_bookmarks.md`

---

## 0. Estado actual

Análisis de la línea base (`origin/main @ 5cd2340`, issue [#249](https://github.com/AECB75/aecb/issues/249)):

| Pieza | Dónde | Hoy | Problema |
| :--- | :--- | :--- | :--- |
| Subagentes lectores | [`agents/`](../../../agents/), [`aecb-secdev/agents/`](../../../aecb-secdev/agents/) | Existen revisores de solo lectura (`secdev-appsec-reviewer`, `code-explorer`), sin perfil dedicado de cuarentena con aislamiento explícito (`disallowedTools`) ni contrato de salida `untrusted`. | El triaje de issues, comentarios, feeds y logs externos puede mezclar lectura no confiable con permisos de escritura/shell o carece de frontera verificada por `workspace_audit.py`. |
| Cursores persistentes | [`drift_gc.py`](../../../scripts/py/drift_gc.py), [`backlog_gh.py`](../../../aecb-factory/scripts/py/backlog_gh.py) | `drift_gc.py` escribe `.agents/gc-report.json` en cada barrido; `backlog gh-sync` reexamina todas las issues en cada ejecución sin cursor persistente. | Sin *bookmarks* atómicos en `.agents/bookmarks.json`, las rutinas recurrentes y flujos de triaje reprocesan elementos ya vistos. |
| Documentación y paridad | [`rules/AGENTS.md`](../../../rules/AGENTS.md), [`secdev-appsec-controls`](../../../aecb-secdev/skills/secdev-appsec-controls/SKILL.md), [`harnesses.json`](../../../harnesses.json) | `rules/AGENTS.md` menciona `untrusted` para `llm_run`, sin formalizar Quarantine-then-Act ni `bookmarks.py`; `harnesses.json` no declara estas capacidades. | Falta guía unificada y declaración explícita de aislamiento y paridad `aecb-agy` ↔ `aecb-cc`. |

## 1. Contexto y objetivos

- **Problema**: Las automatizaciones y tareas de triaje que procesan contenido externo no confiable (issues, comentarios, feeds, logs de terceros) corren riesgo de *prompt injection* si el agente lector conserva permisos de escritura/shell; además, sin cursores persistentes las ejecuciones recurrentes reprocesan elementos ya vistos.
- **Objetivo**: Implantar el patrón **Quarantine-then-Act** con perfiles de subagente lector en cuarentena (`agents/quarantine-reader.md` y `aecb-secdev/agents/secdev-quarantine-reader.md`) y el módulo Python stdlib `scripts/py/bookmarks.py` con persistencia atómica e idempotente en `.agents/bookmarks.json`, con paridad `aecb-agy` ↔ `aecb-cc`.
- **Alcance**:
  - Perfil de subagente lector en cuarentena en `agents/quarantine-reader.md` (sincronizado a `aecb-cc/agents/` e incluido en el perfil `generic` de `aecb-sync.{ps1,sh}`) y `aecb-secdev/agents/secdev-quarantine-reader.md`.
  - Refuerzo en `workspace_audit.py`, `workflow_skeleton.py` y declaración en `harnesses.json` y manifiestos de `aecb-secdev`.
  - Nuevo módulo stdlib `scripts/py/bookmarks.py` (`file_lock` + `write_atomic`, recuperación ante JSON corrupto, concurrencia en hilos/procesos) espejado en `aecb-cc/scripts/py/` vía `sync_harness.py`.
  - Integración idempotente de cursores por fuente en `drift_gc.py` (`drift_gc`) y `backlog_gh.py` / `backlog.py` (`backlog_gh_sync`, soporte `--incremental`), más soporte de fuente `triage`.
  - Documentación en `rules/AGENTS.md`, `aecb-secdev/skills/secdev-appsec-controls/` y suites unitarias `pytest`.
- **Fuera de alcance**:
  - Modificar `AGENTS.md` raíz o ficheros ajenos (`aecb-cc/packs/mods/`, `sync_labels.py`) fuera de `#249`.
  - Servicios externos o de pago (`AECB_BUDGET = 0`).

## 2. Requisitos funcionales

- **RF-01 — Perfil de subagente lector en cuarentena (`CA-01`)**:
  - `agents/quarantine-reader.md` y `aecb-secdev/agents/secdev-quarantine-reader.md` declaran únicamente herramientas de solo lectura (`tools: Read, Grep, Glob`), prohíben explícitamente escritura, edición, shell y red mutadora (`disallowedTools: Write, Edit, MultiEdit, NotebookEdit, Bash, PowerShell, WebFetch, WebSearch`), usan `model: flash` y `effort: low`, y devuelven exclusivamente resúmenes estructurados marcados con `untrusted: true` / `trust_level: "untrusted"`.
  - `workspace_audit.py` valida de forma determinista el bloque `tools:` (sin falsos positivos sobre `disallowedTools:`) y exige lista blanca de solo lectura para cualquier agente `quarantine*`.
- **RF-02 — Módulo `scripts/py/bookmarks.py` (`CA-02`)**:
  - Almacena cursores por fuente (`drift_gc`, `backlog_gh_sync`, `triage` u otra fuente validada) en `.agents/bookmarks.json` usando `file_lock` (con bloqueo intra-proceso + reintentos ante contención NTFS en Windows) y `write_atomic`.
  - Expone API Python (`load_store`, `get_bookmark`, `list_bookmarks`, `advance_bookmark`, `filter_unseen`, `has_seen`, `mark_seen`, `reset_bookmark`, `check_store`) y CLI (`get`, `list`, `advance`, `filter`, `reset`, `check`).
  - Garantiza idempotencia estricta: repetir `advance_bookmark` con el mismo `cursor`, `seen_ids` ya presentes y mismos metadatos devuelve `changed=False` sin reescritura innecesaria.
  - Recuperación segura ante datos corruptos (JSON truncado, UTF-8 inválido, tipos erróneos o entradas malformadas) preservando entradas válidas y sanitizando secretos/caracteres de control.
- **RF-03 — Integración con fuentes (`CA-02`)**:
  - `drift_gc.py` incluye `bookmarks.json` en `AGENT_JSON_NAMES` para detectar corrupción antes de persistir el cursor determinista `drift_gc` en `run_gc()`.
  - `backlog_gh.py` y `backlog.py` persisten el cursor `backlog_gh_sync` en `op_gh_sync` y añaden `--incremental` para omitir issues cuyo estado no ha cambiado respecto al bookmark.
- **RF-04 — Documentación y paridad (`CA-03`, `CA-04`)**:
  - Actualizar `rules/AGENTS.md` (dentro del tope `<= 12 KB` y `SessionStart <= 2048 B`), `aecb-secdev/skills/secdev-appsec-controls/SKILL.md` + guía de referencia, `aecb-secdev/commands/secdev-triage.md`, `harnesses.json` y manifiestos de `aecb-secdev`.

## 3. Requisitos no funcionales

- **Rendimiento**: Operaciones locales de lectura/avance de bookmarks en `< 50 ms`; concurrencia segura entre hilos y subprocesos bajo `file_lock`.
- **Seguridad**: Validación estricta de identificadores `source` (sin path traversal ni caracteres de control), redacción de secretos con `instinct_manager.redact_secrets`, aislamiento estricto sin shell ni escritura en subagentes de cuarentena.
- **Coste**: `0 $` (`100 %` Python 3 stdlib).
- **Calidad**: `sonar_audit.py` Rating A (`<= 400` líneas recomendado, `S3776 <= 15`, `S107 <= 7`, `S1192 = 0`, `S108 = 0`), `sync_harness.py --check` `IN_SYNC`, `prompt_audit.py` `0` hallazgos nuevos y cobertura `>= 80 %`.

## 4. Impacto y retrocompatibilidad

- **Contratos afectados**:
  - Nuevos: `scripts/py/bookmarks.py`, `agents/quarantine-reader.md`, `aecb-secdev/agents/secdev-quarantine-reader.md`, `aecb-secdev/skills/secdev-appsec-controls/references/quarantine-then-act.md`.
  - Extendidos: `drift_gc.py`, `backlog_gh.py`, `backlog.py`, `workspace_audit.py`, `workflow_skeleton.py`, `sync_harness.py`, `aecb-sync.{sh,ps1}`, `harnesses.json`, `rules/AGENTS.md`, `aecb-secdev/skills/secdev-appsec-controls/SKILL.md`, `aecb-secdev/commands/secdev-triage.md`, `aecb-secdev/{plugin.json,.claude-plugin/plugin.json,.claude-plugin/marketplace.json}`.
- **¿Rompe algo?**: **`NO`**. Las firmas existentes de `drift_gc.run_gc` y `backlog_gh.op_gh_sync` mantienen su comportamiento por defecto; `--incremental` es opt-in.
- **Rollback**: `git revert <sha-del-squash>` + `python scripts/py/sync_harness.py` en `< 2` minutos.

<!-- aecb-extensions -->

## 5. Criterios de aceptación

- [x] **CA-01**: Formalizar en `aecb-secdev` y `agents/` un perfil de subagente lector en cuarentena (sin herramientas de escritura ni shell; solo lectura/clasificación devolviendo resúmenes marcados como `untrusted`).
- [x] **CA-02**: Nuevo módulo stdlib `scripts/py/bookmarks.py` con escritura atómica (`file_lock` + `write_atomic`) en `.agents/bookmarks.json` para persistir cursores idempotentes por fuente (`drift_gc`, `backlog gh-sync`, triaje).
- [x] **CA-03**: Documentación de uso en `rules/AGENTS.md` / `secdev-appsec-controls` y tests unitarios cubriendo concurrencia y datos corruptos.
- [x] **CA-04**: `sonar_audit.py` Rating A y `audit_plugin_parity.py` `PASS`.

## 6. Paridad antigravity ↔ claude

| Pieza | `aecb-agy` | `aecb-cc` | Paridad / Asimetría |
| :--- | :--- | :--- | :--- |
| `scripts/py/bookmarks.py` | Fuente en `scripts/py/` (`aecb bookmarks`) | Espejado en `aecb-cc/scripts/py/bookmarks.py` vía `sync_harness.py` | **Paridad 100 %** (sin asimetrías). |
| `agents/quarantine-reader.md` | Instalado por `aecb-sync.{ps1,sh}` (`generic`/`all`) | Espejado en `aecb-cc/agents/quarantine-reader.md` | **Paridad 100 %** con aislamiento declarado en frontmatter y `harnesses.json`. |
| `aecb-secdev/agents/secdev-quarantine-reader.md` | Descubierto por `aecb-secdev/plugin.json` | Descubierto por `aecb-secdev/.claude-plugin/plugin.json` | **Paridad 100 %** en addon autónomo. |

## 7. Preguntas abiertas

- **P-01 (Ubicación del cursor en `bookmarks.py`)**: Por defecto se persiste en `.agents/bookmarks.json` relativo a `repo_root`, consistente con `drift_gc.py` y `pr_steward_ops.py`.

## 8. Referencias

- Issue [#249](https://github.com/AECB75/aecb/issues/249)
- Fuentes: `https://claude.dev/blog/building-effective-agent-automations.md`, `https://code.claude.com/docs/en/routines.md`
- [`scripts/py/file_lock.py`](../../../scripts/py/file_lock.py) | [`scripts/py/drift_gc.py`](../../../scripts/py/drift_gc.py) | [`scripts/py/backlog_gh.py`](../../../aecb-factory/scripts/py/backlog_gh.py)
- [`harnesses.json`](../../../harnesses.json) | [`rules/AGENTS.md`](../../../rules/AGENTS.md)
