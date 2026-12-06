# Custodia SHA-256 de Evidencias, Acta de Decisión y Rollback Seguro

## 1. Custodia SHA-256 de evidencias

- Reunir en `evidences/` todas las salidas sanitizadas (reportes JSON, logs de prueba sintéticos, verificación de backup y manifiestos).
- Generar e inspeccionar integridad antes del acta:
  - `python "<SECDEV_ROOT>/scripts/py/secdev_supply_hygiene.py" generate-manifest --root evidences`
  - `python "<SECDEV_ROOT>/scripts/py/secdev_supply_hygiene.py" verify-manifest --root evidences --manifest evidences/CUSTODY_SHA256.json`

## 2. Regla no promediada del Acta (`VERIFICATION_REPORT_AND_ACTA`)

- Cualquier control obligatorio (`VC-*`) en estado `Incumple` o `Pendiente`, o evidencia caducada de otro `git_commit`, implica decisión **`BLOQUEAR`**.
- Controles opcionales abiertos permiten **`APROBAR CON CONDICIONES`** con propietario y fecha límite declarados.
- Si `DOC-18` (`security_governance.py release-gate`) está presente, prevalece su veredicto automático; si está ausente, `secdev_core_bridge.py` documenta el aviso no bloqueante.

## 3. Tarjeta de Rollback Seguro (4 preguntas obligatorias — CA-11)

Antes de autorizar un rollback se responden explícitamente las 4 preguntas en `TEMPLATE_FIX_RECORD_AND_ROLLBACK.md` (validadas con `secdev_report_scaffold.py check-rollback`):

1. ¿Qué vulnerabilidad o defecto corregía el candidato?
2. ¿La versión previa reintroduce dicha vulnerabilidad u otra conocida?
3. Si reintroduce vulnerabilidad: **¿qué contención activa verificable** (feature flag desactivado, regla WAF, bloqueo de ruta) se aplica *antes* del rollback? *(Obligatoria: sin ella, el rollback se rechaza.)*
4. ¿Requiere reconstruir/firmar un nuevo artefacto en lugar de revertir binario?
