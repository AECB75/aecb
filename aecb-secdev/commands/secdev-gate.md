---
description: "Evaluación QA de salida no promediada, verificación de custodia SHA-256, acta y validación de rollback con contención."
---

# Comando `/secdev-gate`

## Cuándo usarlo

Antes de aprobar una release o al preparar un acta de verificación técnica y validar un rollback seguro con contención activa.

## Uso

```text
/secdev-gate [--rollback <fichero.md>] [--evidences <dir>]
```

## Qué hacer

1. Comprobar disponibilidad de `DOC-18` mediante `python "${CLAUDE_PLUGIN_ROOT}/scripts/py/secdev_core_bridge.py" --root .` y, si existe, evaluar `security_governance.py release-gate --repo .`.
2. Si existe directorio de evidencias y manifiesto, verificar integridad:
   `python "${CLAUDE_PLUGIN_ROOT}/scripts/py/secdev_supply_hygiene.py" verify-manifest --root <dir> --manifest <dir>/CUSTODY_SHA256.json`
3. Si se evalúa un rollback, validar la tarjeta de 4 preguntas con `secdev_report_scaffold.py check-rollback --text-file <fichero.md>` y consolidar el veredicto con `secdev-qa-evaluator`.

## Reglas

- Decisión sin promedios: cualquier control obligatorio en `Incumple`/`Pendiente` o rollback vulnerable sin contención activa resulta en `BLOQUEAR`.
- Sanitizar siempre salidas y plantillas antes de escribir en disco.

## Paridad

Antigravity: cubierto por la skill `secdev-qa-release-gate` y el subagente `secdev-qa-evaluator` compartiendo los mismos scripts y plantillas (asimetría declarada de comandos slash en Claude Code).
