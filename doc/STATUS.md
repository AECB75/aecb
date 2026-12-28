# Estado de Salud y Métricas Operacionales | AECB / `aecb` Ecosystem

> **Repositorio**: [AECB75/aecb](https://github.com/AECB75/aecb)
> **Versión**: `6.0.0` (`/doc` v2) | **Fecha de Auditoría**: 2026-12-27
> **Estado Operativo Global**: 🟢 **SALUDABLE (VERDE)**

---

## 1. Métricas de calidad

Todas salen de la CI local (`python scripts/py/ci_local.py run`, también en `pre-push`). No hay GitHub Actions
activas: el presupuesto es 0 $ ([`MANUAL_ci_local.md`](04-operations/runbooks/MANUAL_ci_local.md)).

| Paso de `ci_local.py` | Qué comprueba | Estado |
| :--- | :--- | :---: |
| `markdownlint` | `.markdownlint.json` en todo el repo (`scripts/py/markdown_lint.py` stdlib) | ✅ |
| `pytest` | Suites unitarias (`scripts/py/tests/`, `aecb-llm/scripts/py/tests/`, `aecb-secdev/scripts/py/tests/`, `aecb-factory/scripts/py/tests/`, `skills/skill-comply/tests/`) | ✅ |
| `workspace_audit` | Presupuesto de reglas (`<= 24 KB`), `docs-map.json`, descripciones ≤ 200 caracteres, esqueleto de workflows, `REVIEW.md`, `consumer_refs`, `language_purity` | ✅ |
| `sonar` | Reglas locales tipo SonarQube (`S104`, `S107`, `S108`, `S1192`, `S3776`...) | ✅ |
| `security` | Secretos e inyecciones de comandos | ✅ |
| `supply_chain` | Auditoría de cadena de suministro y lockfiles (`supply_chain_audit.py`) | ✅ |
| `sast` | Reglas locales vía `sast_adapters.py` (opcional si no hay reglas configuradas) | ✅ |
| `security_governance` | Política `DOC-18` (`.governance/aecb-security.json`, `EXCEPTIONS.md`) | ✅ |
| `arch` | Fitness arquitectónico (`arch_fitness.py`, opcional si no hay reglas) | ✅ |
| `e2e` | Suite E2E declarada en `ci.e2e_cmd` (opcional) | ✅ |
| `mutation` | Compuerta de mutación (`mutation_gate.py`, opcional) | ✅ |
| `templates` | Documentos generados desde la plantilla base y contratos `REVIEW.md` por módulo (`doc_templates.py check`) | ✅ |
| `language_purity` | Pureza 100 % Python sin `.ps1`/`.sh`/`.bat`/`.cmd`/`.js`/`.mjs`/`.cjs`/`.ts` ni hooks no-Python (`language_purity.py`) | ✅ |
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
> Última sincronización de catálogo: `2026-12-26T13:45:02Z` | `aecb-agy` `6.0.0` ↔ `aecb-cc` `6.0.0` (+ addons `aecb-llm`, `aecb-secdev`)

| Pieza | `aecb-agy` (Antigravity) | `aecb-cc` (Claude Code) |
| :--- | :--- | :--- |
| Skills | 164 en `skills/` | 16 en núcleo (`generic`); packs opcionales `aecb-<perfil>`: `angular`, `extras`, `go`, `java-spring`, `network-infra`, `python`, `shared` |
| Subagentes | 48 en `agents/` | 13 en núcleo (`generic`); resto distribuido en `packs/` |
| Comandos slash | Equivalentes por skill (sin `commands/`) | 28 en `aecb-cc/commands/` |
| Reglas Tier 1 | `rules/AGENTS.md` (9,117 bytes, ~2,400 tokens) | Inyección condensada en `SessionStart` (≤ 2 KB) |
| Hooks activos | `PostToolUse`, `PreToolUse`, `SessionStart`, `Stop`, `UserPromptSubmit` | `ConfigChange`, `Notification`, `PostToolUse`, `PreCompact`, `PreToolUse`, `SessionEnd`, `SessionStart`, `Stop`, `UserPromptSubmit` |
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
| [**ADR-0011**](02-adr/ADR_aecb_0011_tracker_abstraction_stitch_loop_and_design_md.md) | 2026-12-27 | **Tracker `$0`, Stitch y `DESIGN.md`**: puerto opcional `tracker_adapter.py` (`github | linear | dual`, cuota 200/250), referencia aditiva `linear=` en backlog/PR, plantilla `design/DESIGN.md.tmpl` + validador en `doc_templates.py` y bucle diseño ↔ código `untrusted`. |
| [**ADR-0012**](02-adr/ADR_aecb_0012_aecb_factory_software_factory_addon.md) | 2026-12-27 | **Addon opcional `aecb-factory` (`$0`)**: 5º plugin autocontenido con plantillas Woodpecker, promoción *fast-forward* atómica, CalVer *forward-only*, deploy card gate sin promedios, auditoría LLM `untrusted`, orquestación E2E sin duplicar el núcleo y limpieza `--clean` en addons. |
| [**ADR-0009**](02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md) · `v6.0.0` | 2026-12-06 | **Renombrado canónico `aecb-*` + `aecb-secdev`** ([`PLAN_aecb_req_secure_dev_plugin.md`](06-backlog/plans/PLAN_aecb_req_secure_dev_plugin.md)): `aecb-agy`, `aecb-cc` (+ 7 packs `aecb-<perfil>`), `aecb-llm` (MCP `aecb-llm`), nuevo addon autónomo `aecb-secdev/` (6 skills, 3 agentes RO, 6 módulos stdlib `$0`, 5 plantillas), `DOC-20`, OWASP 2025 y cierre de Idea 4. |
| `v6.0.0` (`#235`, `#241`, `#244` + Bloque D) | 2026-12-13 | **Best Practices, Unhobbling & Mods** ([`PLAN_aecb_claude_best_practices_unhobbling_mods.md`](06-backlog/plans/PLAN_aecb_claude_best_practices_unhobbling_mods.md)): Bloque A (`paths:`, `disable-model-invocation: true`, `Stop` exit `2` + cap, `--fail-closed-guards all`, `onFailure: "block"`, `.claude/settings.json`), Bloque B (`prompt_audit.py`, `harness_audit.py`, `env_issue_report.py`, poda 165→161 skills, reloj en loops, umbral `60 %`), Bloque C (`aecb-mods` TS opt-in + `mods_check.py`) y Bloque D (`audit_eval.py`, `harnesses.json`). |
| `v6.0.0` (`#247`) | 2026-12-14 | **`REVIEW.md` por módulo, Riesgo de PR y Bucle Incident -> Eval** ([`PLAN_aecb_review_md_risk_classifier_incident_eval.md`](06-backlog/plans/PLAN_aecb_review_md_risk_classifier_incident_eval.md)): plantilla `aecb-cc/project-template/REVIEW.md` + validador en `doc_templates.py`/`workspace_audit.py`, clasificador determinista `bajo\|medio\|alto` en `complete_task_pr.py` e integración `generate_postmortem.py` + `audit_eval.py` (`.governance/eval-bank.json`, `$0`). |
| `v6.0.0` (`#248`) | 2026-12-14 | **Automatización post-PR (`aecb pr-steward` / `/ship` local `$0`)** ([`PLAN_aecb_pr_steward.md`](06-backlog/plans/PLAN_aecb_pr_steward.md)): motores `pr_steward_ops.py` y `pr_steward.py` (`inspect`, `run`, `stop`, `status`, `clear-stop`), integración opt-in `--steward` en `complete_task_pr.py`, límites `pr_steward.*` en `aecb_config.py`, comando `/pr-steward`, skill `aecb-agy/skills/pr-steward/` y plantilla `aecb-cc/project-template/.claude/skills/steward/SKILL.md`. |
| `v6.0.0` (`#249`) | 2026-12-14 | **Arquitectura Quarantine-then-Act y bookmarks atómicos** ([`PLAN_aecb_quarantine_and_bookmarks.md`](06-backlog/plans/PLAN_aecb_quarantine_and_bookmarks.md)): subagentes lectores en cuarentena (`agents/quarantine-reader.md`, `aecb-secdev/agents/secdev-quarantine-reader.md`), auditoría estricta en `workspace_audit.py`, módulo stdlib `scripts/py/bookmarks.py` (`file_lock` + `write_atomic` en `.agents/bookmarks.json`) integrado en `drift_gc.py` y `backlog_gh.py` (`--incremental`), y documentación en `rules/AGENTS.md` y `secdev-appsec-controls`. |
<!-- aecb-live-traceability:end -->

---

## 5. Telemetría y memoria de sesiones (Antigravity / Claude Code)

<!-- aecb-live-telemetry:start -->
> Actualizado: `2026-12-26T13:45:02Z` | Rama: `main` (`e68b250`) | Worktrees activos: `no`

### Antigravity (`session_token_monitor` / `aecb_ui usage --harness agy`)

- **Sesiones en `~/.gemini/antigravity/brain/`**: `0` (0 pasos, ~0 tokens estimados).
- **Sobre umbral `/compact` (`120,000` tokens)**: `0` sesión(es).

| Sesión (`brain/<id>`) | Última actividad | Pasos | Tokens (est.) | Estado |
| :--- | :---: | :---: | :---: | :---: |
| _(sin sesiones)_ | - | 0 | 0 | - |

### Claude Code (`~/.claude/projects/` / `aecb_statusline`)

- **Sesiones detectadas**: `0` (contexto último turno acumulado: 0 tokens; salida: 0).

| Sesión (`sessionId`) | Entorno | Última actividad | Modelo | Contexto | Salida |
| :--- | :---: | :---: | :--- | :---: | :---: |
| _(sin sesiones)_ | - | - | - | 0 | 0 |

Los hooks `SessionStart` y `Stop` refrescan automáticamente `.agents/LIVE_TELEMETRY.md` en el worktree del agente sin ensuciar git; ejecuta `python scripts/py/live_status.py sync` para volcar métricas en `doc/STATUS.md`.
<!-- aecb-live-telemetry:end -->

---

## 6. Backlog

[`doc/06-backlog/TODO.md`](06-backlog/TODO.md) está en paridad con las issues abiertas (`backlog.py gh-sync --check`) y los tableros de GitHub Projects v2 (`gh_projects_sync.py --all`). Matriz estratégica en [`doc/00-governance/DAFO.md`](00-governance/DAFO.md).
Lo terminado se archiva en `doc/06-backlog/done/`. Historial de versiones en [`LOG.md`](LOG.md).
