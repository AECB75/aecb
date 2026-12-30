# Fase 2: Plan de Acción y Arquitectura — Split `aecb-factory`, Scraping Oficial, Automejora y Purga Legacy

> **ID de Tarea**: `refactor/aecb/factory-split-docs-scraping-self-improve`
> **Fecha**: `2026-12-30` | **Autor/Rol**: `Antigravity / Arquitecto de Harness`
> **Estado**: `EN_REVISION`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_aecb_factory_split_audit.md`

---

## 0. Estado actual

La Fase 1 (`REQ_aecb_factory_split_audit.md`) completó el inventario AST de importaciones, el scraping oficial de Google/Antigravity, Anthropic/Claude Code y Google Stitch Loop, el análisis empírico determinista del 100 % de las sesiones accesibles (12 Agy, 142 CC, 107 `gemma4`) y la auditoría P0/P1/P2 de legacy y documentación. `origin/main` está en `789ec23` con `0` PRs abiertas.

## 1. Contexto y objetivos

- **Objetivo**: Ejecutar la reestructuración en 6 lotes priorizados sobre `D:\Workspace\projects\aecb-antigravity` (rama `refactor/aecb/factory-split-docs-scraping-self-improve`) sin romper hooks `PreToolUse`/`PostToolUse`/`Stop`, manteniendo pureza Python `3.12+` stdlib, `$0` estricto y Rating A SonarQube, dejando los cambios sin commit/push ni reinstalación local.
- **Estrategia de acoplamiento mínimo**: Mover a `aecb-factory/` las 13 skills, 11 comandos CC, 11 plantillas lifecycle, `WORKFLOW_RULES.md` y los 26 scripts workflow sin imports desde el kernel; conservar en `scripts/py/` los módulos de los que dependen directamente hooks, `doctor_checks`, `workspace_audit`, `aecb_statusline` y `pre-push`, usando `ADDON_MIRRORS` únicamente para `aecb_config.py`, `aecb_private.py` y `file_lock.py`.

## 2. Arquitectura objetivo

```mermaid
flowchart TB
    subgraph Core["Núcleo y Harnesses (aecb-agy / aecb-cc)"]
        RULES["rules/AGENTS.md (esbelto: seguridad, $0, DOC-17, self-improve)"]
        HOOKS["hooks: PreToolUse / PostToolUse / Stop / SessionStart"]
        OPT["doctor · ui · self_improve (+Agy +gemma4) · instincts · harness_audit · prompt_audit"]
        KERN["Kernel compartido mínimo (aecb_config, aecb_private, file_lock, safety, DOC-18)"]
    end

    subgraph Factory["Addon dual aecb-factory/ ($0 stdlib)"]
        FRULES["rules/WORKFLOW_RULES.md (lifecycle, PR, backlog, worktrees, Stitch)"]
        FSKILLS["17 skills (4 factory-* + 13 workflow/stitch/docs)"]
        FCMDS["14 commands CC (3 factory-* + 11 workflow)"]
        FTMPL["templates/ (4 Woodpecker/gates + 11 lifecycle)"]
        FSCRIPTS["scripts/py/ (6 factory_* + 26 workflow + 3 kernel mirror)"]
    end

    RULES -. "puntero opcional" .-> FRULES
    Factory --> KERN
    HOOKS --> KERN
    OPT --> KERN
