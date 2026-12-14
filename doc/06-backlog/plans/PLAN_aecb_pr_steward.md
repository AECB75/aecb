# Fase 2: Plan de acción, diseño y TDD — Automatización post-PR (`aecb pr-steward` / `/ship` local `$0`)

> **ID de Tarea**: `feat/aecb/issue-248`
> **Fecha**: `2026-12-14` | **Autor/Rol**: `Antigravity / arquitecto`
> **Estado**: `COMPLETADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_aecb_pr_steward.md` (requisitos en [`REQ_aecb_pr_steward.md`](REQ_aecb_pr_steward.md))

---

## 0. Estado actual

- **Se reutiliza**:
  - [`scripts/py/complete_task_pr.py`](../../../scripts/py/complete_task_pr.py): `default_runner`, `passthrough_runner`, `current_branch`, `quality_gate`, `publish`, `merge_and_sync` y `PhaseError`.
  - [`scripts/py/workflow_mode.py`](../../../scripts/py/workflow_mode.py): `resolve()` e `is_auto()` (el proyecto solo puede endurecer a `manual`).
  - [`scripts/py/aecb_config.py`](../../../scripts/py/aecb_config.py): resolución en tres capas (`AECB_*`, `.governance/aecb.json`, `<AECB_ENV_DIR>/aecb/env.json`).
  - [`scripts/py/hook_safety.py`](../../../scripts/py/hook_safety.py), [`scripts/py/file_lock.py`](../../../scripts/py/file_lock.py), [`scripts/py/instinct_manager.py`](../../../scripts/py/instinct_manager.py), [`scripts/py/ci_local.py`](../../../scripts/py/ci_local.py) y [`scripts/py/sync_harness.py`](../../../scripts/py/sync_harness.py).
  - [`scripts/ps1/aecb.ps1`](../../../scripts/ps1/aecb.ps1) y [`scripts/sh/aecb.sh`](../../../scripts/sh/aecb.sh): despacho automático `aecb pr-steward` -> `scripts/py/pr_steward.py`.
- **Falta**:
  - Clave `pr_steward` en `aecb_config.py`.
  - Motores `scripts/py/pr_steward_ops.py` y `scripts/py/pr_steward.py` (y su inclusión en `MIRRORED_PY_MODULES` de `sync_harness.py`).
  - Integración opt-in `--steward` en `scripts/py/complete_task_pr.py`.
  - Skill `aecb-agy/skills/pr-steward/SKILL.md`, comando `aecb-cc/commands/pr-steward.md`, plantilla `aecb-cc/project-template/.claude/skills/steward/SKILL.md` y declaración en `harnesses.json`.
  - Suites TDD en `scripts/py/tests/test_pr_steward.py` y ampliación de `scripts/py/tests/test_complete_task_pr.py`.

## 1. Contexto y objetivos

- **Problema**: Sin automatización post-PR local a `$0`, las incidencias posteriores a abrir una PR (fallos en `ci_local.py` o checks remotos, conflictos de rebase y comentarios pendientes) exigen intervención manual sin topes configurables ni parada segura.
- **Objetivo**: Implementar `aecb pr-steward` (`/pr-steward`, plantilla `.claude/skills/steward/SKILL.md` y flujo `--steward` en `complete_task_pr.py`) con Python 3 stdlib pura, TDD estricto, SonarQube Rating A y paridad `aecb-agy` ↔ `aecb-cc`.
- **Alcance**: `aecb_config.py`, `pr_steward_ops.py`, `pr_steward.py`, `complete_task_pr.py`, `sync_harness.py`, `workflow_skeleton.py`, `harnesses.json`, `aecb-agy/skills/pr-steward/SKILL.md`, `aecb-cc/commands/pr-steward.md`, `aecb-cc/project-template/.claude/skills/steward/SKILL.md`, pruebas `pytest` y docs `/doc` v2.
- **Fuera de alcance**: Servicios cloud de pago, GitHub Actions activas por defecto o cambios en `AGENTS.md` / `aecb-cc/packs/mods/`.

## 2. Diseño

