# Manual de Operación: Telemetría de Tokens en Sesión y Política de Compactación

> **Referencia de Gobernanza**: Optimización de Contexto y Gestión del Ciclo de Vida de Agentes  
> **Ámbito**: Ecosistema Antigravity (`AGY`), Harness `aecb` y Monorepo `app`  
> **Fecha de Publicación**: `2026-11-20`  

---

## 1. Fundamentos y Necesidad de Telemetría

Durante sesiones prolongadas de desarrollo, ejecución de pruebas y análisis de código, el archivo de registro estructurado de la conversación (`transcript.jsonl`) acumula difs, salidas de terminal, llamadas a herramientas y razonamiento interno (*thinking*).

### 1.1. Degradación Atencional y Coste por Turno

- **Crecimiento Lineal del Coste**: En cada turno sucesivo, todo el historial de la conversación previa debe ser re-evaluado, incrementando el coste de inferencia.
- **Degradación Atencional (*Needle-in-a-Haystack*)**: A partir de los 45.000 tokens en sesión, la capacidad del modelo para recordar restricciones operacionales o detalles específicos introducidos al inicio de la sesión experimenta una degradación progresiva.
- **Solución Canónica**: Ejecución oportuna del comando de compactación `/compact`, que resume la trayectoria conservando el estado crítico.

---

## 2. Herramienta `session-token-monitor`

El monitor analiza el archivo `transcript.jsonl` de la sesión en $< 150\text{ ms}$, estimando el recuento total de tokens computados mediante el ratio estándar del arnés ($3.8\text{ caracteres/token}$).

### 2.1. Opciones de Invocación

En Windows 11 (`pwsh`):

```powershell
# Diagnóstico completo interactivo
python3 scripts/py/aecb.py session-token-monitor

# Salida en JSON para automatizaciones
python3 scripts/py/aecb.py session-token-monitor --json

# Modo alerta (silencioso salvo si excede 45k tokens)
python3 scripts/py/aecb.py session-token-monitor --alert-only
```

En Linux o WSL (`bash` / `sh`):

```sh
python3 scripts/py/aecb.py session-token-monitor --alert-only
```

---

## 3. Integración en el Pipeline de Finalización de PR (`aecb complete-task-pr`)

Al concluir con éxito una tarea e integrar su PR en `main`, `aecb complete-task-pr` ejecuta automáticamente:

```powershell
python3 scripts/py/aecb.py session-token-monitor --threshold 45000 --alert-only
```

Si el transcript supera los 45.000 tokens acumulados, el arnés emite una advertencia destacada recomendando al desarrollador o agente ejecutar `/compact` antes de comenzar la siguiente tarea del backlog.

---

## 4. Página viva de telemetría y memoria (`live_status.py`)

El módulo [`scripts/py/live_status.py`](../../../scripts/py/live_status.py) (espejado en `aecb-cc/scripts/py/`) consolida en una vista viva el estado del repositorio, el catálogo real (`aecb-agy` ↔ `aecb-cc`), la telemetría de sesiones de **Antigravity** (`session_token_monitor` / `aecb_ui`) y **Claude Code** (`aecb_statusline`), y la trazabilidad arquitectónica desde Two-Tier ([ADR-0001](../../02-adr/ADR_aecb_0001_two_tier_global_plugin_and_project_scaffolding.md) → [ADR-0004](../../02-adr/ADR_aecb_0004_stack_profiles_declared_by_consumer_repo.md)):

