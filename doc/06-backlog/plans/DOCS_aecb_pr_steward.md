# Fase 3: Documentación y notas de versión — Automatización post-PR (`aecb pr-steward` / `/ship` local `$0`)

> **ID de Tarea**: `feat/aecb/issue-248`
> **Fecha**: `2026-12-14` | **Autor/Rol**: `Antigravity / arquitecto`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/06-backlog/plans/DOCS_aecb_pr_steward.md` (versión `v6.0.0`)

---

## 0. Estado actual

La implementación de la issue [#248](https://github.com/AECB75/aecb/issues/248) añade el flujo post-PR local a coste `$0`: motores Python `pr_steward_ops.py` y `pr_steward.py` (`aecb pr-steward`), integración opt-in `--steward` en `complete_task_pr.py`, límites declarables `pr_steward.*` en `aecb_config.py`, plantilla `.claude/skills/steward/SKILL.md`, comando `/pr-steward` y skill `pr-steward`.

## 1. Contexto y objetivos

- **Problema**: El ciclo tras abrir una PR (fallos de CI local o remoto, conflictos de rebase y comentarios pendientes) requería seguimiento manual sin topes configurables ni parada segura.
- **Objetivo**: Documentar y alinear `doc/STATUS.md`, `doc/LOG.md`, `aecb-cc/README.md`, `doc/00-governance/MANUAL_WORKFLOW.md` y los documentos del lifecycle (`REQ_`, `PLAN_`, `DOCS_`) con paridad `aecb-agy` ↔ `aecb-cc`.
- **Alcance**: `doc/STATUS.md`, `doc/LOG.md`, `aecb-cc/README.md`, `doc/00-governance/MANUAL_WORKFLOW.md`, `REQ_aecb_pr_steward.md`, `PLAN_aecb_pr_steward.md` y `DOCS_aecb_pr_steward.md`.
- **Fuera de alcance**: Implementación de `Quarantine-then-Act` (`#249`) y split `train`/`held-out` (`#250`).

## 2. Notas de versión (`v6.0.0`)

- **feat (`CA-01`)**: Nuevo subcomando `aecb pr-steward` ([`pr_steward.py`](../../../aecb-factory/scripts/py/pr_steward.py) y [`pr_steward_ops.py`](../../../aecb-factory/scripts/py/pr_steward_ops.py)) más plantilla [`aecb-cc/project-template/.claude/skills/steward/SKILL.md`](../../../aecb-cc/project-template/.claude/skills/steward/SKILL.md) para inspeccionar PR abierta (`gh pr view/checks`), fallos de `ci_local.py`, conflictos de rebase (`git merge-tree`) y comentarios pendientes.
- **feat (`CA-02`)**: Gobernanza por `workflow.mode` (`manual` propone y pregunta; `auto` corrige con tope `max_iters` y nunca fuerza merge si existen checks en rojo, pendientes, conflictos o comentarios abiertos) e integración opt-in `--steward` en [`complete_task_pr.py`](../../../scripts/py/complete_task_pr.py).
- **feat (`CA-03`)**: Límites declarables en `.governance/aecb.json` bajo `pr_steward` (`max_iters`, `spend_cap_usd` equivalente a `Steward spend cap`, `max_minutes`, `token_cap`, `step_timeout_s`, `auto_rebase`) en [`aecb_config.py`](../../../scripts/py/aecb_config.py) y comando de parada segura `aecb pr-steward stop` (`clear-stop`, `status`).
- **feat (`CA-04`)**: Suite TDD con mocks de `gh` en [`test_pr_steward.py`](../../../scripts/py/tests/test_pr_steward.py) y [`test_complete_task_pr.py`](../../../scripts/py/tests/test_complete_task_pr.py), SonarQube Rating A (`0` violaciones) y espejado `aecb-cc/` en `IN_SYNC`.
- **Retrocompatibilidad**: `100 % retrocompatible`.

## 3. Espina documental

- [x] Sin ADR requerido (extensión aditiva sobre `complete_task_pr.py`, `workflow_mode.py` y `aecb_config.py`; capacidades y asimetrías declaradas en [`harnesses.json`](../../../harnesses.json)).
- [x] [`aecb-cc/README.md`](../../../aecb-cc/README.md) actualizado con `/pr-steward` y `.claude/skills/steward/SKILL.md`.
- [x] [`doc/00-governance/MANUAL_WORKFLOW.md`](../../00-governance/MANUAL_WORKFLOW.md) actualizado con `aecb pr-steward`.
- [x] Diagrama Mermaid incluido en [`PLAN_aecb_pr_steward.md`](PLAN_aecb_pr_steward.md).
- [x] [`doc/STATUS.md`](../../STATUS.md) y [`doc/LOG.md`](../../LOG.md) actualizados con el hito `#248`.
- [x] Rama `feat/*` (sin postmortem requerido).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: ningún documento cita rutas inexistentes (`map_docs.py` `0` enlaces rotos y `doc_templates.py check` `0`).

## 5. Paridad antigravity ↔ claude

[`sync_harness.py`](../../../scripts/py/sync_harness.py) mantiene espejados `aecb_config.py`, `complete_task_pr.py`, `pr_steward.py`, `pr_steward_ops.py` y `workflow_skeleton.py` en `aecb-cc/scripts/py/`. [`harnesses.json`](../../../harnesses.json) declara `pr_steward` (`aecb-agy/skills/pr-steward/SKILL.md` ↔ `aecb-cc/commands/pr-steward.md` + `aecb-cc/project-template/.claude/skills/steward/SKILL.md`) y la asimetría `skillOverrides` (`ship-local: off`, `steward: off`) exclusiva de Claude Code.

## 6. Preguntas abiertas

- Sin preguntas abiertas pendientes (`P-01` y `P-02` resueltas en el `REQ`).

## 7. Referencias

- [`REQ_aecb_pr_steward.md`](REQ_aecb_pr_steward.md), [`PLAN_aecb_pr_steward.md`](PLAN_aecb_pr_steward.md)
- [`doc/STATUS.md`](../../STATUS.md) | [`doc/LOG.md`](../../LOG.md) | [`aecb-cc/README.md`](../../../aecb-cc/README.md) | [`doc/00-governance/MANUAL_WORKFLOW.md`](../../00-governance/MANUAL_WORKFLOW.md)
