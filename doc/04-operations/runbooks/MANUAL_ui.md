# Manual: UI de Claude Code y Antigravity (`MANUAL_ui.md`)

> **Motor**: [`aecb_ui.py`](../../../scripts/py/aecb_ui.py), [`aecb_statusline.py`](../../../scripts/py/aecb_statusline.py), [`aecb_notify.py`](../../../scripts/py/aecb_notify.py)
> **Claude Code**: `/aecb-ui` | **Antigravity**: skill `aecb-ui` | **Issues**: #116, #122, #123, #124

---

## 1. Qué hace

| Pieza | Claude Code | Antigravity |
| :--- | :--- | :--- |
| Comando | `/aecb-ui` (mismos subcomandos) | Skill `aecb-ui` (mismos subcomandos) |
| Configuración | `ui.*` / `AECB_UI_*` | Igual |
| Status line | Línea fija con modelo, rama, contexto, coste, modo local, épica y tarea, `ccusage` opcional | CLI: la misma línea con `statusline on --harness agy` (sección 2.1). **Asimetría** en el editor: no tiene status line; `/aecb-ui` da el estado en una línea |
| Avisos de escritorio | Al pedir permiso o quedar a la espera (`Notification`) y al terminar un turno largo (`Stop`) | Con la status line del CLI: aviso de confirmación pendiente y `Stop` con `ui.notify_min_s`. **Asimetría** en el editor o sin ella: solo `Stop`, siempre (sección 4.1) |
| `ccusage` / `usage` | Opcional (`ccusage`, con coste en $) | **Asimetría**: `ccusage` solo lee transcripts de Claude Code. `/aecb-ui usage [daily\|monthly\|session]` da tokens estimados con `session_token_monitor.py`, sin coste en $ |
| Extensiones recomendadas | `aecb_ui.py vscode --apply` | Igual (Open VSX) |

Todo corre fuera del contexto del modelo: no gasta tokens. Sin git, sin backlog o sin
escritorio, el segmento o el aviso se omite y el hook sale con 0.

## 2. Status line de Claude Code

```bash
python scripts/py/aecb_ui.py statusline on                 # ~/.claude/settings.json
python scripts/py/aecb_ui.py statusline on --scope project # .claude/settings.json del repo
python scripts/py/aecb_ui.py statusline off
```

Ejemplo:

```text
Opus | feat/aecb/ui-statusline-notify | ctx 120k/200k 60% | $0.42 | local:auto | #116 ui-statusline | hoy $3.10
```

- **Contexto**: verde, amarillo desde `ui.context_warn_pct` (60) y rojo con la pista `/compact` desde
  `ui.context_crit_pct` (80). Es el mismo criterio que la skill `context-budget`, visible siempre.
- **Coste**: el que calcula Claude Code para la sesión (con suscripción es orientativo).
- **llm**: modo pedido del addon `llm` (`auto/off/tool/only`, ver [MANUAL_aecb_llm.md](MANUAL_aecb_llm.md)); no sondea Ollama.
- **Épica y tarea**: la que el agente tiene reclamada con `backlog.py claim` ([MANUAL_shared_backlog.md](MANUAL_shared_backlog.md)).
- El comando solo toca la `statusLine` de aecb. Si ya tienes otra, pide `--force`.
- Al actualizar el plugin cambia su carpeta; el hook `SessionStart` (`aecb_ui.py repair`) corrige la ruta.

### 2.1. Status line del CLI de Antigravity

El CLI de Antigravity tiene `statusLine` en `~/.gemini/antigravity-cli/settings.json`, con el mismo
formato que Claude Code: ejecuta el comando (con `sh -c`, o `cmd /c` en Windows) en cada cambio de estado del
agente, como mucho cada 300 ms, y le pasa la sesión en JSON por `stdin`. Si tarda más de 5 s lo corta.

```bash
python scripts/py/aecb_ui.py statusline on --harness agy    # o off
```

- El comando usa la ruta absoluta del Python que lo instala, sin sintaxis de shell, para que valga con `sh` y con `cmd`.
- Coste: `cost.total_usd` del CLI. Contexto: el de `context_window` si lo trae; si no, la estimación de
  `session_token_monitor.py` sobre `transcript_path`.
