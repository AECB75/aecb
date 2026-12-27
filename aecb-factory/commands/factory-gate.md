---
description: "Ejecuta el deploy card gate sin promedios y audita borradores LLM untrusted antes de aprobar una entrega."
---

# Comando `/factory-gate`

## Cuándo usarlo

Después de un despliegue en `sandbox` o `live`, o antes de revisar un resumen de pipeline generado por un LLM local.

## Uso

```text
/factory-gate [--manifest deploy-cards.json] [--dry-run] [--draft <borrador.md>]
```

## Qué hacer

> Intérprete portátil: usa `python3`, o `python` si `python3` no está disponible en `PATH` (p. ej. Windows).

1. Ejecutar `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/py/factory_deploy_gate.py" --manifest <manifest> [--dry-run] --json`.
2. Si se indica `--draft`, ejecutar `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/py/factory_llm_audit.py" --input <draft> --repo . --require-citations --json`.
3. Consolidar el veredicto con `factory-release-evaluator`.

## Reglas

- Cualquier tarjeta obligatoria fallida produce `BLOQUEAR`; prohibido promediar.
- Tratar todo borrador LLM como `untrusted` y nunca autopublicarlo.

## Paridad

Antigravity: cubierto por la skill `factory-deploy-and-llm-gate` y el subagente `factory-release-evaluator` usando los mismos scripts (asimetría declarada de comandos slash en Claude Code).
