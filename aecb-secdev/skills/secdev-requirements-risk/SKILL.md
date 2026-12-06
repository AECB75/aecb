---
name: secdev-requirements-risk
description: "Modelado 3x3 de riesgos, límites Zero Trust, STRIDE complementario y matriz de datos/claves antes de implementar cambios."
---

# Requisitos de Seguridad y Modelado de Riesgos (`secdev-requirements-risk`)

## Cuándo usarla

Al iniciar el diseño de un servicio, funcionalidad con PII/credenciales o cambio de arquitectura para fijar requisitos de seguridad, matriz `3x3` y fronteras de confianza antes de escribir código.

## Uso

- Cargar esta skill en Fase 1/2 y apoyarse en las guías en `references/`:
  - [references/risk-matrix-3x3-zero-trust.md](references/risk-matrix-3x3-zero-trust.md)
  - [references/stride-trust-boundaries.md](references/stride-trust-boundaries.md)
- Instanciar la ficha y matriz inicial con `secdev_report_scaffold.py scaffold --kind scope` y `--kind risk`.

## Qué hacer

1. Delimitar el inventario de activos, flujos de datos, actores y fronteras Zero Trust (`Público → DMZ → Interno → Datos`).
2. Evaluar escenarios con la matriz de probabilidad/impacto `3x3` (`Bajo`/`Medio`/`Alto`) y mapear requisitos verificables de mitigación.
3. Aplicar opcionalmente la lista de verificación complementaria STRIDE + DFD descrita en `references/stride-trust-boundaries.md`.
4. Verificar la presencia opcional del núcleo `DOC-18` ejecutando `python "<SECDEV_ROOT>/scripts/py/secdev_core_bridge.py"`.

## Reglas

- Ningún escenario crítico o alto puede quedar sin propietario ni fecha objetivo.
- Prohibido introducir PII real o secretos en diagramas, inventarios o ficheros de alcance.
- Cuando se utilice STRIDE/DFD, etiquetarlo explícitamente como estándar complementario al núcleo `3x3` + Zero Trust.

## Paridad

Claude Code: skill homónima `secdev-requirements-risk` en `aecb-secdev` y comando `/secdev-check`.