- El editor de Antigravity no tiene status line: allí el estado sale con `/aecb-ui` (`--plain --agent agy`).
- Fuente: [Status line del CLI](https://antigravity.google/docs/cli/statusline/).

## 3. Configuración (`ui.*`)

Se lee con `aecb_config` (proyecto `.governance/aecb.json`, entorno `~/.config/aecb/env.json` / `%APPDATA%\aecb\env.json`, override opcional `AECB_ENV_DIR`,
o variables `AECB_UI_*`). Los avisos son una preferencia personal: lo normal es ponerlos en la capa de entorno.

| Clave | Variable | Por defecto |
| :--- | :--- | :--- |
| `ui.statusline` | `AECB_UI_STATUSLINE` | `true` (con `false` no se pinta nada) |
| `ui.segments` | `AECB_UI_SEGMENTS` | `["model","branch","context","cost","local","task","usage"]` |
| `ui.context_warn_pct` / `ui.context_crit_pct` | `AECB_UI_CONTEXT_WARN_PCT` / `..._CRIT_PCT` | `60` / `80` |
| `ui.color` | `AECB_UI_COLOR` (o `NO_COLOR`) | `true` |
| `ui.notify` | `AECB_UI_NOTIFY` | `auto` |
| `ui.notify_min_s` | `AECB_UI_NOTIFY_MIN_S` | `30` |
| `ui.ccusage` | `AECB_UI_CCUSAGE` | `false` |
| `ui.osc8` | `AECB_UI_OSC8` | `false` (enlaces clicables OSC 8; siempre apagado con `--plain`) |
| `ui.refresh_interval` | `AECB_UI_REFRESH_INTERVAL` | `0` (TTL en segundos de la caché por `session_id`; `0` desactiva) |

### 3.1. Enlaces OSC 8 y caché por `session_id` (#260)

- **OSC 8 (`--osc8` / `ui.osc8=true` / `AECB_UI_OSC8=true`)**: envuelve `branch` (hacia `.../tree/<rama>`), `task` (`#<issue>` hacia `.../issues/<issue>`) y `context` (hacia `file://` del `transcript_path` local si existe) con secuencias OSC 8. Solo acepta esquemas `https://`, `http://` y `file://`, rechaza caracteres de control/espacios y descarta remotos con credenciales embebidas (`user:pass@`). Con `--plain`, tanto colores como OSC 8 quedan siempre desactivados.
- **Caché ligera por `session_id` (`--refresh-interval <s>` / `ui.refresh_interval`)**: guarda la última línea en `<tmp>/aecb-statusline-cache/session-<sha256[:16]>.json` (sin *path traversal*) mediante escritura atómica (`file_lock.write_atomic`) y solo reutiliza la entrada si coincide `(color, osc8)` y no superó el TTL. Complementa el campo nativo `statusLine.refreshInterval` (en segundos) de Claude Code `settings.json`, que controla cada cuánto invoca la CLI al script.

```bash
python3 scripts/py/aecb_statusline.py --osc8 --refresh-interval 5 < payload.json
```

### 3.2. Exportación `--html` estática en auditores (#260)

[`audit_html.py`](../../../scripts/py/audit_html.py) genera informes HTML5 estáticos autocontenidos (CSS inline mínimo, `0` CDNs externos, `0` `<script>`, cabecera CSP `default-src 'none'; style-src 'unsafe-inline'` y escape estricto `html.escape(..., quote=True)`):

```bash
python3 scripts/py/workspace_audit.py --html informe-workspace.html
python3 scripts/py/harness_audit.py --html informe-harness.html
python3 scripts/py/audit_eval.py --html informe-eval.html
python3 scripts/py/harness_audit.py --html   # sin ruta: imprime HTML por stdout
```

Los archivos `.html` generados se validan con `security_audit.py` (`SEC-HTML-XSS`).

### 3.3. Telemetría OpenTelemetry local ($0, #260)

Receta opt-in sin SaaS externo para exportar métricas y logs OTLP a un colector local (Grafana Alloy + Loki + Prometheus/Mimir, o un OpenTelemetry Collector propio) con atribución opcional por repositorio y host:

```json
{
  "env": {
    "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
    "OTEL_METRICS_EXPORTER": "otlp",
    "OTEL_LOGS_EXPORTER": "otlp",
    "OTEL_EXPORTER_OTLP_PROTOCOL": "grpc",
    "OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:4317",
    "OTEL_METRICS_INCLUDE_REPOSITORY": "true",
    "OTEL_RESOURCE_INCLUDE_HOST": "true"
  },
  "otelHeadersHelper": "python3 /ruta/al/helper_otel_headers.py"
}
```

- `OTEL_METRICS_INCLUDE_REPOSITORY=true`: añade el repositorio remoto como atributo de métrica para desglosar consumo/coste por proyecto.
- `OTEL_RESOURCE_INCLUDE_HOST=true`: incluye el nombre de host en el recurso OTel (desactivar si no deseas exponer hostnames).
- `otelHeadersHelper`: comando que emite por `stdout` un JSON de cabeceras HTTP efímeras (p. ej. `{"Authorization":"Bearer ..."}`) si tu colector Alloy/OTLP local exige autenticación; nunca escribas tokens fijos en `settings.json` ni en `.env` del repo.
- **Stack local `$0` recomendado**: Alloy recibe OTLP en `127.0.0.1:4317` (gRPC) o `127.0.0.1:4318` (HTTP/protobuf), reenvía logs a Loki y métricas a Prometheus/Mimir para visualizarlos en Grafana local.
- **Asimetría**: la exportación nativa OTel y `otelHeadersHelper` son propios de Claude Code; en Antigravity usa `session_token_monitor.py` y `/aecb-ui usage --harness agy`.

## 4. Avisos de escritorio

- `auto`: encendidos salvo en CI, en sesiones remotas de Claude Code (`CLAUDE_CODE_REMOTE`) y por SSH o
  Linux sin escritorio. `on` los fuerza, `off` los apaga.
- Windows 10/11: toast con `powershell.exe` (Windows PowerShell 5.1, viene con el sistema; no hace falta `pwsh`
  ni módulos). macOS: `osascript`. Linux: `notify-send` (paquete `libnotify`).
- El texto del aviso va como dato (variables o argumentos), nunca dentro del código que se ejecuta.

### 4.1. Antigravity: qué da la plataforma

Antigravity documenta estos eventos de hook: `SessionStart`, `PreToolUse`, `PostToolUse`, `PreInvocation`,
`PostInvocation` y `Stop` ([Hooks](https://antigravity.google/docs/hooks/)). El JSON de entrada trae
`conversationId`, `workspacePaths`, `transcriptPath`, `artifactDirectoryPath` y `modelName`. `Stop` añade
`executionNum`, `terminationReason` y `fullyIdle`. No hay evento de permiso ni de mensaje del usuario, y ni los
eventos ni el transcript traen marcas de tiempo.

La status line del CLI sí da el estado: `agent_state` (`idle`, `working`, `tool_use`...) y
`tool_confirmation_pending`. `aecb_notify.agy_observe` lo aprovecha:

- Guarda en `<tmp>/antigravity-turn-<conversationId>.json` cuándo el agente sale de `idle`. Esa es la marca de inicio
  del turno, y `Stop` la usa para respetar `ui.notify_min_s`, como en Claude Code.
- Cuando `tool_confirmation_pending` pasa a `true`, avisa «Antigravity espera tu confirmación». Es el equivalente
  de `Notification`.
- Sin la status line del CLI (en el editor, por ejemplo), `Stop` avisa siempre y no hay aviso de confirmación.
  `Notification` sigue en `HOOK_ASYMMETRY_EVENTS` de `audit_plugin_parity.py`, porque no es un evento de hook.
- Probar sin lanzar nada: `echo '{"message":"prueba"}' | python scripts/py/aecb_notify.py --event notification --dry-run`.

## 5. `ccusage` (opcional)

[`ccusage`](https://github.com/ryoppippi/ccusage) lee los transcripts locales de Claude Code y calcula tokens y
coste. Es gratuito (MIT) y aecb no lo instala ni lo descarga.

```bash
npm install -g ccusage                 # una vez, si lo quieres
python scripts/py/aecb_ui.py ccusage on   # segmento "hoy $X" en la status line
python scripts/py/aecb_ui.py usage monthly
```

El segmento lee una caché de 5 minutos (`<tmp>/aecb-ccusage-<fecha>.json`) que se refresca en segundo plano con
`ccusage daily --json --offline`, así que nunca frena la status line.

En Antigravity, `ccusage` no sirve. `usage --harness agy` suma los tokens estimados de cada transcript de
`~/.gemini/antigravity/brain/` con `session_token_monitor.py` (3,8 caracteres por token). No llama a ninguna API y
no da coste en $:

```bash
python scripts/py/aecb_ui.py usage daily --harness agy     # también monthly o session
```

## 6. Extensión de Claude Code en VS Code y Antigravity

1. Instala **Claude Code** (`anthropic.claude-code`) desde el panel de extensiones. Antigravity es un fork de
   VS Code que usa Open VSX; si no aparece allí, abre el terminal integrado, ejecuta `claude` y luego `/ide`:
   la CLI ofrece instalar la extensión en el editor en el que corre.
2. La extensión y la CLI comparten `~/.claude/settings.json`: los hooks, comandos y skills de `claude` funcionan
   igual en el panel y en el terminal.
3. La status line es de la CLI: se ve cuando usas `claude` en el terminal integrado. En el panel gráfico de la
   extensión puede no mostrarse; para tenerla siempre, usa el terminal (o la opción de la extensión que abre
   Claude Code en el terminal).
4. Con la CLI en el terminal integrado, `/ide` la conecta al editor: comparte selección, diagnósticos y diffs.

## 7. Extensiones recomendadas (VS Code y Antigravity)

```bash
python scripts/py/aecb_ui.py vscode          # lista
python scripts/py/aecb_ui.py vscode --apply  # las añade a .vscode/extensions.json del repo
```

| Extensión | Para qué |
| :--- | :--- |
| `anthropic.claude-code` | Claude Code en el editor |
| `gruntfuggly.todo-tree` | Panel de TODO/FIXME del código |
| `eamodio.gitlens` | Estado Git, blame y ramas (sin las funciones Pro) |
| `mhutchie.git-graph` | Grafo de ramas y commits |
| `davidanson.vscode-markdownlint` | El mismo markdownlint de los hooks |

`--apply` añade sin quitar nada. Si `extensions.json` tiene comentarios, no lo toca y te deja el bloque para copiar.
El editor ofrece instalarlas al abrir el repo; nada se instala solo.

## 8. Validación en Windows 11 (#122)

Pasos para validar la UI y los hooks en un equipo Windows real. Se hacen después de #143, para validar de una vez
la invocación de Python de los dos `hooks.json`. Marca cada CA en el issue con la salida que veas.

### 8.1. Antes de empezar: Python real, no el alias de la Store

En Windows 11, `python` puede ser el alias de `%LOCALAPPDATA%\Microsoft\WindowsApps\python.exe`. Si no hay un
Python instalado detrás, no ejecuta nada: abre la Store o sale con 9009. Los hooks de `claude` resuelven
`command -v python` antes que `python3`, y los de Antigravity llaman a `python`, así que con ese alias **los hooks
no corren y no avisan**: el safety gate queda apagado sin que se note.

```powershell
where.exe python                                   # la primera línea debe ser una instalación real
python -c "import sys; print(sys.executable)"      # debe imprimir una ruta, no abrir la Store
```

Si la primera ruta de `where.exe` está en `WindowsApps` y el segundo comando falla, instala Python (python.org o
`winget install Python.Python.3.13`) o desactiva los alias en *Configuración > Aplicaciones > Configuración
avanzada de aplicaciones > Alias de ejecución de aplicaciones* (`python.exe` y `python3.exe`). El Python de la Store
instalado de verdad sí sirve: responde y el doctor lo da por bueno. `/aecb-doctor --only DOC-10` y
`aecb-doctor --only DOC-10` hacen la misma comprobación (`doctor_core.is_windows_store_stub`).

### 8.2. Criterios

| CA | Cómo se valida | Resultado esperado |
| :--- | :--- | :--- |
| CA-01 | `python scripts/py/aecb_ui.py statusline on` y una respuesta de Claude Code | La línea de la sección 2 (modelo, rama, contexto, coste, modo local, tarea) |
| CA-02 | `$env:AECB_UI_NOTIFY='on'` y el comando de abajo según el shell; luego una acción que pida permiso | Un toast con «prueba» y otro del hook `Notification` |
| CA-03 | Reinstalar el plugin (sección 8.3) y abrir una sesión nueva | `aecb_ui.py repair` corrige la ruta de `statusLine` en `~/.claude/settings.json` |
| CA-04 | `python scripts/py/ci_local.py run` | Verde y **sin** los SKIP «necesita pwsh» (ver abajo) |
| CA-05 | En Antigravity, `/aecb-ui` y un turno de más de `ui.notify_min_s` | Estado en una línea y aviso de `Stop` |
| CA-06 | `python scripts/py/aecb_ui.py statusline on --harness agy` y el CLI de Antigravity | La misma línea, con `cmd /c` |
| CA-07 | Sección 7 de [MANUAL_aecb_doctor.md](MANUAL_aecb_doctor.md) | Documentado |
| #143 | Sección 8.4 | Los hooks de Antigravity corren con `python` en Windows |

CA-02 depende del shell. En PowerShell, `echo {"message":"prueba"}` es un *scriptblock* y no manda JSON válido:

```powershell
'{"message":"prueba"}' | python scripts/py/aecb_notify.py --event notification   # PowerShell
```

```bat
echo {"message":"prueba"} | python scripts/py/aecb_notify.py --event notification
```

El segundo es para `cmd`. En Git Bash, `echo '{"message":"prueba"}' | ...` como en la sección 4.1.

CA-04: `ci_local.py` pasa `-rs` a pytest, que lista cada SKIP con su motivo. Sin `pwsh` (contenedores Linux) salen
4 SKIP «necesita pwsh»: 3 de `test_git_flow_deploy.py` y la parte de paridad con `aecb-sync.ps1` de
`test_hard_sync.py`. En Windows con `pwsh` deben ejecutarse, así que ese recuento tiene que bajar a 0. Un verde con
esos 4 SKIP no valida la CA-04. Los tests que lanzan scripts `.sh` usan `doctor_core.posix_shell`: en Windows
buscan el `bash`/`sh` de Git y descartan el `bash.exe` de WSL (`System32`), que puede ir antes en el `PATH` y no
entiende rutas de Windows. `DOC-10` de `/aecb-doctor` hace la misma comprobación.

### 8.3. Reinstalar el plugin de Claude Code

Desde una terminal **fuera** de Claude Code (una sesión con hooks rotos no puede ejecutar nada):

```powershell
claude plugin uninstall claude@aecb
python3 install.py aecb-cc
```

`claude plugin update` no refresca la caché de un plugin de marketplace local aunque cambien los ficheros: hace
falta desinstalar e instalar.

### 8.4. Hooks de Antigravity con `python` (#143)

El `hooks.json` raíz llama a `python "${AECB_PLUGIN_ROOT}/scripts/py/<hook>.py"`, sin la alternativa `python3` de
`claude` (asimetría P-07 del REQ de parcheo). Hay que comprobar que Antigravity en Windows los ejecuta:

1. Haz la comprobación de la sección 8.1 en la misma cuenta con la que corre Antigravity.
2. Pide al agente de Antigravity que ejecute `git checkout -b prueba-sin-formato`. El hook `PreToolUse`
   (`hook_pretool.py`, despachador único) lo tiene que denegar por el nombre de rama. Si el comando se ejecuta, los hooks no corren:
   revisa el `python` que ve Antigravity (variable `PATH` del proceso, no la de tu terminal). Todos los hooks
   de agy usan el mismo `python`, así que esta prueba vale para `PostToolUse` y `Stop`.

Anota en el issue el resultado y la salida de `where.exe python`. Si falla, la decisión P-07 (mantener `python`)
se revisa en #143.

## 9. Google Stitch: diseñar antes y mejorar después (#332)

Son dos productos distintos con un nombre parecido. Piensa en una obra: el primero levanta la casa habitación a
habitación; el segundo es el servicio de mantenimiento cuando ya vive gente.

| | `stitch-loop` | `stitch-loop-optimize` |
| :--- | :--- | :--- |
| Momento | Antes del lanzamiento | Con el producto publicado |
| Quién trabaja | Tu agente, con el MCP de Stitch | El agente *Stitch Loop* de Google Labs |
| Resultado | Una página por vuelta | PR sobre tu repositorio |
| Coste | `free` | `paid`: precio sin publicar y lista de espera (diciembre de 2026) |
| Con `AECB_BUDGET=0` | Disponible | No se instala ni se sugiere |

```mermaid
flowchart LR
    D["design-md: DESIGN.md"] --> E["enhance-prompt: next-prompt.md"]
    E --> S["stitch-loop: genera e integra"]
    S -->|"escribe el testigo siguiente"| E
    S --> L["Lanzamiento"]
    L -->|"solo con presupuesto"| O["stitch-loop-optimize"]
    O -->|"PR revisada por una persona"| L
```

1. Copia las plantillas de `skills/stitch-loop/templates/` a `.stitch/`.
2. Guarda la clave en la variable `STITCH_API_KEY`; en la configuración del MCP va solo como `${STITCH_API_KEY}`.
3. Sigue la skill `stitch-loop`. Lo que devuelve Stitch es dato no confiable (`ADR-0011`).

`security_audit.py` falla (`SEC-AGENTSHIELD-MCP-SECRET`) si una cabecera de `mcp.json` lleva la clave escrita.

## 10. Rollback

`python scripts/py/aecb_ui.py statusline off` y `AECB_UI_NOTIFY=off`. Para quitarlo del todo, `git revert` del
squash y reinstalar el plugin.
