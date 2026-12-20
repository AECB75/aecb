# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `refactor/aecb/pure-python-block-3`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_pure_python_block_3.md` (versión `v6.0.0`)

---

## 0. Estado actual

Con el cierre del Bloque 3 (`#270`), el repositorio completo `aecb` queda **100 % en Python 3.12+ stdlib pura** sin archivos ejecutables `.ps1`, `.sh`, `.bat`, `.cmd`, `.js`, `.mjs`, `.cjs` ni `.ts`, y con la guarda automatizada `scripts/py/language_purity.py` integrada en `workspace_audit.py` y `ci_local.py`.

## 1. Contexto y objetivos

- **Problema**: Eliminar los últimos residuos `.js` (skills), `.ts` (`aecb-cc/packs/mods/`), PowerShell (`doctor_agy.py`, `aecb_notify.py`), el booster `MUST` de `AGENTS.md:15` y las referencias documentales obsoletas a wrappers retirados.
- **Objetivo**: Documentar los cambios del Bloque 3, actualizar guías, READMEs, runbooks y skills a los comandos Python unificados y dejar todos los gates de calidad en verde.
- **Alcance**: Notas de versión del Bloque 3, actualización de `AGENTS.md`, `rules/AGENTS.md`, `README.md`, READMEs de addons/harnesses, `doc/STATUS.md`, `doc/CONTEXT.md`, `doc/06-backlog/IDEAS.md`, runbooks en `doc/04-operations/runbooks/`, `templates/github-actions/project-auto-sync.yml` y `skills/`.
- **Fuera de alcance**: Implementación de alineación Dic-2026 (`#271`) e integración del SDK de Antigravity (`#272`).

## 2. Notas de versión (`v6.0.0`)

- **refactor**:
  - Portado 1-a-1 de los `4` scripts `.js` de `skills/` a Python stdlib: `skills/council-multi-model/scripts/review_with_codex.py`, `skills/frontend-design-direction/scripts/check_evidence.py`, `skills/story-lifecycle/scripts/ledger.py` y `skills/terminal-opener/scripts/open_terminal.py`. Actualizados sus `4` `SKILL.md`, eliminados los `.js` y sincronizados los espejos en `aecb-cc/packs/extras/skills/`.
  - Retirada completa de `aecb-cc/packs/mods/` (`.ts`, `package.json`, `tsconfig.json`, `README.md`, `hooks/hooks.json`, `.claude-plugin/plugin.json`), su entrada `aecb-mods` en `aecb-cc/.claude-plugin/marketplace.json`, la excepción en `scripts/py/sync_harness.py`, el paso `mods` TS en `scripts/py/ci_local.py` y la capacidad `ts_mods_ui` en `harnesses.json`. Se preservan en Python los checks de gobernanza `DOC-18` en `mods_check.py` y `doctor_claude.py`.
  - Actualizado `DOC-10`: `MIN_PYTHON = (3, 12, 0)` en `scripts/py/doctor_agy.py` y `aecb-cc/scripts/py/doctor_claude.py`, retirada de `MIN_PWSH` y `SCRIPT_EXTENSIONS = (".py",)` en `doctor_agy.py`.
  - Sustituido el toast inline `powershell.exe` de `scripts/py/aecb_notify.py` por notificación nativa Windows vía `ctypes` (`MessageBoxW`) con fallback stdlib seguro (`P-03`).
  - Añadido `scripts/py/language_purity.py` (`MIRRORED_PY_MODULES`), invocado desde `scripts/py/workspace_audit.py` (manteniendo `<= 800` l.) y `scripts/py/ci_local.py`.
  - Eliminado el booster prescriptivo `'MUST'` en `AGENTS.md:15` (`prompt_audit.py --check` con `0` hallazgos y `HIGH=0`) y actualizadas las referencias documentales activas a `python install.py`, `python scripts/py/aecb.py`, `python scripts/py/aecb_sync.py` y `python scripts/py/markdown_lint.py`.
- **Retrocompatibilidad**: corte limpio inmediato (`P-02`).

## 3. Espina documental

- [x] Sin nuevo ADR requerido: completa el corte aprobado en [`REQ_aecb_pure_python_engine.md`](../06-backlog/plans/REQ_aecb_pure_python_engine.md).
- [x] Diagrama de arquitectura incluido en [`PLAN_pure_python_block_3.md`](../06-backlog/plans/PLAN_pure_python_block_3.md).
- [x] `README.md`, `AGENTS.md`, `rules/AGENTS.md`, `doc/STATUS.md`, runbooks y skills actualizados.
- [x] Tarea `#270` marcada `[x]` y archivada con `scripts/py/archive_todo.py`.
- [x] No aplica postmortem (rama `refactor/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-05**: los `4` scripts `.js` de `skills/` están portados a Python y no queda ningún `.js` en `skills/` ni en `aecb-cc/packs/extras/skills/`.
- [x] **CA-06**: `DOC-10` exige `Python >= 3.12` sin `pwsh` en `doctor_agy.py` y `aecb_notify.py` no invoca `powershell.exe`.
- [x] **CA-07**: `language_purity.py` devuelve `0` en el repositorio limpio y `1` ante extensiones prohibidas o hooks no-Python.
- [x] **CA-08**: todos los gates de calidad, paridad y `ci_local.py run --fast` pasan con código `0`.

## 5. Paridad antigravity ↔ claude

`language_purity.py` está incluido en `MIRRORED_PY_MODULES` (`aecb-cc/scripts/py/language_purity.py`) y los `4` scripts de `skills/` se espejan en `aecb-cc/packs/extras/skills/`. Se elimina `ts_mods_ui` de `harnesses.json` para reflejar paridad 100 % sin `.ts`.

## 6. Preguntas abiertas

- **P-01**: Sin preguntas abiertas; el siguiente paso natural de la épica es `#271` (alineación Dic-2026 Antigravity v2.42 / Claude v2.1.353). Por defecto: `cerrar Bloque 3`.

## 7. Referencias

- [`REQ_aecb_pure_python_engine.md`](../06-backlog/plans/REQ_aecb_pure_python_engine.md)
- [`PLAN_pure_python_block_3.md`](../06-backlog/plans/PLAN_pure_python_block_3.md)
- Issue `#270`
