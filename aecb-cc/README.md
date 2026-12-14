# Anything Everything Can Believe for Claude Code (`aecb-cc`)

> **Distribución hermana de Anything Everything Can Believe (`aecb`) para Claude Code**
> Parte del ecosistema maestro [`aecb`](../README.md).

---

## 1. Visión General

`aecb-cc` es el plugin de Claude Code equivalente a `aecb-agy` en Google Antigravity. Claude Code solo carga archivos que viven dentro de la carpeta del plugin, por eso `aecb-cc/` lleva su propia copia de las skills, subagentes, reglas y motores Python, generada desde la raíz por [`sync_harness.py`](../scripts/py/sync_harness.py) y vigilada por [`audit_plugin_parity.py`](../scripts/py/audit_plugin_parity.py).

| Capacidad | `aecb-agy` (Antigravity) | `aecb-cc` (Claude Code) |
| :--- | :--- | :--- |
| Skills | `skills/` (161) | `skills/` (perfil `generic`) + paquetes opcionales en `packs/` |
| Subagentes | `agents/` | `agents/` (perfil `generic`) + paquetes opcionales en `packs/` |
| Reglas Tier 1 | `rules/AGENTS.md` siempre cargado | índice de `rules/AGENTS.md` (espejo) inyectado por el hook `SessionStart`, con la ruta del texto completo |
| Safety gate y guardas | `PreToolUse` `run_command` (y escrituras y lecturas) → `scripts/py/hook_pretool.py --format agy` | `PreToolUse` → `scripts/py/hook_pretool.py --format claude` (espejo; un solo proceso: `hook_safety`, guarda de worktree y `aecb_llm_private_guard`) |
| Linter Markdown | `PostToolUse` `write_file`/`edit_file` → `scripts/py/hook_post_write.py --format agy` | `PostToolUse` `Write\|Edit\|MultiEdit` → `scripts/py/hook_post_write.py --format claude` (espejo) |
| Self-improve | `Stop` → `self_improve.py --capture-stop` | `Stop` → `scripts/py/self_improve.py --capture-stop` (espejo) |
| Resto de hooks | Backlog, reciclado de worktrees, UI, estado vivo y telemetría local | Los mismos motores; tabla completa en [`hooks/README.md`](hooks/README.md) |
| Comandos slash | — | `commands/` (propios de Claude Code) |

---

## 2. Estructura

- **`.claude-plugin/`**: manifiesto [`plugin.json`](.claude-plugin/plugin.json) y marketplace local [`marketplace.json`](.claude-plugin/marketplace.json).
- **`packs/<perfil>/`**: paquetes opcionales generados (plugins `aecb-<perfil>`), uno por perfil de stack de `scripts/sh/aecb-sync.sh`, `shared` con lo que comparten dos o más stacks y `extras` con lo que no está en ningún perfil. Sus `commands/` sí se editan aquí.
- **`skills/`, `agents/`, `rules/AGENTS.md`, `scripts/py/`**: espejos generados (el núcleo lleva el perfil `generic`). **No se editan aquí**; se editan en la raíz y se ejecuta `scripts/ps1/aecb.ps1 sync-harness` (o `scripts/sh/aecb.sh sync-harness`).
- **`hooks/hooks.json`** y **`scripts/hooks/`**: hooks propios de Claude Code (ver [`hooks/README.md`](hooks/README.md)).
- **`commands/`**: comandos slash (`/plan`, `/pr`, `/pr-steward`, `/prp-commit`, `/evolve`, `/promote`, `/aecb-doctor`, `/aecb-todo`, `/epic-*`, `/aecb-worktree`, `/aecb-ui`, `/security-scan`, `/test-coverage`...; `/aecb-llm` viene con [`aecb-llm`](../aecb-llm/) y `/secdev-*` con [`aecb-secdev`](../aecb-secdev/)). Ver [`MANUAL_shared_backlog.md`](../doc/04-operations/runbooks/MANUAL_shared_backlog.md), [`MANUAL_agent_worktrees.md`](../doc/04-operations/runbooks/MANUAL_agent_worktrees.md), [`LLM_GOVERNANCE.md`](../doc/00-governance/LLM_GOVERNANCE.md) y [`MANUAL_aecb_llm.md`](../doc/04-operations/runbooks/MANUAL_aecb_llm.md).
- **`scripts/py/doctor_claude.py`**: motor de `/aecb-doctor` (fuente propia, no espejo). Ver [`MANUAL_aecb_doctor.md`](../doc/04-operations/runbooks/MANUAL_aecb_doctor.md).
- **`project-template/`**: [`CLAUDE.md`](project-template/CLAUDE.md), [`REVIEW.md`](project-template/REVIEW.md) y `.claude/` (`rules/` con `paths:`, `skills/steward/SKILL.md` y `settings.json`) opcionales para copiar en un proyecto.

