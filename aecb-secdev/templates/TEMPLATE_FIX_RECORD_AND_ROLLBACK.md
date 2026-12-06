# Ficha de Corrección y Tarjeta de Rollback Seguro

> **Regla obligatoria (`CA-11`)**: si el rollback reintroduce una vulnerabilidad conocida, requiere medida de contención previa verificable antes de aprobar el retroceso.

## 1. Registro de corrección (`RC`)

- **Identificador de hallazgo / CVE**: `{{FINDING_ID}}`
- **Causa raíz y alcance**: {{ROOT_CAUSE}}
- **Cambio aplicado + test negativo de regresión**: {{FIX_SUMMARY}}

## 2. Tarjeta de Rollback Seguro (4 preguntas obligatorias)

- ¿Qué vulnerabilidad o defecto corrige?: {{VULN_FIXED}}
- ¿Se reintroduce vulnerabilidad conocida al revertir?: {{PRIOR_VULN_REOPENED}}
- Contención previa obligatoria (flag/WAF/desactivación de flujo): {{CONTAINMENT_MEASURE}}
- ¿Requiere rebuild o nuevo artefacto firmado?: {{REBUILD_NEEDED}}

## 3. Notas sanitizadas

{{NOTES}}
