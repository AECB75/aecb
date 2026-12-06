---
title: "**[P1] Reparar lanzadores `aecb.{ps1,sh}`, instaladores/hooks `aecb-llm`, wrappers POSIX y tests WSL/pwsh**"
status: COMPLETED
completed_at: "2026-12-06 19:48:59"
---

# TODO: **[P1] Reparar lanzadores `aecb.{ps1,sh}`, instaladores/hooks `aecb-llm`, wrappers POSIX y tests WSL/pwsh**

## 1. Descripción de la Tarea

- **Estado**: COMPLETED
- **Fecha de Finalización**: 2026-12-06 19:48:59

### Detalle Original

  <!-- aecb-task: id=audit-p1-wrappers-install-wsl-tests epic=auditoria-integral-2026-12-06 issue=216 -->
- **Motivación**: `aecb.{ps1,sh}` fallan en `doctor-claude` por apuntar a `../../claude/scripts/py/`; `install.{ps1,sh}` ignora `-Destination` en `aecb-agy`, no expande `${AECB_PLUGIN_ROOT}` en `aecb-llm/hooks.json` y este carece de `SessionStart`; `lint-markdown.sh` corrompe `--root` por `shift` en `for`, `git-flow-helper.sh` vacía `$@` antes de delegar y carece de rollback completo; `scripts/sh/hooks/` está huérfano/roto; y `test_sh_wrapper_review_only_runs_engine` / `test_hard_sync.py` enmascaran fallos de WSL/`pwsh` en Windows.
- **Criterios de aceptación**: Rama sugerida `fix/scripts/wrappers-install-and-wsl-tests`; `aecb doctor-claude` funciona en `.ps1`/`.sh`, `python` precede a `python3` en Windows, `aecb-llm` expande `${AECB_PLUGIN_ROOT}` y parity-align `SessionStart`, `lint-markdown.sh` y `git-flow-helper.sh` funcionan con sus tests sin enmascarar exit `127`, y se retira `scripts/sh/hooks/`.
- **Paridad**: Paridad Windows (`pwsh`) ↔ POSIX (`.sh` / Git Bash) y paridad de hooks en `aecb-llm` (`hooks.json` ↔ `hooks/hooks.json`).
- **Artefactos**: `scripts/ps1/aecb.ps1`, `scripts/sh/aecb.sh`, `install.ps1`, `install.sh`, `scripts/ps1/aecb-sync.ps1`, `scripts/sh/aecb-sync.sh`, `scripts/sh/lint-markdown.sh`, `scripts/sh/git-flow-helper.sh`, `aecb-llm/hooks.json`, `scripts/sh/hooks/`, `scripts/py/tests/test_complete_task_pr.py`, `scripts/py/tests/test_hard_sync.py`.

## 2. Verificación y Criterios de Aceptación

- [x] Tarea implementada y verificada contra criterios de aceptación.

## 4. Metadatos de Integración y Commit

- **Rama / PR**: `fix/scripts/wrappers-install-and-wsl-tests`
- **Commit SHA**: `d6bb89d`
- **Fecha**: `2026-12-06 19:48:59`
- **Gobernanza**: Quality Gate A / markdownlint OK
