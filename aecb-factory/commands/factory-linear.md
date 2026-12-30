---
description: "Extrae IDs de Linear, planifica eventos de aecb-factory en el outbox idempotente y prepara la sincronización MCP o API."
---

# Comando `/factory-linear`

## Cuándo usarlo

Al abrir una PR, registrar el resultado de CI/deploy-gate o publicar una release CalVer en un repositorio con `tracker.provider` en `linear` o `dual`.

## Uso

```text
/factory-linear [status|extract|event <nombre>|sync|ack|quota] [opciones]
```

## Qué hacer

> Intérprete portátil: usa `python3`, o `python` si `python3` no está disponible en `PATH` (p. ej. Windows).

1. Comprobar configuración y estado con `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/py/factory_linear.py" status --repo . --json`.
2. Para eventos, ejecutar `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/py/factory_linear.py" event <evento> --repo . --auto-branch --mcp`.
3. Revisar el plan con `factory-linear-triager` antes de ejecutar `sync --apply` (solo bajo opt-in con `LINEAR_API_KEY` en entorno) o las llamadas MCP en Antigravity.

## Reglas

- Nunca leer secretos desde `.governance/aecb.json` (`token_env` es `ENV_ONLY`).
- Nunca crear bugs automáticos sin `--active` verificado por debajo de `250`.

## Paridad

Antigravity: cubierto por la skill `factory-linear-sync`, el subagente `factory-linear-triager` y el servidor MCP `linear_linear` (asimetría declarada de comandos slash en Claude Code).