---

## 3. Instalación

Requisitos: Claude Code CLI y Python 3 en el `PATH` (los hooks usan `python` o `python3`).

```powershell
# Windows 11 (PowerShell 7+): sincroniza el espejo e instala el plugin
pwsh -NoProfile -File ../install.ps1 -Target aecb-cc

# Además, copiar la plantilla CLAUDE.md + .claude/ en un proyecto
pwsh -NoProfile -File ../install.ps1 -Target aecb-cc -Destination C:\Ruta\A\Tu\Proyecto
```

```bash
# Linux / WSL / macOS
../install.sh aecb-cc                       # sincroniza e instala
../install.sh aecb-cc /ruta/a/tu/proyecto   # y copia la plantilla de proyecto
```

Instalación manual o desde marketplace:

```bash
python scripts/py/sync_harness.py           # desde la raíz del repositorio
claude plugin marketplace add ./aecb-cc
claude plugin install aecb-cc@aecb
```

```text
/plugin install aecb-cc --marketplace ACB75/aecb
```

### 3.1. Paquetes opcionales

Cada skill, subagente y comando añade su descripción al contexto de **todas** las sesiones, así que el núcleo solo trae el perfil `generic` y el resto se habilita por paquetes, igual que los perfiles de stack de Antigravity (ADR-0004):

| Paquete | Contenido |
| :--- | :--- |
| `aecb-go`, `aecb-python`, `aecb-java-spring`, `aecb-angular`, `aecb-network-infra` | Skills, subagentes y comandos del perfil de stack |
| `aecb-shared` | Lo común a varios stacks (Docker, Kubernetes, PostgreSQL, SRE, benchmarks); se instala junto al del stack |
| `aecb-extras` | Todo lo que no está en ningún perfil (orquestación `orch-*`, PRP, ML, ops...) |
| `aecb-mods` | Mods TypeScript opt-in (`v2.1.287+`): `token-weather`, `blast-radius` (*fail-closed*) y `replay-theater` ([`packs/mods/README.md`](packs/mods/README.md)) |

```bash
claude plugin install aecb-go@aecb --scope user
claude plugin install aecb-shared@aecb --scope user
```

Un repositorio consumidor puede declarar los que necesita en su `.claude/settings.json` (`enabledPlugins`), sin que el plugin sepa nada de él.

Instalar `aecb-cc` no afecta al plugin `aecb-agy` de Antigravity: cada uno vive en su propio harness.

---

## 4. Verificación

```powershell
pwsh -NoProfile -File ../scripts/ps1/aecb.ps1 sync-harness --check   # espejo sin deriva
pwsh -NoProfile -File ../scripts/ps1/aecb.ps1 audit-plugin-parity    # paridad aecb-agy <-> aecb-cc
claude plugin validate --profile directory ./aecb-cc                 # manifiesto, skills, icono y hooks
pwsh -NoProfile -File ../scripts/ps1/aecb.ps1 aecb-doctor            # diagnóstico (DOC-01..20, --harness claude)
```
