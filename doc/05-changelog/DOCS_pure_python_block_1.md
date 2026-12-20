# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `refactor/aecb/pure-python-block-1`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_pure_python_block_1.md` (versión `v6.0.0`)

---

## 0. Estado actual

Tras el Bloque 1 (`#268`), los 6 wrappers reemplazados (`install.ps1`, `install.sh`, `scripts/ps1/aecb-sync.ps1`, `scripts/sh/aecb-sync.sh`, `scripts/ps1/aecb.ps1`, `scripts/sh/aecb.sh`) quedan retirados en favor de Python 3.12 stdlib. La actualización exhaustiva de runbooks y READMEs corresponde al Bloque 3 (`#270`), pero en este PR se ajustan los enlaces Markdown relativos que quedarían rotos en `map_docs.py`.

## 1. Contexto y objetivos

- **Problema**: Eliminar la dependencia de Bash/PowerShell para perfiles, sincronización, instalación y despacho CLI.
- **Objetivo**: Documentar el corte limpio del Bloque 1 y mantener `map_docs.py` con `0` enlaces rotos.
- **Alcance**: Este documento de release notes y los enlaces históricos a los 6 scripts eliminados.
- **Fuera de alcance**: Limpieza documental transversal de `README.md`, `rules/AGENTS.md` y runbooks (asignada a `#270`).

## 2. Notas de versión (`v6.0.0`)

- **refactor**:
  - `.python-version` (`3.12`) y `pyproject.toml` (`requires-python = ">=3.12"`, `dependencies = []`, entrypoint `aecb = "aecb:main"`).
  - `scripts/py/stack_profiles.py`: catálogo declarativo único para `generic`, `network-infra`, `java-spring`, `angular`, `go` y `python` con validación contra `skills/` y `agents/`.
  - `scripts/py/aecb_sync.py`: sincronizador CLI unificado con soporte `--phase`, `--dest`, `--repo`, `--auto`, `--hard`, `--force`, `--dry-run`, `--clean` y `status`, control de presupuesto `AECB_BUDGET=0` / `paid_allowed()` y sustitución de `${AECB_PLUGIN_ROOT}` en `hooks.json`.
  - `install.py`: instalador raíz único para `aecb-agy`, `aecb-cc`, `aecb-llm` y `aecb-secdev`, preservando `.claude/settings.json` y `REVIEW.md` existentes, limpiando `__pycache__`/`tests` y registrando el marketplace cuando `claude` está en `PATH`.
  - `scripts/py/aecb.py`: lanzador CLI multiplataforma (`help` y `<comando> [args]`) con resolución en `scripts/py/` y `aecb-cc/scripts/py/` y propagación exacta de exit codes (`0`, `1`, `2`).
  - `sync_harness.py`, `doctor_agy.py`, `repo_profiles.py` y `stack_detect.py` refactorizados para consumir `stack_profiles.py` sin parseo regex de `aecb-sync.sh`.
- **Retrocompatibilidad**: corte limpio inmediato (`P-02`). Las invocaciones pasan de `install.{ps1,sh}` / `scripts/{ps1,sh}/aecb-sync.*` / `scripts/{ps1,sh}/aecb.*` a `python3 install.py` / `python3 scripts/py/aecb_sync.py` / `python3 scripts/py/aecb.py`.

## 3. Espina documental

- [x] Sin nuevo ADR requerido: implementa el corte ya aprobado en [`REQ_aecb_pure_python_engine.md`](../06-backlog/plans/REQ_aecb_pure_python_engine.md).
- [x] Enlaces relativos a los 6 scripts retirados convertidos a texto histórico en los documentos afectados para mantener `map_docs.py` en `0` enlaces rotos.
- [x] Diagrama de flujo incluido en [`PLAN_pure_python_block_1.md`](../06-backlog/plans/PLAN_pure_python_block_1.md).
- [x] Tarea `#268` marcada `[x]` y archivada con `scripts/py/archive_todo.py`.
- [x] No aplica postmortem (rama `refactor/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: ningún enlace Markdown relativo apunta a los 6 scripts retirados (`map_docs.py` con `0` enlaces rotos).

## 5. Paridad antigravity ↔ claude

`stack_profiles.py`, `aecb_sync.py` y `aecb.py` están incluidos en `MIRRORED_PY_MODULES` y espejados en `aecb-cc/scripts/py/`.

## 6. Preguntas abiertas

- **P-01**: La limpieza completa de menciones de texto plano en runbooks y `README.md` se realizará en `#270`. Por defecto: `Bloque 3`.

## 7. Referencias

- [`REQ_aecb_pure_python_engine.md`](../06-backlog/plans/REQ_aecb_pure_python_engine.md)
- [`PLAN_pure_python_block_1.md`](../06-backlog/plans/PLAN_pure_python_block_1.md)
- Issue `#268`