```mermaid
flowchart LR
    CLI["aecb pr-steward / complete-task-pr --steward"] --> StopCheck{"¿Parada segura?"}
    StopCheck -->|"Sí"| ExitStop["stop_requested (exit 0)"]
    StopCheck -->|"No"| Inspect["inspect_pr: gh pr view/checks + ci_local + git merge-tree"]
    Inspect --> Mode{"workflow.mode?"}
    Mode -->|"manual"| Ask["Proponer plan y preguntar"]
    Mode -->|"auto"| Limits{"¿Dentro de max_iters y spend_cap?"}
    Limits -->|"Excedido"| ExitCap["max_iters / spend_cap_reached"]
    Limits -->|"OK"| Green{"¿Todo en verde?"}
    Green -->|"No"| Fix["Rebase limpio / --fix-cmd / re-check"]
    Fix --> StopCheck
    Green -->|"Sí + --merge"| Merge["gh pr merge --squash --delete-branch"]
    Green -->|"Sí sin --merge"| Ready["all_green (exit 0)"]
```

- **Patrones**:
  - *Separación núcleo / orquestador (`S104 <= 400` líneas)*: `pr_steward_ops.py` concentra modelos inmutables, carga de límites `pr_steward.*`, inspección `gh`/`git`/`ci_local.py`, sanitización de comentarios/secretos y persistencia atómica de estado y parada segura; `pr_steward.py` implementa el bucle acotado, remediación y CLI (`inspect`, `run`, `stop`, `status`, `clear-stop`).
  - *Inspección no destructiva de conflictos*: además de `mergeable`/`mergeStateStatus` de `gh pr view`, usa `git merge-tree --write-tree HEAD origin/<base>` cuando hay remoto disponible, sin mutar el working tree.
  - *Rebase reversible*: si `git rebase origin/<base>` produce conflicto no resuelto por `--fix-cmd`, ejecuta `git rebase --abort` de inmediato antes de devolver `rebase_conflict`.
  - *Inyección de dependencias para pruebas*: `Runner` (`(argv, cwd) -> (code, stdout)`), `gate_run`, `ask` y `clock`, igual que en `complete_task_pr.py` y `autonomous_loop.py`.
- **Tipado e inmutabilidad**:
  - `@dataclass(frozen=True)` para `StewardConfig`, `CheckItem`, `ReviewComment`, `PrInspection`, `IterationRecord` y `StewardResult`.
  - Constantes en nivel de módulo para evitar `S1192`; funciones pequeñas con `S3776 <= 15` y `S107 <= 7`.

## 3. Pasos (TDD)

- [x] **RED**: Crear `scripts/py/tests/test_pr_steward.py` y ampliar `scripts/py/tests/test_complete_task_pr.py` cubriendo `CA-01`..`CA-04`; ejecutar `pytest` para validar fallo esperado antes de implementar.
- [x] **GREEN**: Implementar `aecb_config.py` (`pr_steward`), `pr_steward_ops.py`, `pr_steward.py`, `complete_task_pr.py` (`--steward`), `sync_harness.py`, `workflow_skeleton.py`, `harnesses.json`, `aecb-agy/skills/pr-steward/SKILL.md`, `aecb-cc/commands/pr-steward.md` y `aecb-cc/project-template/.claude/skills/steward/SKILL.md`.
- [x] **REFACTOR**: Revisar complejidad, literales y tamaño con `sonar_audit.py`, regenerar espejos con `sync_harness.py`, y verificar todos los tests en verde.
- [x] **VERIFY**: Completar Fase 3 (`DOCS_aecb_pr_steward.md`, `doc/STATUS.md`, `doc/LOG.md`, `aecb-cc/README.md`, `doc/00-governance/MANUAL_WORKFLOW.md`), ejecutar `lint-markdown.ps1 -Fix`, `map_docs.py`, `doc_templates.py check`, `workflow_skeleton.py`, `sonar_audit.py`, `sync_harness.py --check`, `pytest` y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Reutiliza `complete_task_pr.py`, `workflow_mode.py`, `hook_safety.py` y `file_lock.py` en Python 3 stdlib pura a coste `$0` y con paridad dual `aecb-agy` ↔ `aecb-cc`. | `F-01`, `F-02`, `F-03` |
| **Debilidades** | Las acciones remotas dependen de la disponibilidad y formato de `gh` CLI; mitigado normalizando variantes JSON/rollup y aislando la lógica detrás de `Runner`. | `D-01`, `D-03` |
| **Oportunidades** | Cierra la automatización post-PR local enlazando `complete_task_pr.py --steward` con contratos `REVIEW.md` (`#247`) y dejando la base lista para `Quarantine-then-Act` (`#249`). | `O-01`, `O-02` |
| **Amenazas** | Comentarios de PR con prompt injection o rebase con conflictos podrían dañar el repositorio; mitigado sanitizando comentarios como datos, validando `--fix-cmd` con `hook_safety`, ejecutando `git rebase --abort` y prohibiendo `merge` con checks rojos. | `A-01`, `A-02` |

