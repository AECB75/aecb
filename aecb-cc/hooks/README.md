# Hooks de claude

`hooks/hooks.json` cubre en Claude Code los mismos momentos que el `hooks.json` raíz de
`aecb`, con **un solo motor Python** para los dos plugins (`scripts/py/`, copiado por
`sync_harness.py`). Todos son Python 3 stdlib y se ejecutan desde `${CLAUDE_PLUGIN_ROOT}`.
Los hooks auxiliares degradan en modo *fail-open*, mientras que las guardas críticas de
`PreToolUse` (`hook_pretool.py --fail-closed-guards all`) y el cierre `Stop`
(`session_gate.py`) son **fail-closed** con `"onFailure": "block"` en `hooks/hooks.json`.
En `aecb`, el instalador sustituye `${AECB_PLUGIN_ROOT}` por la carpeta del plugin, así que
los hooks funcionan en cualquier repo.

| Momento | Evento Claude Code | Motor (`scripts/py/`) | En `aecb` (Antigravity) |
| :--- | :--- | :--- | :--- |
| Antes de usar una herramienta | `PreToolUse` `Bash\|PowerShell\|Read\|Write\|Edit\|MultiEdit\|Notebook*\|Grep\|EnterWorktree` | `hook_pretool.py --format claude --agent claude --fail-closed-guards all` (`onFailure: "block"`; un solo proceso: `hook_safety`, guarda de worktree y `aecb_llm_private_guard.py`) | `run_command` (todas), `write_file`/`edit_file` (`--guards worktree,private,manifest`), `read_file`/`view_file`/`grep_search` (`--guards private`) con `--fail-closed-guards all` |
| Después de escribir | `PostToolUse` | `hook_post_write.py --format claude` | `write_file`, `edit_file`, `--format agy` |
| Fin de turno | `Stop` | `self_improve.py --capture-stop`, `backlog.py checkpoint --auto`, `session_gate.py --hook --format claude` (`onFailure: "block"`) | `Stop` (incluyendo `session_gate.py --hook --format agy`) |
| Inicio | `SessionStart` | `scripts/hooks/session_start_rules.py`, `stack_detect.py --hook --format claude`, `session_init.py --hook --format claude`, `agent_worktree.py recycle` | `SessionStart` con `agent_worktree.py recycle --agent agy`, `stack_detect.py --hook --format agy`, `session_init.py --hook --format agy`; las reglas las lee de forma nativa |
| Enrutado de skills | `UserPromptSubmit` | `skill_router.py --hook --format claude` | `UserPromptSubmit` con `skill_router.py --hook --format agy` |
| Telemetría y estado vivo | `SessionStart`, `Stop` | `live_status.py --hook --agent claude` | Mismos eventos con `live_status.py --hook --agent agy` |
| Compactación | `PreCompact` | `backlog.py checkpoint --auto` | Asimetría: sin evento |
| Fin de sesión | `SessionEnd` | `backlog.py handoff --auto` | Asimetría: sin evento |
| Inicio (UI) | `SessionStart` `startup` | `aecb_ui.py --quiet repair` | `SessionStart` (repara la status line del CLI) |
| Fin de turno (UI) | `Stop` | `aecb_notify.py --event stop` | `Stop`, `--format agy` |
| Permiso o espera | `Notification` | `aecb_notify.py --event notification` (`async`) | Asimetría: sin evento; la status line del CLI lo suple con `tool_confirmation_pending` |
| Cambio de configuración | `ConfigChange` | `hook_config_change.py --event config_change` | Asimetría declarada en `harnesses.json` (`hooks.ConfigChange`) |
| Cambio de carpeta (opcional) | `CwdChanged` | `hook_config_change.py --event cwd_changed` | Asimetría declarada (`hooks.CwdChanged`); plantilla en `optional-hooks.template.json` |
| Agent Teams (opcional) | `TeammateIdle`, `TaskCompleted` | `session_gate.py --event teammate_idle\|task_completed` | Asimetría declarada (`hooks.TeammateIdle`, `hooks.TaskCompleted`); plantilla en `optional-hooks.template.json` |

