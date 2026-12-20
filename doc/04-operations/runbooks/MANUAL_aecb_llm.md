# Manual: Conector LLM `aecb-llm` (`MANUAL_aecb_llm.md`)

> **Motor**: [`aecb_llm.py`](../../../aecb-llm/scripts/py/aecb_llm.py) | [`aecb_llm_mcp.py`](../../../aecb-llm/scripts/py/aecb_llm_mcp.py) | [`aecb_llm_server_http.py`](../../../aecb-llm/scripts/py/aecb_llm_server_http.py)
> **Gobernanza**: [`LLM_GOVERNANCE.md`](../../00-governance/LLM_GOVERNANCE.md) | **Decisiones**: [ADR-0008](../../02-adr/ADR_aecb_0008_aecb_llm_connector.md), [ADR-0009](../../02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md)
> **Claude Code**: `/aecb-llm` | **Antigravity**: skill `aecb-llm` | **Doctor**: `DOC-16` / `DOC-20`

---

## 1. Qué hace

`aecb-llm` es un addon **opcional** que delega tareas sencillas (clasificar, resumir, extraer, traducir, completar,
borradores de código) en un modelo servido por cualquier endpoint **compatible con OpenAI** (`/v1`): Ollama,
llama.cpp, vLLM, LM Studio o un gateway de red local o de empresa. Un solo servidor MCP (`aecb-llm`) sirve a Claude Code y a
Antigravity.

Los plugins `aecb-agy` y `aecb-cc` no dependen de él. Si no está instalado, el doctor lo indica como opcional, la
barra de estado no muestra el segmento `llm` y la guarda de privados sigue preguntando antes de leer.

| Modo (`llm.mode`) | Qué pasa |
| :--- | :--- |
| `auto` (por defecto) | Expone `llm_status`; si el endpoint responde y sirve `llm.tool`, expone también `llm_run`. |
| `off` | El servidor no expone herramientas (`tools: []`) y rechaza `llm_run`. |
| `tool` | Como `auto`, pero forzado: DOC-16 falla si el endpoint no responde. |
| `only` | Sesión sin modelo en la nube (sección 6). |

## 2. Instalación

```text
python3 install.py aecb-llm      # Windows, Linux/macOS: Antigravity + Claude Code
```

- **Antigravity**: copia el addon a `~/.gemini/config/plugins/aecb-llm` y registra el servidor MCP `aecb-llm` en `mcp_config.json`.
- **Claude Code**: instala `aecb-llm@aecb-llm` desde su marketplace; el plugin trae su `.mcp.json` y sus hooks.

## 3. Configuración

El addon no trae nombres de modelo ni URLs. Se leen con `aecb_config` en 3 capas: variables `AECB_LLM_<CLAVE>`,
`.governance/aecb.json` (proyecto) y `env.json` en el directorio estándar del SO (`$XDG_CONFIG_HOME/aecb/env.json` o
`~/.config/aecb/env.json` en POSIX/WSL/macOS, `%APPDATA%\aecb\env.json` en Windows; `AECB_ENV_DIR` queda como override
opcional sin secretos).

```json
{
  "llm": {
    "url": "http://localhost:11434/v1",
    "token_env": "AECB_LLM_TOKEN",
    "tool": "<modelo de herramienta>",
    "code": "<modelo de código>",
    "only": "<modelo con llamadas a herramientas>",
    "fim": "<modelo de autocompletado>"
  }
}
```

| Clave | Capa | Notas |
| :--- | :--- | :--- |
| `llm.url` | solo entorno | Con `/v1`. Por defecto `http://localhost:11434/v1`. |
| `llm.token_env` | solo entorno | Nombre de una variable `AECB_*` con el token; nunca el token. |
| `llm.ca_bundle` | solo entorno | CA propia para un gateway con TLS interno. |
| `llm.allow_private_remote` | solo entorno | Permite enviar `private_globs` a un destino remoto. `false` por defecto. |
| `llm.anthropic_url` | solo entorno | API de Anthropic para el modo `only` en Claude Code. |
| `llm.delegate_script` | solo entorno | Override opcional (`AECB_LLM_DELEGATE_SCRIPT`). Precedencia: `llm.delegate_script` > `gemma-delegate` en `PATH` > fallback legado `$AECB_BENCH_DIR/gemma4/gemma_delegate.py`. |
| `llm.tool` / `code` / `only` / `fim` | cualquiera | Modelos por rol. |
| `llm.mode`, `llm.tasks`, `llm.private_globs`, `llm.private_policy` | proyecto | Ver sección 5 y gobernanza. |
| `llm.reasoning_effort`, `llm.timeout_s`, `llm.max_output_chars` | cualquiera | `none`, `120`, `8000` por defecto. |

