# Gobernanza y Uso del Conector LLM (`LLM_GOVERNANCE.md`)

> **Versión**: `2.0.0` | **Ámbito**: addon opcional `llm`, registrado por `antigravity` (Antigravity) y `claude` (Claude Code)
> **Motores**: [`aecb_llm.py`](../../aecb-llm/scripts/py/aecb_llm.py), [`aecb_llm_mcp.py`](../../aecb-llm/scripts/py/aecb_llm_mcp.py), [`aecb_llm_telemetry.py`](../../aecb-llm/scripts/py/aecb_llm_telemetry.py), [`aecb_llm_private_guard.py`](../../scripts/py/aecb_llm_private_guard.py)
> **Decisión**: [ADR-0008](../02-adr/ADR_aecb_0008_aecb_llm_connector.md) | **Manual**: [`MANUAL_aecb_llm.md`](../04-operations/runbooks/MANUAL_aecb_llm.md)
> **Diagrama**: [`DGRM_aecb_local_llm_telemetry_flow.mmd`](../01-architecture/dgrms/DGRM_aecb_local_llm_telemetry_flow.mmd)

---

## 1. Principios e invariantes

1. **Agnóstico (`consumer_refs`)**: el addon no incluye nombres de modelo, URLs de máquina ni referencias a proyectos
   consumidores. Todo entra por las 3 capas de `aecb_config` (`AECB_*` > `.governance/aecb.json` > `~/.config/aecb/env.json` / `%APPDATA%\aecb\env.json`, override opcional `AECB_ENV_DIR`).
2. **Opcional y aislado**: los plugins de harness no importan `llm`. Lo localizan con
   [`aecb_llm_locate.py`](../../scripts/py/aecb_llm_locate.py) y lo ejecutan como proceso aparte; sin él siguen funcionando.
3. **Un dialecto, un endpoint**: solo API compatible con OpenAI contra `llm.url`. Enrutado, respaldo y cuotas son del
   gateway `/v1` externo.
4. **Presupuesto `$0` por defecto**: el endpoint por defecto es local; nada de pago sin `budget > 0`.
5. **Cero secretos en configuración**: los tokens se nombran por variable (`token_env`, `${VAR}` en el registry), nunca
   por valor. Los nombres válidos empiezan por `AECB_`.
6. **Claves solo de entorno**: `llm.url`, `token_env`, `ca_bundle`, `allow_private_remote`, `anthropic_url`,
   `session_sink`, `log_redact_private`, `llm.server` y `mcp_proxy` se ignoran en la capa de proyecto (DOC-17 avisa).
7. **Paridad por construcción**: un solo código y un solo servidor MCP para los dos harnesses.

---

## 2. Modos y herramientas MCP

| Modo (`llm.mode`) | `llm_status` | `llm_run` | Comportamiento |
| :--- | :--- | :--- | :--- |
| `auto` (defecto) | Expuesto | Solo si el endpoint responde y sirve `llm.tool` | Sin endpoint, `effective=off` |
| `off` | Oculto (`tools: []`) | Oculto y rechazado | Cero tokens en reposo |
| `tool` | Expuesto | Expuesto | DOC-16 falla si el endpoint no responde |
| `only` | Expuesto | Según `llm.tool` | Sesión sin modelo en la nube (`only --harness claude\|agy`) |

- Las herramientas llevan anotaciones MCP (`readOnlyHint`). El resultado de `llm_run` lleva `untrusted: true` y un
  presupuesto de salida (`max_output_chars`, `output_truncated`).
- `root` y `roots/list` resuelven `.governance/aecb.json` del repo activo dentro de las raíces autorizadas.
- Con un registry en la capa de entorno aparecen además las 4 meta-tools del proxy (sección 6).

---

## 3. Qué va al modelo del endpoint

1. **Sí**: tareas declarativas de texto (`classify`, `summarize`, `extract`, `translate`, `complete` y las de
   `llm.tasks`) con `model_role="tool"`, y borradores de código (`code_gen`, `code_refactor`, `code_test`,
   `code_prompt`) con `model_role="code"` (respaldo `code → only → tool` salvo `strict_code_model`). Nunca escriben en
   disco ni ejecutan comandos.
2. **No**: diseño, planificación multiarchivo, depuración profunda, revisión de seguridad o de código y decisiones de
   ciclo de vida. Se quedan en el modelo principal (Claude / Gemini).
