# Estado de Salud y Métricas Operacionales | AECB / `aecb` Ecosystem

> **Repositorio**: [ACB75/aecb](https://github.com/ACB75/aecb)
> **Versión**: `6.0.0` (`/doc` v2) | **Fecha de Auditoría**: 2026-12-06
> **Estado Operativo Global**: 🟢 **SALUDABLE (VERDE)**

---

## 1. Métricas de calidad

Todas salen de la CI local (`python scripts/py/ci_local.py run`, también en `pre-push`). No hay GitHub Actions
activas: el presupuesto es 0 $ ([`MANUAL_ci_local.md`](04-operations/runbooks/MANUAL_ci_local.md)).

| Paso de `ci_local.py` | Qué comprueba | Estado |
| :--- | :--- | :---: |
| `markdownlint` | `.markdownlint.json` en todo el repo (con fallback `npx`) | ✅ |
| `pytest` | Suites unitarias (`scripts/py/tests/`, `aecb-llm/scripts/py/tests/`, `aecb-secdev/scripts/py/tests/`, `skills/skill-comply/tests/`) | ✅ |
| `workspace_audit` | Presupuesto de reglas (`<= 24 KB`), `docs-map.json`, descripciones ≤ 200 caracteres, esqueleto de workflows, `consumer_refs` | ✅ |
| `sonar` | Reglas locales tipo SonarQube (`S104`, `S107`, `S108`, `S1192`, `S3776`...) | ✅ |
| `security` | Secretos e inyecciones de comandos | ✅ |
| `supply_chain` | Auditoría de cadena de suministro y lockfiles (`supply_chain_audit.py`) | ✅ |
| `sast` | Reglas locales vía `sast_adapters.py` (opcional si no hay reglas configuradas) | ✅ |
| `security_governance` | Política `DOC-18` (`.governance/aecb-security.json`, `EXCEPTIONS.md`) | ✅ |
| `arch` | Fitness arquitectónico (`arch_fitness.py`, opcional si no hay reglas) | ✅ |
| `e2e` | Suite E2E declarada en `ci.e2e_cmd` (opcional) | ✅ |
| `mutation` | Compuerta de mutación (`mutation_gate.py`, opcional) | ✅ |
| `templates` | Documentos generados desde la plantilla base | ✅ |
| `mirror` | `aecb-cc` sin deriva respecto a la raíz (`sync_harness.py --check`) | ✅ |
| `parity` | Paridad `aecb-agy` ↔ `aecb-cc` y addons (`audit_plugin_parity.py`) | ✅ |

---

## 2. Presupuesto de tokens

| Tope | Valor | Dónde se comprueba |
| :--- | :--- | :--- |
| Índice de reglas que inyecta `SessionStart` (claude) | ≤ 2 KB | `test_token_caps.py` |
| `description` de skills, agentes y comandos | ≤ 200 caracteres | `optimize_catalog_tokens.py --check` |
| Mensaje de un hook | una línea, ≤ 160 caracteres | `test_token_caps.py` |

Antigravity carga [`rules/AGENTS.md`](../rules/AGENTS.md) de forma nativa; el `AGENTS.md` de la raíz solo apunta a él.
Detalle en [`MANUAL_scripts_and_token_optimization.md`](04-operations/runbooks/MANUAL_scripts_and_token_optimization.md).

---

## 3. Catálogo

<!-- aecb-live-catalog:start -->
> Última sincronización de catálogo: `2026-12-06T19:52:15Z` | `aecb-agy` `6.0.0` ↔ `aecb-cc` `6.0.0` (+ addons `aecb-llm`, `aecb-secdev`)

| Pieza | `aecb-agy` (Antigravity) | `aecb-cc` (Claude Code) |
| :--- | :--- | :--- |
| Skills | 165 en `skills/` | 15 en núcleo (`generic`); packs opcionales `aecb-<perfil>`: `angular`, `extras`, `go`, `java-spring`, `network-infra`, `python`, `shared` |
| Subagentes | 47 en `agents/` | 12 en núcleo (`generic`); resto distribuido en `packs/` |
| Comandos slash | Equivalentes por skill (sin `commands/`) | 27 en `aecb-cc/commands/` |
| Reglas Tier 1 | `rules/AGENTS.md` (8,427 bytes, ~2,218 tokens) | Inyección condensada en `SessionStart` (≤ 2 KB) |
| Hooks activos | `PostToolUse`, `PreToolUse`, `SessionStart`, `Stop` | `Notification`, `PostToolUse`, `PreCompact`, `PreToolUse`, `SessionEnd`, `SessionStart`, `Stop` |
<!-- aecb-live-catalog:end -->

---

## 4. Trazabilidad Two-Tier (ADR-0001 -> ADR-0004)

<!-- aecb-live-traceability:start -->
Origen documentado (2026-10-24: `affaan-m/ecc` → `ecc-agy` → `aecb`):

| Hito / ADR | Fecha | Evolución arquitectónica desde Two-Tier |
| :--- | :---: | :--- |
| [**ADR-0001**](02-adr/ADR_aecb_0001_two_tier_global_plugin_and_project_scaffolding.md) | 2026-10-24 | **Two-Tier original**: Nivel 1 plugin global (`rules/AGENTS.md` + core) y Nivel 2 scaffolding `.agents/` por proyecto. |
| [**ADR-0002**](02-adr/ADR_aecb_0002_multi_harness_architecture_and_agent_runtime_design.md) | 2026-11-01 | **Multi-Harness**: distribución simétrica `aecb` (Antigravity) ↔ `claude` (Claude Code) con espejo único. |
| [**ADR-0003**](02-adr/ADR_aecb_0003_doc_structure_v2_and_manual_parity.md) | 2026-11-20 | **Gobernanza `/doc` v2**: `.governance/docs-map.json`, esqueleto común y paridad manual CLI 1-a-1. |
| [**ADR-0004**](02-adr/ADR_aecb_0004_stack_profiles_declared_by_consumer_repo.md) | 2026-11-21 | **Supera Nivel 2 de ADR-0001**: perfiles de stack declarados por el repo consumidor; plugin 100 % agnóstico. |
| [**ADR-0005**](02-adr/ADR_aecb_0005_shared_backlog_multi_harness.md) | 2026-11-21 | **Backlog compartido**: `TODO.md` + estado en `.git/aecb-backlog/` y relevo entre agentes. |
| [**ADR-0006**](02-adr/ADR_aecb_0006_agent_worktrees.md) | 2026-11-22 | **Worktrees fijos**: `<repo>-antigravity` y `<repo>-claude` con guarda PreToolUse y reciclado post-merge. |
| `v5.0.0`–`v5.2.0` | 2026-11-25 | Motor único de hooks, LLM local (hoy addon `aecb-llm`), telemetría [`session_token_monitor`](04-operations/runbooks/MANUAL_session_token_telemetry.md) y [`aecb_ui`](04-operations/runbooks/MANUAL_ui.md). |
| [**ADR-0007**](02-adr/ADR_aecb_0007_rename_and_harness_registry.md) · `v6.0.0` | 2026-12-03 | **Rename a `aecb`**: raíz genérica, `aecb-<harness>` por harness, registro `harnesses.json`, `/aecb-doctor --harness` y migración `aecb_migrate.py`. |
| [**ADR-0008**](02-adr/ADR_aecb_0008_aecb_llm_connector.md) | 2026-12-04 | **Conector LLM `aecb-llm`**: addon opcional con endpoint `/v1`, conector local y remoto y proxy MCP apagado por defecto. |
| `v6.0.0` (`#198`–`#200`) | 2026-12-04 | **Autonomía y coste**: auto-escaneo de stack (`stack_detect.py`), automejora orientada a coste/rendimiento y modos de operación `auto`/`manual`. |
| `v6.0.0` (`#205`–`#207` + Bloque D) | 2026-12-06 | **Madurez Harness Engineering (12/12)** ([`PLAN_aecb_harness_engineering_maturity.md`](06-backlog/plans/PLAN_aecb_harness_engineering_maturity.md)): Bloques A (`feature_list`, `session_init`, `session_gate`), B (`mutation_gate`, `arch_fitness`, E2E y fixtures), C (`codemod_gate`, `runtime_probe`, `drift_gc`) y D (`autonomous_loop`, `task_graph`). |
| [**ADR-0009**](02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md) · `v6.0.0` | 2026-12-06 | **Renombrado canónico `aecb-*` + `aecb-secdev`** ([`PLAN_aecb_req_secure_dev_plugin.md`](06-backlog/plans/PLAN_aecb_req_secure_dev_plugin.md)): `aecb-agy`, `aecb-cc` (+ 7 packs `aecb-<perfil>`), `aecb-llm` (MCP `aecb-llm`), nuevo addon autónomo `aecb-secdev/` (6 skills, 3 agentes RO, 6 módulos stdlib `$0`, 5 plantillas), `DOC-20`, OWASP 2025 y cierre de Idea 4. |
<!-- aecb-live-traceability:end -->

---

## 5. Telemetría y memoria de sesiones (Antigravity / Claude Code)

<!-- aecb-live-telemetry:start -->
> Actualizado: `2026-12-06T19:52:15Z` | Rama: `docs/aecb/sync-active-docs-and-postmortems` (`d9b0977`) | Worktrees activos: `sí`

### Antigravity (`session_token_monitor` / `aecb_ui usage --harness agy`)

- **Sesiones en `~/.gemini/antigravity/brain/`**: `31` (5,165 pasos, ~2,848,927 tokens estimados).
- **Sobre umbral `/compact` (`45,000` tokens)**: `17` sesión(es).

| Sesión (`brain/<id>`) | Última actividad | Pasos | Tokens (est.) | Estado |
| :--- | :---: | :---: | :---: | :---: |
| #1 | `2026-12-06 19:52` | 94 | ~39,225 | ✅ `OK` |
| #2 | `2026-12-06 19:47` | 84 | ~35,480 | ✅ `OK` |
| #3 | `2026-12-06 19:47` | 120 | ~57,904 | ⚠️ `COMPACT` |
| #4 | `2026-12-06 19:30` | 137 | ~68,447 | ⚠️ `COMPACT` |
| #5 | `2026-12-06 19:17` | 81 | ~34,083 | ✅ `OK` |
| #6 | `2026-12-06 19:08` | 89 | ~41,283 | ✅ `OK` |
| #7 | `2026-12-06 18:59` | 95 | ~47,267 | ⚠️ `COMPACT` |
| #8 | `2026-12-06 18:50` | 85 | ~40,892 | ✅ `OK` |

### Claude Code (`~/.claude/projects/` / `aecb_statusline`)

- **Sesiones detectadas**: `54` (contexto último turno acumulado: 7,890,399 tokens; salida: 21,202).

| Sesión (`sessionId`) | Entorno | Última actividad | Modelo | Contexto | Salida |
| :--- | :---: | :---: | :--- | :---: | :---: |
| #1 | `external` | `2026-12-06 19:52` | `claude-opus-5-5` | 357,268 | 246 |
| #2 | `external` | `2026-12-06 15:50` | `claude-opus-5-5` | 157,822 | 565 |
| #3 | `external` | `2026-12-06 15:21` | `claude-opus-5-5` | 214,275 | 440 |
| #4 | `external` | `2026-12-06 12:33` | `claude-opus-5-5` | 144,225 | 557 |
| #5 | `external` | `2026-12-06 12:21` | `claude-opus-5-5` | 116,715 | 229 |
| #6 | `external` | `2026-12-06 01:15` | `claude-opus-5-5` | 119,239 | 365 |
| #7 | `external` | `2026-12-05 15:51` | `claude-opus-5-5` | 163,298 | 102 |
| #8 | `external` | `2026-12-05 15:47` | `claude-opus-5-5` | 105,394 | 133 |

Los hooks `SessionStart` y `Stop` refrescan automáticamente `.agents/LIVE_TELEMETRY.md` en el worktree del agente sin ensuciar git; ejecuta `python scripts/py/live_status.py sync` para volcar métricas en `doc/STATUS.md`.
<!-- aecb-live-telemetry:end -->

---

## 6. Backlog

[`doc/06-backlog/TODO.md`](06-backlog/TODO.md) está en paridad con las issues abiertas (`backlog.py gh-sync --check`) y los tableros de GitHub Projects v2 (`gh_projects_sync.py --all`). Matriz estratégica en [`doc/00-governance/DAFO.md`](00-governance/DAFO.md).
Lo terminado se archiva en `doc/06-backlog/done/`. Historial de versiones en [`LOG.md`](LOG.md).
