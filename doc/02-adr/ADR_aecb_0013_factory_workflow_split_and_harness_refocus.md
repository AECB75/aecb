# ADR-0013: Split del workflow de implementación hacia `aecb-factory` y refocus de `aecb-agy`/`aecb-cc`

> **ID de Tarea**: `refactor/aecb/factory-split-docs-scraping-self-improve`
> **Fecha**: `2026-12-30` | **Autor/Rol**: `Antigravity / Arquitecto de Harness`
> **Estado**: `Propuesto`
> **Ubicación en el repo**: `doc/02-adr/ADR_aecb_0013_factory_workflow_split_and_harness_refocus.md`

---

## 0. Estado actual

`ADR-0012` introdujo `aecb-factory/` como 5º plugin autocontenido con las capacidades de Software Factory (`factory_promote`, `factory_calver`, `factory_deploy_gate`, `factory_llm_audit`, `factory_pipeline_scaffold`, `factory_core_bridge`). Sin embargo, el workflow de implementación (13 skills, 11 comandos CC, plantillas lifecycle, 26 scripts workflow y la Sección 2 de `rules/AGENTS.md`) permaneció en la raíz, `aecb-agy` y `aecb-cc`.

## 1. Contexto y objetivos

Separar responsabilidades de forma nítida:

- **`aecb-agy` y `aecb-cc`**: Exclusivamente optimización y mejora de uso de Google Antigravity y Claude Code (hooks, `doctor`, `ui`, `agent-self-evaluation`, `self_improve*.py`, instincts, `harness_audit.py`, `prompt_audit.py`, `context-budget` y kernel mínimo compartido).
- **`aecb-factory`**: Todo el workflow de implementación agnóstico `$0` (skills, comandos, plantillas `01..04`/ADR/DAFO/Postmortem/`DESIGN.md.tmpl`, scripts de backlog/lifecycle/PR/calidad y `WORKFLOW_RULES.md`) con distribución dual Antigravity + Claude Code.

## 2. Opciones consideradas

1. **Mantener el workflow en los cores**: Descartada por mezclar optimización de harness con proceso de entrega y penalizar el presupuesto eager de contexto.
2. **Split Big Bang de todos los módulos acoplados a hooks**: Descartada en esta iteración por riesgo de romper `PreToolUse` (`hook_safety`/`agent_worktree_guard`), `PostToolUse` (`markdown_lint`) y `DOC-15`/`DOC-22`.
3. **Split pragmático desacoplado (Aceptada)**: Mover a `aecb-factory/` las 13 skills, 11 comandos CC, 11 plantillas lifecycle, `WORKFLOW_RULES.md` y los 26 scripts sin imports desde el kernel; espejar solo `aecb_config.py`, `aecb_private.py` y `file_lock.py` vía `ADDON_MIRRORS`; y mantener puentes mínimos en `scripts/py/` para hooks/doctor/CI local.

## 3. Decisión

Adoptar la **Opción 3** preservando `ADR-0012` intacto e inmutable:

1. Publicar en `aecb-factory/` las 13 skills (`engineering-lifecycle`, `tdd-workflow`, `verification-loop`, `sonarqube-quality-gate`, `search-first`, `shared-backlog`, `todo-lifecycle`, `agent-worktrees`, `git-workflow`, `conventional-commit-review`, `docs-governance`, `stitch-loop`, `pr-steward`), 11 comandos CC, 11 plantillas en `templates/lifecycle/`, `rules/WORKFLOW_RULES.md` y 26 scripts workflow en `scripts/py/`.
2. Añadir `"rules"` a `ADDON_MANAGED_DIRS` en `install.py` y `"aecb-factory"` a `ADDON_MIRRORS` en `sync_harness.py` y a `PLUGIN_TREES` en `audit_plugin_parity.py`.
3. Adelgazar `rules/AGENTS.md` dejando únicamente invariantes core, seguridad, presupuesto `$0`, `DOC-17`, automejora y puntero a `aecb-factory/rules/WORKFLOW_RULES.md`.
4. Incorporar en `doc_templates.py`, `ci_local.py`, `aecb_registry.py`, `stack_profiles.py`, `workflow_skeleton.py` y `harnesses.json` la resolución limpia hacia `aecb-factory/`.
5. Integrar mejoras derivadas del scraping oficial (Google/Antigravity, Anthropic/Claude Code, Stitch Loop) y de las sesiones reales (Agy, CC, `gemma4`).

## 4. Consecuencias

- **Positivas**: Separación clara entre optimización de harness y proceso de entrega; menor carga eager de reglas/skills en `aecb-agy`/`aecb-cc`; punto ciego de `consumer_refs` en `aecb-factory/` cerrado; autodescubrimiento operativo para transcripts Agy y logs `gemma4`.
- **Negativas**: Un grupo acotado de módulos puente (`backlog.py`, `agent_worktree.py`, `validate_branch.py`, `push_guard.py`, `markdown_lint.py`, `docs_map.py`, `doc_templates.py`, `ci_local.py`) permanece en `scripts/py/` hasta una segunda iteración opcional de desacoplo.

<!-- aecb-extensions -->

## 5. Criterios de aceptación

- [ ] `sync_harness.py --check`, `audit_plugin_parity.py`, `language_purity.py`, `consumer_refs.py`, `map_docs.py --check-docs-map` y `pytest` salen con `0`.
- [ ] `aecb-factory/` funciona de forma autónoma con sus 3 módulos kernel espejados (`ADDON_MIRRORS`).

## 6. Paridad antigravity ↔ claude

`aecb-factory` conserva manifiestos duales (`plugin.json` y `.claude-plugin/{plugin.json,marketplace.json}`), skills comunes y comandos CC con equivalente declarado en Antigravity.

## 7. Preguntas abiertas

- **P-01**: Evaluar en una tarea futura el desacoplo total de `backlog.py`, `agent_worktree.py` y `ci_local.py` mediante contratos ligeros en el kernel.

## 8. Referencias

- `doc/02-adr/ADR_aecb_0012_aecb_factory_software_factory_addon.md`
- `doc/06-backlog/plans/REQ_aecb_factory_split_audit.md`
- `doc/06-backlog/plans/PLAN_aecb_factory_split_audit.md`
