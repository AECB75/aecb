# Manual de Arquitectura y Paridad Multi-Harness: Anything Everything Can Believe (`aecb`) y Claude Code (`claude`)

> **Referencia Canónica**: `doc/01-architecture/MANUAL_aecb_claude_parity_and_migration.md`  
> **Ámbito**: Orquestación y Gobernanza Dual `aecb` (Google Antigravity & Gemini) $\leftrightarrow$ `claude` (Anthropic Claude Code)  

---

## 1. Visión General y Propósito

El ecosistema **Anything Everything Can Believe (`aecb`)** implementa una arquitectura desacoplada y simétrica para soportar dos harnesses de inteligencia artificial líderes en la industria:

1. **`aecb` (Raíz del Repositorio)**:
   - Diseñado específicamente para **Google Antigravity** y **Gemini CLI**.
   - Integra catálogo de habilidades en dos niveles (Two-Tier Architecture), agentes canónicos (`argon`, `hydrogen`, `carbon`, `neon`), compuertas de calidad SonarQube Rating A y telemetría de tokens.
2. **`claude` (`claude/`)**:
   - Subplugin dedicado para **Anthropic Claude Code**.
   - Provee artefactos nativos como `CLAUDE.md`, `.claude/commands/`, hooks bash/python de ciclo de vida y configuración de plugins Claude.

```mermaid
flowchart LR
    subgraph Repo["Repositorio Unificado /aecb"]
        AECB["aecb<br/>(Google Antigravity & Gemini)"]
        AECB["claude/<br/>(Anthropic Claude Code)"]
    end

    subgraph Harnesses["Harnesses de Ejecución"]
        AGY_Harness["Google Antigravity IDE / CLI<br/>(~/.gemini/config/plugins/aecb-agy)"]
        Claude_Harness["Claude Code CLI<br/>(claude plugin install ./claude)"]
    end

    subgraph Parity["Compuerta de Paridad"]
        Linter["audit_plugin_parity.py<br/>(Verificación Continua)"]
    end

    AECB --> AGY_Harness
    AECB --> Claude_Harness
    AECB -.-> Linter
    AECB -.-> Linter

    classDef core fill:#e1f5fe,stroke:#0288d1,stroke-width:2px;
    classDef aecb fill:#fff3e0,stroke:#f57c00,stroke-width:2px;
    classDef harness fill:#e8f5e9,stroke:#388e3c,stroke-width:1px;
    classDef tool fill:#f3e5f5,stroke:#7b1fa2,stroke-width:2px;

    class AECB core;
    class AECB aecb;
    class AGY_Harness,Claude_Harness harness;
    class Linter tool;
```

---

## 2. Invocación de la Auditoría de Paridad

Para verificar que no exista deriva ni discrepancias entre ambos plugins:

```powershell
# En Windows 11 con PowerShell 7
pwsh -File scripts/ps1/aecb.ps1 audit-plugin-parity

# Solo verificación (retorna código 0 o 1)
pwsh -File scripts/ps1/aecb.ps1 audit-plugin-parity --check-only

# Salida estructurada JSON para pipelines CI/CD
pwsh -File scripts/ps1/aecb.ps1 audit-plugin-parity --json
```

En entornos Linux / WSL (POSIX LF):

```bash
bash scripts/sh/aecb.sh audit-plugin-parity --check-only
```

---

## 3. Instalación y Despliegue

```powershell
# Instalar / sincronizar plugin para Google Antigravity (aecb)
pwsh -File install.ps1 -Target agy -Profile minimal

# Sincronizar el espejo e instalar claude como plugin de Claude Code
pwsh -File install.ps1 -Target claude

# Además, copiar la plantilla CLAUDE.md + .claude/ en un proyecto
pwsh -File install.ps1 -Target claude -Destination C:\Ruta\A\Proyecto
```

### 3.1. Qué verifica la auditoría de paridad

[`audit_plugin_parity.py`](../../scripts/py/audit_plugin_parity.py) falla (`exit 1`) si:

- `aecb-cc/skills/`, `aecb-cc/agents/`, `aecb-cc/rules/AGENTS.md` o `aecb-cc/scripts/py/` difieren de la raíz (comparación por contenido vía [`sync_harness.py`](../../scripts/py/sync_harness.py)).
- Algún script referenciado con `${CLAUDE_PLUGIN_ROOT}` en `aecb-cc/hooks/hooks.json` no existe dentro del plugin.
- El nombre o la versión de `claude/.claude-plugin/plugin.json` no coinciden con `claude` y con la versión de `plugin.json` raíz, o `marketplace.json` no publica `claude`.

Tras editar skills, agentes, reglas o motores Python en la raíz:

```powershell
pwsh -File scripts/ps1/aecb.ps1 sync-harness
```

---

## 4. Paridad de hooks y asimetrías

Los dos plugins usan los mismos motores Python (`scripts/py/hook_pretool.py`, que agrupa en un solo proceso
`hook_safety.py`, la guarda de worktree y `local_private_guard.py`; `hook_post_write.py`, `self_improve.py`,
`backlog.py`, `live_status.py`) con
`--format claude` o `--format agy`; los hooks llaman directamente al `.py`, sin envoltorios. En `aecb`, `hooks.json` usa `${AECB_PLUGIN_ROOT}` y el instalador lo sustituye por
la carpeta del plugin, como `${CLAUDE_PLUGIN_ROOT}` en `claude`.

Antigravity tiene `SessionStart`, `PreToolUse`, `PostToolUse`, `PreInvocation`, `PostInvocation` y `Stop`
([Hooks](https://antigravity.google/docs/hooks/)). No tiene `PreCompact`, `SessionEnd` ni `Notification`. Así se cubren:

| Momento | Claude Code | Antigravity |
| :--- | :--- | :--- |
| Inicio (reglas, reciclado del worktree, ruta de la status line) | `SessionStart` | `SessionStart`: mismos motores (`agent_worktree.py recycle`, `aecb_ui.py repair`, `live_status.py --hook`); las reglas las lee de forma nativa (`AGENTS.md`) |
| Compactación | `PreCompact` (`checkpoint`) | `checkpoint` en cada `Stop` |
| Fin de sesión | `SessionEnd` (`handoff`) | `checkpoint` en cada `Stop` y caducidad del claim (`AECB_BACKLOG_TTL_HOURS`) |
| Telemetría viva de sesiones y catálogo | `SessionStart` / `Stop` (`live_status.py --hook`) | Mismos eventos y motor (`live_status.py --hook --agent agy`) |
| Pregunta antes de leer un fichero privado | `ask` | `force_ask` (pregunta aunque haya un "Always Allow" guardado) |
| Aviso de escritorio al pedir permiso | `Notification` (`aecb_notify.py`) | Con la status line del CLI, por `tool_confirmation_pending`; sin ella, solo `Stop` (ver `MANUAL_ui.md` §4.1) |

`audit_plugin_parity.py` falla si un evento compartido usa motores distintos o si aparece una asimetría
no declarada (`HOOK_ASYMMETRY_EVENTS`).
