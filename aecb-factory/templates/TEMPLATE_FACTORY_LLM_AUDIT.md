# Borrador de informe de pipeline — `UNTRUSTED`

> **Estado**: `UNTRUSTED — BORRADOR PENDIENTE DE AUDITORÍA HUMANA`
> **Regla**: Prohibido publicar o ejecutar cambios automáticamente desde este documento.

## Resumen verificable

- Commit analizado: `<sha>` `[ref:git:HEAD]`
- Resultado de CI: `<OK|FAIL>` `[ref:ci_local.py:1]`
- Versiones o puertos citados: `<valor>` `[ref:ruta/al/fichero:línea]`

## Lista de verificación antes de uso humano

- [ ] Sin secretos, tokens ni correos reales (`factory_llm_audit.py --input ...`).
- [ ] Sin marcadores de autopublicación.
- [ ] Todas las rutas citadas existen en el repositorio (`--repo .`).
- [ ] Todas las afirmaciones de versión o puerto incluyen cita verificable (`--require-citations`).
