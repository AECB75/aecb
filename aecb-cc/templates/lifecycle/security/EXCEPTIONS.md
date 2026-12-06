# Excepciones de seguridad

Una excepción rebaja el hallazgo de un control (`SC-*`) o de un CVE mientras está vigente. `supply_chain_audit.py` la rechaza si está caducada, no tiene control compensatorio o `owner` y `approver` son la misma persona (con `require_separation_of_duties`, activo por defecto). En modo `enforce` eso hace fallar el gate.

Fechas en `AAAA-MM-DD`. Usa roles o alias, nunca datos personales.

| id | control_or_cve | justification | risk | compensating_control | owner | approver | review_date | expiry_date | remediation_plan |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| EX-000 | SC-EXAMPLE | Fila de ejemplo: bórrala al adoptar la plantilla | Bajo | Ninguno (ejemplo) | desarrollo | seguridad | 2000-01-01 | 2000-01-02 | Borrar esta fila |
