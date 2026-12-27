---
name: factory-pipeline-ci
description: "Plantillas y validación de pipelines Woodpecker ($0) de solo lectura y promoción sin secretos literales ni force-push."
---

# Pipelines CI/CD Woodpecker Agnósticos (`factory-pipeline-ci`)

## Cuándo usarla

Al inicializar o auditar pipelines `.woodpecker/*.yaml` para verificación de PR de solo lectura o promoción *fast-forward*, asegurando presupuesto `$0` y cero fugas de secretos.

## Uso

- `python "<FACTORY_ROOT>/scripts/py/factory_pipeline_scaffold.py" init --dest . --template all`
- `python "<FACTORY_ROOT>/scripts/py/factory_pipeline_scaffold.py" validate --repo . --json`
- Con núcleo presente: `python "<CORE_ROOT>/scripts/py/ci_local.py" run` y `ci_status.py`.

## Qué hacer

1. Comprobar el núcleo con `factory_core_bridge.py --root .`; en ausencia, continuar en modo autónomo con aviso no bloqueante.
2. Copiar las plantillas necesarias (`woodpecker-pr`, `woodpecker-promote`, `deploy-cards`, `llm-audit`) preservando ficheros existentes salvo `--force`.
3. Validar `.woodpecker/*.yaml|*.yml` y `deploy-cards.json` verificando `from_secret:`, ausencia de `docker.sock` en PR y ausencia de `git push --force`.
4. Solicitar revisión de `factory-pipeline-reviewer` antes de proponer cambios en pipelines.

## Reglas

- Ningún pipeline PR puede montar `/var/run/docker.sock` ni exponer claves de despliegue.
- Prohibido escribir credenciales literales en YAML: usar únicamente `from_secret:`.

## Paridad

Claude Code: skill homónima `factory-pipeline-ci` en `aecb-factory`, comando `/factory-check` y subagente `factory-pipeline-reviewer`.

## Gotchas

- `init` no sobrescribe `.woodpecker/pr.yaml` existente si no pasas `--force`; revisa diferencias antes de reemplazarlo.
- `validate` informa `tracker.provider` y `design.design_md` desde `.governance/aecb.json` sin exigirlos.
