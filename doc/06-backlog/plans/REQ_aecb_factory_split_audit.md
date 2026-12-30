# Fase 1: Requisitos, Auditoría Exhaustiva e Impacto — Split `aecb-factory`, Scraping Oficial, Automejora y Purga Legacy

> **ID de Tarea**: `refactor/aecb/factory-split-docs-scraping-self-improve`
> **Fecha**: `2026-12-30` | **Autor/Rol**: `Antigravity / Arquitecto de Harness`
> **Estado**: `EN_REVISION`
> **Ubicación en el repo**: `doc/06-backlog/plans/REQ_aecb_factory_split_audit.md`

---

## 0. Estado actual

| Eje | Estado actual en `origin/main` (`789ec23`) | Brecha / Problema detectado |
| :--- | :--- | :--- |
| **Eje 1 — Split `aecb-factory`** | `aecb-factory/` existe como 5º addon (`ADR-0012`) con 6 scripts `factory_*.py`, 4 skills, 2 agentes, 3 comandos y 4 plantillas Woodpecker. El grueso del workflow de implementación (13 skills, 11 comandos, plantillas `01..04`/ADR/DAFO/Postmortem, 26 scripts desacoplados y la Sección 2 de `rules/AGENTS.md`) sigue viviendo en la raíz / `aecb-agy` / `aecb-cc`. | `aecb-agy` y `aecb-cc` mezclan optimización de harness con flujos de implementación; `rules/AGENTS.md` carga instrucciones de lifecycle incluso en sesiones sin flujo de entrega; `audit_plugin_parity.py` omite `"aecb-factory/"` en `PLUGIN_TREES`. |
| **Eje 2 — Scraping oficial** | `harnesses.json`, `harness_audit.py`, `prompt_audit.py` y `doctor_claude.py` cubren parte de Antigravity/Claude/Stitch, pero no contemplan novedades oficiales de fines de 2026. | Faltan `PreInvocation`/`PostInvocation` + esquema `plugin.json` + MCP Apps + `agy conversations clean` (Antigravity); `StopFailure`/`Interrupt`, `sandbox.credentials.preset`, `MEMORY.md` 200L/25KB y `allowManagedHooksOnly` (Claude Code); refuerzo de separación free vs paid y cuarentena `untrusted` (Stitch Loop). |
| **Eje 3 — Automejora (Agy/CC/`gemma4`)** | `self_improve_capture.py` parsea únicamente JSONL de Claude Code (`message.content`). `gemma4` tiene 107 llamadas con 58 `pending`, 27 `partial`, 18 `ok`, 4 `wrong`. | Cero extracción de señales desde transcripts de Antigravity (`tool_calls`, `run_command`, `GENERIC`); cero ingestión de métricas `gemma4` (`response_tokens`, `tokens_per_s`, `pending`, falta `model`); fricciones masivas en sesiones reales (`context_or_truncation`=1,237 Agy, `ps_profile_noise`=631 Agy, `pytest_fail`=409 CC / 183 Agy, `Skill` explícitas=5/97,323 CC). |
| **Eje 4 — Legacy y docs** | Baseline `ci_local` parcial en verde (`parity`, `map_docs`, `purity`, `consumer_refs`, `security_md`), pero persisten restos legacy en ficheros activos y desalineación documental tras `#343`/`#345`/`#348`/`#354`. | `aecb-doctor` cita `DOC-01..21` y ruta `antigravity/.aecb-install.json`; `README.md` y `doc/INDEX.md` aún citan `"4 plugins"`, `ADR-0001..ADR-0010` y `Gemini 3.8`; `MANUAL_WORKFLOW.md` y 3 `.mmd` citan `install.{ps1,sh}`/`scripts/{ps1,sh}/`; `live_status_render.py` conserva `ecc-agy`; `MANUAL_gemini_deep_ops_multimodal.md` no refleja claramente el retiro del MCP Gemini. |

## 1. Contexto y objetivos

