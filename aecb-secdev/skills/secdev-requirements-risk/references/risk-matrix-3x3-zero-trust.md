# Matriz de Riesgos `3x3` y Límites Zero Trust

## 1. Matriz de probabilidad e impacto (`3x3`)

| Probabilidad \ Impacto | Bajo (`1`) | Medio (`2`) | Alto (`3`) |
| :--- | :--- | :--- | :--- |
| **Alta (`3`)** | Medio (`3`) | Alto (`6`) | Crítico (`9`) |
| **Media (`2`)** | Bajo (`2`) | Medio (`4`) | Alto (`6`) |
| **Baja (`1`)** | Bajo (`1`) | Bajo (`2`) | Medio (`3`) |

- **Crítico (`9`)**: bloqueo inmediato de salida; exige control preventivo y prueba positiva/negativa.
- **Alto (`6`)**: mitigación obligatoria previa a despliegue con responsable y fecha.
- **Medio (`3–4`)**: planificado con control compensatorio verificable y SLA acotado.
- **Bajo (`1–2`)**: aceptable documentado con revisión periódica.

## 2. Fronteras de confianza Zero Trust

1. **Perímetro externo / Cliente** → nunca confiar en identidad declarada, cabeceras de cliente, tokens sin verificar o rutas enviadas por navegador/móvil.
2. **Ingress / API Gateway** → termina TLS, aplica cuotas de tasa/tamaño, valida cabeceras y pasa identidad verificada.
3. **Aplicación / Dominio** → verifica AuthZ por objeto y acción en cada petición (*deny by default*), parametrización y aislamiento de tenants.
4. **Datos / KMS / Colas** → mínimo privilegio de rol por servicio, cifrado en tránsito y en reposo, claves rotadas y logs sin PII/secretos.

## 3. Flujo de requisitos verificables

Cada amenaza priorizada produce un par `(requisito_positivo, criterio_negativo_rechazo)` en `TEMPLATE_SECURITY_REQUIREMENT_AND_SCOPE.md`.