- **Hooks `SessionStart` y `Stop`** (`live_status.py --hook`): actualizan `.agents/LIVE_TELEMETRY.md` (gitignored) dentro del worktree del agente (`<repo>-antigravity` o `<repo>-claude`) en `< 150 ms` gracias a la caché incremental `.agents/telemetry-cache.json` por hash SHA-256 + `mtime/size`. Así el estado vivo nunca ensucia git ni bloquea `agent_worktree.py recycle` ni `backlog.py handoff`.
- **Sincronización de `doc/STATUS.md`**: `python scripts/py/live_status.py sync` actualiza la versión, el catálogo, la trazabilidad y la instantánea de telemetría en [`doc/STATUS.md`](../../STATUS.md); `live_status.py check` verifica coherencia de catálogo y marcadores sin fallar por variación entre turnos.
- **Privacidad y `consumer_refs`**: todas las etiquetas de workspace y textos renderizados se sanitizan contra `consumer_refs` (capa de entorno `env.json` y, si el repo lo declara, `.governance/aecb.json`) para no filtrar rutas locales ni nombres de repositorios consumidores. En `doc/STATUS.md` (versionado) los IDs de sesión se sustituyen por un ordinal (`#1`, `#2`…); solo `.agents/LIVE_TELEMETRY.md` (ignorado por git) los muestra completos.
- **Disciplina de sesión por tarea (`1 tarea TODO / issue = 1 sesión nueva en su <repo>`)**: cada tarea de `TODO.md` o issue se abre en una sesión nueva dentro de su repositorio propietario (`rules/AGENTS.md`, `shared-backlog`, `todo-lifecycle`), evitando sesiones largas con contextos mezclados y manteniendo la telemetría atribuible 1:1.

---

## 5. Métricas de Rendimiento y Rendimiento SRE

- **Tiempo de Parseo**: $< 120\text{ ms}$ para transcripts de más de 2.000 pasos.
- **Tolerancia a Concurrencia**: Manejo de lecturas en caliente con reintentos defensivos ante bloqueos transitorios de I/O.
- **Aislamiento**: Implementado íntegramente con Python stdlib sin dependencias externas pesadas.

---

## 6. Checkpointing, bifurcación y retención de transcripts (`Claude Code`)

Los siguientes controles complementan la compactación (`/compact`) y la telemetría local en sesiones de **Claude Code** (exclusivos de `aecb-cc`; asimetría registrada en [`harnesses.json`](../../../harnesses.json)):

- **`/branch <nombre>`**: bifurca la sesión interactiva actual creando un nuevo ID de sesión independiente para explorar un enfoque alternativo sin contaminar el hilo original.
- **`--fork-session`**: versión CLI al reanudar (`claude --continue --fork-session` o `claude --resume <id> --fork-session`). Crea una copia independiente con nuevo ID (no restaura *plan mode* previo).
- **`/rewind` (o doble `Esc`)**: abre el menú de reversión y resumen sobre turnos previos:
  - *Restore code and conversation* / *Restore conversation* / *Restore code*.
  - *Summarize from here* / *Summarize up to here* para liberar ventana de contexto selectivamente.
  - Truncar hacia atrás reutiliza el prefijo ya en *prompt cache*, reduciendo tokens frente a reescribir la trayectoria.
  - Limitación: solo rastrea ficheros tocados por herramientas de edición de archivos; los cambios realizados exclusivamente mediante `Bash` se revierten con `git`.
- **`CLAUDE_CODE_ENABLE_SDK_FILE_CHECKPOINTING=true`**: activa instantáneas de archivos en ejecuciones `-p` y Agent SDK (junto a `enable_file_checkpointing=True` / `replay-user-messages`) para revertir cambios mediante checkpoint UUID.
- **`CLAUDE_CODE_TRANSCRIPT_LOCAL_GC=1`**: limita el crecimiento del archivo de transcript local en sesiones largas `-p` o del Agent SDK recortando entradas antiguas tras cada compactación.
- **`CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` y `memory: project`**: acotar la profundidad de subagentes (`1..3`, por defecto `3`) evita cascadas de consumo de tokens en delegaciones anidadas, mientras que `memory: project` persiste hallazgos de proyecto sin re-inyectar todo el historial en cada sesión (ver [`MANUAL_agent_worktrees.md`](MANUAL_agent_worktrees.md)).

> **Asimetría `aecb-agy ↔ aecb-cc`**: `--fork-session`, `/branch`, `/rewind`, `CLAUDE_CODE_TRANSCRIPT_LOCAL_GC`, `CLAUDE_CODE_ENABLE_SDK_FILE_CHECKPOINTING`, `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` y `memory: project` son exclusivos de Claude Code. En Antigravity se mantiene la equivalencia operativa con la disciplina `1 tarea = 1 sesión`, reversión vía `git`, `session_token_monitor.py` y `live_status.py`.