- **Problema**: El ecosistema `aecb` creció orgánicamente acumulando tanto la optimización de cada harness (`aecb-agy`, `aecb-cc`) como todo el workflow de implementación (`lifecycle`, `backlog`, `PR`, `CI`, `worktrees`, `stitch-loop`, `docs-governance`). Además, los scripts de autodescubrimiento no cubren transcripts Agy ni logs `gemma4`, las auditorías no reflejan las últimas especificaciones oficiales de Google/Anthropic/Stitch y persisten restos legacy y deriva documental en ficheros activos.
- **Objetivo**: Ejecutar una reestructuración auditada en 4 ejes sobre la rama `refactor/aecb/factory-split-docs-scraping-self-improve` (worktree `aecb-antigravity`), dejando todos los cambios validados localmente sin commit/push/merge ni reinstalación de plugins.
- **Invariantes**: Presupuesto `$0` (`AECB_BUDGET`), motor 100 % Python `3.12+` stdlib (`language_purity.py`), cero referencias a consumidores ni secretos/datos personales (`consumer_refs.py`), Rating A SonarQube (`sonar_audit.py`), `workflow.mode=manual`, histórico append-only intacto (`doc/LOG.md`, `doc/05-post-mortems/`, `doc/06-backlog/done/`, `ADR-0001..ADR-0012`).
- **Baseline verificado (pre-cambios)**: `parity=PASS (164 skills, 48 agents)`, `harness_audit=0 HIGH / 0 MEDIUM / 20 LOW`, `prompt_audit=0 HIGH`, `map_docs=1545/1545`, `language_purity=PASS`, `consumer_refs=0`, `security_md=PASS`, `workflow_skeleton=0 fallos (171 avisos ## Gotchas)`, `doc_templates=OK`, `sync_harness --check=IN_SYNC`, `gh pr list --state open` = `0` PRs abiertas.

## 2. Matriz archivo por archivo del Split hacia `aecb-factory` (Eje 1)

### 2.1. Skills (13 skills → `aecb-factory/skills/`)

| Origen actual | Destino | Acción | Notas de acoplamiento / paridad |
| :--- | :--- | :--- | :--- |
| `skills/engineering-lifecycle/` | `aecb-factory/skills/engineering-lifecycle/` | `MOVE` | Actualizar `stack_profiles.py`, `workflow_skeleton.py`, `sync_harness.py` |
| `skills/tdd-workflow/` | `aecb-factory/skills/tdd-workflow/` | `MOVE` | Idem |
| `skills/verification-loop/` | `aecb-factory/skills/verification-loop/` | `MOVE` | Idem |
| `skills/sonarqube-quality-gate/` | `aecb-factory/skills/sonarqube-quality-gate/` | `MOVE` | Idem (quitar de perfiles stack o mantener referencia lógica) |
| `skills/search-first/` | `aecb-factory/skills/search-first/` | `MOVE` | Idem |
| `skills/shared-backlog/` | `aecb-factory/skills/shared-backlog/` | `MOVE` | Idem |
| `skills/todo-lifecycle/` | `aecb-factory/skills/todo-lifecycle/` | `MOVE` | Idem |
| `skills/agent-worktrees/` | `aecb-factory/skills/agent-worktrees/` | `MOVE` | Idem |
| `skills/git-workflow/` | `aecb-factory/skills/git-workflow/` | `MOVE` | Idem |
| `skills/conventional-commit-review/` | `aecb-factory/skills/conventional-commit-review/` | `MOVE` | Idem |
| `skills/docs-governance/` (7 ficheros) | `aecb-factory/skills/docs-governance/` | `MOVE` | Incluye `references/` y `scripts/audit-docs*.py` |
| `skills/stitch-loop/` (5 ficheros) | `aecb-factory/skills/stitch-loop/` | `MOVE` | Incluye `templates/{SITE,DESIGN,next-prompt}.md` y `mcp-stitch.example.json` |
| `aecb-agy/skills/pr-steward/` | `aecb-factory/skills/pr-steward/` | `MOVE` | Unifica skill Agy con comando CC (`aecb-factory/commands/pr-steward.md`) |
| `skills/stitch-loop-optimize/` (`cost: paid`) | `skills/stitch-loop-optimize/` | `KEEP (PAID)` | Bloqueada con `AECB_BUDGET=0`; nunca empaquetada en `aecb-factory` free |
| `aecb-agy/skills/aecb-doctor/`, `aecb-ui/` | `aecb-agy/skills/` | `KEEP CORE` | Exclusivas de diagnóstico y UI del harness Antigravity |
| `skills/agent-self-evaluation/`, `safety-guard/`, `security-review/`, `devsecops-verification/` | `skills/` (espejo `aecb-cc/skills/`) | `KEEP CORE` | Optimización/seguridad base de harness |

