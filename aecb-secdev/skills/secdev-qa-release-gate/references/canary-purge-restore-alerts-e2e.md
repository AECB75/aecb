# Pruebas Canary, Ciclo Purga/Restore y Alertas E2E en 4 Etapas

## 1. Validación Canary antes de tráfico general

- Desplegar el candidato sobre un porcentaje acotado (o entorno canary aislado) comprobando tasas `4xx/5xx`, latencia p95, errores de autorización y ausencia de fugas en logs antes de promocionar al 100 %.

## 2. Ciclo purga/restore verificado (`VC-04`)

1. Crear dato de prueba sintético con marcador temporal.
2. Ejecutar respaldo cifrado y registrar checksum/identificador de snapshot.
3. Simular purga/eliminación del registro conforme a política de retención RGPD.
4. Ejecutar **restauración verificada** sobre entorno aislado comprobando integridad, respeto de supresiones definitivas posteriores si aplican y limpieza del entorno temporal.

## 3. Alertas de seguridad E2E en 4 etapas (`VC-05`)

1. **Generación**: provocar evento controlado (p. ej. acceso denegado simulado en staging/local).
2. **Emisión y esquema**: validar JSONL con `secdev_log_schema_check.py` (sin duplicados ni CRLF/PII).
3. **Transporte y reconciliación**: comprobar `esperados == recibidos` con `--expected-ids`.
4. **Recepción de alerta**: confirmar disparo en el canal destino dentro de la ventana esperada sin ruido ni pérdidas.
