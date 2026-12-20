# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `otel_statusline_html`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_otel_statusline_html.md` (Issue `#260`)

---

## 0. Estado actual

Se parte de un repositorio **100 % Python 3.12+ stdlib** (`0` dependencias externas, `0` archivos `.ps1`/`.sh`/`.js`/`.ts`):

- [`scripts/py/workspace_audit.py`](../../../scripts/py/workspace_audit.py) (`788` L, límite Sonar `S104 <= 800`), [`scripts/py/harness_audit.py`](../../../scripts/py/harness_audit.py) (`510` L) y [`scripts/py/audit_eval.py`](../../../scripts/py/audit_eval.py) (`725` L) solo emiten texto o JSON, sin salida HTML estática.
- [`scripts/py/aecb_statusline.py`](../../../scripts/py/aecb_statusline.py) (`379` L) soporta colores ANSI y `--plain`, pero no enlaces clicables OSC 8 ni caché ligera por `session_id` con TTL configurable.
- [`doc/04-operations/runbooks/MANUAL_ui.md`](../../04-operations/runbooks/MANUAL_ui.md) no documenta exportación OpenTelemetry local (`$0`, `OTEL_METRICS_INCLUDE_REPOSITORY`, `OTEL_RESOURCE_INCLUDE_HOST`, `otelHeadersHelper`), `--osc8`, `refreshInterval` ni `--html`.
- [`scripts/py/security_audit.py`](../../../scripts/py/security_audit.py) no escanea archivos `.html` en busca de XSS o recursos externos.

## 1. Contexto y objetivos

- **Problema**: La Issue `#260` requiere informes HTML5 estáticos autocontenidos en los auditores extensos, soporte opt-in de enlaces OSC 8 y caché por `session_id` en la status line, y documentación operativa de telemetría OpenTelemetry local a coste `$0`.
- **Objetivo**: Implementar CA-01..CA-04 en Python 3.12+ stdlib puro, manteniendo `workspace_audit.py <= 800` L, `audit_eval.py <= 800` L, `audit_html.py <= 220` L, retrocompatibilidad total en `--plain`, SonarQube Rating A y paridad en `aecb-cc/` vía `sync_harness.py`.
- **Alcance**: `scripts/py/audit_html.py`, `scripts/py/workspace_audit.py`, `scripts/py/harness_audit.py`, `scripts/py/audit_eval.py`, `scripts/py/aecb_statusline.py`, `scripts/py/security_audit.py`, `scripts/py/sync_harness.py`, `doc/04-operations/runbooks/MANUAL_ui.md`, tests y artefactos de ciclo de vida.
- **Fuera de alcance**: Instalar o ejecutar Alloy/Loki/Grafana en el repo; introducir dependencias Python externas o JS/CDN; editar espejos en `aecb-cc/` manualmente.

## 2. Diseño

```mermaid
flowchart LR
    WA["workspace_audit.py --html"] --> AH["audit_html.py (<=220L, CSP, escape)"]
    HA["harness_audit.py --html"] --> AH
    AE["audit_eval.py --html"] --> AH
    AH --> SA["security_audit.py (SEC-HTML-XSS)"]
    SL["aecb_statusline.py (--osc8, --refresh-interval)"] --> FL["file_lock.write_atomic"]
    DOC["MANUAL_ui.md (OTel $0, OSC 8, refreshInterval, --html)"] --> SYNC["sync_harness.py -> aecb-cc/"]
```

- **CA-01 (`audit_html.py` + flag `--html`)**:
  - Nuevo helper `scripts/py/audit_html.py` (`<= 220` L, añadido a `MIRRORED_PY_MODULES`) con CSS inline mínimo, `0` CDNs, `0` `<script>`, CSP `default-src 'none'; style-src 'unsafe-inline'`, escape estricto `html.escape(str(val), quote=True)` y escritura atómica con `file_lock.write_atomic`.
  - Bandera `--html [RUTA]` (`nargs="?"`, `const="-"`, stdout limpio si se omite ruta) en `workspace_audit.py`, `harness_audit.py` y `audit_eval.py`. En `workspace_audit.py` redirige logs y subprocesos delegados a `stderr` cuando `--html` escribe a `stdout`.
- **CA-02 (`aecb_statusline.py`)**:
  - `is_safe_osc8_url` permite solo `https://`, `http://` y `file://`, rechaza caracteres de control (`< 0x20`, `0x7F..0x9F`), espacios, host vacío y credenciales embebidas (`user:pass@`).
  - `osc8_link` envuelve `branch` (`.../tree/<rama>`), `task` (`#<issue>` → `.../issues/<issue>`) y `context` (`file://` del `transcript_path` existente) solo cuando `osc8=True`. `--plain` fuerza siempre `color=False` y `osc8=False`.
  - Caché ligera por `session_id`/`conversation_id` (`ui.refresh_interval` / `--refresh-interval`, clave SHA-256 truncada sin *path traversal*, escritura atómica vía `file_lock.write_atomic` y verificación de `(color, osc8)` y TTL).
