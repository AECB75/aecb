# Inventario de Riesgos, Privacidad y Ciclo de Claves

> **Artefacto agnóstico generado por `aecb-secdev` — datos sintéticos únicamente.**

## 1. Matriz de escenarios de riesgo (`3x3`)

| ID | Escenario de amenaza | Categoría / Frontera | Probabilidad (`1-3`) | Impacto (`1-3`) | Nivel | Control mitigador | Estado |
| :--- | :--- | :--- | :---: | :---: | :---: | :--- | :--- |
| `RK-01` | {{SCENARIO}} | {{BOUNDARY}} | `2` | `3` | Alto | {{MITIGATION}} | Abierto |

*(Nota: si se añade modelado STRIDE/DFD, indicarlo explícitamente como estándar complementario al núcleo `3x3` + Zero Trust.)*

## 2. Inventario de datos y retención (RGPD / LOPDGDD)

| Entidad / Campo | Clasificación | Base legitimadora / Finalidad | Cifrado | Retención máxima | Mecanismo purga/restore |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `{{DATA_ENTITY}}` | {{CLASSIFICATION}} | {{PURPOSE}} | AEAD / TLS | {{RETENTION}} | Verificado (`VC-04`) |

## 3. Ciclo de vida de claves (NIST SP 800-57)

| Clave / Uso | Tipo (`DEK`/`KEK`/`Signing`) | Almacén / KMS | Criptoperíodo | Procedimiento de rotación / compromiso |
| :--- | :--- | :--- | :--- | :--- |
| `{{KEY_NAME}}` | {{KEY_TYPE}} | {{KMS_STORE}} | {{ROTATION_DAYS}} | Rotación dual `A+B` sin indisponibilidad |

## 4. Notas sanitizadas

{{NOTES}}