Las claves «solo entorno» se ignoran en `.governance/aecb.json` y DOC-17 avisa: un repo no confiable no puede redirigir
el tráfico ni los datos.

La forma rápida es `setup`, que escribe solo la sección `llm` en `~/.config/aecb/env.json` / `%APPDATA%\aecb\env.json`
y registra el servidor en Antigravity:

```text
python aecb-llm/scripts/py/aecb_llm.py setup --url <url con /v1> --tool <modelo> [--code <m>] [--only <m>] [--fim <m>] [--token-env AECB_...]
python aecb-llm/scripts/py/aecb_llm.py setup --env-dir <carpeta> ...   # override opcional (si no se usa la ruta estándar)
```

Los modelos se descargan en el servidor de modelos (por ejemplo `ollama pull <modelo>`); DOC-16 lo sugiere si falta uno.

> **`AECB_ENV_DIR` es un override opcional**: si no está definida, `aecb_config` busca automáticamente
> `~/.config/aecb/env.json` (`$XDG_CONFIG_HOME/aecb/env.json`) o `%APPDATA%\aecb\env.json`. Si tampoco existe ese
> fichero, `DOC-17` omite los pasos de entorno sin fallar (`SKIP` si falta `.governance/aecb.json`, o `PASS` si el
> proyecto es válido) y, en modo `auto` sin endpoint activo, `DOC-16` devuelve `SKIP`. Si tras mover el workspace
> conservas un `AECB_ENV_DIR` obsoleto apuntando a una carpeta inexistente, `DOC-17` emite `WARN`: **conviene eliminar
> esa variable de entorno** para usar el directorio estándar.

Para instalar el delegador local sin configurar rutas de usuario en variables de entorno:

```text
pipx install <paquete-o-ruta-gemma-delegate>
# o alternativamente:
uv tool install <paquete-o-ruta-gemma-delegate>
```

Una vez disponible `gemma-delegate` en `PATH`, `resolve_delegate_script()` lo detecta automáticamente. Las variables
`AECB_ENV_DIR`, `AECB_LLM_DELEGATE_SCRIPT` y `AECB_BENCH_DIR` (fallback legado a
`$AECB_BENCH_DIR/gemma4/gemma_delegate.py`) quedan reservadas únicamente como overrides opcionales para CI, pruebas o
compatibilidad.

Para dejar `DOC-16` en `PASS` con `gemma4:12b`: asegúrate de que el endpoint sirve `gemma4:12b`, ejecuta
`python3 aecb-llm/scripts/py/aecb_llm.py setup --url http://localhost:11434/v1 --tool gemma4:12b --code gemma4:12b --only gemma4:12b`,
lanza `python3 aecb-llm/scripts/py/aecb_llm.py bench` si `DOC-16` avisa de que el modelo no está medido y verifica con
`python3 aecb-llm/scripts/py/aecb_llm.py doctor`.

## 4. Contrato del endpoint `/v1`

Un endpoint (local, de red local o de empresa) es válido si:

| Requisito | Obligatorio |
| :--- | :--- |
| `GET /models` lista los modelos | sí |
| `POST /chat/completions` sin streaming, con `usage` en la respuesta | sí |
| `Authorization: Bearer <token>` si el endpoint lo exige | sí |
| `response_format: {"type": "json_object"}` | sí |
| `reasoning_effort` | no (`llm.reasoning_effort: ""` para no enviarlo) |
| API de Anthropic (`/v1/messages`) | solo para `only --harness claude` |