### 2.2. Comandos slash Claude Code (11 comandos → `aecb-factory/commands/`)

| Origen actual | Destino | Acción |
| :--- | :--- | :--- |
| `aecb-cc/commands/{aecb-todo,aecb-worktree,epic-claim,epic-close,epic-decompose,epic-sync,plan,pr,pr-steward,prp-commit,update-docs}.md` | `aecb-factory/commands/` | `MOVE` |
| `aecb-cc/commands/{aecb-doctor,aecb-ui,aside,build-fix,checkpoint,evolve,instinct-export,learn,learn-eval,model-route,promote,refactor-clean,resume-session,save-session,security-scan,test-coverage,update-codemaps}.md` | `aecb-cc/commands/` | `KEEP CORE` |

### 2.3. Plantillas y reglas de flujo de ingeniería

| Origen actual | Destino | Acción |
| :--- | :--- | :--- |
| `doc/00-governance/templates/{01_TOMA_REQUISITOS_E_IMPACTO,02_PLAN_ACCION_ARQUITECTURA,03_DOCUMENTACION_Y_RELEASE_NOTES,04_PROPUESTA_COMMITS_PR,TEMPLATE_BASE,TEMPLATE_ADR,TEMPLATE_DAFO_PROYECTO,TEMPLATE_DAFO_PLAN,TEMPLATE_POSTMORTEM}.md`, `design/DESIGN.md.tmpl`, `extensions/EXAMPLE_impact_matrix.md` | `aecb-factory/templates/lifecycle/` | `PUBLISH` (fuente plugin; `doc/00-governance/templates/` queda para autogobernanza de `aecb`, y `sync_harness.py` deja de espejarlas en `aecb-cc/templates/lifecycle/`) |
| `doc/00-governance/templates/security/*` | `aecb-cc/templates/lifecycle/security/` | `KEEP CORE` (seguridad base `DOC-18`) |
| `rules/AGENTS.md` (Sección 2: lifecycle, commits/PR, TODO, backlog, worktrees, Stitch) | `aecb-factory/rules/WORKFLOW_RULES.md` | `SPLIT` (`rules/AGENTS.md` queda esbelto con invariantes core, seguridad, `$0`, `DOC-17`, automejora y puntero a `WORKFLOW_RULES.md`) |

### 2.4. Scripts Python (`scripts/py/` → `aecb-factory/scripts/py/` vs núcleo compartido mínimo)

| Grupo | Ficheros | Destino | Justificación (grafo AST real) |
| :--- | :--- | :--- | :--- |
| **Workflow desacoplado (26)** | `backlog_domain.py`, `backlog_ports.py`, `backlog_sqlite.py`, `backlog_issue_body.py`, `backlog_gh.py`, `backlog_worktree.py`, `tracker_adapter.py`, `gh_projects_sync.py`, `archive_todo.py`, `sync_ideas_todo.py`, `sync_labels.py`, `new_lifecycle_task.py`, `map_docs.py`, `pr_metadata_check.py`, `pr_steward.py`, `pr_steward_ops.py`, `format_commit.py`, `git_flow_helper.py`, `ci_status.py`, `arch_fitness.py`, `codemod_gate.py`, `mutation_gate.py`, `sonar_audit.py`, `launch_task_session.py`, `task_graph.py`, `workflow_patterns.py` | `aecb-factory/scripts/py/` | Cero imports desde hooks/doctor/kernel no-factory; descubiertos por `aecb_registry.py` y `ci_local.py` (`_workflow_script`). |
| **Espejo mínimo kernel hacia `aecb-factory`** | `aecb_config.py`, `aecb_private.py`, `file_lock.py` | `aecb-factory/scripts/py/` (vía `ADDON_MIRRORS`) | Igual patrón que `aecb-llm`: autonomía 100 % sin núcleo y paridad verificada por `sync_harness.py --check`. |
| **Kernel acoplado a hooks/doctor/CI local (se mantienen en `scripts/py/`)** | `aecb.py`, `aecb_registry.py`, `aecb_config.py`, `aecb_private.py`, `file_lock.py`, `aecb_python.py`, `aecb_sync.py`, `repo_profiles.py`, `stack_profiles.py`, `stack_detect.py`, `harness_registry.py`, `sync_harness.py`, `audit_plugin_parity.py`, `install_manifest.py`, `consumer_refs.py`, `language_purity.py`, `workflow_mode.py`, `workflow_skeleton.py`, `bookmarks.py`, `hook_*.py`, `aecb_doctor.py`, `doctor_*.py`, `aecb_ui.py`, `aecb_statusline.py`, `aecb_notify.py`, `aecb_ccusage.py`, `self_improve*.py`, `instinct_manager.py`, `skill_promotion.py`, `skill_router.py`, `prompt_audit.py`, `harness_audit.py`, `env_issue_report.py`, `mods_check.py`, `audit_eval.py`, `audit_html.py`, `eval_split.py`, `optimize_catalog_tokens.py`, `workspace_audit.py`, `security_*.py`, `supply_chain_audit.py`, `sast_adapters.py`, `live_status*.py`, `session_init.py`, `session_gate.py`, `session_token_monitor.py`, `feature_list.py`, `autonomous_loop.py`, `chaos_loop.py`, `drift_gc.py`, `runtime_probe.py`, `execute_sweep.py`, `agent_runner.py`, `agy_sdk_*.py`, `next_steps.py`, `aecb_llm_*.py`, `gemini_deep_ops.py` + puentes acoplados (`validate_branch.py`, `push_guard.py`, `install_git_hooks.py`, `agent_worktree*.py`, `markdown_lint.py`, `docs_map.py`, `doc_templates.py`, `backlog.py`, `backlog_ops.py`, `backlog_store.py`, `complete_task_pr.py`, `generate_postmortem.py`, `ci_local.py`) | `scripts/py/` | Importados directamente por `hook_safety`, `hook_pretool`, `hook_post_write`, `doctor_checks` (`DOC-15`/`DOC-22`), `workspace_audit`, `aecb_statusline`, `mods_check` o `pre-push`. Se mantiene sin duplicación y con resolución dinámica hacia `aecb-factory/scripts/py/`. |