- **CA-03 (`MANUAL_ui.md`)**:
  - Documenta `ui.osc8`, `ui.refresh_interval`, `statusLine.refreshInterval`, `--html`, y receta OpenTelemetry local `$0` (`OTEL_METRICS_INCLUDE_REPOSITORY`, `OTEL_RESOURCE_INCLUDE_HOST`, `otelHeadersHelper`, compatible con Alloy/Loki/Grafana u OTLP propio).
- **CA-04 (Tests y `security_audit.py`)**:
  - `security_audit.py` añade `.html` a `SCANNED_EXTENSIONS` y regla `SEC-HTML-XSS` (`scan_html_xss`) contra `<script>`, `javascript:`/`vbscript:`/`data:text/html`, manejadores inline `on*=` y recursos externos `http(s)://`/`@import`.
  - Pruebas TDD en `test_audit_html.py`, `test_aecb_ui.py` y `test_security_audit.py`.

## 3. Pasos (TDD)

- [x] **RED**: Escribir tests en `test_audit_html.py`, `test_aecb_ui.py` y `test_security_audit.py`; verificar fallo inicial.
- [x] **GREEN**: Crear `audit_html.py`, registrar en `sync_harness.py`, añadir `scan_html_xss` en `security_audit.py`, cablear `--html` en los 3 auditores y añadir OSC 8 + caché por sesión en `aecb_statusline.py`.
- [x] **REFACTOR**: Compactar `audit_html.py` (`<= 220` L), mantener `workspace_audit.py` y `audit_eval.py` (`<= 800` L), corregir CSP sin escapar comillas simples y usar clave snake_case `ui.refresh_interval`.
- [x] **VERIFY**: Actualizar `MANUAL_ui.md`, ejecutar `sync_harness.py`, archivar `#260` y correr todos los gates del repositorio.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Reutiliza `audit_html.py` y `file_lock.write_atomic`, 100 % stdlib y retrocompatible con `--plain` y CLI actual | `F-01` |
| **Debilidades** | Los enlaces OSC 8 de `branch`/`task` solo se resuelven cuando hay `remote.origin` seguro o `repository_url` | `D-01` |
| **Oportunidades** | Informes HTML auditables sin internet ni CDNs y observabilidad OTel local sin coste de SaaS | `O-01` |
| **Amenazas** | XSS en HTML generado o inyección de escape en OSC 8; mitigado con `html.escape`, CSP estricta, `SEC-HTML-XSS` y filtrado de URLs | `A-01` |

- **Veredicto**: `GO`

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Extraer `scripts/py/audit_html.py` (`<= 220` L) | Pegar HTML dentro de `workspace_audit.py` (`788` L) | +1 módulo espejado | Evita superar Sonar `S104 <= 800` |
| Hash SHA-256 para fichero de caché por `session_id` | Usar `session_id` literal como nombre de fichero | Nombre no legible | Elimina *path traversal* |
| Usar clave `ui.refresh_interval` (snake_case) | Permitir `ui.refreshInterval` en `aecb_config` | Sin alias camelCase | Respeta `_KEY_RE` existente en `aecb_config.py` |

## 6. Riesgos y rollback

- **Riesgo**: Salida HTML en `stdout` mezclada con logs en `workspace_audit.py`. **Mitigación**: cuando `--html` es `"-"`, logging y subprocesos delegados van a `stderr`.
- **Riesgo**: Terminales que no soportan OSC 8 o salida plana parseada por scripts. **Mitigación**: opt-in (`--osc8` / `ui.osc8=true`) y desactivación forzada en `--plain`.
- **Rollback**: `git revert <sha-del-squash>` seguido de `python3 scripts/py/sync_harness.py --repo-root .`.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [x] **CA-01**: `audit_html.py` (HTML5 estático, `0` CDNs, `0` `<script>`, CSP estricta, escape anti-XSS) y flag `--html` en `workspace_audit.py`, `harness_audit.py` y `audit_eval.py`.
- [x] **CA-02**: Soporte opt-in OSC 8 (validación `https://`/`http://`/`file://` sin caracteres de control ni credenciales) y caché atómica por `session_id` con TTL en `aecb_statusline.py`, sin romper `--plain`.
- [x] **CA-03**: Receta OpenTelemetry local `$0`, `--osc8`, `refreshInterval` y `--html` documentados en `MANUAL_ui.md`.
- [x] **CA-04**: Pruebas unitarias y `security_audit.py` (`SEC-HTML-XSS`) en verde.

## 8. Paridad aecb-agy ↔ aecb-cc

`audit_html.py`, `workspace_audit.py`, `harness_audit.py`, `audit_eval.py`, `aecb_statusline.py` y `security_audit.py` residen en la raíz y se espejan en `aecb-cc/scripts/py/` mediante `sync_harness.py`.

## 9. Preguntas abiertas

- **P-01**: Sin preguntas abiertas bloqueantes para `#260`.

## 10. Referencias

- [`DOCS_otel_statusline_html.md`](../../05-changelog/DOCS_otel_statusline_html.md)
- [`MANUAL_ui.md`](../../04-operations/runbooks/MANUAL_ui.md)
- [`scripts/py/audit_html.py`](../../../scripts/py/audit_html.py)
- [`scripts/py/aecb_statusline.py`](../../../scripts/py/aecb_statusline.py)
- Issue `#260`
