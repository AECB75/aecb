# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `otel_statusline_html`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_otel_statusline_html.md` (Issue `#260`)

---

## 0. Estado actual

Esta entrega añade exportación `--html` autocontenida y segura frente a XSS en los tres auditores principales mediante `scripts/py/audit_html.py`, soporte opt-in de enlaces clicables OSC 8 y caché atómica por `session_id` en `scripts/py/aecb_statusline.py`, escaneo estático `SEC-HTML-XSS` en `scripts/py/security_audit.py` y la receta de telemetría OpenTelemetry local `$0` en `MANUAL_ui.md` (`100 % Python 3.12+ stdlib`, `0` dependencias nuevas).

## 1. Contexto y objetivos

- **Problema**: Faltaban reportes HTML estáticos portables en los auditores extensos, enlaces clicables OSC 8 y caché por sesión en la status line, y una guía local `$0` para exportar métricas/logs OTel.
- **Objetivo**: Documentar los cambios funcionales, de seguridad y de paridad entre `aecb-agy` y `aecb-cc` para la Issue `#260`.
- **Alcance**: Plan [`PLAN_otel_statusline_html.md`](../06-backlog/plans/PLAN_otel_statusline_html.md), estas notas de versión y [`MANUAL_ui.md`](../04-operations/runbooks/MANUAL_ui.md).
- **Fuera de alcance**: Configurar servicios externos de observabilidad o editar manualmente los espejos de `aecb-cc/`.

## 2. Notas de versión (`#260`)

- **feat**:
  - `scripts/py/audit_html.py` (espejado en `aecb-cc/scripts/py/`): renderizador HTML5 estático autocontenido (`<= 220` L), CSS inline mínimo, `0` CDNs externos, `0` `<script>`, cabecera CSP `default-src 'none'; style-src 'unsafe-inline'`, escape estricto `html.escape(str(val), quote=True)` y escritura atómica con `file_lock.write_atomic`.
  - `scripts/py/workspace_audit.py`, `scripts/py/harness_audit.py` y `scripts/py/audit_eval.py`: nueva bandera opcional `--html [RUTA]` (sin ruta emite HTML limpio por `stdout`; en `workspace_audit.py` redirige logs y subprocesos delegados a `stderr`).
  - `scripts/py/aecb_statusline.py`: soporte opt-in `--osc8` / `ui.osc8` (`AECB_UI_OSC8`) con validación estricta de esquemas `https://`, `http://` y `file://`, rechazo de caracteres de control y credenciales embebidas; caché atómica por `session_id` (`--refresh-interval` / `ui.refresh_interval`) con clave SHA-256 segura. `--plain` desactiva siempre colores y OSC 8.
  - `scripts/py/security_audit.py`: añade `.html` a `SCANNED_EXTENSIONS` y `scan_html_xss` (`SEC-HTML-XSS`) para detectar `<script>`, URIs peligrosas, manejadores inline y recursos externos.
  - `doc/04-operations/runbooks/MANUAL_ui.md`: documenta `ui.osc8`, `ui.refresh_interval`, `statusLine.refreshInterval`, `--html` y la receta OpenTelemetry local `$0` (`OTEL_METRICS_INCLUDE_REPOSITORY`, `OTEL_RESOURCE_INCLUDE_HOST`, `otelHeadersHelper`).
  - Tests: nuevo `scripts/py/tests/test_audit_html.py` y ampliaciones en `scripts/py/tests/test_aecb_ui.py` y `scripts/py/tests/test_security_audit.py`.
- **Retrocompatibilidad**: `100 % retrocompatible` (`--osc8` y `ui.refresh_interval` apagados por defecto; `--plain` mantiene salida exacta sin escapes; `UiSettings` conserva compatibilidad posicional con los 6 argumentos previos).

## 3. Espina documental

- [x] Sin ADR nuevo: extensión compatible con la arquitectura de `aecb_ui.py`, `audit_eval.py` y `security_audit.py`.
- [x] Runbook `MANUAL_ui.md` actualizado.
- [x] Diagrama Mermaid incluido en `PLAN_otel_statusline_html.md`.
- [x] `TODO.md` y archivo en `doc/06-backlog/done/` actualizados con `archive_todo.py`.
- [x] Postmortem no requerido (rama `feat/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: ningún documento cita scripts, rutas o flujos inexistentes (validado con `map_docs.py` y `consumer_refs.py`).

## 5. Paridad aecb-agy ↔ aecb-cc

Todos los módulos modificados y `audit_html.py` se editan exclusivamente en la raíz y se sincronizan hacia `aecb-cc/scripts/py/` mediante `sync_harness.py`.

## 6. Preguntas abiertas

- **P-01**: Sin preguntas abiertas para `#260`.

## 7. Referencias

- [`PLAN_otel_statusline_html.md`](../06-backlog/plans/PLAN_otel_statusline_html.md)
- [`MANUAL_ui.md`](../04-operations/runbooks/MANUAL_ui.md)
- [`scripts/py/audit_html.py`](../../scripts/py/audit_html.py)
- Issue `#260`