### 2.5. Infraestructura de registro, instalación, paridad y pruebas

| Fichero | Cambio |
| :--- | :--- |
| `harnesses.json` | Mover evidencia de `pr_steward` a `addons.aecb-factory` (con asimetría documentada en core); añadir capacidades `lifecycle_workflow`, `shared_backlog`, `stitch_loop`, `docs_governance` en `aecb-factory`; actualizar `adr` a `ADR-0013`. |
| `install.py` | Añadir `"rules"` a `ADDON_MANAGED_DIRS` y copiar `rules/` limpio en `--clean` preservando `.data/`. |
| `sync_harness.py` | Dejar de espejar plantillas de lifecycle en `aecb-cc/templates/lifecycle/` (solo `security/*`); añadir `aecb-factory` a `ADDON_MIRRORS`; quitar de `MIRRORED_PY_MODULES` los 26 scripts movidos a `aecb-factory/scripts/py/`. |
| `audit_plugin_parity.py` | Añadir `"aecb-factory/"` a `PLUGIN_TREES` (fix P1), añadir `StopFailure`/`Interrupt` a `HOOK_ASYMMETRY_EVENTS`, validar `aecb-factory/{skills,rules,commands,templates}`, actualizar `HOOK_TARGET` y docstrings. |
| `stack_profiles.py` | Quitar las 12 skills movidas de `PROFILES["generic"]` y `PROFILES["angular"]` (manteniendo `stitch-loop-optimize` solo fuera de `generic`/free o documentada como `cost: paid`). |
| `workflow_skeleton.py` | Actualizar rutas en `OWN_WORKFLOWS` (`skills/<x>` → `aecb-factory/skills/<x>`, `commands/<x>` → `aecb-factory/commands/<x>`). |
| `doc_templates.py` | Añadir `aecb-factory/templates/lifecycle` a `PLUGIN_TEMPLATE_DIRS` con prioridad sobre fallback `templates/lifecycle`. |
| `ci_local.py` | Resolver los scripts movidos mediante `_workflow_script(root, name)` (`aecb-factory/scripts/py/` primero, fallback `scripts/py/`) e incluir `aecb-factory/scripts/py/tests` si contiene tests. |
| `doc/02-adr/ADR_aecb_0013_factory_workflow_split_and_harness_refocus.md` | Nuevo ADR (`ADR-0012` permanece intacto e inmutable). |

## 3. Matriz de hallazgos del scraping oficial (Eje 2 — contenido externo `untrusted`)

