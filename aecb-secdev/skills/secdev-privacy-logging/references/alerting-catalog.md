# Catálogo de Alertas de Seguridad y Trazabilidad

| ID Alerta | Señal disparadora | Severidad | Verificación / Reconciliación |
| :--- | :--- | :--- | :--- |
| `ALRT-AUTH-BRUTE` | Múltiples fallos `LOGIN/FAILURE` seguidos por IP/cuenta | Alta | Ratio fallos en ventana corta + bloqueo temporal probado |
| `ALRT-AUTHZ-DENY` | Picos anómalos de `DENY`/`DENIED` en rutas sensibles | Media-Alta | Registra `actor_id`, `resource`, `correlation_id` |
| `ALRT-PRIV-ESC` | Cambios de rol, permisos admin o `KEY_LIFECYCLE` | Crítica | Doble verificación (`owner != approver`) y evento inmutable |
| `ALRT-DATA-EXPORT` | Exportaciones masivas o fuera de horario | Alta | Volúmenes y filtro anti-PII activo |
| `ALRT-LOG-GAP` | Desfase `esperados != recibidos` o fallo de sumidero | Crítica | Reconciliación con `secdev_log_schema_check.py --expected-ids` |

## Reglas de calidad en alertas

- Toda alerta debe poder probarse de extremo a extremo (disparo → transporte → registro → recepción verificada).
- Evitar duplicación tras reintento garantizando `event_id` único e idempotencia en el consumidor.
