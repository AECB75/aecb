# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `admin_governance_python`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_admin_governance_python.md` (Issue `#253`)

---

## 0. Estado actual

Esta entrega completa la gobernanza administrativa de plugins/mods de Claude Code y añade equivalentes CLI/statusline **100 % Python 3.12+ stdlib** conforme a la Issue `#253` (`REQ_aecb_pure_python_engine.md`, `P-01`). Se mantiene `0` archivos `.ts` y `aecb-cc/packs/mods/` continúa retirado.

## 1. Contexto y objetivos

- **Problema**: `mods_check.py` solo validaba `allowManagedModsOnly`, `doctor_claude.py` cubría 3 de las 6 claves admin, `harnesses.json` no declaraba la asimetría `admin_plugin_governance` y faltaba una utilidad CLI/statusline Python para sugerencias de siguiente paso y resumen compacto de diff.
- **Objetivo**: Registrar los cambios implementados, el contrato CLI de `next_steps.py` y `mods_check.py --settings`, y la verificación de retrocompatibilidad.
- **Alcance**: Plan [`PLAN_admin_governance_python.md`](../06-backlog/plans/PLAN_admin_governance_python.md) y estas notas de versión.
- **Fuera de alcance**: Hooks avanzados (`#254`) y políticas SARIF/YAML (`#255`).

## 2. Notas de versión (`#253`)

- **feat**:
  - `scripts/py/mods_check.py`: define `ADMIN_POLICY_SCHEMA` y `ADMIN_POLICY_KEYS` para las 6 claves admin (`allowManagedModsOnly`, `allowManagedHooksOnly`, `disableSideloadFlags`, `disableCommandPluginSources`, `pluginRedirects`, `prependPlugins`), añade `validate_admin_settings()` (comprobando tipos `bool`, `dict[str, str]` y `list[str | dict]`), amplía `doctor_mods_notes()` y añade los flags CLI `--settings` y `--claude-home`.
  - `aecb-cc/scripts/py/doctor_claude.py`: amplía `ADMIN_RECOMMENDED_KEYS` a las 6 claves en `DOC-13` (validación estricta de tipos + notas de recomendación no bloqueantes) manteniendo el archivo `<= 800` líneas y conservando la integración de `doctor_mods_notes()` en `DOC-18`.
  - `scripts/py/next_steps.py`: nuevo helper CLI/statusline 100 % Python (`<= 200` L, espejado en `MIRRORED_PY_MODULES` y accesible como `aecb next-steps`) que combina:
    - sugerencias de siguiente paso reutilizando `backlog_ops.op_next` y `skill_router.route_task`, y
    - resumen compacto de diff (`git diff --shortstat` sin `shell=True`) y nivel de riesgo vía `complete_task_pr.classify_pr_risk`.
    - Modos: `next` (por defecto) y `diff`; flags `--repo`, `--task`, `--base`, `--top-n`, `--json`, `--oneline`.
  - `harnesses.json`: declara `asymmetries.agy.admin_plugin_governance` documentando que las 6 claves admin son específicas de Claude Code.
- **Retrocompatibilidad**: `100 % retrocompatible` con repositorios plantilla mínimos (claves ausentes solo producen recomendaciones informativas, nunca errores ni `WARN` espurios) y con las firmas existentes de `doctor_mods_notes(claude_home)` y `run_mods_checks(repo_root)`.

## 3. Espina documental

- [x] Sin ADR nuevo: extensión directa de `REQ_aecb_pure_python_engine.md`.
- [x] Docstrings de `mods_check.py`, `next_steps.py` y `doctor_claude.py` actualizados.
- [x] Diagrama Mermaid incluido en `PLAN_admin_governance_python.md`.
- [x] `TODO.md` y archivo en `doc/06-backlog/done/` actualizados con `archive_todo.py`.
- [x] Postmortem no requerido (rama `feat/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: ningún documento cita scripts, rutas o flujos inexistentes (validado con `map_docs.py` y `consumer_refs.py`).

## 5. Paridad antigravity ↔ claude

`scripts/py/mods_check.py` y `scripts/py/next_steps.py` se espejan en `aecb-cc/scripts/py/` mediante `sync_harness.py`. La especificidad de las 6 claves admin de `settings.json` en Claude Code queda registrada en `harnesses.json` (`asymmetries.agy.admin_plugin_governance`).

## 6. Preguntas abiertas

- **P-01**: Sin preguntas abiertas para `#253`.

## 7. Referencias

- [`PLAN_admin_governance_python.md`](../06-backlog/plans/PLAN_admin_governance_python.md)
- [`REQ_aecb_pure_python_engine.md`](../06-backlog/plans/REQ_aecb_pure_python_engine.md)
