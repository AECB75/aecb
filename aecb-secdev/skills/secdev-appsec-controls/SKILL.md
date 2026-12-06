---
name: secdev-appsec-controls
description: "Controles AppSec OWASP Top 10:2025, API Security:2023, OAuth2/JWT, KDF, parsers, TOCTOU y seguridad de memoria."
---

# Controles de Seguridad en Aplicaciones (`secdev-appsec-controls`)

## Cuándo usarla

Durante el diseño o revisión de endpoints REST/GraphQL/gRPC, flujos AuthN/AuthZ, criptografía, parsers de ficheros, operaciones de sistema concurrentes o módulos con memoria no segura.

## Uso

- Consultar únicamente la guía específica necesaria en `references/`:
  - [references/owasp-2025-api-2023.md](references/owasp-2025-api-2023.md)
  - [references/authn-oauth2-jwt-session.md](references/authn-oauth2-jwt-session.md)
  - [references/parsers-toctou-memory.md](references/parsers-toctou-memory.md)
- Delegar auditorías estáticas de solo lectura al subagente `secdev-appsec-reviewer`.

## Qué hacer

1. Contrastar cada endpoint frente a OWASP Top 10:2025 (`A01`–`A10`) y OWASP API Security:2023 (`BOLA`, `BOPLA`, `BFLA`, SSRF, consumo sin cota).
2. Validar OAuth2/OIDC (`PKCE`, `state`, `nonce`), verificación estricta de JWT (`alg`, `iss`, `aud`, `exp`, `jti`), sesiones con rotación y KDF moderna (`Argon2id` o `bcrypt`).
3. Endurecer parsers XML/YAML/JSON/archivos (anti-XXE, límites de anidamiento/tamaño, anti-ZipSlip) y evitar carreras `TOCTOU` o errores de memoria en `C/C++/FFI`.

## Reglas

- La autorización debe verificarse en servidor para cada objeto y acción (*deny by default*).
- Nunca usar `HS256` simétrico sin validación estricta ni aceptar `alg: none` o JWTs sin comprobar audiencia/expiración.
- Complementa sin duplicar a `security-review` ni a las reglas globales de `security-reviewer`.

## Paridad

Claude Code: skill homónima `secdev-appsec-controls` en `aecb-secdev`, comando `/secdev-check` y subagente `secdev-appsec-reviewer`.
