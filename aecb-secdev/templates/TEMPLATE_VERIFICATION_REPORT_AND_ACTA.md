# Informe de Verificación Técnica y Acta de Decisión (`Release Gate`)

> **Decisión no promediada**: todo control obligatorio en `Incumple` o `Pendiente`, o evidencia de otro commit, implica **`BLOQUEAR`**.

## 1. Identificación de salida

| Campo | Valor |
| :--- | :--- |
| **Artefacto candidato** | `{{ARTIFACT}}` |
| **Commit (`HEAD`)** | `{{GIT_COMMIT}}` |
| **Evaluador QA / Revisores RACI** | {{REVIEWERS}} |
| **Estado `DOC-18` (`release-gate`)** | {{DOC18_STATUS}} |

## 2. Resumen de verificaciones (`VC-01`..`VC-05` + locales)

| Control | Obligatorio | Estado | Evidencia positiva / negativa | Custodia SHA-256 |
| :--- | :---: | :--- | :--- | :--- |
| `VC-01` Supply Chain + Higiene | Sí | Pendiente | | |
| `VC-02` SAST / Taint / HTTP Pasivo | Sí | Pendiente | | |
| `VC-03` Exenciones VEX vigentes | Sí | Pendiente | | |
| `VC-04` Purga / Restore verificada | No | Pendiente | | |
| `VC-05` Audit Logs + Alertas E2E | No | Pendiente | | |

## 3. Veredicto final

- **Decisión**: `[ APROBAR | APROBAR CON CONDICIONES | BLOQUEAR ]`
- **Condiciones / Rollback contenido**: {{CONDITIONS}}

## 4. Notas sanitizadas

{{NOTES}}
