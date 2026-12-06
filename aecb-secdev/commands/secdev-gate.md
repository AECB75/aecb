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

> Intérprete portátil: usa `python3`, o `python` si `python3` no está disponible en `PATH` (p. ej. Windows).

1. Comprobar disponibilidad de `DOC-18` mediante `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/py/secdev_core_bridge.py" --root .` (o `python`) y, si existe, evaluar `python3 <ruta_security_governance.py> release-gate --repo .` (o `python`).
2. Si existe directorio de evidencias y manifiesto, verificar integridad:
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/py/secdev_supply_hygiene.py" verify-manifest --root <dir> --manifest <dir>/CUSTODY_SHA256.json` (o `python`)
3. Si se evalúa un rollback, validar la tarjeta de 4 preguntas con `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/py/secdev_report_scaffold.py" check-rollback --text-file <fichero.md>` (o `python`) y consolidar el veredicto con `secdev-qa-evaluator`.

## Reglas

- Decisión sin promedios: cualquier control obligatorio en `Incumple`/`Pendiente` o rollback vulnerable sin contención activa resulta en `BLOQUEAR`.
- Sanitizar siempre salidas y plantillas antes de escribir en disco.

## Paridad

Antigravity: cubierto por la skill `secdev-qa-release-gate` y el subagente `secdev-qa-evaluator` compartiendo los mismos scripts y plantillas (asimetría declarada de comandos slash en Claude Code).
