# Privacidad por Defecto (RGPD/LOPDGDD) y Ciclo de Claves NIST SP 800-57

## 1. Principios de privacidad en diseño y código

- **Minimización y DTOs**: recoger y devolver solo los atributos estrictamente necesarios para el caso de uso; evitar `SELECT *` o serialización directa de modelos ORM (`BOPLA`).
- **Retención acotada y supresión**: toda tabla o log con PII debe declarar plazo máximo de retención, proceso automatizado de purga/anonimización y prueba periódica de restauración verificada (`VC-04`).
- **Datos en entornos no productivos**: usar datos sintéticos explícitos (dominios `@example.com`/`.test`/`.invalid`, marcador `synthetic`); prohibido copiar volcados reales de producción en fixtures locales o tests.
- **Tokens efímeros**: códigos de recuperación, enlaces firmados y OTPs deben llevar `expires_at` corto y un único uso.

## 2. Ciclo de vida de claves (NIST SP 800-57)

1. **Generación**: CSPRNG del sistema; separación estricta entre claves de firma, cifrado de datos (`DEK`) y envoltorio (`KEK`).
2. **Uso y rotación**: criptoperíodo definido por sensibilidad y volumen cifrado; soportar rotación sin indisponibilidad (`kid` versionado).
3. **Retirada / Compromiso**: revocación inmediata ante sospecha de exposición, re-cifrado planificado de datos vigentes y destrucción verificada cuando caduque el respaldo histórico.
