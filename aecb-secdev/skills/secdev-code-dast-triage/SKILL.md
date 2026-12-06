---
name: secdev-code-dast-triage
description: "Triaje SAST/taint en 8 pasos, reglas Semgrep, Hotspots, SLA SCA con VEX/alcanzabilidad y auditoría HTTP pasiva."
---

# Triaje de Código, SCA/VEX y DAST Pasivo (`secdev-code-dast-triage`)

## Cuándo usarla

Al analizar hallazgos SAST/SCA, redactar reglas Semgrep locales, priorizar Security Hotspots o inspeccionar de forma pasiva cabeceras, cookies y respuestas de error en un entorno local/staging.

## Uso

- Guías detalladas en `references/`:
  - [references/taint-hotspots-semgrep.md](references/taint-hotspots-semgrep.md)
  - [references/sca-vex-upgrade.md](references/sca-vex-upgrade.md)
  - [references/dast-zap-passive.md](references/dast-zap-passive.md)
- Inspector HTTP pasivo local `$0`:
  `python "<SECDEV_ROOT>/scripts/py/secdev_http_audit.py" --url http://127.0.0.1:<PORT>/ --json`

## Qué hacer

1. Aplicar el triaje de *taint* en 8 pasos (`source → sanitización/validación → sink → contexto de ejecución`) distinguiendo vulnerabilidad explotable de falso positivo con evidencia.
2. Evaluar dependencias vulnerables (`SCA`) en 7 fases con justificantes VEX / análisis de alcanzabilidad (sin exenciones ciegas).
3. Ejecutar `secdev_http_audit.py` únicamente en loopback o staging autorizado para comprobar `Set-Cookie`, CSP/HSTS/`nosniff` y cero fugas de stack trace o SQL.

## Reglas

- **Advertencia `pip-audit -r` (RNF-03)**: resolver dependencias desde `requirements.txt` no confiables puede ejecutar código (`setup.py`/build hooks); aislar siempre en contenedor/sandbox sin secretos.
- Prohibido lanzar payloads activos, fuzzing o apuntar `secdev_http_audit.py` contra producción o hosts externos no autorizados (`fail-closed`).
- Reutilizar `sast_adapters.py` y `supply_chain_audit.py` cuando el núcleo `DOC-18` esté instalado.

## Paridad

Claude Code: skill homónima `secdev-code-dast-triage` en `aecb-secdev` y comando `/secdev-triage`.
