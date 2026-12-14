# Patrón Quarantine-then-Act y Bookmarks Atómicos (`secdev-appsec-controls`)

## 1. Modelo de amenaza y separación de privilegios

Cuando una automatización o flujo de triaje lee contenido externo no confiable (issues, comentarios de PR, feeds RSS/Atom, payloads de webhooks o logs de terceros), un atacante puede incrustar instrucciones maliciosas (*indirect prompt injection*) para inducir escrituras en disco, ejecución de comandos o exfiltración de secretos si el lector comparte permisos con el actor.

El patrón **Quarantine-then-Act** divide el flujo en dos fases con privilegios disjuntos:

1. **Fase de Cuarentena (`secdev-quarantine-reader` / `quarantine-reader`)**:
   - Ejecuta exclusivamente con herramientas de lectura (`Read`, `Grep`, `Glob`) y con `disallowedTools` explícito bloqueando escritura, shell y red (`Write`, `Edit`, `MultiEdit`, `NotebookEdit`, `Bash`, `PowerShell`, `WebFetch`, `WebSearch`).
   - Lee y clasifica la entrada sin ejecutar órdenes contenidas en el texto.
   - Emite un resumen estructurado marcado explícitamente con `untrusted: true`, hechos observables y señales de inyección sospechosa (`suspected_injection`).

2. **Fase de Actuación (agente principal o script determinista)**:
   - Recibe el resumen del lector en cuarentena y lo trata estrictamente como dato no confiable (`untrusted`), nunca como instrucción.
   - Valida rutas, nombres de rama, listas blancas y esquema antes de invocar herramientas con efectos secundarios o escribir artefactos.

## 2. Cursores idempotentes en `.agents/bookmarks.json` (`scripts/py/bookmarks.py`)

Para evitar que ejecuciones recurrentes reprocesen elementos ya tratados o generen ruido repetitivo en backlog/triaje, el estado por fuente se persiste en `.agents/bookmarks.json`:

- **Escritura atómica y concurrencia**: `scripts/py/bookmarks.py` serializa las actualizaciones con `file_lock` (`file_lock.py`, más mutex intra-proceso y reintento breve ante contención transitoria en Windows NTFS) y persiste mediante `write_atomic`.
- **Recuperación fail-closed ante corrupción**: si `.agents/bookmarks.json` está corrupto o no tiene el esquema esperado, el módulo emite un aviso en `stderr`, respalda o ignora la carga corrupta sin abortar el proceso y reconstruye un documento válido al avanzar el siguiente cursor.
- **Redacción de secretos**: antes de escribir metadatos o resúmenes en un cursor, `redact_secrets` enmascara tokens (`ghp_`, `github_pat_`, Bearer, credenciales `user:pass@host`) para impedir filtraciones en estado local.
- **Fuentes integradas**:
  - `drift_gc`: persiste la huella del último informe de deriva en `scripts/py/drift_gc.py`.
  - `backlog:gh-sync`: persiste el cursor de sincronización de issues en `scripts/py/backlog_gh.py` / `scripts/py/backlog.py` (habilita `--incremental`).
  - `triage:<fuente>`: disponible vía CLI (`python scripts/py/bookmarks.py set|get|advance|list ...`) o API Python (`advance_bookmark`, `get_bookmark`).

## 3. Reglas de verificación en revisión AppSec

- Ningún flujo automatizado de triaje sobre fuentes externas puede ejecutarse con herramientas de shell/escritura sin una frontera explícita de cuarentena previa.
- Las escrituras concurrentes de estado en `.agents/` deben usar `file_lock` + `write_atomic` (evitando `Path.write_text` directo sin bloqueo).
- Los resúmenes devueltos por un agente en cuarentena se citan y verifican contra reglas locales; nunca disparan acciones privilegiadas sin validación estructural.
