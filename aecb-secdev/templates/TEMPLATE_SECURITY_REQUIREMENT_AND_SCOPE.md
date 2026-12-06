# Ficha de Requisitos de Seguridad y Alcance (*Scope Sheet*)

> **Artefacto agnóstico generado por `aecb-secdev` — cero PII o credenciales reales.**

## 1. Identificación del candidato

| Campo | Valor |
| :--- | :--- |
| **Servicio / Componente** | `{{SERVICE_NAME}}` |
| **Commit candidato (`HEAD`)** | `{{GIT_COMMIT}}` |
| **Versión / Artefacto** | `{{ARTIFACT}}` |
| **Política de seguridad (`SHA-256`)** | `{{POLICY_SHA256}}` |

## 2. Fronteras de confianza y alcance

- **En alcance**: {{IN_SCOPE}}
- **Fuera de alcance (con justificación)**: {{OUT_OF_SCOPE}}
- **Zonas Zero Trust**: `Público → Ingress/DMZ → Aplicación/Dominio → Datos/KMS`

## 3. Requisitos verificables de seguridad

| ID | Requisito positivo (comportamiento esperado) | Criterio negativo (rechazo / fallo seguro) | Propietario | Estado |
| :--- | :--- | :--- | :--- | :--- |
| `RS-01` | {{REQ_POS}} | {{REQ_NEG}} | {{OWNER}} | Pendiente |

## 4. Notas sanitizadas

{{NOTES}}