`audit_plugin_parity.py` comprueba que los eventos y los motores coinciden, salvo las
asimetrías declaradas (`PreCompact`, `SessionEnd`, `Notification`, `ConfigChange`), y que el
`hooks.json` raíz no usa rutas relativas. Las asimetrías y cómo se cubren están en
`doc/01-architecture/MANUAL_aecb_claude_parity_and_migration.md` y en `harnesses.json`.

- **UI**: `repair` actualiza la ruta de la status line de aecb si el plugin cambió de versión. `aecb_notify.py`
  avisa en el escritorio al pedir permiso y al acabar un turno de más de `ui.notify_min_s` (30 s); se apaga con
  `ui.notify=off` y no hace nada sin escritorio. Ver `doc/04-operations/runbooks/MANUAL_ui.md`.

## Hooks `async`, filtros `if` y hooks opcionales (`#254`)

- **Ejecución `async` no bloqueante**: `aecb-cc/hooks/hooks.json` marca `"async": true` en efectos
  secundarios que no condicionan la respuesta del agente: `self_improve.py --capture-stop`,
  `aecb_notify.py` (`Stop` y `Notification`) y `live_status.py` (`SessionStart` y `Stop`).
  Los gates críticos (`hook_pretool.py`, `session_gate.py`) y el checkpoint/relevo (`backlog.py`)
  permanecen **síncronos**.
- **Filtros `if` en `PreToolUse`**: Claude Code admite la clave `"if"` con sintaxis de regla de
  permisos (por ejemplo `"if": "Bash(git push*)"` o `"if": "Bash(rm *)"`) para evitar lanzar
  Python en llamadas inocuas. En el plugin base `aecb-cc`, `hook_pretool.py` **no** restringe
  con `"if"` para garantizar cobertura fail-closed de las 6 guardas (`safety`, `worktree`,
  `private`, `manifest`, `supply`, `mode`); los proyectos que definan hooks adicionales propios
  pueden añadir `"if"` sobre ese patrón.
- **Auditoría `ConfigChange`**: `hook_config_change.py --event config_change` registra únicamente
  cambios en `.claude/settings*`, `skills/` o fuentes rastreadas (`user_settings`,
  `project_settings`, `local_settings`, `policy_settings`, `skills`) dentro de
  `.agents/config-changes.jsonl`, redactando secretos con `instinct_manager.redact_secrets` bajo
  `file_lock`.
- **`CwdChanged` / `CLAUDE_ENV_FILE` (opcional)**: `hook_config_change.py --event cwd_changed`
  exporta `AECB_CWD` de forma segura en `$CLAUDE_ENV_FILE` validando nombres de variable
  (`^[A-Za-z_][A-Za-z0-9_]*$`), rechazando `\x00`/`\r`/`\n` y escapando valores con
  `shlex.quote` (sin `eval` ni `shell=True`).
- **Agent Teams (`TeammateIdle` / `TaskCompleted`, opcional)**: con
  `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1` (o invocando la CLI directamente),
  `session_gate.py --hook --format claude --event teammate_idle|task_completed` devuelve `exit 2`
  con feedback claro en `stderr` (y JSON opcional con `--json`) si falla `stop_check_cmd`,
  `feature_list.json` es inválido, el `task_id` sigue pendiente o hay criterios pendientes en modo
  estricto. La configuración opt-in está en `optional-hooks.template.json`.

## Intérprete y timeouts

- **Intérprete (asimetría declarada)**: `claude` lanza `P=$(command -v python || command -v python3)`,
  porque Claude Code ejecuta los hooks en un shell POSIX (Git Bash en Windows). El `hooks.json` de
  `aecb` mantiene `python` a secas: no está garantizado que Antigravity use un shell POSIX en Windows y
  la sintaxis `$(...)` rompería todos sus hooks. La asimetría se mantiene hasta validarla en Windows
  (#122); `audit_plugin_parity.py` compara los motores, no el prefijo del intérprete.
- **Timeouts**: los `PreToolUse` siguen en 5 s en los dos plugins. Se igualan hacia arriba solo donde
  hace falta: el linter de `PostToolUse` tiene 30 s en ambos. El reciclado de worktrees de `SessionStart`
  tiene 30 s en ambos, porque `security_audit.py` (`SEC-AGENTSHIELD-HOOK-TIMEOUT`) no admite más de
  30 s en el `hooks.json` raíz.

`scripts/py/` es una copia generada desde la raíz del repositorio; no se edita a mano.
