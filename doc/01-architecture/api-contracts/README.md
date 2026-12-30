# Contratos y Esquemas del Ecosistema (`01-architecture/api-contracts/`)

Esta sección centraliza los contratos estructurales y de interfaz CLI del arnés `aecb` / `aecb`.

## Contratos Vigentes

| Contrato | Archivo Fuente | Validador / Consumidor |
| :--- | :--- | :--- |
| **Mapa Documental v2 y Fallback** | [`.governance/docs-map.json`](../../../.governance/docs-map.json) | [`scripts/py/docs_map.py`](../../../scripts/py/docs_map.py) y [`map_docs.py`](../../../aecb-factory/scripts/py/map_docs.py) |
| **Manifiesto del Plugin AGY** | [`antigravity/plugin.json`](../../../aecb-agy/plugin.json) | [`audit_plugin_parity.py`](../../../scripts/py/audit_plugin_parity.py) |
| **Hooks Nativos de Sesión** | [`antigravity/hooks.json`](../../../aecb-agy/hooks.json) | [`security_audit.py`](../../../scripts/py/security_audit.py) |
| **Reglas Markdown (DavidAnson)** | [`.markdownlint.json`](../../../.markdownlint.json) | [`markdown_lint.py`](../../../scripts/py/markdown_lint.py) |
| **Conector LLM `llm` (contrato `/v1`, telemetría)** | [`LLM_GOVERNANCE.md`](../../00-governance/LLM_GOVERNANCE.md) | [`aecb_llm.py`](../../../aecb-llm/scripts/py/aecb_llm.py) y [`aecb_llm_telemetry.py`](../../../aecb-llm/scripts/py/aecb_llm_telemetry.py) |

## Salidas `--json` Estandarizadas

- `python scripts/py/docs_map.py --repo-root . --validate --json`: emite `{ "valid": bool, "issues": list[str], "schema_version": 1|2 }`.
- `python scripts/py/audit_plugin_parity.py --repo-root . --json`: emite contrato `ParityAuditResult` verificando simetría `aecb` $\leftrightarrow$ `aecb`.
- `python scripts/py/format_commit.py --validate "<msg>" --strict --json`: emite `CommitValidationResult`.
- `.git/aecb-llm/sessions/<session_id>.json`: registro de sesión (`schema_version`, `session_id`, `title`, `source`, `updated_at`, `prompts[]` con `prompt`/`response`/`private_redacted`/`analytics`, y resumen `analytics`).
- *Session Sink* HTTP (`POST`): payload `SessionImportRequest` (`{"sessionId": str, "title": str, "source": str, "rawJson": str}`) emitido por [`aecb_llm_telemetry.py`](../../../aecb-llm/scripts/py/aecb_llm_telemetry.py) en modo fail-open.
