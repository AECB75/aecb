# Evidencias de seguridad

Aquí se guardan las evidencias de las auditorías (informes SCA, SBOM, hashes SHA-256 de artefactos).

## Regla de sanitización

- Nunca secretos, tokens, cookies, cabeceras de autorización ni PII real.
- Usa valores ficticios, hashes o recortes que no permitan reconstruir el dato.
- Un hash SHA-256 prueba integridad frente a una referencia de confianza; no prueba autenticidad (para eso hace falta una firma digital).
- `security_audit.py` revisa esta carpeta en busca de secretos.
