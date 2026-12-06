# AuthN/AuthZ, OAuth2/OIDC, JWT, KDF y Gestión de Sesiones

## 1. OAuth2 / OIDC

- Flujo público (SPA/móvil/CLI): Authorization Code + **PKCE** (`S256` obligatorio); prohibido Implicit Flow.
- Validar siempre `state` (anti-CSRF vinculado a sesión) y `nonce` (anti-replay en `id_token`), además de coincidencia exacta de `redirect_uri` registrada.

## 2. Validación estricta de JWT

1. Rechazar `alg: none` y fijar algoritmo esperado en servidor (`allowed_algorithms`, sin derivarlo del header del token).
2. Validar firma con JWKS confiado/cacheado con rotación (`kid`), `iss`, `aud` exacto, `exp` y `nbf` (margen de reloj <= 60 s).
3. Para revocación o tokens de un solo uso, comprobar `jti` y limitar TTL (`5–15 min` en access tokens; rotación con detección de reuso en refresh tokens).

## 3. Contraseñas, KDF y cookies de sesión

- Hashing de contraseñas: `Argon2id` (recomendado, coste de memoria/tiempo ajustado) o `bcrypt` (factor >= 12); nunca SHA-256 simple sin salt ni iteración.
- Cookies de sesión: `HttpOnly`, `Secure` (bajo HTTPS), `SameSite=Lax` o `Strict`, prefijo `__Host-` cuando aplique, regeneración de identificador al autenticar (`session fixation`) y revocación en servidor al cerrar sesión.