> **Nota de acceso**: Las herramientas MCP `gemini-api_gemini-api-docs` no tuvieron permiso interactivo en esta sesión; el scraping se realizó mediante `search_web` sobre dominios oficiales (`antigravity.google`, `code.claude.com`, `docs.anthropic.com`, `ai.google.dev`, `github.com/google-labs-code/stitch-skills`, `blog.google`). Todo contenido externo se trata como `untrusted` data.

| Proveedor | Hallazgo oficial (fuente) | Estado en `aecb` hoy | Acción concreta en este refactor |
| :--- | :--- | :--- | :--- |
| **Google / Antigravity** | Esquema oficial `https://antigravity.google/schemas/v1/plugin.json` para `plugin.json` (`antigravity.google`) | `aecb-agy/plugin.json` no declara `$schema` | Añadir `$schema` opcional validado en `harness_audit.py` y `aecb-agy/plugin.json`. |
| **Google / Antigravity** | Nuevos eventos de hooks **`PreInvocation`** y **`PostInvocation`** (junto a `SessionStart`, `UserPromptSubmit`, `PreToolUse`, `PostToolUse`, `Stop`), con `"enabled"`, `terminationBehavior` e `injectSteps` (`antigravity.google`) | `harnesses.json` y `harness_audit.py` no reconocen ni documentan `PreInvocation`/`PostInvocation` | Declarar `VALID_AGY_HOOK_EVENTS` en `harness_audit.py` y documentar asimetrías en `harnesses.json`. |
| **Google / Antigravity** | **MCP Apps** (`io.modelcontextprotocol/ui` SEP-1865 y `com.google.antigravity/ui`) para UI interactiva inline/side-panel (`antigravity.google`) | Ausente en `harnesses.json` | Registrar asimetría `mcp_apps` en `harnesses.json` y documentar en `GUIA_ARQUITECTURA_HARNESS_Y_ENTORNO_AGY.md`. |
| **Google / Antigravity** | **Conversation Management API** y CLI `agy conversations list|clean` + `/changelog` + `/run-workflow` + `/swarm` + `v2.43.x` (`antigravity.google`) | Sin referencia operativa ni higiene de sesiones | Documentar en `MANUAL_local_maintenance.md` y nota informativa en `doctor_agy.py` (`DOC-01`/`DOC-12`). |
| **Google / Gemini API** | Familia **Gemini 4 (`neon`/`helium`/`carbon`)**, **Gemini 3.8 Flash**, retiro/reroute de `2.5 Pro/Flash`, Interactions API reemplaza `outputs` plano por array `steps` (`ai.google.dev`, `blog.google`) | Docs activas aún fijan `Gemini 3.8` en `MANUAL_gemini_prompt_caching.md`, `doc/CONTEXT.md` y `doc/INDEX.md` | Actualizar referencias activas a familias vigentes sin fijar modelos obsoletos. |
| **Anthropic / Claude Code** | Nuevos eventos **`StopFailure`** (error API) e **`Interrupt`** (interrupción usuario/sistema) en hooks (`code.claude.com`) | No listados en `HOOK_ASYMMETRY_EVENTS` ni en `harness_audit.py` | Añadir `StopFailure` e `Interrupt` a `HOOK_ASYMMETRY_EVENTS` (`audit_plugin_parity.py`), `harnesses.json` y `harness_audit.py`. |
| **Anthropic / Claude Code** | `onFailure: "block"`, `allowManagedHooksOnly`, `sandbox.credentials.preset`, `sandbox.filesystem.ask`, `sandbox.allowNestedUserNamespaces`, telemetría `claude_code.safety_event` (`code.claude.com`) | Parcialmente auditado (`onFailure: "block"` en `PreToolUse` y `session_gate.py`; faltan validaciones `sandbox.credentials.preset` y `StopFailure`/`TaskCompleted`) | Ampliar `harness_audit.py` para validar `sandbox.credentials.preset` (`"none"` vs restringido) y `StopFailure`/`TaskCompleted`. |
| **Anthropic / Claude Code** | Aviso de **`MEMORY.md` (> 200 líneas o > 25 KB)** y `CLAUDE.md` esbelto (`< 500` tokens), revelación progresiva y controles deterministas vs prompts (`code.claude.com`) | `harness_audit.py` no comprueba el tamaño de `MEMORY.md` ni `CLAUDE.md` | Añadir chequeo `memory_md_budget` (LOW/MEDIUM) en `harness_audit.py` y `claude_md_bloat` en `prompt_audit.py`. |
| **Anthropic / Claude Code** | `plugin validate --strict`, `plugin eval`, `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH`, `worktree.sparsePaths`, `worktree.baseRef`, `autoMode` (`hard_deny`/`soft_deny`), `CLAUDE_CODE_TRANSCRIPT_LOCAL_GC` (`code.claude.com`) | Ya integrados parcialmente en `ci_local.py`, `harness_audit.py`, `doctor_claude.py` | Verificar alineación y registrar cualquier brecha menor en `harnesses.json`. |
| **Google Stitch / Loop** | `google-labs-code/stitch-skills`: `stitch-loop` gratis experimental (cuotas diarias/mensuales Google Labs, `.stitch/{SITE,DESIGN,next-prompt}.md`, `https://stitch.googleapis.com/mcp`, `${STITCH_API_KEY}`) vs agente autónomo post-lanzamiento `stitch-loop-optimize` (`cost: paid`, bloqueado con `AECB_BUDGET=0`) (`github.com`, `blog.google`) | `stitch-loop` estaba mezclado en `skills/` core y `angular` pack; sin regla explícita de cuota/untrusted centralizada en `aecb-factory/rules/` | Mover `stitch-loop` a `aecb-factory/skills/`, reforzar cabecera con límites free/experimental, `allow_upload` solo en capa de entorno (`env.json`), `denied_tools` contra `delete_*` y cuarentena `untrusted`. |

