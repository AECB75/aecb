---
description: "Evalúa o ejecuta promoción fast-forward atómica del commit probado y calcula/valida tags CalVer forward-only."
---

# Comando `/factory-promote`

## Cuándo usarlo

Al comprobar si un commit probado de `main` puede avanzar a `sandbox` por *fast-forward* o al calcular el siguiente tag CalVer `vYYYY.MM.DD.N`.

## Uso

```text
/factory-promote [--source main] [--target sandbox] [--commit <sha>] [--skip-docs-only] [--apply]
```

## Qué hacer

> Intérprete portátil: usa `python3`, o `python` si `python3` no está disponible en `PATH` (p. ej. Windows).

1. Ejecutar `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/py/factory_promote.py" check --repo . --source <source> --target <target> [--commit <sha>] [--skip-docs-only] --json`.
2. Solo con `--apply` explícito y estado `READY`, ejecutar `promote --apply`.
3. Calcular o validar la versión con `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/py/factory_calver.py" next --repo . --json`.

## Reglas

- Prohibido forzar el avance de ramas divergidas.
- No aplicar cambios de rama sin confirmación cuando el usuario solo pide diagnóstico.

## Paridad

Antigravity: cubierto por la skill `factory-promote-calver` usando los mismos scripts (asimetría declarada de comandos slash en Claude Code).
