---
name: secdev-privacy-logging
description: "Privacidad RGPD/LOPDGDD por defecto, ciclo NIST de claves, esquema canónico de audit logs y catálogo de alertas."
---

# Privacidad por Defecto y Logs de Auditoría (`secdev-privacy-logging`)

## Cuándo usarla

Al modelar entidades con datos personales, definir retención/supresión, rotación de claves NIST SP 800-57 o implementar y auditar logs de auditoría y alertas de seguridad.

## Uso

- Guías y esquema en `references/`:
  - [references/privacy-gdpr-key-lifecycle.md](references/privacy-gdpr-key-lifecycle.md)
  - [references/audit-event.schema.json](references/audit-event.schema.json)
  - [references/alerting-catalog.md](references/alerting-catalog.md)
- Controles deterministas `$0`:
  - `python "<SECDEV_ROOT>/scripts/py/secdev_privacy_audit.py" --root .`
  - `python "<SECDEV_ROOT>/scripts/py/secdev_log_schema_check.py" --input audit.jsonl`

## Qué hacer

1. Ejecutar `secdev_privacy_audit.py` para detectar volcados de `request.body`/`__dict__`, `SELECT *`, tokens efímeros sin TTL, JWTs o PII real sin marcador sintético.
2. Validar eventos JSONL con `secdev_log_schema_check.py` (timestamp `UTC Z`, `event_id` único sin duplicados en reintentos, `correlation_id` disociado de tokens, vocabulario controlado y reconciliación).
3. Revisar retención mínima, cifrado/rotación de claves y envío íntegro de alertas con el subagente `secdev-privacy-architect`.

## Reglas

- Nunca usar tokens de sesión o JWTs como `correlation_id`.
- Toda exportación o log debe filtrar secretos y PII antes de salir o persistirse.

## Paridad

Claude Code: skill homónima `secdev-privacy-logging` en `aecb-secdev`, comando `/secdev-check` y subagente `secdev-privacy-architect`.
