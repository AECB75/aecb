# `aecb-factory` — Addon de Software Factory Agnóstica (`aecb`)

> Plugin opcional multi-harness y autocontenido del ecosistema [`aecb`](../README.md) (`ADR-0009`, `ADR-0012`).

`aecb-factory` aporta flujos agnósticos de entrega continua con presupuesto estricto **`0 $`** (solo Python `>= 3.12` stdlib, cero dependencias externas y cero referencias a repositorios consumidores):

- **CI/CD Woodpecker de solo lectura y promoción**: plantillas reutilizables (`woodpecker-pr.yaml.tmpl`, `woodpecker-promote.yaml.tmpl`) y validador contra secretos literales, `docker.sock` en PR y `push --force` sobre ramas protegidas.
- **Promoción *fast-forward* determinista**: `factory_promote.py` promueve exactamente el commit probado mediante `git update-ref`, detectando divergencia y cambios solo de documentación.
- **Releases CalVer *forward-only***: `factory_calver.py` valida y calcula tags monotónicos `vYYYY.MM.DD.N`.
- **Deploy Card Gate sin promedios**: `factory_deploy_gate.py` verifica tarjetas UI y endpoints post-despliegue con URLs seguras y timeout acotado (`1..10s`).
- **Auditoría determinista de borradores LLM (`untrusted`)**: `factory_llm_audit.py` detecta secretos/PII, marcadores de autopublicación, referencias a rutas inexistentes y afirmaciones sin cita comprobable.
- **Orquestación E2E sin duplicación**: compone `tracker_adapter.py`/`backlog.py`, `stitch-loop`/`DESIGN.md`, `ci_local.py`/`ci_status.py` y `pr_steward.py` cuando el núcleo está instalado; en solitario opera al 100 % emitiendo aviso no bloqueante.

## Inventario

- **4 skills lazy**: `factory-pipeline-ci`, `factory-promote-calver`, `factory-deploy-and-llm-gate`, `factory-e2e-orchestrator`.
- **2 subagentes de solo lectura**: `factory-pipeline-reviewer`, `factory-release-evaluator`.
- **3 comandos slash (Claude Code)**: `/factory-check`, `/factory-promote`, `/factory-gate`.
- **6 scripts stdlib `$0`**: `factory_core_bridge.py`, `factory_promote.py`, `factory_calver.py`, `factory_deploy_gate.py`, `factory_llm_audit.py`, `factory_pipeline_scaffold.py`.
- **4 plantillas**: `woodpecker-pr.yaml.tmpl`, `woodpecker-promote.yaml.tmpl`, `deploy-cards.example.json`, `TEMPLATE_FACTORY_LLM_AUDIT.md`.

## Instalación

```bash
python3 ../install.py aecb-factory --clean
```

```text
/plugin install aecb-factory@aecb-factory
```

## Licencia

Distribuido bajo licencia [`MIT`](../LICENSE).
