---
title: "**[P1] Alinear `aecb-secdev` con `release-gate` (`DOC-18`), integrar `detect_core()` y endurecer guardas/portabilidad**"
status: COMPLETED
completed_at: "2026-12-06 20:07:34"
---

# TODO: **[P1] Alinear `aecb-secdev` con `release-gate` (`DOC-18`), integrar `detect_core()` y endurecer guardas/portabilidad**

## 1. Descripción de la Tarea

- **Estado**: COMPLETED
- **Fecha de Finalización**: 2026-12-06 20:07:34

### Detalle Original

  <!-- aecb-task: id=audit-p1-secdev-release-gate-guards epic=auditoria-integral-2026-12-06 issue=218 -->
- **Motivación**: `TEMPLATE_VERIFICATION_REPORT_AND_ACTA.md` no cumple el esquema de columnas de `security_governance.py release-gate`, los 5 scripts de `aecb-secdev` no invocan `detect_core()`, `secdev_privacy_audit.py` desactiva emails con palabras clave en los primeros 400 bytes, `secdev_report_scaffold.py` acepta `{{CONTAINMENT_MEASURE}}` sin rellenar, `_core_candidates` ignora `CLAUDE_CONFIG_DIR` y los comandos slash de `aecb-secdev` usan `python` sin fallback `python3`.
- **Criterios de aceptación**: Rama sugerida `fix/aecb-secdev/release-gate-and-guards`; actas generadas por `aecb-secdev` pasan `security_governance.py release-gate`, modo degradado autónomo emite aviso desde sus scripts, regresiones cubiertas en `aecb-secdev/scripts/py/tests/` y `claude plugin validate` en verde.
- **Paridad**: Comportamiento consistente en `aecb-agy` y `aecb-cc` con y sin núcleo `DOC-18`.
- **Artefactos**: `aecb-secdev/templates/TEMPLATE_VERIFICATION_REPORT_AND_ACTA.md`, `aecb-secdev/scripts/py/secdev_core_bridge.py`, `aecb-secdev/scripts/py/secdev_privacy_audit.py`, `aecb-secdev/scripts/py/secdev_report_scaffold.py`, `aecb-secdev/scripts/py/secdev_supply_hygiene.py`, `aecb-secdev/scripts/py/secdev_log_schema_check.py`, `aecb-secdev/scripts/py/secdev_http_audit.py`, `aecb-secdev/commands/`.

## 2. Verificación y Criterios de Aceptación

- [x] Tarea implementada y verificada contra criterios de aceptación.

## 4. Metadatos de Integración y Commit

- **Rama / PR**: `fix/aecb-secdev/release-gate-and-guards`
- **Commit SHA**: `30d8925`
- **Fecha**: `2026-12-06 20:07:34`
- **Gobernanza**: Quality Gate A / markdownlint OK