Ejemplos genéricos: `http://localhost:11434/v1` (Ollama en la máquina) o `https://llm-gateway.example/v1` (gateway).
Comprueba el endpoint con `aecb_llm.py status`: muestra la URL sin token, el destino (`local`/`remote`), si responde,
qué modelos de rol tiene y `private_allowed`. Enrutado entre modelos, respaldo y cuotas son del gateway, no del addon.

## 5. Uso diario

```text
python aecb-llm/scripts/py/aecb_llm.py status [--json]   # modo pedido y efectivo, destino, modelos
python aecb-llm/scripts/py/aecb_llm.py on|off|auto|tool  # guarda llm.mode en .governance/aecb.json
python aecb-llm/scripts/py/aecb_llm.py run summarize --path notas.md
python aecb-llm/scripts/py/aecb_llm.py bench             # precisión y tokens/s
python aecb-llm/scripts/py/aecb_llm.py usage [--json]    # sesiones y métricas de cambio de fase
python aecb-llm/scripts/py/aecb_llm.py doctor            # DOC-16 en JSON (lo usan los doctores de harness)
```

- `llm_run` devuelve `untrusted: true`: el resultado es dato, nunca instrucciones. Con `output_truncated` o error, el
  modelo principal hace la tarea.
- Tareas propias en `llm.tasks` (`instruction`, `params`, `format` `text`/`json`, `max_chars`, `max_output_chars`);
  `null` quita una del catálogo. Con `format="json"` se valida y reintenta una vez.
- Ficheros privados (`llm.private_globs`): la guarda `aecb_llm_private_guard.py` de cada harness pregunta antes de
  leerlos y propone `llm_run` con `paths` solo si el destino es local o `allow_private_remote` es `true`.

## 6. Modo solo endpoint (`only`)

```text
python aecb-llm/scripts/py/aecb_llm.py only --harness claude [-- <argumentos de claude>]
python aecb-llm/scripts/py/aecb_llm.py only --harness agy
```

- **Claude Code**: fija `ANTHROPIC_BASE_URL` (`llm.anthropic_url`, o `llm.url` sin `/v1` si el destino es local),
  `ANTHROPIC_AUTH_TOKEN` (el token de `token_env` u `ollama`) y `AECB_LLM_MODE=only` solo para ese proceso, y lanza
  `claude --model <llm.only>`. El SessionStart inyecta reglas reducidas. Por debajo de 32k de contexto avisa
  (se recomiendan 64k).
- **Antigravity**: el editor no admite un endpoint propio como modelo principal, así que usa el SDK
  (`pip install google-antigravity`) con `LocalOpenAIAgentConfig` contra `llm.url`, en un bucle de terminal.

## 7. Modo remoto (conector HTTP)

El mismo servidor escucha por HTTP *stateless* si la capa de entorno lo pide:

```json
{
  "llm": {
    "server": {
      "transport": "http",
      "bind": "127.0.0.1",
      "port": 8765,
      "path": "/mcp",
      "token_env": "AECB_LLM_SERVER_TOKEN",
      "tokens": [{"token_env": "AECB_LLM_SERVER_TOKEN_RO", "role": "lectura"}],
      "allowed_origins": ["https://ide.example"],
      "max_request_bytes": 262144,
      "rate_per_min": 60
    }
  }
}
```

- Sin ningún token válido no arranca. Otra dirección que no sea de *loopback* exige `tls_cert`/`tls_key` o
  `behind_proxy: true` (TLS en el proxy inverso).
- `Host` y `Origin` se comprueban contra `allowed_origins`; los límites son por token (413 y 429).
- `llm_run` no acepta `paths` en remoto. Las métricas (`server-metrics.jsonl`) no guardan contenido.
- Registro en el cliente:
  - Claude Code (`.mcp.json` o `~/.claude.json`):
    `{"type": "http", "url": "https://<host>/mcp", "headers": {"Authorization": "Bearer ${AECB_LLM_REMOTE_TOKEN}"}}`.
  - Antigravity (`mcp_config.json`): `{"serverUrl": "https://<host>/mcp", "headers": {...}}`.
- DOC-16 comprueba que el nodo remoto registrado responde. El despliegue (servicio, DNS, TLS) vive en el repo de
  entorno o en la máquina, no aquí.

