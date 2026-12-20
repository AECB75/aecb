# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `checkpointing_worktree_depth`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_checkpointing_worktree_depth.md` (Issue `#259`)

---

## 0. Estado actual

Esta entrega incorpora auditoría no bloqueante (`LOW`/`MEDIUM`) de profundidad de subagentes, aislamiento `isolation: worktree`, `memory: project` y `sparsePaths`/`baseRef` en `harness_audit.py`, soporte seguro de `.worktreeinclude` en `agent_worktree_provision.py` y documentación de checkpointing/bifurcación/retención de transcripts en los runbooks operativos (`100 % Python 3.12+ stdlib`, `0` dependencias nuevas).

## 1. Contexto y objetivos

- **Problema**: Faltaban guardas informativas sobre recursividad y aislamiento de subagentes, soporte explícito y seguro de `.worktreeinclude` al aprovisionar worktrees y documentación de los patrones de sesión y worktree de Claude Code.
- **Objetivo**: Documentar los cambios funcionales, de seguridad y de asimetría entre `aecb-agy` y `aecb-cc` para la Issue `#259`.
- **Alcance**: Plan [`PLAN_checkpointing_worktree_depth.md`](../06-backlog/plans/PLAN_checkpointing_worktree_depth.md), estas notas de versión, `MANUAL_agent_worktrees.md`, `MANUAL_session_token_telemetry.md` y `harnesses.json`.
- **Fuera de alcance**: Cambiar `agent_worktree.py` para activar `git sparse-checkout` o editar los espejos de `aecb-cc/` manualmente.

## 2. Notas de versión (`#259`)

- **feat**:
  - `scripts/py/harness_audit.py` (espejado en `aecb-cc/scripts/py/`): añade `SEV_LOW = "LOW"`, contadores `medium`/`low` y validaciones no bloqueantes para `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH`/`max_depth` (`missing_subagent_depth_limit`, `invalid_subagent_depth`, `excessive_subagent_depth`), `isolation: worktree` (`mutating_agent_without_worktree_isolation`, `invalid_agent_isolation`), `memory: project` (`missing_agent_project_memory`, `invalid_agent_memory`), `sparsePaths` (`invalid_worktree_sparse_paths`, `worktree_sparse_paths_advisory`) y `baseRef` (`invalid_worktree_base_ref`). Mantiene `HIGH=0`.
  - `scripts/py/agent_worktree_provision.py` (espejado en `aecb-cc/scripts/py/`): añade `WorktreeInclude`, `load_worktreeinclude` y `resolve_config_files` para soportar `.worktreeinclude` como *allowlist* explícita con exclusiones `!patrón`, literales bajo directorios ignorados (`git check-ignore -q`), rechazo de rutas absolutas, `..` (*path traversal*), bytes nulos, vacíos y symlinks que escapen de `repo_root`/worktree destino, además de avisos para patrones vacíos o sin coincidencias propagados vía `provision()`.
  - `doc/04-operations/runbooks/MANUAL_agent_worktrees.md` y `doc/04-operations/runbooks/MANUAL_session_token_telemetry.md`: documentan `.worktreeinclude`, `sparsePaths`, `baseRef`, `isolation: worktree`, `memory: project`, `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH`, `--fork-session`, `/rewind`, `/branch`, `CLAUDE_CODE_TRANSCRIPT_LOCAL_GC` y `CLAUDE_CODE_ENABLE_SDK_FILE_CHECKPOINTING`.
  - `harnesses.json`: declara bajo `asymmetries.agy` las claves `checkpointing_and_session_branching`, `subagent_depth_and_memory` y `worktree_sparse_and_baseref`.
  - Tests: ampliaciones en `scripts/py/tests/test_harness_audit.py` y `scripts/py/tests/test_agent_worktree.py`.
- **Retrocompatibilidad**: `100 % retrocompatible` (sin `.worktreeinclude`, `agent_worktree_provision.py` mantiene el comportamiento `copy` por defecto; `harness_audit.py --check` mantiene `HIGH=0` en el repositorio actual).

## 3. Espina documental

- [x] Sin ADR nuevo: extensión compatible con `ADR-0006` y los contratos de `harness_audit.py`.
- [x] Runbooks `MANUAL_agent_worktrees.md` y `MANUAL_session_token_telemetry.md` actualizados.
- [x] Diagrama Mermaid incluido en `PLAN_checkpointing_worktree_depth.md`.
- [x] `TODO.md` y archivo en `doc/06-backlog/done/` actualizados con `archive_todo.py`.
- [x] Postmortem no requerido (rama `feat/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: ningún documento cita scripts, rutas o flujos inexistentes (validado con `map_docs.py` y `consumer_refs.py`).

## 5. Paridad aecb-agy ↔ aecb-cc

`harness_audit.py` y `agent_worktree_provision.py` se editan exclusivamente en la raíz y se sincronizan hacia `aecb-cc/` mediante `sync_harness.py`. Los flags propios de Claude Code constan en `harnesses.json`.

## 6. Preguntas abiertas

- **P-01**: Sin preguntas abiertas para `#259`.

## 7. Referencias

- [`PLAN_checkpointing_worktree_depth.md`](../06-backlog/plans/PLAN_checkpointing_worktree_depth.md)
- [`MANUAL_agent_worktrees.md`](../04-operations/runbooks/MANUAL_agent_worktrees.md)
- [`MANUAL_session_token_telemetry.md`](../04-operations/runbooks/MANUAL_session_token_telemetry.md)
- Issue `#259`