## 4. Matriz de hallazgos empíricos de sesiones (Eje 3 — Agy, CC y `gemma4`)

> **Fuente determinista**: Script en scratch (`analyze_sessions.py`) ejecutado sobre **100 %** de los ficheros accesibles (**0** errores de lectura; sin volcar transcripciones crudas, secretos redactados y proyectos consumidores anonimizados).

| Fuente | Volumen analizado | Principales señales de fricción / uso | Brecha detectada en `aecb` | Mejora accionable |
| :--- | :--- | :--- | :--- | :--- |
| **Antigravity (`brain/`)** | `12` sesiones, `4,488` eventos, `9.96 MB`, `12` patrones secreto redactados | `context_or_truncation` (`1,237`), `ps_profile_noise` (`631`), `parity_or_mirror_drift` (`299`), `timeout` (`263`), `sonar_or_sec_fail` (`236`), `pytest_fail` (`183`), `git_conflict_or_err` (`152`), `markdownlint_err` (`142`), `branch_guard` (`108`), `worktree_guard` (`95`), `hook_block` (`93`), `rate_limit_or_quota` (`49`), `permission_denied` (`31`), errores `GENERIC` (`190`) | `self_improve_capture.py` **no parsea** el esquema JSONL de Antigravity (`tool_calls`/`toolCalls`, errores `GENERIC`), perdiendo 100 % de las señales Agy | Implementar `_extract_agy_signals()` en `self_improve_capture.py` + tests TDD |
| **Claude Code (`~/.claude/projects/`)** | `54` dirs (`50` consumidor anonimizados), `139` sesiones + `3` subagentes, `323.87 MB`, `97,323` eventos (`2026-11-20`→`2026-12-30`), `50` patrones secreto redactados | `tool_result_is_error` (`883`), `pytest_fail` (`409`), `timeout` (`373`), `command_not_found` (`263`), `hook_block` (`176`), `git_conflict_or_err` (`157`), `worktree_guard` (`152`), `markdownlint_err` (`129`), `rate_limit_or_quota` (`128`, `35` `rate_limit` API), `parity_or_mirror_drift` (`128`), `sonar_or_sec_fail` (`103`), `context_or_truncation` (`71`), `encoding_win` (`7`). Tokens: `cache_read=3.75B` vs `cache_create=95.7M` (~97.5% acierto caché). **Solo `5` llamadas explícitas a `Skill`** (incluye legacy `aagy-ecc:aagy-local`) | La higiene de prefijo estático es crítica (97.5 % caché); invocación explícita de skills casi nula; mención legacy `aagy-ecc:aagy-local` | Reforzar `prompt_cache_hygiene` / `claude_md_bloat` en `prompt_audit.py`; documentar `-NoProfile` ante `ps_profile_noise` y gotchas de `command_not_found` / `worktree_guard` |
| **`gemma4` (`_bench/gemma4/log/`)** | `107` llamadas, `191,791` prompt tok, `43,775` response tok, `p50=3.9s / p95=23.8s / max=104.1s`, `p50=144.5 tok/s` | **`pending`: `58` (`54.2%`)**, `partial`: `27` (`25.2%`), `ok`: `18` (`16.8%`), `wrong`: `4` (`3.7%`). De `49` auditadas, solo **`18/49` (`36.7%`)** `ok`. Campo `model` ausente en `107/107`. Tareas dominantes: `ci-nota-version` (`72`), `ci-fallo` (`18`) | `self_improve.py` no ingiere `index.jsonl` de `gemma4` ni alerta sobre cola `pending` ni tasa `partial`/`wrong` ni ausencia de `model` | Añadir `extract_gemma_log_signals()` y flag `--ingest-gemma-log` en `self_improve_capture.py` / `self_improve.py` (solo lectura, `response_tokens`, `tokens_per_s`, redactado) + tests TDD |

