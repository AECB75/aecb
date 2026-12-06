# Scope Sheet, Matriz RACI y Criterios ASVS / SSDF

## 1. Scope Sheet de verificación (`TEMPLATE_SECURITY_REQUIREMENT_AND_SCOPE.md`)

- **Identificador del candidato**: `git_commit` exacto (`HEAD`), artefacto/versión y hash de política (`.governance/aecb-security.json`).
- **Superficie en alcance**: APIs, autenticación, persistencia/PII, workers/jobs, pipeline CI y dependencias.
- **Exclusiones explícitas**: componentes fuera de ámbito con justificación y fecha de revisión.

## 2. Matriz RACI mínima de salida

| Actividad | Desarrollo | AppSec / Privacidad | QA Evaluador | Operaciones |
| :--- | :---: | :---: | :---: | :---: |
| Remediación y tests positivos/negativos | **R** | C | I | I |
| Revisión AppSec / Privacidad / Exenciones | C | **A / R** | C | I |
| Evaluación QA no promediada (`release-gate`) | I | C | **R / A** | C |
| Despliegue, monitoreo y rollback contenido | C | I | C | **R / A** |

## 3. Alineación ASVS y NIST SSDF

- Cubrir verificación de requisitos (`SSDF PW.4`), pruebas estáticas/dinámicas y dependencias (`PW.7/PW.8`), evidencias reproducibles (`RV.1`) y criterios proporcionales al nivel **OWASP ASVS** del servicio (L1 base / L2 estándar con PII o negocio crítico).
