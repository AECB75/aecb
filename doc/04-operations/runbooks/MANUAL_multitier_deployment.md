# Manual de Operación: Despliegue Automatizado por Etiquetas (`git_flow_helper.py`)

> **Ecosistema**: AECB (cualquier repo consumidor)  
> **Ubicación Canónica**: `scripts/py/git_flow_helper.py`  
> **Gobernanza**: [ADR-0010](../../02-adr/ADR_aecb_0010_branching_strategy_archetypes.md) (`tbd-tags` y `tbd-env-ff`)  

---

## 1. Filosofía de Promoción Multi-Tier

El repo consumidor declara su arquetipo en `.governance/aecb.json` (`git.model`):

- **`tbd-tags`**: todo cambio entra en `main` mediante PR con *Squash & Merge*; la promoción hacia `SANDBOX` y `LIVE` se orquesta mediante etiquetas Git semánticas anotadas (`vX.Y.Z-sandbox`, `vX.Y.Z`) usando `--action promote`.
- **`tbd-env-ff`**: `main`, `sandbox` y `live` son ramas persistentes; la promoción es exclusivamente **Fast-Forward** (`--action promote-ff --from-branch main --to-branch sandbox`), sin PRs con merge commit, y opcionalmente añade etiqueta anotada (`--tag`).

Los hosts no viven en el plugin: se leen de la capa de entorno de `aecb_config`
(`~/.config/aecb/env.json` / `%APPDATA%\aecb\env.json`, override opcional `AECB_ENV_DIR`) o de `AECB_HOSTS_SANDBOX` / `AECB_HOSTS_LIVE`.
Si falta el del entorno pedido, `-Deploy` para y dice qué clave declarar.

La acción `promote` de `git_flow_helper.py` automatiza el etiquetado, la publicación en GitHub y el despliegue físico desatendido con sondas de salud y rollback instantáneo.

---

## 2. Diagrama de Secuencia del Despliegue y Rollback

```mermaid
sequenceDiagram
    autonumber
    actor Dev as Ingeniero / Pipeline
    participant Tool as git-flow-helper (-Deploy)
    participant Host as Host Sandbox / Live
    participant SRE as Sondas de Salud

    Dev->>Tool: promote -Tag v1.2.0-sandbox -Deploy
    Tool->>Tool: Registrar commit previo (Backup)
    Tool->>Host: docker compose pull && up -d
    loop 3 Intentos x 5s
        Tool->>SRE: docker compose ps --filter "health=unhealthy"
        SRE-->>Tool: Estado de salud
    end
    alt Contenedores Saludables
        Tool-->>Dev: [OK] Despliegue confirmado en sandbox (Exit 0)
    else Fallo en Sondas
        Tool->>Host: docker compose down && git checkout <prev> && up -d
        Tool-->>Dev: [!] Rollback automático ejecutado en < 2 min (Exit 1)
    end
```

---

## 3. Comandos y Sintaxis CLI

### PowerShell (Windows 11)

```powershell
# 1. Simulación segura previa (-DryRun)
python3 scripts/py/git_flow_helper.py promote --tag v1.2.0-sandbox --deploy --dry-run

# 2. Despliegue en SANDBOX (hosts.sandbox)
python3 scripts/py/git_flow_helper.py promote --tag v1.2.0-sandbox --deploy

# 3. Despliegue en LIVE (hosts.live)
python3 scripts/py/git_flow_helper.py promote --tag v1.2.0 --deploy --environment live

# 4. Promoción clásica sin despliegue (solo etiquetado Git)
python3 scripts/py/git_flow_helper.py promote --tag v1.2.0-sandbox
```

### Bash / Linux (WSL / Debian 12)

```bash
# Simulación en Bash
python3 scripts/py/git_flow_helper.py promote --tag v1.2.0-sandbox --deploy --dry-run

# Despliegue real
python3 scripts/py/git_flow_helper.py promote --tag v1.2.0-sandbox --deploy
```

---

## 4. Garantía de Rollback Desatendido (< 2 minutos)

Si cualquier contenedor falla su liveness probe tras 3 intentos sucesivos (15 segundos):

1. Se interrumpe la secuencia de promoción.
2. Se ejecuta `docker compose down`.
3. Se restaura el commit previo con `git checkout <prevCommit>`.
4. Se levanta la versión estable previa con `docker compose up -d`.
5. Se finaliza con código de salida `1` para alertar al operador sin dejar servicios degradados.
