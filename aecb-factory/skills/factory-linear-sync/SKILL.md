---
name: factory-linear-sync
description: "Sincroniza eventos de aecb-factory con Linear ($0, outbox idempotente, MCP oficial en Antigravity y GraphQL opcional en CI)."
---

# Sincronización de Fábrica con Linear (`factory-linear-sync`)

## Cuándo usarla

Cuando un repositorio usa `tracker.provider` en `linear` o `dual` y quieres reflejar eventos de `aecb-factory` (ramas, PRs, CI local, promoción *fast-forward*, deploy card gate, auditoría LLM y releases CalVer) en Linear sin duplicar comentarios ni superar la cuota gratuita (`200/250`).

## Uso

- Estado y cuota: `python "<FACTORY_ROOT>/scripts/py/factory_linear.py" status --repo . --json`
- Extraer IDs y referencias mágicas: `python "<FACTORY_ROOT>/scripts/py/factory_linear.py" extract --repo . --auto-branch --format-refs`
- Planificar y encolar evento: `python "<FACTORY_ROOT>/scripts/py/factory_linear.py" event <evento> --repo . --ids AEC-42 --sha <sha> --mcp`
- Leer plan MCP pendiente: `python "<FACTORY_ROOT>/scripts/py/factory_linear.py" sync --repo . --mcp`
- Confirmar tras ejecutar MCP: `python "<FACTORY_ROOT>/scripts/py/factory_linear.py" ack --repo . --all`
- Headless CI (opt-in explícito): `python "<FACTORY_ROOT>/scripts/py/factory_linear.py" sync --repo . --apply`

## Qué hacer

1. Comprobar `status --json` y verificar que `tracker.provider` es `linear` o `dual` y el módulo `tracker_adapter` está cargado.
2. Extraer IDs `TEAM-123` con `extract` (descarta prefijos normativos como `ADR-12`, `DOC-17` o `UTF-8`).
3. Encolar el evento (`pr_opened`, `ci_failed`, `promoted`, `deploy_gate_failed`, `llm_audit_failed`, `released`, etc.) adjuntando `--gate-report` o `--audit-report` cuando existan.
4. En Antigravity, auditar el plan con `factory-linear-triager`, ejecutar las llamadas del bloque `mcp_calls` sobre el servidor MCP `linear_linear` (`RetrieveEntities`, `UpdateIssue`, `PostComment`, `CreateIssue`, `CreateProjectUpdate`) y cerrar con `ack`.
5. En Woodpecker CI o Claude Code (sin MCP), ejecutar `sync --apply` solo bajo opt-in con el secreto en entorno (`LINEAR_API_KEY`).

## Reglas

- Presupuesto `$0`: nunca crear bugs automáticos si falta `--active` o la cuota alcanza `250` (*fail-closed*).
- Redacción obligatoria: nunca publicar secretos, PII ni texto libre de borradores LLM `untrusted` en Linear.
- Idempotencia estricta: cada operación lleva `op_id` determinista en `.agents/factory-linear-outbox.json`.

## Paridad

Claude Code: skill homónima `factory-linear-sync`, subagente `factory-linear-triager` y comando `/factory-linear` usando los mismos scripts Python stdlib.

## Gotchas

- `tracker.linear.token_env` y `tracker.linear.api_url` son `ENV_ONLY`: se ignoran si aparecen en `.governance/aecb.json`.
- El subagente `factory-linear-triager` es de solo lectura; el agente principal ejecuta el MCP o `--apply`.