3. **Fallback**: con error o `output_truncated` insuficiente, el modelo principal hace la tarea o la divide.
   `format="json"` valida y reintenta una vez.

---

## 4. Privacidad según el destino

- `llm.url` define el destino: `local` (loopback) o `remote`. Los ficheros de `llm.private_globs` solo se envían con
  `paths` si el destino es local o `llm.allow_private_remote=true` (capa de entorno). Si no, se rechazan sin enviar nada.
- La guarda de cada harness pregunta antes de leer un privado (`ask` / `force_ask`) o lo bloquea con
  `private_policy="block"`, y adapta el consejo al destino. Funciona sin el addon y sin red.
- `private_globs` se une entre capas y `private_policy` toma la más estricta: el repo solo puede endurecer.
- En modo remoto (HTTP) `llm_run` no acepta `paths`.
- La detección en comandos de shell es heurística: defensa en profundidad, no una frontera.

---

## 5. Telemetría

- `.git/aecb-llm/usage.jsonl` (sin contenido) y `sessions/<session_id>.json` (bajo lock, rotado por
  `session_log_max_files` y `session_log_max_prompts`). Con `log_redact_private=true` los privados se guardan como
  `[REDACTED: private_glob]`.
- `analytics` incluye `destination` y la URL sin ruta ni credenciales; los tokens salen de `usage` del endpoint.
- *Session sink* opcional (`llm.session_sink`, solo entorno): `POST {"sessionId", "title", "source", "rawJson"}`
  fail-open tras cada `llm_run` y en el hook `Stop`.
- Proxy: `mcp-audit.jsonl` sin argumentos (servidor, herramienta, resultado y los 5 primeros resultados de búsqueda).
  Remoto: `server-metrics.jsonl` sin contenido.

---

## 6. Proxy MCP y modo remoto

- **Proxy**: apagado por defecto; solo lo activa la capa de entorno (`mcp_proxy.registry` o `mcp-registry.json`).
  Secretos solo como `${VAR}`, RBAC por servidor y herramienta, `denied` gana, y confirmación de la persona para
  herramientas destructivas. En local el rol es un filtro de visibilidad; en remoto lo fija el token.
- **Remoto**: `llm.server.transport=http` en la capa de entorno. Bearer obligatorio, `127.0.0.1` por defecto, TLS o
  `behind_proxy` para exponerlo, `Host`/`Origin` validados, límites de tamaño y ritmo por token.
- **Señales para crecer** (`aecb_llm.py usage --json`): activar el proxy con el primer MCP sensible, varios usuarios o un
  harness sin carga bajo demanda; BM25 hasta ~30 herramientas; búsqueda híbrida solo si `top5_hit_rate` cae. Sin RAG.

---

## 7. Compuertas de verificación

- `/aecb-doctor` (DOC-16, DOC-17): addon y versión, endpoint, token, modelos, registro MCP, nodo remoto y claves en la
  capa equivocada.
- `python scripts/py/consumer_refs.py`: `0` referencias a proyectos consumidores o máquinas.
- `python scripts/py/audit_plugin_parity.py`: paridad y ningún nombre del conector anterior fuera del histórico.
- `python scripts/py/ci_local.py run`: suite completa en verde.

---

## 8. Protocolo effort-first y patrón Advisor

- **Regla *effort-first***: ajustar el nivel de esfuerzo (`low` -> `medium` -> `high` -> `xhigh`/`max`) antes de escalar a un modelo de tier superior.
- **Ciclo de trabajo**: `entrevista -> implementación (low/medium) -> revisión -> verificación (high)` (reservando `high` para casos de borde, seguridad y regresiones).
- **Patrón *Advisor***: ejecutar microtareas acotadas o de lectura masiva con un ejecutor rápido/local (p. ej. `gemma4:12b`, configurable vía `llm.tool` / `llm.only`) y escalar al modelo principal únicamente cuando haya bloqueo, error o `output_truncated=true` insuficiente.
- **Subagentes de búsqueda/lectura masiva**: declarar un modelo ligero (`flash`, `flash_lite`, `haiku`); `scripts/py/prompt_audit.py` emite una advertencia no bloqueante (`MEDIUM`, familia `subagent_model_tier`) cuando detecta un modelo pesado o ausente.
- **Paridad**: `/effort` y `/model-route` son propios de Claude Code; Antigravity aplica el mismo protocolo mediante el frontmatter `effort:`/`model:` de los subagentes y el mismo servidor `aecb-llm`.
