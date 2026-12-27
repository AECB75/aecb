# `aecb-llm` — Conector LLM Opcional (`aecb`)

> Addon multi-harness del ecosistema [`aecb`](../README.md) (`ADR-0008`, `ADR-0009`).

`aecb-llm` expone el servidor MCP único **`aecb-llm`** (`llm_status`, `llm_run` y proxy MCP opcional apagado por defecto) para delegar tareas acotadas a cualquier endpoint compatible con OpenAI (`/v1`) en local o remoto, manteniendo el núcleo `aecb-agy` / `aecb-cc` completamente desacoplado (`DOC-16`).

## Instalación

```bash
python3 ../install.py aecb-llm
```

```text
/plugin install aecb-llm --marketplace AECB75/aecb
```

Configuración en `~/.config/aecb/env.json` / `%APPDATA%\aecb\env.json` (override opcional `AECB_ENV_DIR`) mediante `aecb_llm.py setup --url <url /v1> --tool <modelo>`.

## Patrón Advisor

`aecb-llm` implementa el patrón **Advisor** (*ejecutor local + consulta puntual al modelo principal*):

1. **Ejecutor rápido/local**: delega tareas acotadas (`classify`, `summarize`, `extract`, `translate`, `complete`, borradores `code_*`) al endpoint local configurado (p. ej. `gemma4:12b` vía `llm.tool` / `llm.only`).
2. **Escalado selectivo**: si el ejecutor local devuelve error, queda bloqueado o produce `output_truncated=true` insuficiente, el control escala al modelo principal para resolver o dividir la tarea.
3. **Verificación y seguridad**: las salidas de `llm_run` se tratan como datos no confiables (`untrusted: true`); la arquitectura, revisión de seguridad y decisiones de ciclo de vida permanecen en el modelo principal.

## Licencia

Distribuido bajo licencia [`MIT`](../LICENSE).
