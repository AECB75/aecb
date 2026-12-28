# Fase 2: Plan de acción y arquitectura — Addon opcional `aecb-factory`

> **ID de Tarea**: `feat/aecb/addon-aecb-factory`
> **Fecha**: `2026-12-27` | **Autor/Rol**: `Antigravity / Arquitecto de Harness`
> **Estado**: `APROBADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_aecb_factory_addon.md`

---

## 0. Estado actual

`AECB75/aecb` dispone en `origin/main` (`7e7f598`) del instalador dinámico dirigido por `harnesses.json` (`#328`), la abstracción de tracker `$0` (`#336`), Google Stitch Loops (`#339`) y verificación PR en Woodpecker (`#341`). Aún no existe un addon opcional que unifique la Software Factory (`promote`, `calver`, `deploy-gate`, `llm-audit`, `pipeline-scaffold`) ni que orqueste esos motores sin duplicarlos.

## 1. Contexto y objetivos

- **Objetivo**: Implementar `aecb-factory/` como 5º plugin autocontenido (`ADR-0009`), integrarlo en el ecosistema `aecb`, verificar todos los gates locales (`$0`) y reinstalar limpiamente `aecb-agy`, `aecb-llm`, `aecb-secdev` y `aecb-factory` en Antigravity.
- **Restricciones**: Solo worktree `aecb-antigravity`, Python `3.12+` stdlib pura, Rating A SonarQube, cero referencias a consumidores (`DOC-17`), `AECB75` canónico, `workflow.mode=manual` (PR sin auto-merge).

## 2. Arquitectura y composición

```mermaid
flowchart LR
    subgraph Core["Núcleo aecb (sin duplicar)"]
        TR["tracker_adapter.py / backlog.py"]
        ST["stitch-loop / design-md / DESIGN.md"]
        CI["ci_local.py / ci_status.py"]
        PR["complete_task_pr.py / pr_steward.py"]
    end

    subgraph Factory["Addon opcional aecb-factory ($0 stdlib)"]
        BR["factory_core_bridge.py"]
        PM["factory_promote.py (FF atómico)"]
        CV["factory_calver.py (vYYYY.MM.DD.N)"]
        DG["factory_deploy_gate.py (sin promedios)"]
        LA["factory_llm_audit.py (untrusted)"]
        SC["factory_pipeline_scaffold.py"]
    end

    TR -. "orquesta" .-> BR
    ST -. "orquesta" .-> BR
    CI -. "orquesta" .-> BR
    PR -. "orquesta" .-> BR
    Factory --> BR
    BR -- "con core" --> Core
    BR -- "sin core" --> Solo["Modo autónomo degradado (aviso stderr)"]
```

## 3. Etapas de ejecución (TDD)

1. **Etapa 1 — Gobernanza documental**: Crear `REQ`, `PLAN`, `ADR-0012` y registrar en `doc/02-adr/README.md`.
2. **Etapa 2 — Identidad del plugin**: Crear manifiestos duales (`plugin.json`, `.claude-plugin/{plugin.json,marketplace.json}`), icono PNG `512x512` generado con stdlib (`zlib`/`struct`) y `README.md`.
3. **Etapa 3 — Motores Python `$0` con TDD (`RED -> GREEN -> REFACTOR`)**:
   - `factory_core_bridge.py` + `tests/test_factory_core_bridge.py`
   - `factory_promote.py` + `tests/test_factory_promote.py`
   - `factory_calver.py` + `tests/test_factory_calver.py`
   - `factory_deploy_gate.py` + `tests/test_factory_deploy_gate.py`
   - `factory_llm_audit.py` + `tests/test_factory_llm_audit.py`
   - `factory_pipeline_scaffold.py` + `tests/test_factory_pipeline_scaffold.py`
4. **Etapa 4 — Activos de flujo**: 4 plantillas (`aecb-factory/templates/`), 4 skills lazy (`<= 140c`), 2 subagentes solo lectura (`<= 120c`, `model: flash`) y 3 comandos slash (`aecb-factory/commands/`).
5. **Etapa 5 — Integración en el repo**: `harnesses.json`, `install.py` (`--clean` en `_install_addon` preservando `.data/`), `workflow_skeleton.py`, `doctor_checks.py`, `ci_local.py`, `aecb_registry.py`, `.governance/security-surface.json` + `security_md.py write`, `MANUAL_aecb_factory.md`, `README.md`, `aecb-cc/README.md`, `doc/INDEX.md`, `doc/STATUS.md`, `doc/LOG.md`, diagrama multi-plugin, tests `test_install_py.py` y `test_harness_addons.py`, `sync_harness.py` y `markdown_lint.py --fix`.
6. **Etapa 6 — Verificación y PR**: `pytest`, `ci_local.py run --fast`, `consumer_refs.py`, commit multilínea validado con `format_commit.py --strict`, push y `gh pr create` sin merge.
7. **Etapa 7 — Reinstalación limpia en Antigravity**: `install.py aecb-agy aecb-llm aecb-secdev aecb-factory --clean --profile minimal --no-plugin`, verificación de `mcp_config.json`, `aecb_doctor.py` (`DOC-01..DOC-22`) y smoke test de `factory_core_bridge.py`.

## 4. Plan de rollback (< 2 min)

- **Repositorio**: `git revert <sha-del-squash>` + `python scripts/py/sync_harness.py`.
- **Instalación local Antigravity**: eliminar `~/.gemini/config/plugins/aecb-factory` y ejecutar `python install.py aecb-agy --clean --profile minimal --no-plugin` (no toca `mcp_config.json` ni `AECB_ENV_DIR`).

## 5. Criterios de aceptación

- [x] Todos los tests nuevos y afectados salen con `exit 0`.
- [x] `ci_local.py run --fast` y `consumer_refs.py` salen con `exit 0`.
- [x] `aecb_doctor.py` valida `aecb-agy` y los 3 addons en `DOC-20`.

## 6. Paridad antigravity ↔ claude

Mismos scripts, plantillas, skills y subagentes; los comandos slash de `aecb-factory/commands/` son exclusivos de Claude Code y apuntan a las skills equivalentes de Antigravity.

## 7. Preguntas abiertas

- Sin preguntas bloqueantes; todas las decisiones de alcance y reinstalación quedaron aprobadas antes de iniciar la ejecución.

## 8. Referencias

- `doc/06-backlog/plans/REQ_aecb_factory_addon.md`
- `doc/02-adr/ADR_aecb_0012_aecb_factory_software_factory_addon.md`
- `doc/02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md`