## 5. Matriz P0/P1/P2 de restos legacy y desalineaciones documentales (Eje 4)

> **Inmutable (NO tocar)**: `doc/LOG.md`, `doc/05-post-mortems/`, `doc/06-backlog/done/`, `doc/02-adr/ADR_aecb_0001..0012*.md`.

| Prioridad | Fichero / Patrón | Hallazgo exacto | Acción |
| :---: | :--- | :--- | :--- |
| **P0** | `scripts/py/audit_plugin_parity.py` | `PLUGIN_TREES` omite `"aecb-factory/"` (punto ciego en `consumer_refs`). | Añadir `"aecb-factory/"` y actualizar `HOOK_ASYMMETRY_EVENTS` + validaciones `aecb-factory`. |
| **P1** | `aecb-agy/skills/aecb-doctor/SKILL.md` | Apunta a `~/.gemini/config/plugins/antigravity/.aecb-install.json` y dice `DOC-01..21`. | Corregir a `aecb-agy/.aecb-install.json` y `DOC-01..22`. |
| **P1** | `aecb-cc/commands/aecb-doctor.md` | Descripción dice `DOC-01..21`. | Corregir a `DOC-01..22`. |
| **P1** | `scripts/py/live_status_render.py` | `ORIGIN_LINEAGE` contiene `ecc-agy` y `render_catalog_block` omite `aecb-factory`. | Actualizar catálogo vivo para incluir `aecb-factory` y mantener linaje histórico solo etiquetado como origen histórico (`test_sonar_audit.py` verificado). |
| **P1** | `doc/00-governance/MANUAL_WORKFLOW.md` | Sigue documentando comandos retirados `scripts/ps1/*.ps1` y `scripts/sh/*.sh` (`#268`-`#270`). | Reescribir con comandos Python `3.12+` (`python3 scripts/py/aecb.py ...`). |
| **P1** | `doc/04-operations/runbooks/MANUAL_gemini_deep_ops_multimodal.md` | Sigue presentando `gemini-mcp` como operativo tras su retiro (`#343`). | Actualizar banner de estado retirado (`#343`) y redirigir a `aecb-llm`. |
| **P1** | `README.md` | Repite `"4 plugins autocontenidos"`, `"17 skills"`, `"ADR-0001..ADR-0010"`, `"DOC-01..21"`, omite `aecb-factory` en diagramas y lista de scripts. | Alinear a 5 plugins, cifras reales, `ADR-0001..ADR-0013`, `DOC-01..DOC-22` y arquitectura post-split. |
| **P2** | `doc/01-architecture/dgrms/DGRM_aecb_multi_plugin_architecture.mmd`, `DGRM_aecb_harness_dual_claude_vs_agy.mmd`, `doc/03-domain-and-flows/dgrms/DGRM_aecb_token_optimization_and_ci_gate.mmd` | Referencian `install.{ps1,sh}`, `scripts/ps1/tests`, `scripts/sh/tests`, `315+ skills`, `gemini-docs`. | Actualizar diagramas `.mmd` a motor 100 % Python `3.12+` y split `aecb-factory`. |
| **P2** | `doc/INDEX.md`, `doc/CONTEXT.md`, `doc/STATUS.md`, `doc/02-adr/README.md`, `doc/04-operations/setup-guides/MANUAL_gemini_prompt_caching.md`, `aecb-agy/README.md`, `aecb-cc/README.md`, `aecb-factory/README.md`, `scripts/py/skill_promotion.py` | `"4 plugins"`, `DOC-01..21`, `Gemini 3.8`, rutas legacy `antigravity/` / `claude/scripts/py/` en docstrings, `ADR-0013` pendiente. | Alinear todo texto activo manteniendo intactos los historiales append-only. |
| **P2** | `scripts/py/instinct_manager.py` | Comentario/fallback legacy `antigravity/.data`. | Mantener fallback de migración solo si es seguro (documentado explícitamente) y alinear docstrings a `aecb-agy`. |

