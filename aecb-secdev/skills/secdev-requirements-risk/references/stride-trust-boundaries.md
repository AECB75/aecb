# STRIDE + Trust Boundaries *(Estándar complementario)*

> **Etiqueta normativa**: guía complementaria de diseño para DFD y fronteras de confianza que refuerza el núcleo `3x3` + Zero Trust cuando el servicio expone múltiples actores o integraciones.

## Mapeo STRIDE → Controles base

| Categoría | Pregunta clave en frontera de confianza | Control de mitigación principal |
| :--- | :--- | :--- |
| **S — Spoofing** | ¿Puede un actor suplantar identidad o sesión? | AuthN fuerte, OAuth2/PKCE, firma JWT verificada, mTLS interno. |
| **T — Tampering** | ¿Pueden alterarse payloads, cookies o registros? | Integridad HMAC/AEAD, `HttpOnly`, esquemas estrictos y logs append-only. |
| **R — Repudiation** | ¿Puede negarse una acción sensible sin traza? | Audit log canónico `UTC Z` con `event_id` y `correlation_id` disociado de tokens. |
| **I — Information Disclosure** | ¿Se filtran PII, secretos, errores SQL o trazas? | DTOs proyectados (sin `SELECT *`), cabeceras pasivas, sanitización en error y log. |
| **D — Denial of Service** | ¿Un payload o consulta agota CPU/RAM/cuotas? | Límites de payload, timeouts `2s-5s`, paginación obligatoria y rate limiting. |
| **E — Elevation of Privilege** | ¿Un rol inferior alcanza recursos o acciones admin? | Validación AuthZ en servidor por objeto (`BOLA`) y función (`BFLA`). |

## Checklist rápida de DFD

- Todo cruce de frontera (`Cliente -> API`, `API -> Worker`, `Worker -> Storage`) debe mostrar mecanismo de AuthN/AuthZ y formato validado.
- Cualquier almacén de secretos o claves se representa aislado del almacén de aplicación.
