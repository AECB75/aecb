# Inspección HTTP Pasiva (`secdev_http_audit.py`) y Guía OWASP ZAP Pasiva

## 1. Inspector HTTP pasivo `$0` (`secdev_http_audit.py`)

- **Alcance seguro**: exclusivamente peticiones de lectura (`GET`/`HEAD`/`OPTIONS`) con timeout de `2s–5s`, cero reintentos y bloqueo fail-closed contra URLs externas no autorizadas o marcadas como producción (`prod`/`production`/`live`).
- **Comprobaciones**:
  - Cabeceras: `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options`, `Referrer-Policy` y `Strict-Transport-Security` (en HTTPS).
  - Cookies (`Set-Cookie`): `HttpOnly`, `SameSite` y `Secure` (en HTTPS).
  - Errores (`401`/`403`/`404`/`405`/`500`): ausencia de stack traces, mensajes internos o trazas SQL.

## 2. Guía documental para OWASP ZAP en modo pasivo

1. Ejecutar siempre contra entorno local o staging efímero autorizado; **nunca** lanzar escaneo activo contra producción.
2. Utilizar baseline pasivo (`zap-baseline.py` o perfil *Safe/Passive Scan Only*) con tiempo acotado sobre especificación OpenAPI o navegación smoke.
3. Correlacionar únicamente alertas confirmadas (cabeceras, cookies, CORS, exposición de información) con los controles AppSec antes de abrir exenciones o tareas de remediación.