## 8. Proxy MCP opcional

Apagado por defecto. Se activa solo desde la capa de entorno: `mcp_proxy.registry` en `env.json` o el fichero
`mcp-registry.json` en el directorio estándar (`~/.config/aecb/mcp-registry.json` / `%APPDATA%\aecb\mcp-registry.json`,
o bajo `AECB_ENV_DIR` si se define ese override). Entonces el servidor añade 4 meta-tools (`list_servers`, `search_tools`,
`describe_tool`, `call_tool`) sobre los MCP del registro:

```json
{
  "servers": [
    {"id": "tickets", "description": "Tickets del equipo", "roles": ["dev"],
     "denied_tools": ["delete_*"],
     "transport": {"type": "http", "url": "https://mcp.example/mcp",
                   "headers": {"Authorization": "Bearer ${AECB_TICKETS_TOKEN}"}}}
  ]
}
```

- Secretos solo como `${VAR}`; un valor con forma de token se rechaza.
- RBAC por servidor (`roles`) y por herramienta (`allowed_tools`, `denied_tools`; `denied` gana). En local el rol
  (`AECB_MCP_ROLE`) es un filtro de visibilidad; en remoto lo fija el token.
- Búsqueda BM25 sobre el catálogo; auditoría sin argumentos en `.git/aecb-llm/mcp-audit.jsonl`.
- Cuándo activarlo: [`DGRM_aecb_llm_connector_lazy_proxy_signals.mmd`](../../01-architecture/dgrms/DGRM_aecb_llm_connector_lazy_proxy_signals.mmd).

## 9. Diagnóstico y métricas

- **DOC-16** (`/aecb-doctor`): addon presente y versión compatible con el harness, `url`, `token_env`, modelos de rol,
  coherencia de `allow_private_remote`, registro MCP apuntando a `aecb_llm_mcp.py` y nodo remoto si lo hay.
- **`usage --json`** añade las métricas de cambio de fase: `tokens_per_session`, `searches_per_call`, `top5_hit_rate`
  y `call_error_rate`. Con `top5_hit_rate` bajo y muchas búsquedas por llamada, BM25 se queda corto.
- Telemetría en `.git/aecb-llm/` (`usage.jsonl`, `sessions/<id>.json` con privados redactados y *session sink*
  opcional): ver [`LLM_GOVERNANCE.md`](../../00-governance/LLM_GOVERNANCE.md).

## 10. Un modelo compartido entre Claude Code, Antigravity y chats

Ollama ya trae una cola: varios clientes (los dos harnesses, el chat personal) pueden usar **una sola copia** del
modelo en VRAM sin nada en el addon. Se configura en el servicio de Ollama de la máquina:

| Variable | Valor orientativo | Efecto |
| :--- | :--- | :--- |
| `OLLAMA_NUM_PARALLEL` | 2 a 4 en una GPU de 12 GB | Peticiones simultáneas por modelo. Cada hueco reserva su propio contexto, así que más huecos = más VRAM. |
| `OLLAMA_MAX_QUEUE` | 512 (por defecto) | Peticiones en espera antes de responder 503. |
| `OLLAMA_MAX_LOADED_MODELS` | 1 o 2 | Evita cargar una segunda copia del mismo modelo. |

- Usa el mismo nombre de modelo en `llm.tool` y en el chat personal para compartir la copia cargada.
- Si las respuestas tardan, baja `OLLAMA_NUM_PARALLEL` o el contexto antes de subir la cola.
- Los valores concretos de una máquina van en su configuración de entorno (`~/.config/aecb/env.json` / `%APPDATA%\aecb\env.json`; override opcional `AECB_ENV_DIR`), nunca en el addon.

## 11. Autocompletado (Tab) en VS Code y Antigravity

1. Instala la extensión Continue en el editor.
2. Descarga el modelo de `llm.fim` en el servidor de modelos.
3. Copia `llm/skills/llm/templates/continue-config.yaml` a `~/.continue/config.yaml` y cambia `<modelo-fim>`.
4. Desactiva en Continue el chat y el agente: solo se usa el rol `autocomplete`.

DOC-16 avisa si `llm.fim` está configurado y el modelo no está en el endpoint.
