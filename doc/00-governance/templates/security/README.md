# Gobernanza de seguridad del repo

Plantilla del plugin. Cópiala a `doc/00-governance/security/` (clave `security_governance` de `.governance/docs-map.json`) cuando el repo adopte una política de seguridad.

## Qué hay en esta carpeta

| Fichero | Para qué sirve | Quién lo valida |
| :--- | :--- | :--- |
| `EXCEPTIONS.md` | Excepciones a controles o CVE, con caducidad, control compensatorio y aprobación separada | `supply_chain_audit.py`, `DOC-18` |
| `VERIFICATION_MATRIX.md` | Puerta `release-gate`: candidato, controles y decisión de salida | `security_governance.py release-gate` |
| `SECURITY_BACKLOG.md` | Hallazgos confirmados y su estado | revisión manual |
| `SECURITY.md.tmpl` y `SECURITY.component.md.tmpl` | Plantillas canónicas del `SECURITY.md` raíz y de cada componente; no se copian, las rellena `security_md.py write` desde `.governance/security-surface.json` | `security_md.py check`, `DOC-21` |
| `evidences/` | Evidencias sanitizadas (informes SCA, SBOM, hashes) | `security_audit.py` |

## Política (`.governance/aecb-security.json`)

```json
{
  "schema_version": 1,
  "mode": "enforce",
  "fail_closed_on_missing": true,
  "required_tools": {"python": ["pip-audit"], "node": ["npm"]},
  "allowed_registries": ["https://pypi.org/simple", "https://registry.npmjs.org"],
  "governance": {"exceptions_file": "doc/00-governance/security/EXCEPTIONS.md"}
}
```

- **Solo endurecer**: el repo puede subir `mode` (`off` < `warn` < `enforce`), activar `fail_closed_on_missing`, añadir herramientas obligatorias o reducir los registros permitidos. Lo que relaje la política se ignora y `DOC-18` lo avisa.
- **Relajar** (rollback de emergencia) solo se hace en la máquina: clave `security` de `env.json` o `AECB_SECURITY_MODE=off`.
- **Sin red**: una herramienta SCA que no llega a su base de datos o supera `tool_timeout_s` da `DEGRADED`, nunca un `PASS` falso.

## Guardarraíles en tiempo real

El despachador único `hook_pretool.py` (un proceso por llamada) aplica dos guardas con esta misma política:

- `supply` (comandos): ejecución remota sin verificar (`curl | bash`, `iwr | iex`), TLS desactivado (`curl -k`, `--insecure`, `NODE_TLS_REJECT_UNAUTHORIZED=0`...), `GIT_HOOKS_BYPASS=1` e índices `http://` se deniegan siempre (salvo `mode: off` desde la máquina). `--no-verify`, `AECB_CI_SKIP=1` e índices HTTPS fuera de `allowed_registries` piden confirmación en `warn` y se deniegan en `enforce`. `-k` solo cuenta con `curl`: `pytest -k` o `sort -k` no se tocan.
- `manifest` (escrituras): workflows, Dockerfile/compose, `requirements*.txt`, `.npmrc`, `.mcp.json` y `.claude/settings*.json`. Un hallazgo alto pide confirmación en `warn` y se deniega en `enforce`.
- Cada decisión deja un `security-event` en `<git-dir>/aecb-security/events.jsonl` (sin secretos, correos ni saltos de línea; rota a 2 MB y guarda 3 ficheros).
- El hook `pre-commit` bloquea secretos staged siempre y los manifiestos de riesgo en `enforce`. `GIT_HOOKS_BYPASS=1` sigue disponible para emergencias, pero queda registrado.
- Son defensa en profundidad: una regex se evade (`base64 -d | sh`). No sustituyen a la revisión ni al gate de CI.

## Roles

| Rol | Responsabilidad |
| :--- | :--- |
| Desarrollo | Corrige hallazgos y propone excepciones (`owner`) |
| Plataforma/Operaciones | Mantiene herramientas y entornos de CI |
| Seguridad | Aprueba excepciones (`approver`, distinto de `owner`) |
| Responsable funcional/datos | Acepta el riesgo residual |

## Correspondencia con marcos de referencia

| Control del plugin | OWASP Top 10:2025 | IFCT122 |
| :--- | :--- | :--- |
| Lockfiles, registros, imágenes, Actions por SHA (`SC-*`) | A03 Supply Chain, A08 Integridad | M1 (cadena de suministro) |
| Herramientas obligatorias ausentes = `FAIL` | A10 Manejo de fallos | M1 1.6.5 (*fail-closed*) |
| Guardas `supply` y `manifest`, `pre-commit` | A03, A08, A02 | M1 (prevención) |
| `security-event` saneado y rotado | A09 Logging | M4 (esquema de eventos) |
| `EXCEPTIONS.md` con caducidad y separación de funciones | — | M1 1.6.5.6, M4 4.8.6 |
| Evidencias sanitizadas | A09 Logging | M3 5.4.7, M5 4.3 |
| SAST delegado (`sast_adapters.py`): categoría `owasp_2025`, `cwe`, `vulnerability`/`hotspot` | A01–A10 | M2, M3 2.4.11 |
| `release-gate` (triplete, 4 estados, sin promedios) | — | M5 |