```

## 3. Lotes priorizados de ejecución

| Lote | Alcance | Ficheros clave | Validación de salida |
| :---: | :--- | :--- | :--- |
| **Lote 0 (Completado primero)** | Fase 1 (`REQ`), Fase 2 (`PLAN`), `DAFO_PLAN`, `ADR-0013` | `doc/06-backlog/plans/*`, `doc/02-adr/ADR_aecb_0013_*.md` | `doc_templates.py check` |
| **Lote 1 — Split estructural `aecb-factory` (Eje 1)** | Mover 13 skills, 11 comandos CC, 26 scripts workflow; publicar 11 plantillas en `aecb-factory/templates/lifecycle/`; crear `aecb-factory/rules/WORKFLOW_RULES.md`; adelgazar `rules/AGENTS.md`; actualizar `harnesses.json`, `install.py`, `sync_harness.py`, `audit_plugin_parity.py`, `stack_profiles.py`, `workflow_skeleton.py`, `doc_templates.py`, `ci_local.py`, `aecb_registry.py`, `skill_router.py` | `aecb-factory/`, `scripts/py/`, `harnesses.json`, `install.py`, `rules/AGENTS.md` | `sync_harness.py` + `audit_plugin_parity.py` + `stack_profiles.py validate` + `workflow_skeleton.py` |
| **Lote 2 — Mejoras oficiales (Eje 2)** | `$schema` en `aecb-agy/plugin.json`; `PreInvocation`/`PostInvocation`, `StopFailure`/`Interrupt`, `mcp_apps`, `sandbox.credentials.preset`, `memory_md_budget` en `harness_audit.py` y `harnesses.json`; `claude_md_bloat` en `prompt_audit.py`; nota `agy conversations` en `doctor_agy.py`; refuerzo free/paid/`untrusted` en `aecb-factory/skills/stitch-loop/SKILL.md` | `aecb-agy/plugin.json`, `scripts/py/harness_audit.py`, `scripts/py/prompt_audit.py`, `scripts/py/doctor_agy.py`, `aecb-factory/skills/stitch-loop/SKILL.md` | `harness_audit.py --check`, `prompt_audit.py --check`, tests nuevos TDD |
| **Lote 3 — Automejora Agy + `gemma4` (Eje 3)** | Añadir `_extract_agy_signals()` y `extract_gemma_log_signals()` + `--ingest-gemma-log` en `self_improve_capture.py` / `self_improve.py` (con `response_tokens`, `tokens_per_s`, tasa `pending`/`partial`/`wrong`, sin datos de consumidor); tests unitarios offline | `scripts/py/self_improve_capture.py`, `scripts/py/self_improve.py`, `scripts/py/tests/test_self_improve*.py` | `pytest` tests self-improve + smoke test `self_improve.py --discover` |
| **Lote 4 — Purga legacy y alineación docs (Eje 4)** | Corregir P0/P1/P2 (`PLUGIN_TREES`, `aecb-doctor`, `live_status_render.py`, `MANUAL_WORKFLOW.md`, `MANUAL_gemini_deep_ops_multimodal.md`, `MANUAL_gemini_prompt_caching.md`, `MANUAL_local_maintenance.md`, `GUIA_ARQUITECTURA_HARNESS_Y_ENTORNO_AGY.md`, `README.md`, `aecb-*/README.md`, `doc/INDEX.md`, `doc/STATUS.md`, `doc/CONTEXT.md`, `doc/02-adr/README.md`, diagramas `.mmd`, `security-surface.json` + `security_md.py write`) | `doc/`, `README.md`, `SECURITY.md`, `.governance/security-surface.json` | `map_docs.py --check-docs-map`, `markdown_lint.py`, `security_md.py check` |
| **Lote 5 — Verificación integral** | Regenerar espejo (`sync_harness.py`), ejecutar tests afectados + suite completa y todos los gates obligatorios; smoke tests de `install.py --dry-run`/`--status`, `aecb_doctor.py` y `self_improve.py` | Todo el worktree | `ci_local.py`, `language_purity.py`, `consumer_refs.py`, `audit_plugin_parity.py`, `map_docs.py`, `sonar_audit.py`, `security_audit.py`, `security_md.py`, `pytest`, `markdown_lint.py` |

## 4. Resumen DAFO

Detalle completo en [`DAFO_PLAN_aecb_factory_split_audit.md`](DAFO_PLAN_aecb_factory_split_audit.md).

- **Fortalezas**: `aecb-factory`, `harnesses.json`, `aecb_registry.py` y `ADDON_MIRRORS` ya existen y evitan inventar infraestructura nueva.
- **Debilidades**: Acoplamiento histórico entre `hooks`/`doctor` y módulos de backlog/worktree/git, que obliga a mantener un núcleo puente mínimo en esta iteración.
- **Oportunidades**: Reducción de tokens siempre cargados (`rules/AGENTS.md` esbelto), autodescubrimiento real en Agy y `gemma4`, y cobertura alineada con las especificaciones oficiales de finales de 2026.
- **Amenazas**: Regresiones en imports de tests o en `audit_plugin_parity.py` durante el movimiento masivo; mitigado con `sync_harness.py`, resolución `_workflow_script()` y batería completa de tests.

## 5. Plan de rollback (< 2 min)

Al mantenerse `workflow.mode=manual` (sin commits ni pushes ni reinstalación local):

1. Descartar cambios no confirmados en el worktree (`git checkout -- .` y limpieza de archivos nuevos tras confirmación humana), o volver a `origin/main` (`git switch main`).
2. Ningún plugin instalado en `~/.gemini/config/plugins/` ni en `~/.claude/` ni `mcp_config.json` ni `AECB_ENV_DIR` es modificado por esta tarea.
3. Tiempo estimado de reversión: **`< 15 s`**.

<!-- aecb-extensions -->

## 6. Criterios de aceptación

- [x] **CA-01**: Los 6 lotes completados en `D:\Workspace\projects\aecb-antigravity` sobre `refactor/aecb/factory-split-docs-scraping-self-improve`.
- [x] **CA-02**: `pytest` (raíz + addons + `skill-comply`: `1877 passed, 0 failed, 3 skipped` tras corregir los 3 últimos fallos y revalidar `38 passed` + `20 passed`); `ci_local.py run --fast` en verde salvo `sast` (herramientas `semgrep`/`bandit` no instaladas en el host bajo modo `enforce`) y `gh_sync` `DEGRADED` (sin red/sesión).
- [x] **CA-03**: `language_purity.py`, `consumer_refs.py`, `audit_plugin_parity.py`, `map_docs.py --check-docs-map`, `sonar_audit.py` (Rating A, `0` violaciones), `security_audit.py`, `security_md.py check`, `optimize_catalog_tokens.py --check`, `harness_audit.py --check`, `prompt_audit.py --check` y `markdown_lint.py` salen con `exit 0`.
- [x] **CA-04**: Smoke tests de `install.py --dry-run`/`--status`, `aecb_doctor.py` (`--list-checks` / `--harness agy --only DOC-01,DOC-03,DOC-05,DOC-14,DOC-21`, con `WARN` esperado en `DOC-14` por ejecutar el plugin instalado previo al split), `self_improve.py --discover --dry-run` y `--ingest-gemma-log --dry-run` salen con `exit 0`.
- [x] **CA-05**: Cero escrituras en `D:\Workspace\projects\aecb`, cero commits/pushes/merges, cero reinstalaciones locales.

## 7. Paridad antigravity ↔ claude

Cambios duales aplicados en paralelo a `aecb-agy`, `aecb-cc` (regenerado con `sync_harness.py`) y `aecb-factory` (manifiestos duales, skills comunes, comandos CC declarando su skill equivalente en Antigravity).

## 8. Preguntas abiertas

- Sin bloqueos abiertos para iniciar los lotes 1–5. La segunda iteración opcional de desacoplo profundo (`backlog.py`/`agent_worktree.py`/`ci_local.py` → `aecb-factory`) queda registrada en `REQ` (`P-01`).

## 9. Referencias

- `doc/06-backlog/plans/REQ_aecb_factory_split_audit.md`
- `doc/06-backlog/plans/DAFO_PLAN_aecb_factory_split_audit.md`
- `doc/02-adr/ADR_aecb_0013_factory_workflow_split_and_harness_refocus.md`