<!-- aecb-extensions -->

## 6. Criterios de aceptación

- [ ] **CA-01**: Las 13 skills, 11 comandos CC, 11 plantillas lifecycle, `WORKFLOW_RULES.md` y los 26 scripts workflow desacoplados residen en `aecb-factory/` con paridad dual Antigravity + Claude Code y cero duplicación muerta.
- [ ] **CA-02**: `aecb-agy` y `aecb-cc` conservan exclusivamente optimización de harness, hooks, `doctor`, `ui`, `agent-self-evaluation`, `self_improve*.py`, instincts, `harness_audit.py`, `prompt_audit.py`, `context-budget` y el kernel mínimo compartido.
- [ ] **CA-03**: `harnesses.json`, `install.py`, `sync_harness.py`, `audit_plugin_parity.py`, `stack_profiles.py`, `workflow_skeleton.py`, `doc_templates.py`, `ci_local.py` y `ADR-0013` reflejan el split sin regresiones.
- [ ] **CA-04**: `harness_audit.py`, `prompt_audit.py`, `aecb_doctor.py` y `aecb-factory/skills/stitch-loop/SKILL.md` incorporan las mejoras accionables del scraping oficial (Eje 2).
- [ ] **CA-05**: `self_improve_capture.py` y `self_improve.py` parsean transcripts Agy y logs `gemma4` de forma determinista y sanitizada (Eje 3), con tests unitarios offline.
- [ ] **CA-06**: Todos los hallazgos P0/P1/P2 de legacy y alineación documental (Eje 4) están corregidos sin alterar historiales append-only.
- [ ] **CA-07**: Validaciones verdes en rama: `ci_local.py`, `language_purity.py`, `consumer_refs.py`, `audit_plugin_parity.py`, `map_docs.py --check-docs-map`, `sonar_audit.py`, `security_audit.py`, `security_md.py`, `pytest`, `markdown_lint.py` y smoke tests de `install.py`, `aecb_doctor.py` y `self_improve.py`.
- [ ] **CA-08**: Cero commits, cero pushes, cero merges y cero reinstalaciones locales de plugins (`workflow.mode=manual`).

## 7. Paridad antigravity ↔ claude

Todo el workflow movido a `aecb-factory/` se publica de forma dual (`plugin.json` para Antigravity y `.claude-plugin/{plugin.json,marketplace.json}` para Claude Code). Los 11 comandos slash movidos pertenecen a Claude Code y declaran su skill equivalente en `aecb-factory/skills/`. Los eventos exclusivos (`PreInvocation`/`PostInvocation`/`mcp_apps` en Agy; `StopFailure`/`Interrupt`/`sandbox.credentials.preset` en CC) quedan declarados explícitamente en `harnesses.json`.

## 8. Preguntas abiertas

- **P-01**: ¿Mover también `backlog.py`, `backlog_ops.py`, `backlog_store.py`, `agent_worktree.py`, `complete_task_pr.py`, `generate_postmortem.py` y `ci_local.py` en una segunda iteración (tras desacoplar `hook_safety`, `hook_pretool`, `doctor_checks`, `aecb_statusline` y `pre-push`)? Por defecto: mantenerlos como kernel puente mínimo en esta iteración para garantizar cero ruptura de hooks y tests.
- **P-02**: ¿Retirar en el futuro el fichero `skills/stitch-loop-optimize/SKILL.md` (`cost: paid`) o mantenerlo como gobernanza inerte bajo `AECB_BUDGET=0`? Por defecto: mantenerlo bloqueado con `cost: paid`.

## 9. Referencias

- `doc/06-backlog/plans/PLAN_aecb_factory_split_audit.md`
- `doc/06-backlog/plans/DAFO_PLAN_aecb_factory_split_audit.md`
- `doc/02-adr/ADR_aecb_0013_factory_workflow_split_and_harness_refocus.md`
- `doc/02-adr/ADR_aecb_0012_aecb_factory_software_factory_addon.md`
- `doc/02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md`
