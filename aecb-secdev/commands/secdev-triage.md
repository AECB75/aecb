---
description: "Triaje AppSec y DAST pasivo: análisis taint, OWASP 2025/API 2023, SCA/VEX e inspección HTTP loopback fail-closed."
---

# Comando `/secdev-triage`

## Cuándo usarlo

Para auditar hallazgos SAST/SCA, revisar controles AppSec de endpoints o inspeccionar cabeceras y cookies de un servicio local/staging de forma estrictamente pasiva.

## Uso

```text
/secdev-triage [--url http://127.0.0.1:<PORT>/]
```

## Qué hacer

> Intérprete portátil: usa `python3`, o `python` si `python3` no está disponible en `PATH` (p. ej. Windows).

1. Lanzar al subagente de solo lectura `secdev-appsec-reviewer` apoyado en las skills `secdev-appsec-controls` y `secdev-code-dast-triage`.
2. Si se indica una URL de prueba local (`127.0.0.1` / `localhost`), ejecutar:
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/py/secdev_http_audit.py" --url <URL> --json` (o `python`)
3. Consolidar hallazgos con análisis taint en 8 pasos y plan VEX/upgrade en 7 fases.

## Reglas

- Prohibido ejecutar `secdev_http_audit.py` contra producción o hosts externos sin `--allow-nonlocal-staging` ni realizar fuzzing/ataques activos.
- Recordar aislar `pip-audit -r` si se inspeccionan manifiestos Python no confiables.

## Paridad

Antigravity: cubierto por las skills `secdev-appsec-controls` y `secdev-code-dast-triage` junto al subagente `secdev-appsec-reviewer` (asimetría declarada de comandos slash en Claude Code).
