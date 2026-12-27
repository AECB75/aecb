---
description: "Inicializa o valida plantillas Woodpecker ($0) y detecta los módulos del núcleo aecb disponibles."
---

# Comando `/factory-check`

## Cuándo usarlo

Al preparar o auditar los pipelines `.woodpecker/*.yaml` y `deploy-cards.json` de un repositorio antes de abrir una PR.

## Uso

```text
/factory-check [--init [all|woodpecker-pr|woodpecker-promote|deploy-cards|llm-audit]]
```

## Qué hacer

> Intérprete portátil: usa `python3`, o `python` si `python3` no está disponible en `PATH` (p. ej. Windows).

1. Comprobar módulos del núcleo con `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/py/factory_core_bridge.py" --root . --json`.
2. Si se pide `--init`, ejecutar `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/py/factory_pipeline_scaffold.py" init --dest . --template <nombre>`.
3. Validar el repositorio con `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/py/factory_pipeline_scaffold.py" validate --repo . --json` y revisar hallazgos con `factory-pipeline-reviewer`.

## Reglas

- Preservar ficheros existentes salvo confirmación explícita de `--force`.
- Rechazar secretos literales, `docker.sock` en PR y `git push --force`.

## Paridad

Antigravity: cubierto por la skill `factory-pipeline-ci` y el subagente `factory-pipeline-reviewer` usando los mismos scripts (asimetría declarada de comandos slash en Claude Code).
