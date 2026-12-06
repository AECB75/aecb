# ADR-0008: Conector LLM genérico como addon opcional `llm`

**Date**: 2026-12-04
**Status**: accepted
**Deciders**: mantenedor
**Runbook**: [`MANUAL_aecb_llm.md`](../04-operations/runbooks/MANUAL_aecb_llm.md)
**Issues**: #172, #176, #177, #178, #179, #180, #181, #185, #186

## Context

El conector de modelos de los harnesses solo servía para una máquina con Ollama: hablaba la API
nativa de Ollama (`/api/tags`, `/api/chat`, `/api/pull`) contra una URL sin autenticación y vivía espejado dentro de
`antigravity` y `claude`. No valía para una red local con varios nodos ni para una empresa con un gateway.
Cada harness había propuesto un diseño:

- **A** (Antigravity, PR #184): *Lazy MCP Proxy* completo dentro del plugin, con catálogo, RBAC, búsqueda BM25,
  pool de conexiones y 4 meta-tools.
- **B** (Claude Code, PR #182): plugin fino, núcleo solo con la API compatible con OpenAI (`/v1`) contra un único
  endpoint autenticado, sin addon.

Un DAFO comparativo ([REQ](../06-backlog/plans/REQ_aecb_generic_llm_connector.md)) puso los dos lado a lado.

## Decision

Opción **C**, que toma lo mejor de A y B:

1. **Addon aislado y opcional `llm/`** con un solo código y un solo servidor MCP
   ([`aecb_llm_mcp.py`](../../aecb-llm/scripts/py/aecb_llm_mcp.py)) que registran los dos harnesses. La paridad es
   por construcción, sin espejo. `harnesses.json` lo declara en `addons.llm`.
2. **Los plugins de harness no dependen de él.** Lo localizan con
   [`aecb_llm_locate.py`](../../scripts/py/aecb_llm_locate.py) y lo ejecutan como proceso aparte
   (`aecb_llm.py <subcomando>` con salida JSON). Sin addon, el doctor, la barra de estado y la guarda de privados
   siguen funcionando.
3. **Núcleo B**: solo API compatible con OpenAI (`GET /models`, `POST /chat/completions`) contra `llm.url`, con
   `token_env`, `ca_bundle` y privacidad según el destino (local o remoto). El enrutado entre modelos, el respaldo y
   las cuotas son del gateway `/v1` externo (LiteLLM, vLLM o el de la empresa).
4. **Proxy A como módulo opcional, apagado por defecto**: solo se activa si la capa de entorno declara
   `mcp_proxy.registry` o existe `<AECB_ENV_DIR>/aecb/mcp-registry.json`. La capa de proyecto nunca lo activa.
5. **Dos transportes, un servidor**: `stdio` en local y HTTP *stateless* (`llm.server.transport=http`) como conector
   remoto, con Bearer obligatorio, `127.0.0.1` por defecto y sin `paths`.
6. **Renombrado completo** del conector anterior a `llm` (`AECB_LLM_*`, `.git/llm/`, `llm.*`), con migración que avisa
   antes de actuar y se puede deshacer ([`aecb_migrate_llm.py`](../../scripts/py/aecb_migrate_llm.py), `--restore`).
7. **Señales para crecer**, medidas con `aecb_llm.py usage` (`top5_hit_rate`, `searches_per_call`):
   - Activar el proxy con el primer MCP sensible, con varios usuarios o con un harness sin carga bajo demanda.
   - BM25 hasta ~30 herramientas en el catálogo; búsqueda híbrida solo si `top5_hit_rate` cae. Sin RAG antes.

## Consequences

### Positive

- El mismo addon sirve en una máquina, en una red local multi-nodo y en una empresa cambiando solo `env.json`.
- Cualquier servidor compatible con OpenAI vale (Ollama, llama.cpp, vLLM, LM Studio, gateways).
- Los harnesses quedan más pequeños y no cargan herramientas MCP si el addon no está instalado.
- Un solo servidor MCP evita divergencias entre Claude Code y Antigravity.

### Negative

- Una instalación más (`install -Target llm`) y una migración por máquina.
- Se pierde `setup --pull`: descargar modelos es tarea del servidor de modelos (DOC-16 lo sugiere como texto).
- El modo `only` de Claude Code necesita que el endpoint sirva también la API de Anthropic (`llm.anthropic_url`).

### Alternatives Considered

- **A, proxy completo dentro del plugin y siempre activo**: descartado; añade 4 meta-tools y su coste en tokens a
  todas las sesiones aunque solo haya un MCP, y mete RBAC donde no hay usuarios.
- **B, plugin fino sin addon**: descartado; deja el conector espejado en cada harness y sin camino para el proxy ni
  para el modo remoto.
