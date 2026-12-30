# Fase 1: Toma de requisitos e impacto — Automatización post-PR (`aecb pr-steward` / `/ship` local `$0`)

> **ID de Tarea**: `feat/aecb/issue-248`
> **Fecha**: `2026-12-14` | **Autor/Rol**: `Antigravity / arquitecto`
> **Estado**: `APROBADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/REQ_aecb_pr_steward.md`

---

## 0. Estado actual

Análisis de la línea base (`origin/main @ c2a3ce5`, issue [#248](https://github.com/AECB75/aecb/issues/248)) sobre el flujo de integración de PRs (`complete_task_pr.py`, `workflow_mode.py`, `aecb_config.py`):

| Pieza | Dónde | Hoy | Problema |
| :--- | :--- | :--- | :--- |
| Publicación y cierre de PR | [`complete_task_pr.py`](../../../scripts/py/complete_task_pr.py) | Ejecuta gate previo, commit, push, `gh pr create` y, en modo `auto`, intenta `gh pr merge` de inmediato. | No existe bucle post-PR que inspeccione `gh pr view`/`gh pr checks`, detecte fallos de `ci_local.py`, conflictos de rebase o comentarios de revisión pendientes. |
| Límites y parada segura | [`aecb_config.py`](../../../scripts/py/aecb_config.py), [`autonomous_loop.py`](../../../scripts/py/autonomous_loop.py) | `aecb_config.py` declara `autonomous_loop`, pero carece de la clave `pr_steward` (`max_iters`, `spend_cap_usd`, `max_minutes`, `token_cap`) y de comando de parada segura post-PR. | Sin topes declarables equivalentes a `Steward spend cap` / `max_iters` ni parada atómica para detener seguimientos de PR sin riesgos destructivos. |
| Superficie dual `aecb-agy` ↔ `aecb-cc` | [`aecb-agy/`](../../../aecb-agy/plugin.json), [`aecb-cc/`](../../../aecb-cc/README.md) | `aecb-cc/project-template/` incluye `CLAUDE.md`, `REVIEW.md`, `.claude/rules/` y `.claude/settings.json`; faltan comando `/pr-steward`, plantilla `.claude/skills/steward/SKILL.md` y skill `pr-steward` en `aecb-agy`. | El trabajo tras abrir la PR sigue siendo manual y carece de plantilla reutilizable para proyectos consumidores. |

## 1. Contexto y objetivos

- **Problema**: Tras abrir una PR con `complete_task_pr.py`, cualquier fallo posterior en checks remotos o `ci_local.py`, conflicto de rebase frente a la rama base o comentario de revisión requiere seguimiento e intervención manual sin topes configurables ni parada segura.
- **Objetivo**: Incorporar un flujo local `$0` de automatización post-PR (`aecb pr-steward` y `/pr-steward`, junto con integración opt-in `--steward` en `complete_task_pr.py` equivalente a `/ship` local) gobernado por `workflow.mode`, límites declarables en `.governance/aecb.json` y parada segura, con paridad `aecb-agy` ↔ `aecb-cc`.
- **Alcance**:
  - Motor Python stdlib `scripts/py/pr_steward_ops.py` y `scripts/py/pr_steward.py` (subcomando CLI `aecb pr-steward`: `inspect`, `run`, `stop`, `status`, `clear-stop`), espejado en `aecb-cc/scripts/py/` mediante `sync_harness.py`.
  - Extensión opt-in `--steward` en `scripts/py/complete_task_pr.py` (y su espejo en `aecb-cc/scripts/py/`).
  - Registro de la clave `pr_steward` en `scripts/py/aecb_config.py` (`PROJECT_KEYS` y `ENV_KEYS`).
  - Plantilla `aecb-cc/project-template/.claude/skills/steward/SKILL.md`, comando `aecb-cc/commands/pr-steward.md`, skill `aecb-agy/skills/pr-steward/SKILL.md` y registro de capacidades y asimetrías (`skillOverrides`) en `harnesses.json`.
  - Pruebas unitarias con mocks de `gh` (`pytest`), cumplimiento SonarQube Rating A y documentación `/doc` v2.
- **Fuera de alcance**:
  - Ejecución en la nube de Anthropic (`PR Steward` cloud de pago) o activación de GitHub Actions remotas (presupuesto estricto `0 $`).
  - Modificar reglas globales previas o ficheros ajenos a `#248` (`AGENTS.md`, `aecb-cc/packs/mods/`).
  - Auto-aprobación o fusión forzada (`--admin`) cuando existen checks rojos, pendientes, conflictos o comentarios bloqueantes.

## 2. Requisitos funcionales

- **RF-01 — Subcomando `aecb pr-steward` e inspección integral (`inspect`)**:
  - Despachado desde `scripts/ps1/aecb.ps1` y `scripts/sh/aecb.sh` hacia `scripts/py/pr_steward.py`.
  - Consulta la PR abierta mediante `gh pr view --json ...`, `gh pr checks --json ...` y `gh api repos/{owner}/{repo}/pulls/{n}/comments` (tolerando repos sin GitHub Actions configuradas), además de ejecutar `ci_local.py` (con soporte `--fast` / `--skip-local-ci`) y detectar conflictos o desfase frente a `origin/<base>` (`mergeable == CONFLICTING`, `mergeStateStatus == DIRTY|BEHIND`, `git merge-tree --write-tree`).
  - Extrae y sanitiza comentarios de revisión pendientes (`CHANGES_REQUESTED`, hilos inline sin respuesta del autor y comentarios posteriores), tratándolos estrictamente como datos no confiables.
- **RF-02 — Gobernanza por `workflow.mode` (`manual` vs `auto`)**:
  - Resuelve el modo efectivo vía `workflow_mode.resolve(root)` (`manual` por defecto; `.governance/aecb.json` solo puede endurecer a `manual`).
  - En `manual`: muestra el diagnóstico, propone acciones correctivas y pide confirmación explícita (`ask`); sin confirmación no ejecuta rebase, comando remediador, commit, push ni merge (`stop_reason=manual_proposed`).
  - En `auto`: ejecuta remediación acotada (rebase limpio sobre `origin/<base>` con `git rebase --abort` inmediato ante conflicto no resuelto, comando remediador `--fix-cmd` validado previamente por `hook_safety.deny_reason`, commit convencional y push) hasta `max_iters`, re-verificando `ci_local.py` y `gh pr checks`.
  - **Invariante de bloqueo**: nunca invoca `gh pr merge` si algún check remoto falla o sigue pendiente, si `ci_local.py` falla, si hay conflicto de rebase o si persisten revisiones/comentarios pendientes; solo fusiona con `--merge` cuando `is_green` es verdadero.
- **RF-03 — Límites declarables y parada segura**:
  - Añade `"pr_steward"` a `PROJECT_KEYS` y `ENV_KEYS` de `aecb_config.py` soportando `max_iters`, `spend_cap_usd` (equivalente a `Steward spend cap`), `max_minutes`, `token_cap`, `step_timeout_s` y `auto_rebase` en `.governance/aecb.json`, `<AECB_ENV_DIR>/aecb/env.json` o variables `AECB_PR_STEWARD_*` (prevaleciendo el tope más estricto entre proyecto y entorno).
  - En modo `$0` por defecto (`spend_cap_usd = 0.0`), los pasos locales con coste `0.0` proceden dentro de `max_iters`/`max_minutes` y cualquier gasto declarado positivo detiene el ciclo con `spend_cap_reached`; si `spend_cap_usd > 0`, se detiene al alcanzar o superar el tope.
  - Subcomando `aecb pr-steward stop [--pr N] [--reason ...]` (más `status` y `clear-stop`): persiste de forma atómica con `file_lock.write_atomic` una marca de parada segura en `.agents/` que detiene la iteración en curso o siguiente con `stop_reason=stop_requested` y salida `0` sin operaciones git destructivas.
- **RF-04 — Integración `/ship` local en `complete_task_pr.py` y superficie de plantilla/comandos**:
  - Añade `--steward`, `--steward-max-iters` y `--steward-spend-cap` en `complete_task_pr.py`: tras `publish()`, ejecuta el bucle post-PR y recicla worktree solo si el steward fusiona en verde.
  - Añade `aecb-cc/project-template/.claude/skills/steward/SKILL.md`, `aecb-cc/commands/pr-steward.md` (con `disable-model-invocation: true`) y `aecb-agy/skills/pr-steward/SKILL.md`, y registra `pr_steward` + asimetría `skillOverrides` (`ship-local: off`, `steward: off`) en `harnesses.json`.

## 3. Requisitos no funcionales

- **Rendimiento**: `inspect` con `gh` simulado o `--skip-local-ci` resuelve en `< 200 ms`; límites de bucle y lectura de estado `.agents/pr-steward-state.json` en `< 50 ms`.
- **Seguridad**: cero `shell=True`; validación previa de `--fix-cmd` con `hook_safety.deny_reason`; redacción de secretos con `instinct_manager.redact_secrets` antes de guardar estado o imprimir comentarios; tratamiento de comentarios de PR como datos no confiables (eliminación de caracteres de control y acotado de longitud); escrituras atómicas con `file_lock`; `git rebase --abort` ante conflictos no resueltos.
- **Coste**: `0 $` estricto por defecto (`100 %` Python 3 stdlib, sin dependencias de pago ni APIs externas).
- **Calidad**: SonarQube Quality Gate Rating A (`<= 400` líneas por módulo recomendado / `<= 800` máx., `S3776 <= 15`, `S107 <= 7`, `S1192 = 0`, `S108 = 0`), `pytest >= 80 %` en los módulos nuevos, `sync_harness.py --check` `IN_SYNC`, `map_docs.py` `0` rotos y `workflow_skeleton.py` `0` fallos.

## 4. Impacto y retrocompatibilidad

- **Contratos afectados**:
  - `scripts/py/aecb_config.py`, `scripts/py/complete_task_pr.py`, `scripts/py/sync_harness.py`, `scripts/py/workflow_skeleton.py` (y espejos en `aecb-cc/scripts/py/`).
  - Nuevos módulos `scripts/py/pr_steward_ops.py` y `scripts/py/pr_steward.py` (espejados en `aecb-cc/scripts/py/`).
  - Nuevos artefactos `aecb-agy/skills/pr-steward/SKILL.md`, `aecb-cc/commands/pr-steward.md`, `aecb-cc/project-template/.claude/skills/steward/SKILL.md` y `harnesses.json`.
- **¿Rompe algo?**: **`NO`**.
  - `complete_task_pr.py` sin `--steward` conserva intacto su comportamiento previo y todas sus firmas públicas.
  - `aecb_config.py` solo amplía `PROJECT_KEYS` y `ENV_KEYS` de forma aditiva con `"pr_steward"`.
  - Las plantillas bajo `aecb-cc/project-template/.claude/` ya se copian recursivamente en `install.ps1` e `install.sh` sin alterar `.claude/settings.json` existente.
- **Rollback**:
  - Reversión atómica con `git revert <sha-del-squash>` + `python scripts/py/sync_harness.py` en `< 2` minutos.

<!-- aecb-extensions -->

## 5. Criterios de aceptación

- [x] **CA-01**: Nuevo subcomando `aecb pr-steward` (`scripts/py/pr_steward.py` + plantilla `.claude/skills/steward/SKILL.md`) que inspeccione una PR abierta (`gh pr view/checks`), detecte fallos de `ci_local.py`, conflictos de rebase y comentarios pendientes.
- [x] **CA-02**: Respeta `workflow.mode` (`manual` propone y pregunta; `auto` corrige con tope de iteraciones `max_iters` y nunca fuerza merge si hay checks en rojo).
- [x] **CA-03**: Soporta límites declarables (equivalente a `Steward spend cap` / `max_iters` en `.governance/aecb.json`) y comando de parada segura.
- [x] **CA-04**: Pruebas unitarias con mocks de `gh` (`pytest`), SonarQube Rating A y `sync_harness.py --check` `IN_SYNC`.

## 6. Paridad antigravity ↔ claude

| Capacidad | `aecb-agy` | `aecb-cc` | Paridad / Asimetría |
| :--- | :--- | :--- | :--- |
| Motores `pr_steward_ops.py`, `pr_steward.py` y `complete_task_pr.py` | Fuente en `scripts/py/` + CLI `aecb pr-steward` | Espejados en `aecb-cc/scripts/py/` vía [`sync_harness.py`](../../../scripts/py/sync_harness.py) | **Paridad 100 %**. |
| Punto de entrada interactivo | Skill [`aecb-agy/skills/pr-steward/SKILL.md`](../../../aecb-factory/skills/pr-steward/SKILL.md) | Comando [`aecb-cc/commands/pr-steward.md`](../../../aecb-factory/commands/pr-steward.md) + plantilla [`.claude/skills/steward/SKILL.md`](../../../aecb-cc/project-template/.claude/skills/steward/SKILL.md) | **Paridad funcional** (skill en Antigravity ↔ slash command + plantilla en Claude Code). |
| Control `skillOverrides` (`ship-local: off`, `steward: off`) | No aplica (usa `hook_pretool.py` / `hook_mode_guard.py`) | Soportado en `.claude/settings.json` de Claude Code | **Asimetría declarada** en [`harnesses.json`](../../../harnesses.json): `skillOverrides` es exclusivo de Claude Code. |

## 7. Preguntas abiertas

- **P-01 (Ubicación de la plantilla `.claude/skills/steward/SKILL.md`)** — **RESUELTA**: `aecb-cc/project-template/.claude/skills/steward/SKILL.md`, reutilizando la copia recursiva ya existente en `install.ps1` e `install.sh`.
- **P-02 (Comportamiento sin `--fix-cmd` en modo `auto`)** — **RESUELTA**: si no hay `--fix-cmd`, el bucle ejecuta rebase automático limpio cuando procede y sigue iterando si hay checks remotos `PENDING` o `poll_interval_s > 0`; si persisten fallos locales o comentarios sin remediador, detiene limpiamente sin forzar merge.

## 8. Referencias

- Issue [#248](https://github.com/AECB75/aecb/issues/248)
- Fuentes: `https://claude.dev/blog/the-work-after-you-open-a-pr.md`, `https://code.claude.com/docs/en/ship-command.md`, `https://code.claude.com/docs/en/ship-command-troubleshooting.md`, `https://code.claude.com/docs/en/pr-steward.md`, `https://code.claude.com/docs/en/pr-steward-setup.md`
- [`doc/00-governance/templates/01_TOMA_REQUISITOS_E_IMPACTO.md`](../../00-governance/templates/01_TOMA_REQUISITOS_E_IMPACTO.md)
- [`scripts/py/complete_task_pr.py`](../../../scripts/py/complete_task_pr.py) | [`scripts/py/workflow_mode.py`](../../../scripts/py/workflow_mode.py) | [`scripts/py/aecb_config.py`](../../../scripts/py/aecb_config.py)
- [`harnesses.json`](../../../harnesses.json) | [`scripts/py/sync_harness.py`](../../../scripts/py/sync_harness.py)
