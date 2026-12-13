# ADR-0007: Rename a `aecb` y Registro de Harnesses

**Date**: 2026-12-03
**Status**: accepted (la migración `aecb_migrate.py`, su runbook y `DOC-19` se borraron el 2026-12-13 a petición de Master)
**Deciders**: mantenedor
**Issues**: #163, #164

## Context

El proyecto nació como plugin de Antigravity y su hermano de Claude Code se añadió después como «la versión ECC».
Con dos harnesses ya en paridad y más en camino (ChatGPT, Grok…), el nombre ataba el proyecto a un solo harness, el
espejo solo sabía generar un destino, cada harness tenía su propio doctor y su propio comando, y el código mezclaba
lo genérico con lo propio de Antigravity en la raíz.

## Decision

1. **Nombre único `aecb`** (*Anything Everything Can Believe*). El rename es completo: ficheros, rutas, variables
   (`AECB_*`), MCP (`aecb-local`), marketplace (`aecb`), plugins (`antigravity`, `claude@aecb`, `claude-<perfil>`)
   y documentación histórica. No hay capa de compatibilidad.
2. **Raíz genérica, no instalable**: reglas, skills, agentes, motores Python, documentación y gobernanza.
   **`aecb-<harness>`** contiene solo lo propio de cada harness: `antigravity/` (manifiesto, `hooks.json`, skills de
   adaptador) y `claude/` (espejo generado + comandos y hooks de Claude Code).
3. **Registro [`harnesses.json`](../../harnesses.json)** con
   [`harness_registry.py`](../../scripts/py/harness_registry.py): carpeta, si se espeja, prefijo de packs, marketplace,
   capacidades con evidencia (`hook:<Evento>` o `file:<ruta>`) y asimetrías aceptadas.
   [`sync_harness.py`](../../scripts/py/sync_harness.py) genera el espejo de cada harness con `mirror: true` y
   [`audit_plugin_parity.py`](../../scripts/py/audit_plugin_parity.py) valida el registro.
4. **Un solo doctor** [`/aecb-doctor`](../04-operations/runbooks/MANUAL_aecb_doctor.md) con `--harness <id>|all`
   sobre implementaciones `doctor_<id>.py` y el catálogo común `DOC-01..19`.
5. **Migración que avisa antes de actuar**: `aecb_migrate.py` (retirado el 2026-12-13 en `#236`) enseñaba el plan y
   pedía confirmación (sin terminal no tocaba nada). La llamaban `install.ps1`/`install.sh`, `aecb-sync --repo` y
   `DOC-19 --fix`. Era el único fichero que nombraba al proyecto anterior; la auditoría de paridad fallaba si otro lo hacía.
6. Versión mayor **`6.0.0`** en todos los manifiestos.

## Consequences

### Positive

- Añadir un harness es una entrada en `harnesses.json`, su carpeta y su `doctor_<id>.py`.
- Un solo comando de diagnóstico y un catálogo que no puede divergir.
- Ningún resto del nombre anterior en el repo, comprobado en CI.

### Negative

- Cada máquina y cada repo consumidor tiene que migrar una vez (`aecb_migrate.py`), y Claude Code necesita
  reinstalar el plugin desde el marketplace nuevo.
- Los enlaces externos al repositorio antiguo dependen de la redirección de GitHub.

### Alternatives Considered

- **Rename parcial con alias**: descartado; deja dos nombres vivos y una capa de compatibilidad que mantener.
- **Un doctor por harness**: descartado; duplicaba comandos y documentación sin aportar nada.
