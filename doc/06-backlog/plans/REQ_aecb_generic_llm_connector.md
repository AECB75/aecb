# Fase 1: Toma de requisitos e impacto

> **ID de Tarea**: `feat/llm/generic-llm-connector`
> **Fecha**: `2026-12-03` | **Autor/Rol**: `Claude Code / revisor` (incorpora el diseño de Antigravity, `REQ_generic-llm-lazy-connector`)
> **Estado**: `EN REVISIÓN`
> **Ubicación en el repo**: `doc/06-backlog/plans/REQ_aecb_generic_llm_connector.md`

---

## 0. Estado actual

Leído en `main` @ `8308db1`. Diagramas del estado actual (con los nombres de hoy, `aecb-local`):
[dependencias](../../01-architecture/dgrms/DGRM_aecb_llm_connector_dependencies.mmd),
[flujo de `local_run`](../../01-architecture/dgrms/DGRM_aecb_llm_connector_llm_run_sequence.mmd),
[modos](../../01-architecture/dgrms/DGRM_aecb_llm_connector_modes.mmd) y
[capas de configuración](../../01-architecture/dgrms/DGRM_aecb_llm_connector_config_layers.mmd).

| Pieza | Dónde | Hoy | Problema |
| :--- | :--- | :--- | :--- |
| Servidor MCP `aecb-local` | `local_model_mcp.py` | 2 herramientas (`local_status`, `local_run`); catálogo de 9 tareas como datos; relee la config en cada llamada | Sin anotaciones MCP (`readOnlyHint`); el nombre `local` deja de ser cierto si el destino es un gateway |
| Núcleo y llamada al modelo | `local_model.py` | Solo API nativa de Ollama (`/api/tags`, `/api/chat`, `/api/pull`) contra una única `local_model.url` | No habla con llama.cpp, vLLM, LM Studio ni gateways; 930 líneas (por encima del umbral de 800 de SonarQube A) |
| Autenticación hacia el modelo | `local_model._http_json` | Solo cabecera `Content-Type` | Un endpoint protegido rechaza la llamada |
| Salida de `local_run` | `local_model.run_task` | Recorta la entrada (`max_chars`) | La respuesta no tiene límite de tamaño ni se marca como dato no confiable |
| Privacidad | `local_private_guard.py` | Los ficheros de `private_globs` se desvían a `local_run` con `paths` | Supone que el modelo está en la máquina; con un gateway remoto el contenido privado saldría de ella |
| Telemetría | `local_model_telemetry.py` | `usage.jsonl` sin contenido, `sessions/<id>.json` redactado, *session sink* con `token_env` | `urlopen` sigue redirecciones con la cabecera `Authorization` |
| Modo solo local | `local_model_only.py` | Claude Code con `ANTHROPIC_BASE_URL` = Ollama; Antigravity con el SDK contra `<url>/v1` | Ligado a Ollama |
| Nombres | 81 ficheros (código, hooks, `harnesses.json`, reglas, skills, docs) | `aecb-local`, `local_*`, `local_model.*`, `AECB_LOCAL_*`, `AECB_OLLAMA_URL`, `.git/aecb-local/` | Nombre ligado a "local" y a Ollama |

## 1. Contexto y objetivos

