# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `loop_validate_strict`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_loop_validate_strict.md` (Issue `#261`)

---

## 0. Estado actual

Esta entrega incorpora la plantilla [`aecb-cc/project-template/.claude/loop.md`](../../aecb-cc/project-template/.claude/loop.md) preservada por `install.py`, la detección automática de `--strict` para `claude plugin validate` en `scripts/py/ci_local.py` y `scripts/py/mods_check.py` (con fallback sin `--strict` y `SKIP` limpio `exit 0`), la documentación de aislamiento `CLAUDE_CONFIG_DIR` + `--setting-sources user` y `claude plugin configure --values-stdin` en [`MANUAL_aecb_doctor.md`](../04-operations/runbooks/MANUAL_aecb_doctor.md), y la asimetría declarada en [`harnesses.json`](../../harnesses.json) (`100 % Python 3.12+ stdlib`).

## 1. Contexto y objetivos

- **Problema**: Faltaban una plantilla base para `/loop` (preservando personalizaciones del usuario), soporte `--strict` en validación de plugins en CI y documentación operativa para depuración aislada y configuración por `stdin` sin secretos en línea de comandos.
- **Objetivo**: Documentar los cambios funcionales, de seguridad y de paridad entre `aecb-agy` y `aecb-cc` para la Issue `#261`.
- **Alcance**: Plan [`PLAN_loop_validate_strict.md`](../06-backlog/plans/PLAN_loop_validate_strict.md), estas notas de versión, [`MANUAL_aecb_doctor.md`](../04-operations/runbooks/MANUAL_aecb_doctor.md) y [`aecb-cc/README.md`](../../aecb-cc/README.md).
- **Fuera de alcance**: Modificar `workspace_audit.py` o `doctor_claude.py`, o editar espejos de `aecb-cc/` manualmente.

## 2. Notas de versión (`#261`)

- **feat**:
  - `aecb-cc/project-template/.claude/loop.md`: plantilla concisa para `/loop` sin argumentos (respaldo `~/.claude/loop.md`), con rutina segura en sesión, límites de parada/presupuesto, aviso de truncado en `25 000` bytes y comandos Python `aecb.py` / `ci_local.py` sin scripts de shell externos.
  - `install.py`: añade `FILE_LOOP_MD = "loop.md"` a `PRESERVED_TEMPLATE_FILES` para respetar personalizaciones del usuario.
  - `scripts/py/ci_local.py` (espejado en `aecb-cc/scripts/py/`): añade `probe_claude_plugin_validate` y `_validate_single_target` para ejecutar `claude plugin validate <dir> --strict` cuando `--help` anuncia `--strict`, con fallback sin `--strict` y `SKIP` limpio `exit 0` cuando falta el binario o no soporta el subcomando.
  - `scripts/py/mods_check.py` (espejado en `aecb-cc/scripts/py/`): reutiliza `ci_local.probe_claude_plugin_validate` mediante `_claude_plugin_steps` para evitar duplicación y aplicar `--strict` cuando esté disponible.
  - `doc/04-operations/runbooks/MANUAL_aecb_doctor.md`: nueva sección `8` con `claude --safe-mode`, aislamiento `CLAUDE_CONFIG_DIR` + `--setting-sources user` (Bash/Zsh y PowerShell), `claude plugin configure <plugin>@<marketplace> --values-stdin` y referencias a `--strict` y `.claude/loop.md`.
  - `harnesses.json`: declara `asymmetries.agy.loop_and_plugin_validate_strict`.
  - `aecb-cc/README.md`: actualiza la descripción de `project-template/` para enlazar `.claude/loop.md`.
  - Tests: ampliaciones en `test_ci_local.py`, `test_install_py.py` y `test_mods_governance.py`.
- **Retrocompatibilidad**: `100 % retrocompatible` (`SKIP` limpio si `claude` no está instalado o no soporta `plugin validate`; fallback sin `--strict` en versiones anteriores; instalaciones previas conservan su `.claude/loop.md`).

## 3. Espina documental

- [x] Sin ADR nuevo: extensión operativa compatible con la arquitectura de `ci_local.py`, `mods_check.py` y `project-template/`.
- [x] Runbook `MANUAL_aecb_doctor.md` y `aecb-cc/README.md` actualizados.
- [x] Diagrama Mermaid incluido en `PLAN_loop_validate_strict.md`.
- [x] `TODO.md` y archivo en `doc/06-backlog/done/` actualizados con `archive_todo.py`.
- [x] Postmortem no requerido (rama `feat/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: ningún documento cita scripts, rutas o flujos inexistentes (validado con `map_docs.py` y `consumer_refs.py`).

## 5. Paridad aecb-agy ↔ aecb-cc

Los motores `ci_local.py` y `mods_check.py` se editan exclusivamente en la raíz y se sincronizan hacia `aecb-cc/scripts/py/` mediante `sync_harness.py`. La asimetría específica de Claude Code queda registrada en `harnesses.json`.

## 6. Preguntas abiertas

- **P-01**: Sin preguntas abiertas para `#261`.

## 7. Referencias

- [`PLAN_loop_validate_strict.md`](../06-backlog/plans/PLAN_loop_validate_strict.md)
- [`MANUAL_aecb_doctor.md`](../04-operations/runbooks/MANUAL_aecb_doctor.md)
- [`aecb-cc/project-template/.claude/loop.md`](../../aecb-cc/project-template/.claude/loop.md)
- Issue `#261`
