# Manual de Migración a `aecb` 6.0.0 y Nombres Canónicos `aecb-*`

> **Versión**: `6.0.0` | **Fecha**: 2026-12-06 | **Decisiones**: [ADR-0007](../../02-adr/ADR_aecb_0007_rename_and_harness_registry.md), [ADR-0009](../../02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md)

---

## 1. Qué Hace

[`aecb_migrate.py`](../../../scripts/py/aecb_migrate.py) retira la instalación anterior al rename y lleva su estado a
los nombres nuevos. Siempre enseña el plan y pide confirmación antes de tocar nada. Sin terminal interactiva no
cambia nada y sale con código `3`. Si no hay nada que migrar, no pregunta.

| Paso | Qué migra |
| :--- | :--- |
| `M-1` | Plugins y marketplace anteriores de Claude Code (instalaciones pre-6.0.0, `claude@aecb`, `claude-*@aecb`, `llm@llm`; manual si no hay CLI). |
| `M-2` | Plugin global anterior de Antigravity (instalación pre-6.0.0 o `antigravity`): pasa a `~/.gemini/config/plugins/aecb-agy` (reversible con `--restore` para `antigravity`). |
| `M-3` | Servidor MCP local anterior en `~/.gemini/antigravity/mcp_config.json` y `~/.claude.json` (servidor legado retirado; `L-5` migra `llm` → `aecb-llm` y `L-7` mueve `plugins/llm` → `plugins/aecb-llm` con `--restore`). |
| `M-4` | Memoria y datos del home a `~/.aecb` (une carpetas; en conflicto conserva los dos ficheros y avisa). |
| `M-5` | Ficheros del repo consumidor: `.governance/aecb.json`, `aecb-profiles.json`, `.agents/.aecb-*`, estado del backlog en el directorio común de git y referencias en texto. |
| `M-6` | Variables de entorno a `AECB_*`: perfiles de shell (con `.bak`), entorno de usuario de Windows y `env` de `~/.claude/settings.json`. Las variables vivas que no estén en ningún perfil se avisan como paso manual. |
| `M-7` | Carpeta de configuración externa (`<AECB_ENV_DIR>/aecb`), con `git mv` si está versionada. |

---

## 2. Uso

```bash
python scripts/py/aecb_migrate.py --dry-run          # solo el plan
python scripts/py/aecb_migrate.py                    # plan + confirmación
python scripts/py/aecb_migrate.py --repo <ruta>      # incluye un repo consumidor (M-5)
python scripts/py/aecb_migrate.py --json             # plan en JSON
python scripts/py/aecb_migrate.py --yes              # aplica sin preguntar (enseña el plan igualmente)
```

**Códigos de salida**: `0` migrado o nada que hacer, `1` error al aplicar un paso, `3` sin confirmar o con pasos
manuales pendientes.

---

## 3. Orden Recomendado

1. Cerrar Claude Code y Antigravity.
2. Desde un clon actualizado: `pwsh -File install.ps1 -Target aecb-agy` y `pwsh -File install.ps1 -Target aecb-cc`
   (o `./install.sh aecb-agy` / `./install.sh aecb-cc`). El instalador ejecuta la migración primero y no instala si no se confirma.
3. En cada repo consumidor: `aecb-sync --repo <ruta>` (migra `M-5` y reinstala sus perfiles).
4. Abrir una terminal nueva (para las variables `AECB_*`) y pasar `/aecb-doctor --harness all` (`DOC-01`..`DOC-20`). `DOC-19` falla si queda algún resto anterior y su `--fix` relanza la migración; `DOC-20` audita addons activos (`aecb-llm`, `aecb-secdev`). Para deshacer, ejecutar `--restore`.
