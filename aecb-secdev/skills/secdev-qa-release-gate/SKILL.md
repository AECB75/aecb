---
name: secdev-qa-release-gate
description: "Pruebas de verificación QA, ciclo purga/restore, alertas E2E, custodia SHA-256, actas y rollback seguro con contención."
---

# Verificación QA, Custodia de Evidencias y Rollback Seguro (`secdev-qa-release-gate`)

## Cuándo usarla

Antes de aprobar una salida a producción (`release-gate`), consolidar informe técnico/acta de decisión, verificar restauración de copias o documentar un rollback sin reabrir vulnerabilidades.

## Uso

- Guías detalladas en `references/`:
  - [references/scope-raci-asvs-ssdf.md](references/scope-raci-asvs-ssdf.md)
  - [references/canary-purge-restore-alerts-e2e.md](references/canary-purge-restore-alerts-e2e.md)
  - [references/custody-acta-safe-rollback.md](references/custody-acta-safe-rollback.md)
- Validación y custodia `$0`:
  - `python "<SECDEV_ROOT>/scripts/py/secdev_supply_hygiene.py" verify-manifest --root evidences --manifest evidences/CUSTODY_SHA256.json`
  - `python "<SECDEV_ROOT>/scripts/py/secdev_report_scaffold.py" check-rollback --text-file rollback.md`

## Qué hacer

1. Reunir Scope Sheet, matriz RACI, evidencia positiva+negativa (`VC-01`..`VC-05`, ciclo purga/restore y alertas E2E en 4 etapas) y custodia SHA-256 verificada.
2. Consultar `secdev_core_bridge.py`: si `DOC-18` está presente, ejecutar `security_governance.py release-gate` (decisión sin promedios); si falta, emitir aviso no bloqueante y evaluar con los criterios locales.
3. Si procede rollback sobre una corrección de seguridad, exigir primero contención activa (`secdev_report_scaffold.py check-rollback`) y validar con `secdev-qa-evaluator`.

## Reglas

- Prohibido promediar controles obligatorios fallidos para aprobar una entrega.
- Todo rollback que reintroduzca un riesgo conocido queda bloqueado mientras no exista contención verificable.

## Paridad

Claude Code: skill homónima `secdev-qa-release-gate` en `aecb-secdev`, comando `/secdev-gate` y subagente `secdev-qa-evaluator`.
