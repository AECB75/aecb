---
name: steward
description: "Post-PR local $0 steward: check gh pr view/checks, ci_local.py, rebase conflicts and comments."
disable-model-invocation: true
---

# Steward (Post-PR Local $0)

Plantilla de skill de proyecto para seguimiento post-PR en Claude Code con presupuesto `$0`.

## Cuándo usarlo

- Cuando una PR abierta tiene checks fallidos o pendientes, conflictos de rebase frente a la rama base o comentarios de revisión por atender.

## Uso

```bash
python scripts/py/pr_steward.py inspect [--pr <N>] [--json]
python scripts/py/pr_steward.py run [--pr <N>] [--max-iters 3] [--spend-cap 0]
python scripts/py/pr_steward.py stop [--pr <N>]
```

Si `scripts/py/pr_steward.py` no está copiado en el repositorio consumidor, invoca el del plugin `${CLAUDE_PLUGIN_ROOT}/scripts/py/pr_steward.py` o `aecb pr-steward`.

## Qué hacer

1. Ejecuta `inspect` y revisa el diagnóstico (`local_ci_ok`, `failing_remote_checks`, `has_rebase_conflict`, `pending_comments`).
2. Ajusta los topes del proyecto en `.governance/aecb.json` bajo `pr_steward` (`max_iters`, `spend_cap_usd`, `max_minutes`, `token_cap`, `auto_rebase`).
3. Respeta `workflow.mode`: en `manual` propone y pregunta; en `auto` corrige dentro de los topes y detiene con `stop` ante cualquier bloqueo.

## Reglas

1. No fuerces merge con checks en rojo, pendientes, conflictos o comentarios abiertos.
2. En Claude Code puedes ocultar o desactivar esta capacidad por proyecto con `skillOverrides` (`"ship-local": "off"`, `"steward": "off"`) en `.claude/settings.json`.

## Paridad

Motor compartido con `aecb-agy` (`aecb pr-steward` en `scripts/py/pr_steward.py`). Asimetría: `skillOverrides` en `.claude/settings.json` aplica únicamente a Claude Code.
