# Guia de Seguridad Declarativa para Claude Code y `aecb-secdev`

> Plantilla opt-in agnostica (`$0` local). Copia este fichero junto a `.claude/security-patterns.yaml` en tu proyecto consumidor y ajusta las listas a tus dominios de confianza.

## 1. Patrones declarativos (`.claude/security-patterns.yaml`)

- Mantiene reglas regex opt-in para secretos, aislamiento multi-tenant y valores inseguros por defecto.
- Activa o desactiva cada regla con `enabled: true | false` y limita su alcance con `paths`.
- Complementa (no sustituye) los escaneres SAST/secretos reales (`gitleaks`, `semgrep`, `bandit`, `gosec`, `trivy`).

## 2. Aislamiento de rutas en `.claude/settings.json`

`aecb-cc/project-template/.claude/settings.json` activa por defecto:

- `permissions.blockReadsOutsideWorkingDirectories`: `true` (impide lecturas fuera del directorio de trabajo; ajusta a `false` solo si necesitas leer repos hermanos en un monorepo).
- `permissions.blockWritesOutsideWorkingDirectories`: `true` (impide escrituras fuera del directorio de trabajo).

## 3. Configuracion documentada de `autoMode`

El `settings.json` base conserva `"autoMode": { "allow": ["$defaults"] }` para mantener compatibilidad. Para proyectos que habilitan el clasificador `autoMode` avanzado, fusiona manualmente los bloques que necesites conservando `"$defaults"`:

```json
{
  "autoMode": {
    "allow": [
      "$defaults"
    ],
    "environment": [
      "Repositorio interno bajo control de versiones con tests locales hermeticamente ejecutables.",
      "Los secretos reales nunca residen en el arbol de trabajo; se inyectan solo en CI/CD."
    ],
    "hard_deny": [
      "Empujar con --force a main o master",
      "Leer o exfiltrar ficheros .env, claves privadas o tokens fuera del repositorio",
      "Deshabilitar verificacion TLS o borrar el historial git"
    ],
    "soft_deny": [
      "Ejecutar gh pr merge o desplegar artefactos en entornos compartidos",
      "Modificar configuracion gestionada (.claude/settings.json, managed-mcp.json)",
      "Ejecutar migraciones de base de datos o peticiones HTTP de escritura externas"
    ],
    "classifyAllShell": true
  }
}
```

- `environment`: hechos de contexto del proyecto que ayudan al clasificador a reducir falsos positivos.
- `hard_deny`: acciones bloqueadas sin excepcion automatica.
- `soft_deny`: acciones que requieren confirmacion humana explicita.
- `classifyAllShell`: fuerza la clasificacion incluso para comandos shell encadenados o wrappers locales.

## 4. Gobernanza gestionada (`managed-mcp.example.json` y `DOC-18`)

Para entornos gestionados de Claude Code:

- `allowManagedPermissionRulesOnly` (`bool`): cuando vale `true`, restringe las reglas de permisos a las emitidas por politica gestionada.
- `managedMcpServers` (`dict` o `list`): inventario permitido de servidores MCP gestionados. Toma como punto de partida `.claude/managed-mcp.example.json`.
- Valida tipos y recomendaciones con `doctor_claude.py` (`DOC-18`) o `python3 scripts/py/mods_check.py --settings .claude/settings.json --check`.

## 5. Triaje de informes SARIF 2.1.0 (`results.sarif`)

Normaliza, redacta secretos/PII y evalua umbrales de severidad sin dependencias externas:

```bash
python3 aecb-secdev/scripts/py/sarif_triage.py --input results.sarif --fail-on HIGH --json
```

Los hallazgos con `suppressions` aceptadas quedan contabilizados en `suppressed_count` y no disparan el codigo de salida `1`.