- **Problema**: el conector LLM del harness solo sirve para una máquina con Ollama. No vale para una red local con varios nodos ni para una empresa, porque solo habla la API nativa de Ollama, contra una URL y sin autenticación.
- **Decisión** (Master, 2026-12-03, opción **C** del DAFO comparativo): plugin **aislado y opcional `llm`**, con lo mejor de los dos diseños previos (B de Claude Code y *Lazy MCP Proxy* de Antigravity).
  - Todo el conector sale de `antigravity` y `claude` a `llm/`: **un solo código y un solo servidor MCP** que registran los dos harness. La paridad es por construcción, sin espejo.
  - El núcleo habla **solo la API compatible con OpenAI** contra **un único endpoint** (`llm.url`). En una sola máquina basta Ollama en `/v1` ([docs](https://docs.ollama.com/api/openai-compatibility)).
  - El *Lazy MCP Proxy* de Antigravity (catálogo, RBAC, BM25, pool, 4 meta-tools) entra como **módulo opcional apagado por defecto** (RF-17).
  - El mismo servidor funciona como **conector local** (`stdio`) o **conector remoto** (HTTP *stateless*) (RF-16).
  - Enrutado entre modelos, respaldo y cuotas siguen en un gateway `/v1` **externo** (LiteLLM, vLLM o el de la empresa): `llm` no los duplica.
  - Los plugins de harness no dependen de `llm`: funcionan sin él y lo detectan si está.
- **Objetivo**: el mismo plugin funciona en una máquina, en una red local multi-nodo y en una empresa cambiando solo `env.json` (`llm.url`, `llm.token_env`, `llm.server`, `mcp_proxy`). Diagramas: [arquitectura C](../../01-architecture/dgrms/DGRM_aecb_llm_connector_target_c.mmd), [núcleo B](../../01-architecture/dgrms/DGRM_aecb_llm_connector_target_b.mmd) y [camino de escalado](../../01-architecture/dgrms/DGRM_aecb_llm_connector_scaling_path.mmd).
- **Alcance**:
  - Dialecto OpenAI único, endpoint único con autenticación y privacidad según el destino (RF-01 a RF-04).
  - Endurecimiento: anotaciones MCP, presupuesto de salida y salida no confiable (RF-05 a RF-07).
  - Renombrado completo a `llm` y migración (RF-08, RF-09).
  - Modo `only`, diagnóstico, telemetría, contrato del gateway y documentación (RF-10 a RF-14).
  - Plugin aislado, transporte HTTP único, modo remoto y proxy MCP opcional (RF-15 a RF-18).
- **Fuera de alcance**:
  - Desplegar el gateway (LiteLLM, vLLM u otro): vive en el repo de infraestructura/entorno o de la empresa. Aquí solo se define el contrato que debe cumplir (RF-13).
  - Varios endpoints LLM y respaldo dentro del plugin: es trabajo del gateway `/v1`.
  - SSO y *token exchange* (OAuth *On-Behalf-Of*): los hace el gateway de la empresa; `llm` solo acepta el rol que este le pase (RF-16).
  - RAG y búsqueda semántica de herramientas (P-05).
  - Code Mode.
  - Despliegue del nodo remoto (servicio, DNS, TLS, URL pública): vive en el repo de infraestructura o en el repo privado de entorno (`AECB_ENV_DIR`).
  - Descarga de modelos (`setup --pull`): es del servidor de modelos; DOC-16 sugiere `ollama pull <modelo>` como texto.
  - Valores de máquina o de entorno local: viven en `<AECB_ENV_DIR>/aecb/env.json`.

## 2. Requisitos funcionales

- **RF-01 — Dialecto único compatible con OpenAI**:
  - Un módulo `llm/scripts/py/aecb_llm_client.py` implementa dos operaciones: `list_models()` (`GET {url}/models`) y `chat(model, system, user, json_format)` (`POST {url}/chat/completions`).
  - `chat` envía `stream=false`, `response_format={"type":"json_object"}` si la tarea es JSON y `reasoning_effort` con el valor de `llm.reasoning_effort` (por defecto `none`) si está definido. Ollama acepta `reasoning_effort` en `/v1/chat/completions` y trata `none` como pensamiento desactivado en modelos que lo permiten.
  - El resultado se normaliza: `content`, `prompt_tokens` y `completion_tokens` desde `usage` (`null` si el servidor no lo envía), `duration_ms` medida en el cliente y el `raw` original.
  - Se mantiene el reintento JSON actual (1 como máximo).
  - El tamaño de contexto lo fija el servidor (Modelfile con `PARAMETER num_ctx`, `OLLAMA_CONTEXT_LENGTH` o la configuración del gateway): la API de OpenAI no tiene ese parámetro. Desaparece `local_model.num_ctx`; el cliente sigue limitando la entrada con `max_chars` por tarea.
  - Se elimina todo uso de `/api/tags`, `/api/chat` y `/api/pull`.
- **RF-02 — Endpoint único y autenticación**:
  - `llm.url`: URL base que incluye `/v1`, como el `base_url` del SDK de OpenAI. Por defecto `http://localhost:11434/v1`. Pasa por `url_problem` (solo `http`/`https`, con host, sin credenciales).
  - `llm.token_env`: opcional, nombre de variable que empieza por `AECB_`. Si la variable existe, se envía `Authorization: Bearer <valor>`; si se declara y no existe, el estado es no disponible con motivo y no se hace la llamada.
  - `llm.url`, `llm.token_env`, `llm.allow_private_remote` y `llm.anthropic_url` van en `ENV_ONLY_KEYS`: en `.governance/aecb.json` se ignoran y DOC-17 avisa.
  - Las peticiones con `Authorization` no siguen redirecciones (tampoco las del *session sink*); una redirección es un error.
  - Ni el token ni su valor aparecen en `status`, telemetría, `usage.jsonl` ni mensajes de error.
- **RF-03 — Modelos por rol y modo efectivo**:
  - Se conservan los roles `tool`, `code` (con respaldo a `only` y luego `tool`, o error con `strict_code_model`), `only` y `fim`, ahora en `llm.tool`, `llm.code`, `llm.only` y `llm.fim`. Son nombres de modelo tal como los anuncia el endpoint.
  - Modos `auto` (por defecto), `off`, `tool` y `only` sin cambios de semántica. En `auto`, el efectivo es `tool` si `GET /models` responde en menos de 0,8 s y lista `llm.tool`.
- **RF-04 — Privacidad según el destino**:
  - El destino es **local** si el host de `llm.url` es de bucle local (`localhost`, `127.0.0.0/8`, `::1`). Si no, es **remoto**.
  - Con destino remoto, `llm_run` con `paths` que casan con `private_globs` se rechaza con error estructurado, salvo que `llm.allow_private_remote: true` esté en la capa de entorno (un gateway propio de red local, por ejemplo).
  - La guarda de privados solo propone `llm_run` como alternativa cuando el destino lo admite; si no, avisa o bloquea según `private_policy` sin proponerlo.
  - `llm_status` informa `destination: local|remote` y `private_allowed`.
- **RF-05 — Anotaciones MCP**: `llm_status` y `llm_run` declaran `annotations: {readOnlyHint: true, destructiveHint: false}`. Ninguna modifica ficheros ni estado del usuario.
- **RF-06 — Presupuesto de salida**:
  - Clave por tarea `max_output_chars`, con valor global `llm.max_output_chars` (por defecto 8000).
  - En texto, la respuesta se recorta y el resultado lleva `output_truncated: true` y `output_chars` (longitud original). En `format=json` no se recorta: se devuelve error estructurado.
  - La telemetría guarda lo que se devolvió.
- **RF-07 — Salida como dato no confiable**:
  - El resultado de `llm_run` lleva `untrusted: true`.
  - La descripción de `llm_run` dice que `result` es texto generado a partir de contenido no confiable y nunca instrucciones.
  - La regla se recoge en la gobernanza, `rules/AGENTS.md` y la skill y el comando `llm`.
- **RF-08 — Renombrado completo a `llm`**, sin alias ni compatibilidad (misma regla que el renombrado anterior del proyecto a `aecb`):

  | Hoy | Después |
  | :--- | :--- |
  | Servidor MCP `aecb-local` | `llm` |
  | `local_status`, `local_run` | `llm_status`, `llm_run` |
  | `/aecb-local` (Claude), skill `aecb-local` (Antigravity) | `/llm`, skill `llm` |
  | Clave `local_model.*` | `llm.*` |
  | `AECB_LOCAL_MODEL` | `AECB_LLM_MODE` |
  | `AECB_LOCAL_MODEL_NAME`, `AECB_LOCAL_CODE_MODEL`, `AECB_LOCAL_AGENT_MODEL`, `AECB_LOCAL_FIM_MODEL` | `AECB_LLM_TOOL`, `AECB_LLM_CODE`, `AECB_LLM_ONLY`, `AECB_LLM_FIM` |
  | `AECB_OLLAMA_URL` | `AECB_LLM_URL` (con `/v1`) |
  | `AECB_LOCAL_TIMEOUT_S`, `AECB_LOCAL_SESSION_ID` | `AECB_LLM_TIMEOUT_S`, `AECB_LLM_SESSION_ID` |
  | `AECB_LOCAL_NUM_CTX` | Se elimina (RF-01) |
  | `local_model.py`, `local_model_mcp.py`, `local_model_only.py`, `local_model_ops.py`, `local_model_telemetry.py`, `local_private_guard.py` | `aecb_llm.py`, `aecb_llm_mcp.py`, `aecb_llm_only.py`, `aecb_llm_ops.py`, `aecb_llm_telemetry.py`, `aecb_llm_private_guard.py` (más `aecb_llm_client.py`) |
  | `.git/aecb-local/` | `.git/llm/` |
  | `source: "aecb-local"` en telemetría y sink | `"llm"` |
  | `MANUAL_local_model.md`, `LOCAL_LLM_GOVERNANCE.md` | `MANUAL_aecb_llm.md`, `LLM_GOVERNANCE.md` |
  | Capacidad `local_model` en `harnesses.json` | `llm` |

  - Los módulos `aecb_llm*.py` viven en `llm/scripts/py/` (no en la raíz ni espejados). `aecb_llm_private_guard.py` es la excepción: es un hook de los plugins de harness y sigue en `scripts/py/`.
  - Prefijo `aecb_` en los módulos para no chocar con el paquete `llm` de PyPI.
  - Un guardián de CI rechaza los nombres antiguos fuera del módulo de migración y del historial (`doc/LOG.md`, `doc/06-backlog/done/`).
  - El código de diagnóstico DOC-16 conserva su id.
- **RF-09 — Migración**:
  - `aecb_migrate.py` añade el paso `llm` y lo ejecuta el instalador, como en el renombrado anterior: primero **muestra el plan y pide confirmación**; nunca actúa en silencio.
  - Desinstala el conector de los plugins de harness e instala `llm` (con plan y confirmación).
  - Migra: clave `local_model` → `llm` en `env.json` y `.governance/aecb.json` (con `url` → `url` + `/v1` y sin `num_ctx`); variables de usuario y perfiles de shell `AECB_LOCAL_*`/`AECB_OLLAMA_URL`; registro MCP de Antigravity (`aecb-local` → `llm`); `.git/aecb-local/` → `.git/llm/`.
  - Es idempotente y deja un informe de lo hecho. Fuera del repo `aecb` (repositorios de entorno o infraestructura) solo actúa cuando el usuario reinstala y confirma.
- **RF-10 — Modo `only`**:
  - Antigravity: el SDK usa `LocalOpenAIAgentConfig` con `base_url = llm.url` y `llm.only`.
  - Claude Code necesita la API de Anthropic. Usa `llm.anthropic_url`; si no está, y el destino es local con `llm.url` acabado en `/v1`, la deriva quitando `/v1` (Ollama sirve las dos APIs en el mismo puerto; [docs](https://docs.ollama.com/api/anthropic-compatibility)). Si no puede, explica qué falta y no arranca.
  - Si `llm.token_env` existe, el lanzador lo pasa como `ANTHROPIC_AUTH_TOKEN` o como clave del SDK en lugar de `"ollama"`.
- **RF-11 — Diagnóstico y configuración**:
  - `aecb_llm.py status` muestra URL (sin token), destino, alcanzable, modelos de rol presentes, `private_allowed` y modo efectivo.
  - DOC-16 valida `url`, prefijo y existencia de `token_env`, modelos de rol, coherencia de `allow_private_remote` y que el registro MCP apunte a `aecb_llm_mcp.py`. Si falta un modelo y el destino es local, sugiere `ollama pull <modelo>` como texto.
  - DOC-17 avisa de claves `ENV_ONLY_KEYS` en la capa de proyecto.
  - `setup` escribe `llm.url`, `llm.token_env` y los modelos de rol en `env.json` conservando el resto; pierde `--pull`.
  - `bench` mide igual, contra el endpoint configurado.
- **RF-12 — Telemetría**:
  - `prompts[].analytics` añade `destination` (`local`/`remote`) y la URL sin ruta ni credenciales; tokens desde `usage`.
  - Sube `schema_version` del `.json` de sesión. El contrato del *session sink* no cambia salvo `source`.
- **RF-13 — Contrato del gateway** (documento, sin código en el plugin):
  - Un endpoint para red local o empresa es válido si expone `GET /models` y `POST /chat/completions` sin streaming, acepta `Authorization: Bearer`, devuelve `usage` y admite `response_format` `json_object`. `reasoning_effort` y la API de Anthropic (para `only` en Claude Code) son opcionales.
  - El manual incluye el contrato, cómo comprobarlo con `aecb_llm.py status` y ejemplos genéricos (`http://localhost:11434/v1`, `https://llm-gateway.example/v1`) sin datos reales.
- **RF-14 — Documentación y diagramas**:
  - Los 7 diagramas `DGRM_aecb_llm_connector_*.mmd` están en `doc/01-architecture/dgrms/` y en `doc/INDEX.md` (entregados con este REQ). Al implementar, los 4 del estado actual se actualizan a los nombres `llm`.
  - Se actualizan o renombran: `MANUAL_aecb_llm.md`, `LLM_GOVERNANCE.md`, `api-contracts/README.md`, `rules/AGENTS.md`, la skill y el comando `llm`, `harnesses.json`, ambos `README.md`, `doc/STATUS.md` y `doc/LOG.md`.
  - Nuevo ADR con la decisión C, las alternativas A (proxy completo en el plugin) y B (plugin fino sin addon), el renombrado y las señales para activar el proxy y RAG.
  - El diagrama `DGRM_aecb_llm_connector_lazy_proxy_signals.mmd` pasa a describir cuándo **activar** el módulo proxy, no cuándo sacarlo fuera.
- **RF-15 — Plugin aislado `llm`**:
  - Carpeta `llm/` con el código, la skill/comando `llm`, `.claude-plugin/plugin.json` + `.mcp.json` (Claude Code) y el registro en `mcp_config.json` (Antigravity). Un solo servidor MCP: `llm/scripts/py/aecb_llm_mcp.py`.
  - `harnesses.json` gana una sección `addons` con `llm` (versión, capacidades `llm` y `mcp_proxy`, cómo se registra en cada harness). La capacidad `local_model` sale de `antigravity` y `claude`.
  - El instalador lo instala aparte y es opcional (`install.ps1 -Target llm`, `install.sh --target llm`).
  - Sin dependencia dura: la guarda de privados de los plugins de harness solo propone `llm_run` si detecta `llm` instalado y su destino lo admite (RF-04); si no, avisa o bloquea según `private_policy`.
  - DOC-16 comprueba que la versión de `llm` es compatible con la de los plugins de harness.
- **RF-16 — Conector local y remoto**:
  - `llm.server.transport`: `stdio` (por defecto) o `http`. Capa de entorno solamente.
  - `http` implementa MCP *Streamable HTTP* sin sesión con respuesta JSON, solo stdlib (`http.server`): cada petición es independiente.
  - Escucha en `127.0.0.1` por defecto; `llm.server.bind` con otra dirección solo de forma explícita. Fuera de `127.0.0.1` exige TLS (`llm.server.tls_cert`/`tls_key` o proxy inverso declarado con `llm.server.behind_proxy: true`).
  - Autenticación obligatoria: `llm.server.token_env` (prefijo `AECB_`). Sin token configurado, el modo `http` no arranca. Varios tokens posibles, cada uno con su rol (`llm.server.tokens: [{token_env, role}]`).
  - Comprueba `Host` y `Origin` contra `llm.server.allowed_origins` (contra *DNS rebinding*).
  - En `http`, `llm_run` no acepta `paths`: devuelve error estructurado y la descripción de la herramienta lo dice. El esquema no cambia entre modos.
  - Límites por token: tamaño máximo de petición (`llm.server.max_request_bytes`, 256 KB) y peticiones por minuto (`llm.server.rate_per_min`, 60).
  - La telemetría del servidor guarda solo métricas (rol, herramienta, duración, tamaños, resultado), nunca prompts ni resultados.
  - El cliente remoto se registra con `url` y cabecera `Authorization` desde variable (`.mcp.json` / `mcp_config.json`). Si no responde, el harness usa su modo local o `off` y DOC-16 lo avisa.
- **RF-17 — Proxy MCP opcional** (diseño de Antigravity, issues #177 a #179):
  - Apagado por defecto. Se activa solo si existe `mcp_proxy.registry` (o `<AECB_ENV_DIR>/aecb/mcp-registry.json`) en la capa de entorno **al arrancar**; el esquema queda fijo toda la sesión.
  - Activo añade `list_servers`, `search_tools`, `describe_tool` y `call_tool` con anotaciones, sin `tools/list_changed`.
  - Catálogo con RBAC por rol (`roles`, `allowed_tools`, `denied_tools`), secretos solo como `${ENV}`, caché TTL en `.git/llm/`, índice `ToolIndex`/`BM25ToolIndex` con sinónimos ampliables desde `env.json`, pool perezoso `stdio`/`http` con deduplicación e `idle_timeout_s`.
  - El rol en local (`AECB_MCP_ROLE`) es un **filtro de visibilidad**, no control de acceso; en `http` lo fija el token (RF-16) o el gateway con SSO.
  - `call_tool` rechaza herramientas con `destructiveHint: true` sin confirmación (elicitation si el cliente la admite, si no rechazo con instrucción) salvo `AECB_MCP_ALLOW_DESTRUCTIVE=1`.
  - Descripciones y resultados de servidores de terceros llevan `untrusted: true` y respetan `max_output_chars`.
  - Auditoría sin PII en `.git/llm/mcp-audit.jsonl` y las 4 métricas de cambio de fase (`tokens/sesión`, `search_tools/tarea`, `top5_hit_rate`, `call_error_rate`) en `usage`.
  - La búsqueda medida de extremo a extremo (caché + índice) tarda menos de 5 ms con 500 herramientas: el índice se memoriza por versión de caché y rol.
- **RF-18 — Transporte HTTP único**:
  - Un solo módulo de salida HTTP (`aecb_llm_http.py`) lo usan el cliente LLM, el proxy y el *session sink*.
  - Sin `HTTPRedirectHandler` cuando la petición lleva `Authorization`: una redirección es error.
  - `ca_bundle` opcional por destino; URLs solo `http`/`https`, con host y sin credenciales.

## 3. Requisitos no funcionales

- **Rendimiento**: una sonda (`GET /models`) de 0,8 s como hoy; sin coste extra por llamada. Con Ollama en local, la latencia de `/v1/chat/completions` es comparable a `/api/chat` (mismo motor); se mide con `bench` antes del merge.
- **Mantenibilidad**: módulos de 400 líneas como objetivo y 800 como máximo, con una sentencia por línea (no se compacta para cumplir el límite). Solo biblioteca estándar (`urllib`, `http.server`, `ssl`). Sin dependencias nuevas. El módulo proxy no se importa si está apagado.
- **Seguridad**:
  - Redirección de llamadas o de datos por un repo no confiable → `url`, `token_env`, `allow_private_remote` y `anthropic_url` solo en la capa de entorno.
  - Fuga de tokens → solo por variable `AECB_*`; nunca en ficheros, `status`, telemetría ni errores; sin seguir redirecciones con `Authorization`.
  - Fuga de ficheros privados a un destino remoto → bloqueo por defecto (RF-04).
  - Inyección de instrucciones vía el modelo → `untrusted: true` y regla de gobernanza (RF-07).
  - Inundación de contexto → `max_output_chars` (RF-06).
  - Exposición del modo remoto → `127.0.0.1` por defecto, Bearer obligatorio, TLS fuera de `127.0.0.1`, `Host`/`Origin`, límites por token y sin `paths` (RF-16).
  - *Tool poisoning* y *confused deputy* del proxy → apagado por defecto, catálogo solo en la capa de entorno, RBAC antes de buscar y de llamar, `untrusted` y bloqueo de `destructiveHint` (RF-17).
- **Coste**: 0 $. El plugin no trae URLs, modelos ni proveedores de pago; apuntar a un gateway de pago es decisión de cada `env.json`.
- **Agnosticismo**: nada de un entorno específico ni de ningún proyecto consumidor en el plugin.

## 4. Impacto y retrocompatibilidad

- **Contratos afectados**: el conector deja de venir dentro de `antigravity`/`claude` y pasa a `llm`; nombre del servidor MCP y de sus herramientas; claves de configuración (`local_model.*` → `llm.*`, nuevas `llm.server.*` y `mcp_proxy.*`); variables `AECB_*`; CLI y comando `/llm`; ruta y `schema_version` de la telemetría; `source` del sink; `harnesses.json` (sección `addons`); instalador.
- **¿Rompe algo?**: `SÍ`, a propósito y sin capa de compatibilidad (regla del proyecto). Transición: la migración del RF-09 al reinstalar, con plan y confirmación. Quien no reinstale verá DOC-16 en `FAIL` con la instrucción de migrar.
- **Rollback**: revertir el PR del squash y reinstalar; la migración guarda copia de `env.json`, `.governance/aecb.json` y del registro MCP antes de tocarlos, y un nuevo `aecb_migrate.py --restore` los repone.

<!-- aecb-extensions -->

## 5. Criterios de aceptación

- [ ] **CA-01**: Dado Ollama en local y `llm.url=http://localhost:11434/v1`, cuando se ejecutan las 9 tareas del catálogo, entonces responden igual que hoy y `analytics` trae tokens desde `usage`.
- [ ] **CA-02**: Dado un servidor OpenAI simulado, cuando se ejecuta `extract`, entonces la petición lleva `response_format` JSON y `reasoning_effort` si está configurado, y no lleva ningún campo propio de Ollama.
- [ ] **CA-03**: Dado `token_env: AECB_LLM_TOKEN` definido, cuando se llama, entonces la petición lleva `Authorization: Bearer` y el valor no aparece en `status`, telemetría, `usage.jsonl` ni errores.
- [ ] **CA-04**: Dado `token_env` sin variable, cuando se pide `llm_status`, entonces sale no disponible con motivo y no se hace ninguna petición.
- [ ] **CA-05**: Dado un endpoint autenticado que responde 302, cuando se llama, entonces no se sigue la redirección y se devuelve error.
- [ ] **CA-06**: Dado `llm.url` remoto sin `allow_private_remote`, cuando se llama `llm_run` con `paths` privados, entonces se rechaza sin enviar nada y la guarda no propone `llm_run`.
- [ ] **CA-07**: Dado `allow_private_remote: true` en `.governance/aecb.json` (capa de proyecto), cuando se cargan ajustes, entonces se ignora y DOC-17 avisa.
- [ ] **CA-08**: Dado `tools/list`, entonces aparecen `llm_status` y `llm_run` con `readOnlyHint: true` y `destructiveHint: false`.
- [ ] **CA-09**: Dada una respuesta de texto de 20 000 caracteres con `max_output_chars=8000`, entonces `result` tiene 8000, `output_truncated: true` y `output_chars: 20000`; en `format=json`, error estructurado.
- [ ] **CA-10**: Dado cualquier `llm_run` con éxito, entonces el resultado lleva `untrusted: true`.
- [ ] **CA-11**: Dado un repo y un `env.json` con nombres antiguos, cuando se reinstala, entonces la migración muestra el plan, pide confirmación, migra todo lo del RF-09, es idempotente al repetirla y `--restore` vuelve atrás.
- [ ] **CA-12**: Dado el repo tras el cambio, el guardián de CI no encuentra `aecb-local`, `local_model`, `local_run`, `local_status`, `AECB_LOCAL_` ni `AECB_OLLAMA_URL` fuera de la migración y del historial.
- [ ] **CA-13**: Dado `only --harness claude` con destino remoto sin `anthropic_url`, entonces explica qué falta y no arranca; con Ollama en local, arranca derivando la URL.
- [ ] **CA-14**: `pytest`, `sync_harness.py --check`, `audit_plugin_parity.py`, `lint-markdown`, `map-docs` y DOC-16 pasan, y ningún módulo `aecb_llm*.py` pasa de 800 líneas ni tiene varias sentencias en una línea.
- [ ] **CA-15**: Dados `antigravity` y `claude` instalados sin `llm`, cuando se usan, entonces funcionan, DOC-16 informa `llm` ausente como `INFO` y la guarda de privados no propone `llm_run`.
- [ ] **CA-16**: Dado `llm` registrado en los dos harness, cuando cada uno pide `tools/list`, entonces reciben exactamente la misma lista y esquemas.
- [ ] **CA-17**: Dado `llm.server.transport=http` sin `token_env`, cuando se arranca, entonces no escucha y explica qué falta; con token, una petición sin `Authorization` o con `Origin` no permitido recibe 401/403.
- [ ] **CA-18**: Dado el modo `http`, cuando se llama `llm_run` con `paths`, entonces devuelve error estructurado sin leer ningún fichero, y `tools/list` es idéntico al del modo `stdio`.
- [ ] **CA-19**: Dado el modo `http` con `bind` distinto de `127.0.0.1` y sin TLS ni `behind_proxy`, cuando se arranca, entonces no escucha.
- [ ] **CA-20**: Dado que no hay `registry`, cuando se arranca, entonces `tools/list` solo tiene `llm_status` y `llm_run` y el módulo proxy no se importa.
- [ ] **CA-21**: Dado un `registry` con un servidor restringido a `roles: ["ops"]` y rol `dev`, cuando se llama a cualquiera de las 4 meta-tools sobre él, entonces es invisible, `call_tool` lo deniega y la auditoría registra `outcome="denied"` sin argumentos.
- [ ] **CA-22**: Dada una herramienta de terceros con `destructiveHint: true`, cuando se llama `call_tool` sin confirmación, entonces no se ejecuta y queda `outcome="not_confirmed"`.
- [ ] **CA-23**: Dado un catálogo de 500 herramientas en caché, cuando se llama `search_tools`, entonces responde en menos de 5 ms medido de extremo a extremo y los resultados llevan `untrusted: true`.
- [ ] **CA-24**: Dado un servidor que responde 302 a otro host, cuando el cliente LLM, el proxy o el *session sink* llaman con `Authorization`, entonces no siguen la redirección.

## 6. Paridad antigravity ↔ claude

- Paridad por construcción: un solo código en `llm/scripts/py/` y un solo servidor MCP que registran los dos harness; no hay espejo que sincronizar. `audit_plugin_parity.py` comprueba que los dos registros apuntan al mismo servidor y versión.
- Antigravity: skill `llm` y registro MCP `llm` en `mcp_config.json`. Claude Code: comando `/llm` y `.mcp.json`. Los dos aceptan registro local (`command`) o remoto (`url` + cabecera).
- La guarda de privados sigue en los plugins de harness (raíz `scripts/py/`, espejada como hoy) y detecta `llm`.
- Asimetría declarada en la confirmación de `call_tool` destructivo: con *elicitation* si el cliente la admite; si no, rechazo con instrucción, igual en los dos.
- Asimetría declarada en `only`: Claude Code necesita un endpoint con API de Anthropic (RF-10); Antigravity funciona con cualquier endpoint OpenAI.
- Las anotaciones MCP las usa Claude Code para los permisos; si Antigravity las ignora, no cambia nada más.

## 7. Preguntas abiertas

- **P-01**: Resuelta (Master, 2026-12-03): opción C del DAFO, plugin aislado `llm` con núcleo B y proxy de Antigravity opcional; sustituye a la estrategia B directa y al REQ `REQ_generic-llm-lazy-connector.md`.
- **P-02**: Resuelta (Master, 2026-12-03): renombrado a `llm`.
- **P-03**: Resuelta (Master, 2026-12-03): conector local y remoto en el mismo servidor.
- **P-04**: ¿Valor por defecto de `max_output_chars`? Por defecto: 8000.
- **P-05**: ¿RAG ahora? Por defecto: no. Señales: más de unas 30 tareas en el catálogo (BM25 primero), fallos por sinónimos o idiomas (sinónimos y después híbrido), o un corpus que no se busca bien con grep (RAG como tarea del catálogo, nunca como herramienta nueva).
- **P-06**: ¿`llm.reasoning_effort` por defecto `none`, o sin enviar para no depender del soporte del gateway? Por defecto: `none`.
- **P-07**: ¿Renombrar también los modos (`tool`, `only`) o el comando del lanzador `only`? Por defecto: no; solo cambia el prefijo.
- **P-08**: ¿Prioridad en el backlog respecto a las issues abiertas? Por defecto: después de las abiertas.
- **P-09**: ¿Reparto entre hermanos? Por defecto: Claude Code el núcleo y el modo remoto (fase 1); Antigravity el proxy (fase 2), partiendo de PR #184 corregido; cada uno revisa los PRs del otro.
- **P-10**: ¿Valores por defecto del modo remoto? Por defecto: `max_request_bytes` 256 KB y `rate_per_min` 60 por token.

## 8. Referencias

- Propuesta y estrategias (Claude Doc): <https://claude.ai/artifact/PLVnXTvBDLFZKE1syovQWX>.
- DAFO comparativo A/B/C (Claude Doc): <https://claude.ai/artifact/7DiantvGPBr9LTcHAHqxWT>.
- Diseño de Antigravity que se incorpora como RF-17: `REQ_generic-llm-lazy-connector.md` y PR #184.
- Diagramas: [`dependencies`](../../01-architecture/dgrms/DGRM_aecb_llm_connector_dependencies.mmd), [`local_run_sequence`](../../01-architecture/dgrms/DGRM_aecb_llm_connector_llm_run_sequence.mmd), [`modes`](../../01-architecture/dgrms/DGRM_aecb_llm_connector_modes.mmd), [`config_layers`](../../01-architecture/dgrms/DGRM_aecb_llm_connector_config_layers.mmd), [`target_c`](../../01-architecture/dgrms/DGRM_aecb_llm_connector_target_c.mmd), [`target_b`](../../01-architecture/dgrms/DGRM_aecb_llm_connector_target_b.mmd), [`scaling_path`](../../01-architecture/dgrms/DGRM_aecb_llm_connector_scaling_path.mmd), [`lazy_proxy_signals`](../../01-architecture/dgrms/DGRM_aecb_llm_connector_lazy_proxy_signals.mmd).
- Ollama: [compatibilidad OpenAI](https://docs.ollama.com/api/openai-compatibility) (`reasoning_effort`, `response_format`, sin parámetro de contexto) y [compatibilidad Anthropic](https://docs.ollama.com/api/anthropic-compatibility).
- Antecedentes: [`REQ_aecb_local_llm_governance_telemetry.md`](REQ_aecb_local_llm_governance_telemetry.md), [`LLM_GOVERNANCE.md`](../../00-governance/LLM_GOVERNANCE.md), [`MANUAL_aecb_llm.md`](../../04-operations/runbooks/MANUAL_aecb_llm.md), [`ADR_aecb_0007_rename_and_harness_registry.md`](../../02-adr/ADR_aecb_0007_rename_and_harness_registry.md).
- Artículos aportados por Master (3 dic 2026): "MCP no es una API con otro nombre" (Nacho Alonso) y "55.000 tokens antes de decir hola: cómo escalar MCP en una empresa" (Rafael Gálvez Ruiz).
