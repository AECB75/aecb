# Respuesta ante Fuga de Secretos en 8 Pasos y Rotación Doble `A+B`

## Protocolo operativo en 8 pasos

1. **Contener y clasificar**: confirmar tipo de credencial, entorno alcanzado (local, CI, público) y privilegios asociados sin copiar el secreto en tickets ni chat.
2. **Revocar o limitar alcance de urgencia**: deshabilitar la credencial comprometida (o reducir permisos temporalmente si requiere transición coordinada).
3. **Rotación doble `A+B`**: emitir clave `B` manteniendo ventana breve `A+B` para servicios consumidores → verificar rollout → invalidar completamente `A`.
4. **Revisar telemetría de abuso**: auditar logs de autenticación, llamadas API, creación de tokens/claves y accesos a datos durante la ventana de exposición.
5. **Purgar de artefactos e historial**: retirar el secreto del working tree, cachés de CI, imágenes y reescribir historial Git solo si el repositorio y equipo lo coordinan explícitamente tras rotar.
6. **Añadir salvaguarda preventiva**: incorporar hook/regla de detección (`hook_safety.py`, `security_audit.py`) y validar `.env.example` con marcadores sintéticos.
7. **Registrar evidencia sanitizada**: documentar línea temporal e impacto en `TEMPLATE_FIX_RECORD_AND_ROLLBACK.md` tras pasar `secdev_report_scaffold.py`.
8. **Cerrar con post-mortem**: si afectó entorno compartido o producción, elaborar post-mortem 5W en `doc/05-post-mortems/`.
