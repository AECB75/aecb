# `aecb-factory` — Addon de Software Factory Agnóstica (`aecb`)

> Plugin opcional multi-harness y autocontenido del ecosistema [`aecb`](../README.md) (`ADR-0009`, `ADR-0012`, `ADR-0013`).

`aecb-factory` concentra el **workflow completo de implementación y Software Factory** con presupuesto estricto **`0 $`** (solo Python `>= 3.12` stdlib, cero dependencias externas y cero referencias a repositorios consumidores):

- **Workflow de implementación (`ADR-0013`)**: `13` skills (`engineering-lifecycle`, `tdd-workflow`, `verification-loop`, `sonarqube-quality-gate`, `search-first`, `shared-backlog`, `todo-lifecycle`, `agent-worktrees`, `git-workflow`, `conventional-commit-review`, `docs-governance`, `stitch-loop`, `pr-steward`), `11` comandos slash CC, reglas `rules/WORKFLOW_RULES.md`, plantillas `templates/lifecycle/` (`01..04`, `TEMPLATE_ADR`, `TEMPLATE_DAFO_*`, `TEMPLATE_POSTMORTEM`, `DESIGN.md.tmpl`) y `26` motores Python desacoplados.
- **CI/CD Woodpecker de solo lectura y promoción**: plantillas reutilizables (`woodpecker-pr.yaml.tmpl`, `woodpecker-promote.yaml.tmpl`) y validador contra secretos literales, `docker.sock` en PR y `push --force` sobre ramas protegidas.
- **Promoción *fast-forward* determinista**: `factory_promote.py` promueve exactamente el commit probado mediante `git update-ref`, detectando divergencia y cambios solo de documentación.
- **Releases CalVer *forward-only***: `factory_calver.py` valida y calcula tags monotónicos `vYYYY.MM.DD.N`.
- **Deploy Card Gate sin promedios**: `factory_deploy_gate.py` verifica tarjetas UI y endpoints post-despliegue con URLs seguras y timeout acotado (`1..10s`).
- **Auditoría determinista de borradores LLM (`untrusted`)**: `factory_llm_audit.py` detecta secretos/PII, marcadores de autopublicación, referencias a rutas inexistentes y afirmaciones sin cita comprobable.
- **Orquestación E2E sin duplicación**: opera con sus `3` módulos kernel espejados (`aecb_config.py`, `aecb_private.py`, `file_lock.py`) vía `ADDON_MIRRORS` y compone el núcleo cuando está presente.

## Inventario

- **17 skills lazy**: `4` `factory-*` + `13` skills de workflow/docs/Stitch.
- **2 subagentes de solo lectura**: `factory-pipeline-reviewer`, `factory-release-evaluator`.
- **14 comandos slash (Claude Code)**: `3` `/factory-*` + `11` comandos de workflow (`aecb-todo`, `aecb-worktree`, `epic-*`, `plan`, `pr`, `pr-steward`, `prp-commit`, `update-docs`).
- **Reglas**: `rules/WORKFLOW_RULES.md`.
- **35 scripts stdlib `$0`**: `6` `factory_*.py` + `26` motores de workflow + `3` espejos de kernel (`aecb_config.py`, `aecb_private.py`, `file_lock.py`).
- **Plantillas**: `4` Woodpecker/gates + `11` `templates/lifecycle/`.

## Instalación

```bash
python3 ../install.py aecb-factory --clean
```

```text
/plugin install aecb-factory@aecb-factory
```

## Licencia

Distribuido bajo licencia [`MIT`](../LICENSE).