- **Veredicto**: `GO` (implementación incremental sobre `feat/aecb/issue-248`).

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Dividir en `pr_steward_ops.py` + `pr_steward.py` | Un único script monolítico de `> 500` líneas | Ambos módulos quedan `< 400` líneas con baja complejidad | Dos entradas adicionales en `MIRRORED_PY_MODULES` |
| Plantilla en `aecb-cc/project-template/.claude/skills/steward/SKILL.md` | Duplicar plantilla en raíz `.claude/` | `install.ps1`/`install.sh` la copian automáticamente a repos destino | Los usuarios de Antigravity usan `aecb-agy/skills/pr-steward/SKILL.md` |
| `--steward` opt-in en `complete_task_pr.py` | Cambiar el flujo por defecto sin flag | Retrocompatibilidad `100 %` con `test_complete_task_pr.py` | Requiere pasar `--steward` para activar el modo `/ship` completo |

## 6. Riesgos y rollback

- **Riesgo — Regresión en `complete_task_pr.py` o `workflow_mode`**: Los tests existentes simulan `gh` con `FakeRunner` mínimo que devuelve `(0, "")`. **Mitigación**: mantener intacta la ruta sin `--steward` y validar `--steward` con mocks completos de `gh pr view`/`gh pr checks`.
- **Riesgo — Bucle infinito ante checks `PENDING` o comentarios sin `--fix-cmd`**: **Mitigación**: tope duro `max_iters`, `max_minutes`, `spend_cap_usd`, `token_cap` y parada inmediata cuando no hay `--fix-cmd` ni checks `PENDING`/`BEHIND` y `poll_interval_s == 0`.
- **Rollback**: `git revert <sha-del-squash>` + `python scripts/py/sync_harness.py` en `< 2` minutos.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [x] **CA-01**: Subcomando `aecb pr-steward` (`scripts/py/pr_steward.py` + plantilla `.claude/skills/steward/SKILL.md`) que inspeccione una PR abierta (`gh pr view/checks`), detecte fallos de `ci_local.py`, conflictos de rebase y comentarios pendientes.
- [x] **CA-02**: Respeta `workflow.mode` (`manual` propone y pregunta; `auto` corrige con tope `max_iters` y nunca fuerza merge si hay checks en rojo).
- [x] **CA-03**: Soporta límites declarables (`pr_steward.max_iters`, `pr_steward.spend_cap_usd` equivalente a `Steward spend cap`, `max_minutes`, `token_cap` en `.governance/aecb.json`) y comando de parada segura (`aecb pr-steward stop`).
- [x] **CA-04**: Pruebas unitarias con mocks de `gh` (`pytest`), SonarQube Rating A y `sync_harness.py --check` `IN_SYNC`.

## 8. Paridad antigravity ↔ claude

- **Espejados vía `sync_harness.py`**: `aecb_config.py` (también en `aecb-llm/`), `pr_steward_ops.py`, `pr_steward.py`, `complete_task_pr.py`, `workflow_skeleton.py`.
- **Superficie interactiva**: `aecb-agy/skills/pr-steward/SKILL.md` ↔ `aecb-cc/commands/pr-steward.md` + `aecb-cc/project-template/.claude/skills/steward/SKILL.md`.
- **Asimetría declarada**: `skillOverrides` (`ship-local: off`, `steward: off`) es exclusivo de `.claude/settings.json` en Claude Code.

## 9. Preguntas abiertas

- Todas resueltas en [`REQ_aecb_pr_steward.md`](REQ_aecb_pr_steward.md) (`P-01`, `P-02`).

## 10. Referencias

- [`REQ_aecb_pr_steward.md`](REQ_aecb_pr_steward.md)
- [`doc/00-governance/DAFO.md`](../../00-governance/DAFO.md)
- [`doc/00-governance/templates/02_PLAN_ACCION_ARQUITECTURA.md`](../../00-governance/templates/02_PLAN_ACCION_ARQUITECTURA.md)
- [`scripts/py/complete_task_pr.py`](../../../scripts/py/complete_task_pr.py) | [`scripts/py/workflow_mode.py`](../../../scripts/py/workflow_mode.py) | [`scripts/py/aecb_config.py`](../../../scripts/py/aecb_config.py)
