# Registro Histórico de Decisiones y Cambios Materiales | AECB / `aecb` Ecosystem

> **Espina Dorsal de Gobernanza Documental**: [AECB75/aecb](https://github.com/AECB75/aecb)  
> **Versión Canónica**: `6.0.0`

---

## 2026-12-31: archivo de la tarea `#360` tras la fusión de la PR `#363`

1. **Qué cambia**: se archiva la tarea `#360` (`factory-linear-integration`) en `doc/06-backlog/done/` con `archive_todo.py` tras la fusión de la PR `#363` (`e696421`) y el cierre automático de la issue.
2. **Garantías**: `backlog.py gh-sync --check` vuelve a salir con código `0` (`0` issues abiertas ↔ `0` tareas activas con `issue=`).
3. **Rollback (`< 2 min`)**: `git revert` del squash en `main`.

---

## 2026-12-30: integración Linear (`$0`, MCP-first + headless CI) en `aecb-factory`

1. **Qué cambia**: se añaden `factory_linear*.py` (`config`, `events`, `outbox`, `client`, CLI), `5` ficheros de tests offline, skill `factory-linear-sync`, subagente solo lectura `factory-linear-triager`, comando `/factory-linear` y plantilla `factory-linear.example.json` sobre el addon `aecb-factory` post-`ADR-0013`.
2. **Garantías**: compone `tracker_adapter.py` sin duplicarlo, respeta cuota gratuita `200/250`, blinda `token_env`/`api_url` como `ENV_ONLY` y redacta borradores LLM `untrusted`.
3. **Rollback (`< 2 min`)**: `git revert` del squash en `main`.

---

## 2026-12-30: ramas abiertas unificadas (#361)

1. **Qué se hizo**: las 21 ramas `stitch/*` se compararon con `main`. Su contenido ya entró en #328, #329 y #330, así que no queda nada que fusionar. La tabla está en la issue #361.
2. **Backlog**: se archiva la tarea de #358 (PR #359) y se añade la de #360. Con esas diferencias, `gh-sync --check` fallaba y el `pre-push` bloqueaba cualquier envío, también el borrado de ramas.
3. **Rollback (`< 2 min`)**: `git revert` del squash. Una rama borrada se recupera con el commit de la tabla.

---

## 2026-12-30: regla transversal «Archive Completed Work» (`aecb-agy`, `aecb-cc`, `aecb-factory`)

1. **Qué cambia**: todo trabajo completado pasa al archivo: tareas `[x]` con `archive_todo.py`, claims con `backlog.py done`, worktrees fusionados con `agent_worktree.py recycle` y sesiones post-merge archivadas (Antigravity: `ConversationService/UpdateConversation` con `{"archived": true}`, nunca `DeleteConversation`; Claude Code: cierre/limpieza `CLAUDE_CODE_TRANSCRIPT_LOCAL_GC`).
2. **Paridad**: `rules/AGENTS.md` (espejado a `aecb-cc/rules/AGENTS.md`), `aecb-factory/rules/WORKFLOW_RULES.md`, `aecb-factory/skills/todo-lifecycle/SKILL.md`, asimetría `session_archival` en `harnesses.json` y test `test_archive_completed_work_rule_parity()`.
3. **Rollback (`< 2 min`)**: `git revert` del squash y `python scripts/py/sync_harness.py`.

---

## 2026-12-29: dos claves inventadas de los tests dejan de contar como secretos (home-lab#760)

1. **Qué pasaba**: la primera CI de `aecb` en Woodpecker falló en `sast`: `gitleaks` marcaba tres líneas de tests con claves de ejemplo. El pre-push no lo veía si `gitleaks` no estaba instalado.
2. **Arreglo**: los dos valores se permiten en `.gitleaks.toml` por valor exacto; un secreto real en esos ficheros sigue fallando.
3. **Rollback (`< 2 min`)**: `git revert` del squash.

---

## 2026-12-29: `DOC-17` reconoce la clave `git` de `aecb.json` (#346)

1. **Qué pasaba**: tras `#338`, `.governance/aecb.json` declara `git.protected_branches` (lo usa `DOC-22`), pero `PROJECT_KEYS` de `aecb_config.py` no incluía `git` y `DOC-17` avisaba de una clave desconocida.
2. **Arreglo**: `git` entra en `PROJECT_KEYS` (núcleo y espejos `aecb-cc` / `aecb-llm`) con un test de regresión; sale de `TODO.md` la tarea cerrada de `#349`.
3. **Rollback (`< 2 min`)**: `git revert` del squash y `python scripts/py/sync_harness.py`.

---

## 2026-12-29: `ci_local.py run` en verde en Windows (#349)

1. **Qué pasaba**: en Windows fallaban 6 tests y el pre-push bloqueaba todo push. Cinco suponían POSIX (`PATHEXT`, `<`/`>` en nombres, `sh` en el `PATH`, separador `/` y un MessageBox real); el sexto destapó un bug de `story-lifecycle/ledger_fs.py`, que borraba ficheros con el fd abierto.
2. **Arreglo**: tests portables y `release_owned()` en el ledger, que en Windows cierra el fd antes de borrar y en POSIX conserva el borrado con el fd abierto. El hook `pre-push` lanza la CI sin las variables locales de Git (`git rev-parse --local-env-vars`): con `GIT_DIR` heredado, los tests que crean repos temporales escribían en el repo real (`core.bare`, `core.hooksPath`, `user.*` y commits en la rama). Salen de `TODO.md` las tareas cerradas de `#344` y `#347`.
3. **Rollback (`< 2 min`)**: `git revert` del squash, `python scripts/py/sync_harness.py` y `python scripts/py/install_git_hooks.py --force`.

---

## 2026-12-29: Fix de raíces autorizadas (`paths.workspace`) y `setup --workspace` en `aecb-llm`

1. **Qué se corrige**: `aecb_private.within()` normaliza con `resolve()` y `os.path.normcase()`; `CoreTools.allowed_roots()` acepta `paths.workspace` como lista o cadena separada por `os.pathsep` y emite error accionable; `aecb_llm_ops.py setup` añade `--workspace` sin tocar `llm.*`.
2. **Post-Mortem**: [`PM_fix_aecb_llm_workspace_roots_20261229.md`](05-post-mortems/PM_fix_aecb_llm_workspace_roots_20261229.md).
3. **Rollback (`< 2 min`)**: `git revert` del squash, `python scripts/py/sync_harness.py` y `python install.py aecb-llm --clean --no-plugin`.

---

## 2026-12-27: Nuevo addon opcional `aecb-factory` de Software Factory agnóstica (`ADR-0012`)

1. **Qué se añade**: 5º plugin autocontenido [`aecb-factory/`](../aecb-factory/README.md) (`4` skills lazy, `2` subagentes de solo lectura, `3` comandos `/factory-*`, `4` plantillas y `6` módulos Python `3.12+` stdlib `$0`) con pruebas TDD offline y guía en [`MANUAL_aecb_factory.md`](04-operations/runbooks/MANUAL_aecb_factory.md).
2. **Integración**: registrado en `harnesses.json`, `workflow_skeleton.py`, `doctor_checks.py`, `ci_local.py`, `aecb_registry.py` y `security-surface.json`; `install.py --clean` ahora limpia subdirectorios gestionados en addons preservando `.data/`.
3. **Rollback (`< 2 min`)**: `git revert` del squash, `python scripts/py/sync_harness.py` y `python install.py aecb-agy --clean --profile minimal --no-plugin`.

---

## 2026-12-27: Fuera lo que depende de APIs de pago (#342)

1. **Qué se retira**: la plantilla `gemini-mcp`, `toggle_gemini_mcp.py`, la lectura de `GEMINI_API_KEY` en `gemini_deep_ops.py` y la skill `council-multi-model`, que enviaba datos a OpenAI.
2. **Qué sigue**: `gemini-deep-ops` con heurística y modelo local, `stitch-loop`, `stitch-loop-optimize` y el aviso de `workspace_audit.py` si alguien vuelve a activar `gemini-mcp`.
3. **Rollback (`< 2 min`)**: `git revert` del squash y reinstalar el plugin.

---

## 2026-12-27: Pipeline de solo lectura en el Woodpecker de home-lab (#340)

1. **Qué hace**: [`.woodpecker/pr.yaml`](../.woodpecker/pr.yaml) ejecuta la misma `ci_local.py` que el pre-push y publica el estado del commit con [`ci_status.py`](../scripts/py/ci_status.py). No despliega.
2. **Activación**: no corre hasta dar de alta el repositorio en Woodpecker y añadirlo a `POLL_REPOS` (runbook de home-lab, sección 23, paso 10).
3. **Rollback (`< 2 min`)**: quitar `AECB75/aecb` de `POLL_REPOS`.

---

## 2026-12-27: Google Stitch Loops, gratis antes de lanzar y de pago después (#332)

1. **Skills**: `stitch-loop`, `design-md` y `enhance-prompt` (`cost: free`) y `stitch-loop-optimize` (`cost: paid`), con plantillas `.stitch/` y ejemplo MCP con la clave en `${STITCH_API_KEY}`. Guía en [`MANUAL_ui.md`](04-operations/runbooks/MANUAL_ui.md).
2. **Presupuesto 0 $**: los perfiles con nombre y `skill_router.py` ya no ofrecen skills de pago; en `aecb-cc` viajan solo en el paquete `extras`.
3. **Seguridad**: AgentShield detecta credenciales escritas en las cabeceras de un servidor MCP. Rollback (`< 2 min`): `git revert` del squash y `python scripts/py/sync_harness.py`.

---

## 2026-12-27: Los clones sin hooks también quedan protegidos (#324)

1. **Agentes**: [`push_guard.py`](../scripts/py/push_guard.py) rechaza `--no-verify` y el push directo a las ramas de `git.protected_branches`, con o sin hooks en el clon.
2. **Clones**: `install_git_hooks.py --global-template` protege los nuevos; el check `DOC-22` y `SessionStart` avisan en los que ya existen, y `aecb-doctor --fix` lo arregla.
3. **Rollback (`< 2 min`)**: `git revert` del squash y `install_git_hooks.py --uninstall-global-template`.

---

## 2026-12-27: Abstracción opcional de tracker (`$0`), bucle Stitch y gobernanza `DESIGN.md` (`ADR-0011`)

1. **Puerto `tracker` `$0` (`tracker_adapter.py`)**: añadidas claves `tracker` y `design` en [`aecb_config.py`](../scripts/py/aecb_config.py) con endpoints/tokens/`design.stitch.allow_upload` en `ENV_ONLY_KEYS`, cursor `tracker_linear_sync` en [`bookmarks.py`](../scripts/py/bookmarks.py), validación `TEAM-123` y guarda de cuota gratuita de Linear (`200` aviso / `250` bloqueo) en [`tracker_adapter.py`](../scripts/py/tracker_adapter.py). Soporte aditivo `linear=` en `backlog*.py` y `--linear` en `complete_task_pr.py`.
2. **Gobernanza `DESIGN.md` y bucle Stitch `untrusted`**: añadida plantilla agnóstica [`design/DESIGN.md.tmpl`](00-governance/templates/design/DESIGN.md.tmpl), claves `design_system`/`design_template` en [`docs_map.py`](../scripts/py/docs_map.py), validador `check_design_md` / `check_design_system` (secciones ES/EN y secretos) en [`doc_templates.py`](../scripts/py/doc_templates.py), actualización de `engineering-lifecycle` y `shared-backlog`, y asimetría documentada en [`harnesses.json`](../harnesses.json).
3. **Verificación y rollback**: formalizado [`ADR-0011`](02-adr/ADR_aecb_0011_tracker_abstraction_stitch_loop_and_design_md.md) y artefactos `REQ`/`PLAN`/`DAFO_PLAN`; espejado con `sync_harness.py`. Rollback (`< 2 min`): `git revert` del squash en `main` y `python scripts/py/sync_harness.py`.

---

## 2026-12-27: Las PR de Dependabot omiten el control de título (#334)

1. **Control**: [`pr_metadata_check.py`](../scripts/py/pr_metadata_check.py) omite las PR cuyo autor en el evento de GitHub es `dependabot[bot]`, que no puede poner el título ni enlazar una issue. El resto de controles sigue igual para ellas.
2. **CI**: [`ci-quality-gate.yml`](../.github/workflows/ci-quality-gate.yml) y su plantilla corren también con `edited`, para que corregir el título o el cuerpo de una PR repita el control.
3. **Dependencias**: `pytest` 9.0.3 en [`requirements-ci.txt`](../requirements-ci.txt); sustituye a #331. Rollback (`< 2 min`): `git revert` del squash.

---

## 2026-12-26: Política de seguridad estricta, CI activa y tipado moderno (#327)

1. **Política `enforce`**: [`aecb-security.json`](../.governance/aecb-security.json) exige `pytest`, `bandit` y `semgrep`, fijados en [`requirements-ci.txt`](../requirements-ci.txt); sin ellos `ci_local.py run` falla. `gitleaks` corre si está instalado, con los falsos positivos revisados en [`.gitleaks.toml`](../.gitleaks.toml). Los registros de paquetes se validan por URL canónica.
2. **CI**: activo [`ci-quality-gate.yml`](../.github/workflows/ci-quality-gate.yml), que solo llama a `ci_local.py`; se añaden los pasos `harness_audit` y `map_docs`, y markdownlint cubre todo el repo.
3. **Rendimiento y limpieza**: el cliente MCP de `aecb-llm` multiplexa respuestas por `id` sin retener el cerrojo durante la E/S; reglas `UP` de ruff aplicadas a todo el repo. Unifica #303, #304, #306, #312, #313, #318, #319 y #323. Rollback (`< 2 min`): `git revert` del squash y `python scripts/py/sync_harness.py`.

---

## 2026-12-26: Backlog con puertos, bloqueos con dueño y `pr-steward` fail-closed (#326)

1. **Dominio y puertos**: [`backlog_domain.py`](../scripts/py/backlog_domain.py) y [`backlog_ports.py`](../scripts/py/backlog_ports.py) separan reglas y E/S; `backlog.py epic` enlaza épicas con issues de GitHub y sincroniza labels.
2. **Bloqueos**: [`file_lock.py`](../scripts/py/file_lock.py) marca cada bloqueo con un token y solo libera o recupera el suyo o uno obsoleto, con un guarda que serializa la recuperación.
3. **CI local**: pasos nuevos `gh_sync` (paridad issues y TODO, salida `75` si no hay GitHub) y `pr_metadata` (título y `Closes #N`). Unifica #307, #314, #317, #320, #321 y #322. Pendiente en TODO: #324. Rollback (`< 2 min`): `git revert` del squash.

---

## 2026-12-26: Instalador y CLI dirigidos por `harnesses.json` (#325)

1. **Instalador**: [`install.py`](../install.py) toma los destinos de `harnesses.json`, propaga los códigos de salida, admite varios destinos, `--all`, `--status`, `--dry-run`, `--force`, `--clean` y `--python`, y conserva los ficheros del usuario.
2. **CLI**: [`aecb.py`](../scripts/py/aecb.py) queda como lanzador y [`aecb_registry.py`](../scripts/py/aecb_registry.py) descubre harnesses y addons; `aecb llm` reenvía al addon. Paquete Python completo y workflow `release.yml` por etiqueta `v*`.
3. **Referencias**: enlaces a la organización canónica `AECB75` y guarda en la auditoría de paridad. Unifica #305, #308, #309, #310, #311, #315 y #316. Rollback (`< 2 min`): `git revert` del squash y reinstalar.

---

## 2026-12-25: Arquetipos de Estrategia de Ramas (`ADR-0010`) y Guarda `pre-push` Parametrizada

1. **Gobernanza parametrizada por arquetipo (`ADR-0010`)**: formalizado [`ADR_aecb_0010_branching_strategy_archetypes.md`](02-adr/ADR_aecb_0010_branching_strategy_archetypes.md) (registrado en [`doc/02-adr/README.md`](02-adr/README.md)) con los dos modelos soportados en `.governance/aecb.json` (`git.model`: `tbd-tags` y `tbd-env-ff`), aclarando la separación respecto a `ADR-0006` (worktrees por agente).
2. **Validación y promoción lineal**: [`validate_branch.py`](../scripts/py/validate_branch.py) lee `git.protected_branches` y `git.allow_patch` (`patch/*`) y exime `dependabot/*` solo en `git push`; [`format_commit.py`](../scripts/py/format_commit.py) incorpora `infra` y `patch`; [`git_flow_helper.py`](../scripts/py/git_flow_helper.py) añade `--action promote-ff`; [`scripts/py/hooks/pre-push`](../scripts/py/hooks/pre-push) bloquea pushes directos o borrados en ramas protegidas salvo promoción fast-forward (`AECB_PROMOTE_FF=1`).
3. **Documentación y verificación**: actualizados [`skills/git-workflow/SKILL.md`](../skills/git-workflow/SKILL.md), [`MANUAL_git_hooks.md`](04-operations/setup-guides/MANUAL_git_hooks.md) y [`MANUAL_multitier_deployment.md`](04-operations/runbooks/MANUAL_multitier_deployment.md); espejado con `sync_harness.py` y verificado con `ci_local.py run` en verde. Rollback (`< 2 min`): `git revert` del squash en `main` y `python scripts/py/sync_harness.py`.

---

## 2026-12-14: Arquitectura Quarantine-then-Act y bookmarks atómicos (#249)

1. **Subagentes lectores en cuarentena (`CA-01`)**: formalizados [`agents/quarantine-reader.md`](../agents/quarantine-reader.md) (sincronizado a `aecb-cc/agents/` e incluido en `aecb-sync.{ps1,sh}`) y [`aecb-secdev/agents/secdev-quarantine-reader.md`](../aecb-secdev/agents/secdev-quarantine-reader.md) con `tools: Read, Grep, Glob`, `disallowedTools` explícito para escritura/shell/red, `model: flash`, `effort: low` y salida estrictamente `untrusted`. Reforzado [`workspace_audit.py`](../scripts/py/workspace_audit.py) con `_tools_block(frontmatter)` para validar herramientas sin falsos positivos sobre `disallowedTools`.
2. **Cursores atómicos e idempotentes (`CA-02`)**: creado [`scripts/py/bookmarks.py`](../scripts/py/bookmarks.py) (stdlib `0 $`) con `file_lock` + mutex intra-proceso + reintentos Windows NTFS + `write_atomic` + `redact_secrets` + recuperación ante `.agents/bookmarks.json` corrupto; integrado en [`drift_gc.py`](../scripts/py/drift_gc.py) (`drift_gc` y `AGENT_JSON_NAMES`) y [`backlog_gh.py`](../scripts/py/backlog_gh.py) / [`backlog.py`](../scripts/py/backlog.py) (`backlog_gh_sync` y `--incremental`), además de soportar la fuente `triage`.
3. **Documentación, paridad y verificación (`CA-03`, `CA-04`)**: actualizados [`rules/AGENTS.md`](../rules/AGENTS.md), [`aecb-secdev/skills/secdev-appsec-controls/SKILL.md`](../aecb-secdev/skills/secdev-appsec-controls/SKILL.md) (con [`quarantine-then-act.md`](../aecb-secdev/skills/secdev-appsec-controls/references/quarantine-then-act.md)), [`aecb-secdev/commands/secdev-triage.md`](../aecb-secdev/commands/secdev-triage.md), los manifiestos de `aecb-secdev` y [`harnesses.json`](../harnesses.json). Verificado con [`test_bookmarks.py`](../scripts/py/tests/test_bookmarks.py), [`test_quarantine_and_bookmarks.py`](../scripts/py/tests/test_quarantine_and_bookmarks.py), `sonar_audit.py` Rating A y `sync_harness.py --check` `IN_SYNC`. Rollback (<2 min): `git revert` del PR + `sync_harness.py`.

---

## 2026-12-14: Automatización post-PR (`aecb pr-steward` / `/ship` local `$0`) (#248)

1. **Subcomando `aecb pr-steward` (`CA-01`, `CA-02`)**: añadidos [`pr_steward_ops.py`](../scripts/py/pr_steward_ops.py) y [`pr_steward.py`](../scripts/py/pr_steward.py) (espejados en `aecb-cc/scripts/py/`) e integración opt-in `--steward` en [`complete_task_pr.py`](../scripts/py/complete_task_pr.py). Inspeccionan PRs abiertas (`gh pr view/checks` + `gh api`), detectan fallos de `ci_local.py`, conflictos de rebase (`git merge-tree`) y comentarios pendientes, y respetan `workflow.mode` (`manual` propone y pregunta; `auto` corrige con tope `max_iters` y nunca fuerza merge con checks en rojo).
2. **Límites declarables y parada segura (`CA-03`)**: registrada la clave `pr_steward` en [`aecb_config.py`](../scripts/py/aecb_config.py) (`max_iters`, `spend_cap_usd` equivalente a `Steward spend cap`, `max_minutes`, `token_cap`, `step_timeout_s`, `auto_rebase`) y añadido `aecb pr-steward stop` (`clear-stop`, `status`) con escritura atómica en `.agents/` y `git rebase --abort` seguro sin mutar trabajo.
3. **Paridad `aecb-agy` ↔ `aecb-cc` y pruebas (`CA-04`)**: creados [`aecb-agy/skills/pr-steward/SKILL.md`](../aecb-agy/skills/pr-steward/SKILL.md), [`aecb-cc/commands/pr-steward.md`](../aecb-cc/commands/pr-steward.md) y la plantilla [`aecb-cc/project-template/.claude/skills/steward/SKILL.md`](../aecb-cc/project-template/.claude/skills/steward/SKILL.md), declarando capacidades y asimetría `skillOverrides` (`ship-local: off`, `steward: off`) en [`harnesses.json`](../harnesses.json). Suite TDD en [`test_pr_steward.py`](../scripts/py/tests/test_pr_steward.py) con SonarQube Rating A (`0` violaciones) y `sync_harness.py --check` `IN_SYNC`. Rollback (<2 min): `git revert` del PR.

---

## 2026-12-14: `REVIEW.md` por Módulo, Clasificador de Riesgo de PR y Bucle Incident -> Eval (#247)

1. **Contrato `REVIEW.md` por módulo (`CA-01`)**: creada la plantilla genérica [`aecb-cc/project-template/REVIEW.md`](../aecb-cc/project-template/REVIEW.md) con secciones `Bloqueantes`, `Nits ignorables` (tope `5`) y `Evidencia exigida`, copia no destructiva en `install.ps1` / `install.sh`, y validación en [`doc_templates.py`](../scripts/py/doc_templates.py) y [`workspace_audit.py`](../scripts/py/workspace_audit.py).
2. **Clasificador determinista de riesgo de PR (`CA-02`)**: [`complete_task_pr.py`](../scripts/py/complete_task_pr.py) clasifica el diff en `bajo|medio|alto` según rutas sensibles (`seguridad`, `auth`, `migraciones`, `infra`, `hooks/`), localiza los `REVIEW.md` aplicables por módulo e inserta `## Riesgo de revisión` en el cuerpo de la PR y en `--review-only`.
3. **Bucle `Incident -> Eval` (`CA-03`)**: [`generate_postmortem.py`](../scripts/py/generate_postmortem.py) (`--register-eval`) y [`audit_eval.py`](../scripts/py/audit_eval.py) (`--register-incident`, `--register-postmortem`, `--register-revert`, `--regressions-only`) registran y validan incidentes y *reverts* en [`.governance/eval-bank.json`](../.governance/eval-bank.json) a coste `0 $`. Espejo `aecb-cc/` actualizado con [`sync_harness.py`](../scripts/py/sync_harness.py) y capacidades declaradas en [`harnesses.json`](../harnesses.json). Rollback (<2 min): `git revert` del PR.

---

## 2026-12-13: Ciclo de Ingeniería Común `Ideas -> To-Do -> Testing -> Feature -> Bug Hunting -> Doc`

1. **Plan maestro de Master (Fase I)**: todos los proyectos siguen el ciclo `Ideas -> To-Do -> Testing -> Feature -> Bug Hunting -> Doc`; las 4 fases documentales generan los artefactos de cada etapa. Regla en [`rules/AGENTS.md`](../rules/AGENTS.md), tabla en la skill `engineering-lifecycle`, diagrama Mermaid en el [`README.md`](../README.md) y sección 0 de [`MANUAL_WORKFLOW.md`](00-governance/MANUAL_WORKFLOW.md).
2. **Prioridad de issues** `feat > others > security > docs` y **gate de despliegue**: tras cada despliegue en `sandbox` o `live` todas las cards deben responder; una card que falla bloquea el despliegue hasta arreglar la causa raíz de su endpoint. Rollback (<2 min): `git revert` del PR.

---

## 2026-12-13: `SECURITY.md` como Código en Todos los Proyectos (`DOC-21`)

1. **Master aprobó la propuesta (D1–D5)**: cada repo genera su `SECURITY.md` desde `.governance/security-surface.json` con las plantillas canónicas `SECURITY.md.tmpl` y `SECURITY.component.md.tmpl`; home-lab añade una ficha por componente. Épica [#237](https://github.com/AECB75/aecb/issues/237).
2. **`security_md.py write|check`** con las reglas `SM-01` a `SM-05` (presencia, deriva, fugas, caducidad y cobertura de routers); nuevo check `DOC-21` en los dos doctores y paso `security_md` en `ci_local`. Las cadenas prohibidas (dominio real) viven en la capa de confianza, no en el repo.
3. **Canal de reporte**: aecb (público) usa *Private vulnerability reporting*; fractal y home-lab (privados) una issue con el nuevo label `security`. Manual: [`MANUAL_security_md.md`](04-operations/runbooks/MANUAL_security_md.md). Rollback (<2 min): `git revert` del PR.

---

## 2026-12-13: Borrado de la Migración Heredada (`aecb_migrate*.py`, `DOC-19`)

1. **Master: «borra todo lo legacy»**: se borran `aecb_migrate.py` y `aecb_migrate_llm.py` (raíz y espejo `aecb-cc`), sus tests, `MANUAL_aecb_migration.md` y `DGRM_aecb_plugin_migration_lifecycle.mmd`.
2. **Doctor**: se retira el check `DOC-19` (restos de la instalación anterior) de `doctor_core.py`, `doctor_checks.py`, `doctor_agy.py` y `doctor_claude.py`; el catálogo queda `DOC-01..DOC-18` + `DOC-20`.
3. **Instalación**: `install.{ps1,sh}` y `aecb-sync --repo` ya no lanzan la migración; `sync_harness.py` deja de copiarla y `audit_plugin_parity.py` pierde los guardianes de nombres anteriores, que solo confinaban esos nombres al migrador. Rollback (<2 min): `git revert` del PR.

---

## 2026-12-09: Labels Estándar de GitHub y Comunicación por Issues

1. **Fuente única [`.github/labels.json`](../.github/labels.json)** con el set común (`type:*`, `priority:*`, `status:*`, `agent:*`, cierre y `dependencies`) más los `area:*` de `aecb`, `fractal` y `home-lab`; [`sync_labels.py`](../scripts/py/sync_labels.py) renombra alias, crea, corrige y, solo con `--prune`, borra.
2. **Backlog**: `claim --gh` pone `agent:*`; `block`, `handoff`, `release` y `review` con `--gh` reflejan `status:blocked`/`status:handoff` y comentan con formato fijo. Las issues nuevas llevan `type:feat` por defecto (antes `enhancement,harness:both`) y `new_lifecycle_task.py` infiere el tipo de rama desde `type:*`.
3. **Plantillas** de issue y `project-auto-sync.yml` usan `type:*`. Manual: [`MANUAL_github_labels.md`](04-operations/runbooks/MANUAL_github_labels.md).

---

## 2026-12-06: Renombrado Canónico `aecb-*`, Contrato Multi-Addon (`DOC-20`) y Addon `aecb-secdev` ([ADR-0009](02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md))

1. **Renombrado unificado y distribución propia (`Etapa 1`)**: directorios y manifiestos migrados a [`aecb-agy/`](../aecb-agy/), [`aecb-cc/`](../aecb-cc/) (con 7 packs `aecb-<perfil>` en verde ante `claude plugin validate`), [`aecb-llm/`](../aecb-llm/) (servidor MCP `aecb-llm`, estado `.git/aecb-llm/`) y [`aecb-secdev/`](../aecb-secdev/), con iconos `512x512`, `README.md`, licencia `MIT` compartida (AECB Contributors + ECC Affaan Mustafa) y migración reversible (`aecb_migrate*.py --restore` + `DOC-19`). Cierre de Idea 4.
2. **Remediaciones `P-02` y contrato multi-addon (`Etapa 2`)**: [`agents/security-reviewer.md`](../agents/security-reviewer.md) actualizado a OWASP Top 10:2025 + API Security:2023; [`production-audit`](../skills/production-audit/SKILL.md) armonizado con la puerta no promediada `release-gate`; `require_vex_or_reachability_for_waiver` implementado en [`security_policy.py`](../scripts/py/security_policy.py) + [`security_governance.py`](../scripts/py/security_governance.py); `security_governance` conectado en [`ci_local.py`](../scripts/py/ci_local.py); [`workflow_skeleton.py`](../scripts/py/workflow_skeleton.py), [`audit_plugin_parity.py`](../scripts/py/audit_plugin_parity.py) y [`workspace_audit.py`](../scripts/py/workspace_audit.py) generalizados para `agents/` en addons; check `DOC-20` añadido en `doctor_core.py`, `doctor_agy.py` y `doctor_claude.py`.
3. **Addon autónomo `aecb-secdev` (`Etapa 3`)**: `6` skills lazy (`<= 140c`) + `references/`, `3` subagentes de solo lectura (`<= 120c`), `3` comandos (`/secdev-check`, `/secdev-triage`, `/secdev-gate`), `5` plantillas y `6` módulos Python stdlib `$0` (`secdev_core_bridge.py`, `secdev_privacy_audit.py`, `secdev_log_schema_check.py`, `secdev_http_audit.py`, `secdev_supply_hygiene.py`, `secdev_report_scaffold.py`) con SonarQube Rating A y operación autónoma sin core.

---

## 2026-12-06: Madurez Harness Engineering 12/12 — Bloques A–D (#205, #206, #207 y Bloque D)

1. **Bloque A — Ciclo de sesión cerrado (`#205`)**: [`feature_list.py`](../scripts/py/feature_list.py) (verificación determinista y redacción de secretos), [`session_init.py`](../scripts/py/session_init.py) (`SessionStart`), [`session_gate.py`](../scripts/py/session_gate.py) (`Stop` estricto en `auto`/épica y `warn` en `manual`, escritura atómica de `.agents/progress.md`) y guarda de integridad en [`hook_manifest_guard.py`](../scripts/py/hook_manifest_guard.py).
2. **Bloque B — Behaviour & Architecture Fitness (`#206`)**: [`mutation_gate.py`](../scripts/py/mutation_gate.py), [`arch_fitness.py`](../scripts/py/arch_fitness.py), pasos `arch`/`e2e`/`mutation` en `ci_local.py` con `SKIP` limpio y protección de *approved fixtures* en `hook_manifest_guard.py`.
3. **Bloque C — Guides computacionales, Runtime y GC (`#207`)**: [`codemod_gate.py`](../scripts/py/codemod_gate.py), [`runtime_probe.py`](../scripts/py/runtime_probe.py) (`ENV_ONLY_KEYS` `runtime.*`, tope `<= 4 KB`, redacción de secretos) y [`drift_gc.py`](../scripts/py/drift_gc.py) (`.agents/gc-report.json` vía `execute_sweep.py --gc`).
4. **Bloque D — Loops autónomos acotados y DAG (PR 4)**: [`autonomous_loop.py`](../scripts/py/autonomous_loop.py) (con *circuit breaker* tras fallos consecutivos y topes iteraciones/tiempo) y [`task_graph.py`](../scripts/py/task_graph.py) (validación DAG, orden topológico, fan-out sobre worktrees y fan-in con verificación). Plan y requisitos completos en [`REQ_aecb_harness_engineering_maturity.md`](06-backlog/plans/REQ_aecb_harness_engineering_maturity.md).

---

## 2026-12-04: Enlaces automáticos al repo y 4 secciones reales en GitHub Issues (#202)

1. **[`backlog_issue_body.py`](../scripts/py/backlog_issue_body.py)** (espejado en `claude/scripts/py/`): extrae `Motivación`, `Criterios de aceptación`, `Paridad` y `Artefactos` de cada tarea en `TODO.md`, hereda rutas documentales del bloque `> ...` bajo `## Épica:`, sanitiza remotos `origin` (sin credenciales) y formatea ficheros versionados (`git ls-files -z`) como enlaces HTTPS (`/blob/` o `/tree/`) dejando rutas futuras o inseguras como código.
2. **[`backlog.py`](../scripts/py/backlog.py)**: `issue_body_for` vuelca las 4 secciones reales (retrocompatible), `gh-sync` pide `body` en la misma llamada y actualiza issues abiertas que conserven una línea placeholder `- <rutas>` (desactivable con `--no-sync-bodies`, añadiendo `"updated"` al payload).
3. **[`new_lifecycle_task.py`](../scripts/py/new_lifecycle_task.py)**: `format_lifecycle_artifacts_comment()` emite enlaces clicables para artefactos versionados y código para borradores locales.

---

## 2026-12-04: Renombrado de harnesses/addon a `antigravity`, `claude` y `llm` y saneamiento documental (#201)

1. **Estructura simplificada**: directorios, `plugin_id` y destinos de instalación renombrados de `aecb-agy/`, `aecb-claude/` y `aecb-llm/` a `antigravity/`, `claude/` y `llm/` en `harnesses.json`, manifiestos, hooks, instaladores, scripts y tests.
2. **Documentación y enlaces**: añadida guía y diagramas Mermaid de `llm` en `README.md`, actualizada la tabla de trazabilidad en `doc/STATUS.md` (`#198`–`#200`) y reparados 55 enlaces rotos detectados por `map_docs.py`.

---

## 2026-12-04: Modos de operación `auto` y `manual` (#175)

1. **[`workflow_mode.py`](../scripts/py/workflow_mode.py)** (espejado): `workflow.mode` (`manual` por defecto). `auto` solo vale desde `env.json` o `AECB_WORKFLOW_MODE`; la capa de proyecto solo puede endurecer y el doctor avisa si pide `auto`.
2. **Guarda `mode` en `hook_pretool.py`** ([`hook_mode_guard.py`](../scripts/py/hook_mode_guard.py)): en `manual` pregunta antes de cada commit, push, PR, fusión o acción destructiva (`ask` / `force_ask`); en `auto` deja pasar commit, push y PR y sigue preguntando ante fusiones directas y acciones destructivas.
3. **`complete_task_pr.py`**: en `auto` no pregunta y fusiona solo si el gate de esa ejecución sale en verde (`--skip-gate` nunca fusiona). `self_improve.py --promote` toma el modo `auto` como confirmación; las otras 3 compuertas siguen.
4. Textos de «sin auto-merge» alineados (skill `engineering-lifecycle`, agente `lifecycle-coordinator`, plantilla de fase 4, `MANUAL_WORKFLOW.md`, `rules/AGENTS.md`).

---

## 2026-12-04: Automejora orientada a coste/rendimiento (#174)

1. **[`self_improve_score.py`](../scripts/py/self_improve_score.py)** (espejado): coste en tokens por sesión según el tier, rendimiento por repeticiones observadas y veredicto `promote`/`review`/`skip`.
2. **`self_improve.py --discover`** ordena por `ratio`, añade `cost_perf` al JSON y descarta candidatos no portables (rutas absolutas locales y `consumer_refs`), que tampoco se pueden promover.

---

## 2026-12-04: Auto-escaneo de stack del repositorio (#173)

1. **[`stack_detect.py`](../scripts/py/stack_detect.py)** (espejado en `claude`): detección determinista por nombres de fichero hasta dos carpetas, sin leer contenido ni escribir.
2. **`aecb-sync -Repo <repo> -Auto`** / **`--repo <repo> --auto`** y `repo_profiles.py install --auto|detect`: sin `.governance/aecb-profiles.json` instala los perfiles detectados (el lock guarda `source`); la declaración siempre manda.
3. **`SessionStart`** en Claude Code (contexto) y Antigravity (salida del hook): una línea de aviso si hay stack sin perfiles declarados ni instalados. Nunca instala por su cuenta ([ADR-0004](02-adr/ADR_aecb_0004_stack_profiles_declared_by_consumer_repo.md), punto 5).

## 2026-12-04: Conector LLM genérico como addon opcional `llm` (#172, #176–#181, #185, #186)

1. **Decisión** ([ADR-0008](02-adr/ADR_aecb_0008_aecb_llm_connector.md)): opción C. Addon opcional `llm/` con un solo servidor MCP para Claude Code y Antigravity, núcleo solo `/v1` contra un endpoint autenticado, conector local (`stdio`) o remoto (HTTP *stateless*) y proxy MCP apagado salvo registry en la capa de entorno.
2. **Harnesses**: sin dependencia del addon; lo localizan con `aecb_llm_locate.py` y lo ejecutan como proceso aparte. La guarda de privados (`aecb_private.py`) decide según el destino.
3. **Migración** desde el conector anterior con `aecb_migrate.py` (avisa antes de actuar, `--restore` deshace). DOC-16 comprueba versión del addon y nodo remoto; `usage --json` da las métricas de cambio de fase.
4. **Documentación**: [`MANUAL_aecb_llm.md`](04-operations/runbooks/MANUAL_aecb_llm.md) (contrato del gateway, modo remoto, proxy, modelo compartido con la cola de Ollama), [`LLM_GOVERNANCE.md`](00-governance/LLM_GOVERNANCE.md) 2.0.0 y diagramas del estado actual.

---

## 2026-12-03: 6.0.0 Rename a `aecb`, registro `harnesses.json` y migración sin legado (#163, #164)

1. **Arquitectura `aecb` 6.0.0** ([ADR-0007](02-adr/ADR_aecb_0007_rename_and_harness_registry.md)): raíz genérica no instalable, registro [`harnesses.json`](../harnesses.json) validado por [`harness_registry.py`](../scripts/py/harness_registry.py) y espejado con [`sync_harness.py`](../scripts/py/sync_harness.py).
2. **Doctor único y migración**: `/aecb-doctor --harness agy|claude|all` con `DOC-19` y `aecb_migrate.py` (`M-1..M-7`, plan con confirmación; retirados en `#236`). Versión `6.0.0` alineada en todos los manifiestos.

---

## 2026-12-03: Ranura `local_model.code` y tareas de codificación básica `code_*` con prompts en `aecb-local`

1. **`local_model.py` y `local_model_mcp.py`**: añadida ranura agnóstica `local_model.code` (`AECB_LOCAL_CODE_MODEL`), `strict_code_model`, parámetro opcional `model_role` (`auto|tool|code`) con cadena de fallback `code -> only -> tool`, entrada opcional sin `paths`/`text` para tareas generativas y 4 tareas de codificación básica (`code_gen`, `code_refactor`, `code_test`, `code_prompt`) con `params.prompt`.
2. **Paridad, gobernanza y tests**: añadida suite `test_local_model_code.py` (hoy consolidada en `llm`), espejado completo en `claude/` y actualizados `LLM_GOVERNANCE.md`, `rules/AGENTS.md` y `skills/aecb-local/SKILL.md`.

---

## 2026-12-02: Manifiestos, auditoría documental y hooks alineados (#143)

1. **Manifiestos**: `package.json` raíz en `5.2.0` y `claude/package.json` sin el `main` que apuntaba a un `CLAUDE.md` inexistente.
2. **Hooks**: `hooks.json` (Antigravity) mantiene `python` a secas (asimetría declarada y comprobada en [`audit_plugin_parity.py`](../scripts/py/audit_plugin_parity.py) hasta validarla en #122) e sube a 30 s el timeout del linter; los `PreToolUse` siguen en 5 s y el reciclado de worktrees se queda en 30 s, el máximo que admite `security_audit.py`.
3. **`audit-docs.py --scope full` en verde**: ignora `.claude/worktrees/`, no toma los nombres de rama por rutas, `ADR-0006` indexado y 7 enlaces rotos reparados.
4. **Post-mortems**: los 4 que seguían siendo la plantilla pasan a [`05-post-mortems/archive/`](05-post-mortems/archive/README.md) y `workspace_audit.py` avisa de los nuevos sin rellenar. Las operaciones de la máquina de desarrollo van a [`MANUAL_local_maintenance.md`](04-operations/runbooks/MANUAL_local_maintenance.md).

---

## 2026-12-02: Fugas DOC-17 y estado persistente con lock común (#142)

1. **Lock común [`file_lock.py`](../scripts/py/file_lock.py)** (extraído de `backlog.state_lock`, espejado en `claude`): lock entre procesos con `O_EXCL` que solo rompe un lock viejo si su dueño ya no vive, y escritura atómica con `NamedTemporaryFile` + `os.replace`. Lo usan `backlog.py`, `local_model_telemetry.py` y `self_improve.py`.
2. **Estado persistente**: `backlog.py done` actualiza estado, `[x]` (relocalizado por ID de tarea) y archivado bajo el mismo lock; la telemetría de `aecb-local` escribe bajo lock y acota los prompts por sesión (`session_log_max_prompts`, 200); `observations.jsonl` se recorta bajo lock y `discovered_candidates.json` se escribe de forma atómica.
3. **DOC-17**: `consumer_refs.py` lleva patrones genéricos versionados (rutas de usuario, UUIDs en `doc/`, dominios privados) y la lista concreta sale de `.governance/aecb.json` hacia `env.json`; `doc/STATUS.md` ya no publica IDs de sesión (`live_status` los sustituye por ordinales); el nombre del usuario pasa a "mantenedor" en ADR, planes y post-mortems, y `generate_postmortem.py` firma con el rol (`AECB_AUTHOR_ROLE`) en lugar de `git user.name`.

---

## 2026-12-02: Guardas de hooks y despachador único PreToolUse (`#141`, PR 2 del parcheo de seguridad)

1. **`hook_pretool.py`**: un solo proceso Python por llamada ejecuta `hook_safety`, la guarda de worktree y `local_private_guard` (antes tres procesos); fail-open por guarda y `--guards` por matcher en Antigravity.
2. **`hook_safety.py`**: borrado recursivo de raíces con cualquier orden de flags (`rm`, `Remove-Item`), `DROP TABLE`/`TRUNCATE` desde clientes SQL, flush de firewall y `Format-Volume`; con JSON roto aplica los patrones al comando en bruto.
3. **Guarda de worktree**: el gestor solo se exime como única llamada directa; `git -c`, `config`, `remote` y `reflog` que escriben, y `find -delete/-exec` y `sort -o`, ya no cuentan como lectura.
4. **`local_private_guard.py`**: cubre `Grep`/`grep_search` sobre carpetas con privados y comandos de shell que los nombran. `audit_plugin_parity.py` comprueba que los scripts de los hooks existen.

---

## 2026-12-02: Capas de configuración de confianza (`#141`, PR 1 del parcheo de seguridad)

1. **`aecb_config.ENV_ONLY_KEYS`**: `local_model.url`, `local_model.session_sink`, `local_model.log_redact_private` y `paths.workspace` solo se aceptan del entorno (`env.json` o `AECB_*`); la capa de proyecto las ignora y DOC-17 avisa. Cierra la exfiltración por *session sink* con token de cualquier variable de entorno.
2. **Solo endurecer**: `private_globs` se une entre capas y `private_policy` toma la más estricta. URL de Ollama y del sink solo `http`/`https` sin credenciales; `token_env` exige el prefijo `AECB_`.
3. **MCP `aecb-local`**: `root` confinado a las raíces del cliente o, sin ellas, a la carpeta del servidor y `paths.workspace`. Requisitos en [`REQ_aecb_security_stability_patch.md`](06-backlog/plans/REQ_aecb_security_stability_patch.md).

---

## 2026-11-29: Sistema DAFO, `gh_projects_sync.py`, `launch_task_session.py` y limpieza documental

1. **Sistema DAFO transversal**: incorporadas [`TEMPLATE_DAFO_PROYECTO.md`](00-governance/templates/TEMPLATE_DAFO_PROYECTO.md), [`TEMPLATE_DAFO_PLAN.md`](00-governance/templates/TEMPLATE_DAFO_PLAN.md), sección `Análisis DAFO` en [`02_PLAN_ACCION_ARQUITECTURA.md`](00-governance/templates/02_PLAN_ACCION_ARQUITECTURA.md), fases `--phase DAFO|DAFO_PLAN` en [`new_lifecycle_task.py`](../scripts/py/new_lifecycle_task.py) y matriz inicial [`DAFO.md`](00-governance/DAFO.md).
2. **Sincronización local de GitHub Projects v2 (`$0`)**: creado [`gh_projects_sync.py`](../scripts/py/gh_projects_sync.py) (espejado en `claude`) e integrado en [`complete_task_pr.py`](../scripts/py/complete_task_pr.py) para mover ítems a `In Review` al abrir PR y a `Done` al fusionar, más reconciliación masiva (`--all`) y limpieza de referencias heredadas en `project-auto-sync.yml`.
3. **Sesiones y saneamiento**: integrado [`launch_task_session.py`](../scripts/py/launch_task_session.py), purgados worktrees legacy, corregida fuga `consumer_refs` en `test_launch_task_session.py` y actualizados `INDEX.md`, `STATUS.md`, `rules/AGENTS.md` y `engineering-lifecycle/SKILL.md`.

---

## 2026-11-29: Gobernanza, telemetría `.json` y mejoras MCP de `aecb-local`

1. **`local_model_telemetry.py`**: registro atómico por sesión en `.git/aecb-local/sessions/<session_id>.json` (prompts, respuestas y `analytics`) con redacción automática de `private_globs` (`[REDACTED: private_glob]`), rotación configurable, retrocompatibilidad con `usage.jsonl` y *session sink* HTTP fail-open (`SessionImportRequest`) tras `local_run` y en hook `Stop`.
2. **MCP y privacidad**: `local_status` visible en `auto`/`tool`/`only` (`[]` solo en `off`), resolución de workspace vía `root` / `roots/list`, `listChanged`, validación JSON con 1 reintento, matchers `read_file` (Antigravity) y `NotebookEdit` (Claude Code) en `local_private_guard.py` con política `ask|block`, y registro automático en `install.ps1`/`install.sh`.
3. **Gobernanza y documentación**: nuevo estándar [`LLM_GOVERNANCE.md`](00-governance/LLM_GOVERNANCE.md), diagrama [`DGRM_aecb_local_llm_telemetry_flow.mmd`](01-architecture/dgrms/DGRM_aecb_local_llm_telemetry_flow.mmd), actualización de `README.md`, manuales y cierre de [`PM_fix_aecb_local_model_env_fallback_20261125_220641.md`](05-post-mortems/PM_fix_aecb_local_model_env_fallback_20261125_220641.md).

---

## 2026-11-25: Telemetría viva de sesiones, catálogo y trazabilidad Two-Tier (Opción B)

1. **`live_status.py` y `live_status_render.py`**: nuevo motor Python stdlib (espejado en `claude/scripts/py/`) conectado a los hooks `SessionStart` y `Stop` de ambos plugins (`hooks.json` y `claude/hooks/hooks.json`).
2. **Estado vivo sin ruido en Git**: los hooks refrescan `.agents/LIVE_TELEMETRY.md` (gitignored, caché incremental por hash SHA-256 + `mtime/size`) dentro del worktree del agente (`<repo>-antigravity` / `<repo>-claude`) con telemetría de Antigravity (`session_token_monitor` / `aecb_ui`) y Claude Code (`aecb_statusline`), sanitizando `consumer_refs`.
3. **`doc/STATUS.md`**: `live_status.py sync` mantiene actualizados el catálogo dinámico, las métricas de tokens, la instantánea de sesiones y la trazabilidad arquitectónica desde Two-Tier (`ADR-0001` → `ADR-0004` → `v5.2.0`).
4. **Aislamiento de sesión por tarea (`1 tarea TODO / issue = 1 sesión nueva en su <repo>`)**: formalizada de forma agnóstica (`DOC-17`) en `rules/AGENTS.md`, `skills/shared-backlog/SKILL.md`, `skills/todo-lifecycle/SKILL.md`, `claude/commands/aecb-todo.md` y sus espejos en `claude`.

---

## 2026-11-25: 5.2.0 Configurar los modelos locales de una máquina en un paso

1. **`local_model.py setup`**: guarda `local_model.*` (URL y modelos `tool`, `only`, `fim`) en el `env.json` de la
   máquina (`AECB_ENV_DIR` o `--env-dir`) sin tocar el resto, avisa de los modelos que faltan en Ollama y los
   descarga con `--pull`, y registra `aecb-local` en Antigravity con el Python actual. Disponible en `/aecb-local`
   y en la skill `aecb-local`. El plugin sigue sin nombres de modelo.
2. **Backlog**: la reinstalación de claude y los doctores quedan apuntados en la tarea de #122, sin ejecutar.

---

## 2026-11-25: 5.1.1 El servidor MCP del modelo local vuelve al plugin

1. **Revierte 5.1.0 (#131)**: el servidor `aecb-local` es código genérico y depende de `local_model.py`, así que
   vuelve al plugin (`claude/.mcp.json` y `local_model.py register-agy`). La configuración del equipo
   (modelos, URL, `local_model.mode`) sigue en la capa de entorno; con `auto` y sin Ollama no expone herramientas.

---

## 2026-11-25: 5.0.0 Plugin agnóstico, modelo local, plantilla común y paridad de UI

Versión mayor: se retiran los envoltorios `.ps1`/`.sh` y los comandos cambian de nombre (ver
[`MANUAL_scripts_and_token_optimization.md`](04-operations/runbooks/MANUAL_scripts_and_token_optimization.md) §2).

### Hitos y Decisiones Materiales

1. **Configuración externa y plugin agnóstico (#103)**: capas de `aecb_config` (proyecto, entorno, variables)
   y DOC-17 (#99). Ni datos de proyectos consumidores ni de máquinas: `consumer_refs` falla en CI si reaparecen
   (#121). Sincronización dura con manifiesto de hashes y `--hard` (#125). Un solo lanzador `aecb <comando>`
   en lugar de 26 envoltorios, y el paquete `claude-shared` para lo común a varios stacks (#126). Topes de
   tokens comprobados en CI (#127).
2. **Modelo local con Ollama (#80)**: servidor MCP `aecb-local` e interruptores `auto/off/tool/only` (#110),
   guarda de ficheros privados, DOC-16 y bench (#111), modo solo local y autocompletado (#112).
3. **Plantilla genérica y paridad (#91)**: presupuesto 0 $ con CI local en `pre-push` y Actions apagadas
   (#113). Plantilla base con puntos de extensión (#114). Issues, PR y TODO con las mismas secciones (#115).
   Esqueleto común de workflows (#117), obligatorio también en los 224 heredados de ECC desde #97. Fase 4 con
   motor Python único (#118) y hooks con un solo motor en los dos plugins (#120).
4. **UI (#116)**: status line, avisos de escritorio, `ccusage` opcional y extensiones de VS Code (#119).
   Uso de tokens en Antigravity con `/aecb-ui usage` (#128). Status line del CLI de Antigravity, aviso de
   confirmación y duración del turno (#129).
5. **Revisión final (#97)**: Antigravity tiene `SessionStart` (recicla el worktree y repara la status line) y
   `force_ask` para ficheros privados. Se borran los REQ y PLAN ya implementados (quedan en git) y los
   post-mortems duplicados. Versión 5.0.0 en los dos plugins.

---

## 2026-11-22: 4.4.0 Un Worktree Fijo por Agente (ADR-0006)

### Hitos y Decisiones Materiales

1. **Worktrees por agente**: [`agent_worktree.py`](../scripts/py/agent_worktree.py) (+ `agent-worktree.ps1`/`.sh`) crea `<repo>-antigravity` (Antigravity) y `<repo>-claude` (Claude Code) junto al checkout principal, que queda para el mantenedor. `recycle` limpia el worktree tras el merge, copia los `.env`, regenera `node_modules`/`.venv` y actualiza el principal con `--ff-only` si está limpio; nunca borra trabajo sin guardar.
2. **Guarda**: hooks PreToolUse en ambos harnesses (`worktree_guard.py`, `agent-worktree.ps1 guard`) impiden escribir fuera del worktree propio y el worktree nativo de Claude Code.
3. **Integración**: `complete-task-pr.ps1` recicla en lugar de `git checkout -f main` cuando corre en un worktree de agente; `backlog.py` crea la rama en el worktree del agente, suelta la rama en `handoff` y recicla en `claim`/`done`; la rama por defecto usa el nombre del checkout principal. `SessionStart` de `claude` recicla y avisa si la sesión está fuera de su worktree.
4. **Superficie y gobernanza**: `/aecb-worktree`, skill `agent-worktrees` (perfil `generic`), check `DOC-15` en los dos doctors, regla Tier 1 en `rules/AGENTS.md` §2, [ADR-0006](02-adr/ADR_aecb_0006_agent_worktrees.md) y [`MANUAL_agent_worktrees.md`](04-operations/runbooks/MANUAL_agent_worktrees.md).

---

## 2026-11-21: 4.3.0 Backlog Compartido entre Claude Code y Antigravity (ADR-0005)

### Hitos y Decisiones Materiales

1. **Backlog común**: [`backlog.py`](../scripts/py/backlog.py) (+ `backlog.ps1`/`backlog.sh`) gestiona `TODO.md` para los dos agentes: `claim` exclusivo con caducidad de 4 h, `checkpoint`, `handoff` con nota `quick/HANDOFF_<id>.md`, `review`/`block`/`release`/`done` y épicas (`epic add|sync|close`). El estado vivo está en `.git/aecb-backlog/state.json`, común a todos los worktrees; `claim --worktree` permite trabajar a la vez en tareas distintas.
2. **Claude Code**: comandos `/aecb-todo`, `/epic-decompose`, `/epic-claim`, `/epic-sync`, `/epic-close`; hooks de checkpoint en `Stop`/`PreCompact`, relevo en `SessionEnd` y resumen del backlog en `SessionStart`. `claude` incluye ahora `backlog.py`, `archive_todo.py`, `sync_ideas_todo.py` y `new_lifecycle_task.py`.
3. **Antigravity**: skill `shared-backlog` (perfil `generic`, también en el núcleo de `claude`) y checkpoint en el hook `Stop`.
4. **Gobernanza**: regla nueva en `rules/AGENTS.md` §2.3; `dev-team` y `story-lifecycle` apuntan al backlog compartido en lugar de GitHub Issues. Requisitos y plan en `doc/06-backlog/plans/`, decisión en [ADR-0005](02-adr/ADR_aecb_0005_shared_backlog_multi_harness.md), manual en [`MANUAL_shared_backlog.md`](04-operations/runbooks/MANUAL_shared_backlog.md).

---

## 2026-11-21: claude 4.2.1 Corrige las Herramientas de Cuatro Subagentes

### Hitos y Decisiones Materiales

1. **Herramientas de Claude Code**: `lifecycle-coordinator`, `sync-aligner`, `tdd-guide` y `todo-archiver` declaraban herramientas con nombres de Antigravity (`read_file`, `run_command`, `view_file`…) que Claude Code no reconoce, así que se quedaban sin herramientas; ahora usan `Read`, `Write`, `Edit`, `Bash`, `Grep` y `Glob` en `agents/` y en la copia de `claude/agents/`.

---

## 2026-11-21: Convención de Ramas Aplicada También en Claude Code

### Hitos y Decisiones Materiales

1. **Causa**: Claude Code creaba ramas con su propio esquema (`claude/project-thread-*`) porque el repo no tenía `CLAUDE.md` (solo `AGENTS.md`, que lee Antigravity) y el índice del hook `SessionStart` reducía la regla *Mandatory Branch Naming* a su etiqueta. `complete-task-pr` rechazaba esas ramas y el CI de los PR #50 y #52 fallaba.
2. **Reglas**: nuevo [`CLAUDE.md`](../CLAUDE.md) que importa `AGENTS.md` y explica cómo publicar desde una rama asignada por el entorno (`git push -u origin HEAD:<tipo>/<proyecto>/<nombre>`). `AGENTS.md`, la plantilla de proyecto de `claude` y la skill `git-workflow` (que usaba `feature/*`) recogen el formato `<tipo>/<proyecto>/<nombre>`. El índice de `SessionStart` mantiene completo el texto de la regla de ramas.
3. **Guardarraíl simétrico**: [`validate_branch.py`](../scripts/py/validate_branch.py) añade `--git-command`, que detecta las ramas que crea, renombra o publica un comando (`checkout -b`, `switch -c`, `branch`, `branch -m`, `push`; ignora borrados y tags). Lo usan el hook PreToolUse de `aecb` (`safety-check.ps1`) y el de `claude` (`safety_check.py`, con `validate_branch.py` espejado), que deniegan nombres fuera de convención.

---

## 2026-11-21: claude 4.2.0 en Paquetes por Perfil para Reducir Tokens

### Hitos y Decisiones Materiales

1. **Núcleo ligero**: [`sync_harness.py`](../scripts/py/sync_harness.py) solo copia al plugin `claude` el perfil `generic` (22 skills, 12 agentes); cada perfil de stack se publica como plugin opcional `claude-<perfil>` en `claude/packs/` y lo que no está en ningún perfil va a `claude-extras`. Antes el núcleo cargaba 169 skills, 49 agentes y 47 comandos en cada sesión (~8-10k tokens).
2. **Comandos repartidos**: los comandos que dependen de skills o agentes de un paquete viajan con él; se elimina el alias `/prp-pr` y `/code-review` pasa a `extras` (Claude Code ya trae uno).
3. **Reglas Tier 1**: el hook `SessionStart` inyecta un índice de `rules/AGENTS.md` (~2,3 KB en vez de 10 KB, que Claude Code recortaba) con la ruta del texto completo, y ya no se dispara en `resume`.
4. **Desacople**: se elimina `agents/sdk-synchronizer.md` (específico de `app`, que mantiene su propia copia) y `lifecycle-coordinator` deja de nombrar `app`.

---

## 2026-11-21: Perfiles de Stack Declarados por el Repositorio Consumidor (ADR-0004)

### Hitos y Decisiones Materiales

1. **Plugin desacoplado de `app`**: `aecb-sync.{ps1,sh}` sustituye las fases `infra`/`app`/`cluster`/`web` por perfiles de stack (`network-infra`, `java-spring`, `angular`, `go`, `python`) y retira `-TargetProject`; se elimina `netmiko-ssh-automation` (no existía en `skills/`).
2. **Modo repositorio**: `aecb-sync -Repo <repo>` / `--repo` delega en [`repo_profiles.py`](../scripts/py/repo_profiles.py), que lee `<repo>/.governance/aecb-profiles.json`, instala la unión de perfiles (sin `generic`) en `<repo>/.agents/`, registra un lock y mantiene un bloque gestionado en `.agents/.gitignore` para no versionar copias.
3. **ADR**: [ADR-0004](02-adr/ADR_aecb_0004_stack_profiles_declared_by_consumer_repo.md) reemplaza el Nivel 2 de ADR-0001. Pruebas en [`test_repo_profiles.py`](../scripts/py/tests/test_repo_profiles.py).

---

## 2026-11-21: Comandos de Diagnóstico `/aecb-doctor` y `/aecb-doctor`

### Hitos y Decisiones Materiales

1. **Dos doctors con paridad 1:1**: [`aecb_doctor.py`](../scripts/py/aecb_doctor.py) (Antigravity) y [`doctor_claude.py`](../aecb-cc/scripts/py/doctor_claude.py) (Claude Code) implementan el catálogo común `DOC-01..14` de [`doctor_core.py`](../scripts/py/doctor_core.py). [`audit_plugin_parity.py`](../scripts/py/audit_plugin_parity.py) falla si sus IDs divergen.
2. **Solo lectura por defecto**: `--fix` muestra el plan y aplica cada arreglo tras confirmarlo (`--yes` para no preguntar). Salida humana o `--json`; exit `0`/`1`/`2`.
3. **Manifiesto de instalación**: los instaladores escriben `.aecb-install.json` (harness, fase, versión, commit, repo de origen) con [`install_manifest.py`](../scripts/py/install_manifest.py).
4. **Puntos de entrada**: skill [`aecb-doctor`](../aecb-agy/skills/aecb-doctor/SKILL.md) (añadida a la fase `generic` y excluida del espejo de claude) y comando [`/aecb-doctor`](../aecb-cc/commands/aecb-doctor.md). Wrappers en `scripts/ps1/` y `scripts/sh/`. Requisitos y plan en `doc/06-backlog/plans/`; manual en [`MANUAL_aecb_doctor.md`](04-operations/runbooks/MANUAL_aecb_doctor.md).

---

## 2026-11-20: Paridad Real `claude` para Claude Code (Espejo, Hooks Python y Auditoría Estricta)

### Hitos y Decisiones Materiales

1. **Espejo generado dentro del plugin**: Claude Code solo carga archivos de la carpeta del plugin, así que [`sync_harness.py`](../scripts/py/sync_harness.py) copia `skills/` (169), `agents/` (49), `rules/AGENTS.md` y los motores Python de self-improve en `claude/`. Wrappers `scripts/ps1/sync-harness.ps1` y `scripts/sh/sync-harness.sh`.
2. **Hooks reescritos**: el `hooks.json` heredado llamaba a ~25 scripts Node inexistentes. Sustituido por hooks Python stdlib equivalentes a los de `aecb`: `SessionStart` (inyecta `rules/AGENTS.md`), `PreToolUse` safety gate, `PostToolUse` markdownlint y `Stop` self-improve.
3. **Limpieza**: retirados restos de otros harnesses (`hermes`, `codex`, `qoder`, `cursor`, `memory-persistence`, `agent.yaml`, `SOUL.md`, `.claude/` generado) y 50 comandos que dependían de scripts, skills o subagentes inexistentes. `CLAUDE.md` pasa a [`project-template/`](../aecb-cc/project-template/CLAUDE.md).
4. **Auditoría de paridad estricta**: [`audit_plugin_parity.py`](../scripts/py/audit_plugin_parity.py) ya no cuenta las skills de la raíz cuando falta `claude/skills/`; ahora detecta deriva de contenido, scripts de hooks ausentes, versión y marketplace.
5. **Frontmatter**: corregidas 5 skills con `description` YAML inválido (`module-regression`, `change-impact`, `context-and-decisions`, `prompt-caching-strategy`, `recursive-decision-ledger`). Versión `4.1.0` alineada en `plugin.json` raíz y `claude`.

---

## 2026-11-20: Cierre Maestro — Migración a `/aecb` (`Anything Everything Can Believe`), Nuevo `README.md`, Sincronización `claude` y Reinstalación Limpia (`Tarea 5.1`)

### Hitos y Decisiones Materiales

1. **Nuevo `README.md` Raíz y Sincronización `claude/`**:
   - Regenerado [`README.md`](../README.md) de raíz reflejando la arquitectura definitiva (`aecb` + `claude/`, `/doc` v2 con `.governance/docs-map.json`, `scripts/{py,ps1,sh}/tests/`, motor `self_improve.py`, instalación manual `install.ps1` / `install.sh` y paridad CLI 1-a-1).
   - Sincronizados [`claude/README.md`](../aecb-cc/README.md) y [`claude/project-template/CLAUDE.md`](../aecb-cc/project-template/CLAUDE.md) con paridad verificada al 100% mediante [`audit_plugin_parity.py`](../scripts/py/audit_plugin_parity.py).
2. **Cutover a `<padre>\aecb` Conservando Historial Git y Reinstalación Limpia del Plugin**:
   - Construido y sincronizado `<padre>\aecb` conservando el historial Git íntegro y el remoto renombrado `https://github.com/AECB75/aecb.git`.
   - Reinstalado limpiamente el plugin global en `~/.gemini/config/plugins/antigravity` mediante `install.ps1 -Target agy -Profile minimal` y superadas todas las compuertas (`pytest` 154/154, `audit-workspace.ps1 -Clean`, `audit-plugin-parity.ps1`, `map-docs.ps1`, `audit-docs.py`, `lint-markdown.ps1 -CheckOnly`, SonarQube Rating A).

---

## 2026-11-20: Limpieza de Raíz, Consolidación Final de `scripts/`, Compactación de `rules/AGENTS.md` (< 12 KB) y Paridad `claude` (`Tarea 0.4`)

### Hitos y Decisiones Materiales

1. **Consolidación Final de `scripts/{py,ps1,sh}/tests/` y Purga de Raíz**:
   - Eliminados los directorios proxy heredados `scripts/bin/` y `scripts/aecb/`, junto con los scripts `scripts/*.js` y `scripts/lib/` del antiguo instalador Node.js.
   - Purgados en raíz `manifests/`, `schemas/`, `templates/` (reubicando la plantilla opcional Gemini MCP en `skills/gemini-deep-ops/templates/gemini-mcp/`), `.gemini/GEMINI.md`, `plugin.json`, `VERSION`, `package-lock.json` y `.vscode/aecb.code-workspace`.
   - Trasladados `aecb-sync.ps1` y `aecb-sync.sh` a `scripts/ps1/aecb-sync.ps1` y `scripts/sh/aecb-sync.sh`, manteniendo en raíz `install.ps1` e `install.sh`.
2. **Compactación de `rules/AGENTS.md` (< 12 KB), `AGENTS.md` Raíz y Retiro de Copia Duplicada `aecb`**:
   - Fusionada `rules/pr-automerge-lifecycle.md` dentro de [`rules/AGENTS.md`](../rules/AGENTS.md) y compactado el archivo único a `< 12 KB` (~7.8 KB / ~2.050 tokens) delegando tutoriales a skills *lazy-loaded*.
   - Reducido [`AGENTS.md`](../AGENTS.md) de raíz a 14 líneas (~1 KB) preservando el marcador de Prompt Caching y retirada la copia duplicada `~/.gemini/config/plugins/antigravity` dejando únicamente `~/.gemini/config/plugins/antigravity`.
3. **Renombrado y Paridad Total `claude/`**:
   - Renombrado `aecb/` a `claude/`, actualizados `package.json` (`workspaces: ["claude"]`, retirado en Bloque 2 `#269`), `claude/package.json`, [`claude/.claude-plugin/plugin.json`](../aecb-cc/.claude-plugin/plugin.json) y [`audit_plugin_parity.py`](../scripts/py/audit_plugin_parity.py).

---

## 2026-11-20: Motor Unificado de Autodescubrimiento, Instintos a Doble Nivel y Automejora con Budget Gate (`Tarea 0.3`)

### Hitos y Decisiones Materiales

1. **Motor Unificado y Agnóstico (`scripts/py/self_improve.py` + `instinct_manager.py`)**:
   - Unificación de `auto-evolve.ps1`/`.sh`, `instinct_manager.py` y `agent-self-evaluation` en [`scripts/py/self_improve.py`](../scripts/py/self_improve.py) eliminando todo acoplamiento hardcodeado a `app` (`RF-05`).
   - Captura híbrida zero-overhead (`RF-01`): hook pasivo `Stop` en [`antigravity/hooks.json`](../aecb-agy/hooks.json) (`< 500 ms`, timeout `5s`, `0` tokens en prompt, retorno `{}` con aislamiento de fallos) y CLI manual (`--discover`, `--review`, `--promote`, `--capture-stop`, `--evaluate`).
   - Persistencia a doble nivel (`RF-02`): `<repo>/.agents/instincts/` (nivel proyecto) y `$PLUGIN_DATA/instincts/` (resuelto vía `AGY_PLUGIN_DATA`, `CLAUDE_PLUGIN_DATA` o `~/.gemini/config/plugins/antigravity/.data`).
2. **Sanitización AgentShield, Redacción de Secretos y Promoción por 4 Compuertas (`RF-03` & `RF-04`)**:
   - Redacción automática de credenciales (`Bearer`, `API_KEY`, `password`, GitHub/AWS/Google keys $\rightarrow$ `[REDACTED]`) y bloqueo de vectores de *prompt injection* antes de persistir o promover.
   - Promoción controlada por 4 compuertas (AgentShield, Hard Gate de presupuesto de [`workspace_audit.py`](../scripts/py/workspace_audit.py), *smoke-test* en directorio efímero y confirmación explícita `--confirm`).
3. **Consolidación de Skills Redundantes y Documentación**:
   - Consolidadas `continuous-learning`, `continuous-learning-v2` y `eval-harness` dentro de [`skills/agent-self-evaluation/SKILL.md`](../skills/agent-self-evaluation/SKILL.md) (descripción $\le 140$ caracteres) y [`eval-driven-development.md`](../skills/agent-self-evaluation/references/eval-driven-development.md).
   - Manual operativo en [`MANUAL_unified_self_improvement.md`](04-operations/runbooks/MANUAL_unified_self_improvement.md) y suite [`test_self_improve.py`](../scripts/py/tests/test_self_improve.py) (154/154 tests pasando, SonarQube Rating A).

---

## 2026-11-20: Estructura Documental `/doc` v2, `.governance/docs-map.json` y Paridad 1-a-1 Manual

### Hitos y Decisiones Materiales

1. **Nueva Arquitectura `/doc` v2 y Purga de Planes Obsoletos (`ADR-0003`)**:
   - Raíz de [`doc/`](INDEX.md) saneada a 4 archivos vivos (`INDEX.md`, [`CONTEXT.md`](CONTEXT.md), [`STATUS.md`](STATUS.md), [`LOG.md`](LOG.md)), eliminando la duplicidad de `doc/README.md`.
   - Creación de jerarquía numerada (`00-governance/` a `06-backlog/`) y convención transversal `<folder>/dgrms/` separando `.mmd`, `.puml` ([`UC_aecb_lifecycle_parity.puml`](03-domain-and-flows/dgrms/UC_aecb_lifecycle_parity.puml)) y `.bpmn` ([`BP_aecb_task_delivery.bpmn`](03-domain-and-flows/dgrms/BP_aecb_task_delivery.bpmn)).
   - Consolidación de `TEMPLATE_ADR.md` y `TEMPLATE_POSTMORTEM.md` en [`00-governance/templates/`](00-governance/templates/README.md), preservación de [`the-security-guide.md`](00-governance/references/the-security-guide.md) y renombre de `STACK_MODERNO_GOOGLE.md` a [`google-modern-stack.md`](00-governance/references/google-modern-stack.md).
2. **Resolvedor Parametrizado `docs_map.py` y Retrocompatibilidad `app`**:
   - Implementado [`scripts/py/docs_map.py`](../scripts/py/docs_map.py) con esquema `.governance/docs-map.json` v2, bloqueo estricto contra *path traversal* y *fallback* automático transparente hacia rutas heredadas de `app`.
   - Parametrizados todos los scripts (`archive_todo.py`, `sync_ideas_todo.py`, `new_lifecycle_task.py`, `generate_postmortem.py`, `map_docs.py`, `workspace_audit.py`, `complete-task-pr.ps1`/`.sh` y wrappers `.ps1`/`.sh`).
3. **Flujo Flexible y Paridad Manual 1-a-1 (`MANUAL_WORKFLOW.md`)**:
   - Habilitados los 4 puntos de entrada `[IDEAS -> REQ -> PLAN -> TODO]` en `new_lifecycle_task.py --phase` y completados wrappers Linux faltantes (`sync-ideas-todo.sh`, `generate-postmortem.sh`, `map-docs.sh`).
   - Documentados estándares en [`DOC_STANDARDS.md`](00-governance/DOC_STANDARDS.md) y matriz completa de terminal en [`MANUAL_WORKFLOW.md`](00-governance/MANUAL_WORKFLOW.md).

---

## 2026-11-20: Optimización Máxima de Tokens, Purga de Artefactos Muertos y Reestructuración `scripts/`

### Hitos y Decisiones Materiales

1. **Poda y Lazy-Loading de Reglas**:
   - Deduplicado `AGENTS.md` raíz (< 1 KB) como puntero ligero con marcador de Prompt Caching, consolidando `rules/` en `AGENTS.md` + `AGENTS.md` y migrando 37 reglas de stack a skills *on-demand* (incl. `typescript-patterns`).
2. **Reorganización Multi-Runtime `scripts/{py,ps1,sh}/tests/`**:
   - Separación limpia por runtime con suites dedicadas (`120/120` tests) y proxies retrocompatibles en `scripts/ps1/` y `scripts/py/`. Ver [`MANUAL_scripts_and_token_optimization.md`](04-operations/runbooks/MANUAL_scripts_and_token_optimization.md).

---

## 2026-11-20: Cierre Maestro — Migración a Anything Everything Can Believe (aecb) y Paridad con Claude Code

### Hitos y Decisiones Materiales

1. **Rebranding Maestro a Anything Everything Can Believe (`aecb`)**:
   - Rebranding estructural del ecosistema unificado a **Anything Everything Can Believe (`aecb`)**, manteniendo el historial Git completo (`git log` intacto).
   - Consolidación del subplugin para Anthropic Claude Code en `aecb/aecb/`, garantizando una arquitectura multi-harness coordinada y sin acoplamientos.
   - Actualización de identificadores en `plugin.json` (`name: aecb`, `displayName: Anything Everything Can Believe (aecb)`).
2. **Linter Automático de Paridad de Plugins (`audit_plugin_parity.py`)**:
   - Analizador de simetría estructural y de capacidades entre el plugin raíz `aecb` y el subplugin `aecb/`.
   - Verificación de consistencia de manifiestos, coincidencia de nombres e integración en el paso 7.6 de `complete-task-pr.ps1` y `complete-task-pr.sh`.
   - Wrappers `scripts/ps1/audit-plugin-parity.ps1` y `audit-plugin-parity.sh`.
3. **Calidad y Documentación**:
   - Manual operativo [`doc/manual/MANUAL_aecb_claude_parity_and_migration.md`](01-architecture/MANUAL_aecb_claude_parity_and_migration.md).
   - Suite de pruebas `test_audit_plugin_parity.py` con cobertura completa.
   - SonarQube Rating A (0 violaciones), markdownlint 100% compliant.

---

## 2026-11-20: Automatización de Despliegue Tagged y Sondas de Salud en git-flow-helper

### Hitos y Decisiones Materiales

1. **Pipeline de Despliegue Multi-Tier (`git-flow-helper.ps1` y `git-flow-helper.sh`)**:
   - Integración de los parámetros `-Deploy`, `-Environment [sandbox|live]` y `-DryRun` en la acción `promote`.
   - Soporte para despliegue físico desatendido en los hosts de proyecto consumidor: equipo local (`<ip>`) para SANDBOX y servidor Live (`<ip>`) para LIVE.
   - Verificación de sondas de salud (liveness probes con 3 reintentos x 5s) sobre contenedores recién recreados.
   - Protocolo de rollback automático desatendido en $< 2\text{ minutos}$ hacia el commit/tag anterior ante fallos en sondas.
2. **Ergonomía y Calidad**:
   - Modo de simulación `-DryRun` para comprobar el plan de ejecución sin mutaciones físicas.
   - Manual operativo [`doc/manual/MANUAL_multitier_deployment.md`](04-operations/runbooks/MANUAL_multitier_deployment.md).
   - Suite de pruebas [`scripts/py/tests/test_git_flow_deploy.py`](../scripts/py/tests/test_git_flow_deploy.py) con 3/3 tests pasando (total 111/111 superados al 100%).
   - SonarQube Rating A (0 violaciones), markdownlint 100% compliant.

---

## 2026-11-20: Validador de Congruencia Ingress Traefik, Split-DNS y Catálogo Portal

### Hitos y Decisiones Materiales

1. **Validador Trilateral de Congruencia (`validate_ingress_routes.py`)**:
   - Extracción léxica de hostnames en etiquetas Traefik (`docker-compose*.yml`), registros Split-DNS (`Corefile` de CoreDNS) y servicios catalogados en `/portal` (`cluster/cmd/server/main.go`).
   - Detección de subdominios huérfanos sin entrada en DNS o sin visibilidad en el portal.
   - Generador de sugerencias exactas de configuración (`--fix`) para Corefile y código Go.
   - Omisión limpia (`SKIPPED`, exit code 0) en repositorios sin infraestructura compose ni CoreDNS.
2. **Ergonomía CLI e Integración en Lifecycle**:
   - Wrappers multiplataforma `scripts/ps1/validate-ingress-routes.ps1` y `validate-ingress-routes.sh` con flags `--fix`, `--json` y `--no-strict`.
   - Integración como compuerta de validación previa en el paso 7.5 de `complete-task-pr.ps1` y `complete-task-pr.sh`.
3. **Calidad y Documentación**:
   - Manual operativo `doc/manual/MANUAL_ingress_routes_validator.md`.
   - Suite de pruebas `scripts/py/tests/test_validate_ingress_routes.py` con 6/6 tests pasando (total 108/108 superados al 100%).
   - SonarQube Rating A (0 violaciones), markdownlint 100% compliant.

---

## 2026-11-20: Analizador Estático de Bloqueos DDL y Concurrencia en PostgreSQL LTS

### Hitos y Decisiones Materiales

1. **Analizador Estático de Bloqueos DDL (`audit_pg_locks.py`)**:
   - Clasificación léxica de sentencias SQL en tres niveles de riesgo (`HIGH`, `MEDIUM`, `LOW`).
   - Detección de bloqueos críticos `ACCESS EXCLUSIVE` y reescritura de tablas (`DROP TABLE`, `TRUNCATE`, `DROP COLUMN`, `ALTER COLUMN TYPE`, `ADD CONSTRAINT` sin `NOT VALID`, y `DEFAULT` volátiles).
   - Detección de bloqueos `SHARE` sobre escrituras (`CREATE INDEX` y `DROP INDEX` sin `CONCURRENTLY`).
   - Sugerencias inmediatas de remediación segura para garantizar disponibilidad en PostgreSQL LTS multitenant.
   - Exclusión automática de directorios internos (`.git`, `node_modules`, `skills`, `.agents`) en escaneos de árbol.
2. **Ergonomía CLI e Integración en Lifecycle**:
   - Wrappers multiplataforma `scripts/ps1/audit-pg-locks.ps1` y `audit-pg-locks.sh` con flags `--file`, `--dir`, `--json` y `--no-strict`.
   - Integración en la compuerta de validación previa en el paso 7.4 de `complete-task-pr.ps1` y `complete-task-pr.sh`.
3. **Calidad y Documentación**:
   - Manual operativo `doc/manual/MANUAL_audit_pg_locks.md`.
   - Suite de pruebas `scripts/py/tests/test_audit_pg_locks.py` con 8/8 tests pasando (total 102/102 superados al 100%).
   - SonarQube Rating A (0 violaciones), markdownlint 100% compliant.

---

## 2026-11-20: Linter de Paridad Estática de Contratos entre Microservicios y SDK

### Hitos y Decisiones Materiales

1. **Analizador Estático de Paridad (`audit_sdk_parity.py`)**:
   - Extracción léxica de endpoints REST en controladores backend: Go (Gin, Chi, gorilla/mux), Python (FastAPI/Flask) y Java (Spring Boot `@GetMapping`, `@PostMapping`, etc.).
   - Extracción de rutas y métodos en clientes polyglot de `<repo>-sdk/` (TypeScript, Go, Python, Java).
   - Exclusión automática de endpoints internos de infraestructura (`/metrics`, `/health`, `/livez`, `/readyz`, `/debug/*`, `/ping`, `/favicon.ico`).
   - Omisión elegante (`SKIPPED`, exit code 0) en repositorios sin carpetas `services/` ni `<repo>-sdk/`.
2. **Ergonomía CLI e Integración en Lifecycle**:
   - Wrappers multiplataforma `scripts/ps1/audit-sdk-parity.ps1` y `audit-sdk-parity.sh` con flags `--json` y `--no-strict`.
   - Integración como compuerta de validación previa en el paso 7.3 de `complete-task-pr.ps1`.
3. **Calidad y Documentación**:
   - Manual operativo `doc/manual/MANUAL_sdk_parity_audit.md`.
   - Suite de pruebas `scripts/py/tests/test_audit_sdk_parity.py` con 6/6 tests pasando (total 94/94 pasando al 100%).
   - SonarQube Rating A (0 violaciones), markdownlint 100% compliant.

---

## 2026-11-20: Reubicación y Estandarización de Plantillas Documentales (ADR y Post-Mortem)

### Hitos y Decisiones Materiales

1. **Estandarización de Ubicaciones y Nombres Canónicos**:
   - `doc/TEMPLATE_REQUISITOS_ARQUITECTURA.md` trasladado canónicamente a [`doc/adr/TEMPLATE_ADR.md`](00-governance/templates/TEMPLATE_ADR.md).
   - `doc/post-mortem/TEMPLATE_POSTMORTEM_5W.md` renombrado canónicamente a [`doc/post-mortem/TEMPLATE_POSTMORTEM.md`](00-governance/templates/TEMPLATE_POSTMORTEM.md).
2. **Refactorización de Referencias en Código y Documentación**:
   - Actualizadas referencias en `scripts/py/generate_postmortem.py` y `scripts/ps1/generate-postmortem.ps1` con retrocompatibilidad ante templates existentes.
   - Actualizadas referencias en `README.md`, `doc/INDEX.md`, `doc/README.md`, `.gemini/GEMINI.md`, `rules/common/development-workflow.md` y planes históricos.
3. **Calidad y Verificación**:
   - Suite [`scripts/py/tests/test_generate_postmortem.py`](../scripts/py/tests/test_generate_postmortem.py) con test específico de path por defecto.
   - 88/88 tests pasando, markdownlint 100% compliant, SonarQube Rating A.

---

## 2026-11-20: Promoción On-Demand de Skills Tier-2 a Tier-1

### Hitos y Decisiones Materiales

1. **Gestor de Promoción On-Demand (`skill_promotion.py`)**:
   - Copia dinámica de skills especializadas de `skills/<name>` a `~/.gemini/config/plugins/antigravity/skills/<name>`.
   - Validación estricta de frontmatter (`description` $\le 140$ caracteres).
   - Protección de skills core de Tier 1 frente a sobreescritura o eliminación accidental.
   - Registro transaccional en `.active_promotions.json`.
2. **Utilidades de Ergonomía CLI (`scripts/ps1/`)**:
   - `enable-skill.ps1` y `enable-skill.sh` (promoción y flag `-List`).
   - `disable-skill.ps1` y `disable-skill.sh` (retirada limpia de skills temporales).
3. **Calidad y Documentación**:
   - Manual operativo [`doc/manual/MANUAL_skill_promotion.md`](04-operations/setup-guides/MANUAL_skill_promotion.md).
   - Suite [`scripts/py/tests/test_skill_promotion.py`](../scripts/py/tests/test_skill_promotion.py) con 87/87 tests pasando (100%).
   - SonarQube Rating A (0 violaciones), markdownlint 100% compliant.

---

## 2026-11-20: Telemetría Proactiva de Presupuesto en Sesión y Política de Compactación

### Hitos y Decisiones Materiales

1. **Monitor de Telemetría de Sesión (`session_token_monitor.py`)**:
   - Detección automática del transcript activo `transcript.jsonl` en la estructura de Antigravity brain.
   - Cálculo estandarizado de tokens acumulados (ratio $3.8\text{ chars/token}$) sobre inputs de usuario, respuestas del modelo, thinking y llamadas a herramientas.
   - Banderas CLI `--threshold <n>`, `--json` y `--alert-only`.
2. **Integración en Flujo de CI/PR (`complete-task-pr.ps1`)**:
   - Invocación automática al término de la integración de PR alertando con advertencia si la conversación supera los 45.000 tokens recomendando ejecutar `/compact`.
3. **Calidad y Documentación**:
   - Manual operativo [`doc/manual/MANUAL_session_token_telemetry.md`](04-operations/runbooks/MANUAL_session_token_telemetry.md).
   - Suite [`scripts/py/tests/test_session_token_monitor.py`](../scripts/py/tests/test_session_token_monitor.py) con 86/86 tests pasando (100%).
   - SonarQube Rating A (0 violaciones), markdownlint 100% compliant.

---

## 2026-11-20: Git Hooks Nativos e Instalador Determinista

### Hitos y Decisiones Materiales

1. **Hooks Git Locales (`scripts/py/hooks/`)**:
   - `pre-commit`: Hook POSIX sh que filtra archivos `.md` staged e invoca `lint-markdown.ps1 -CheckOnly` o `lint-markdown.sh --check-only`, impidiendo confirms con sintaxis rota.
   - `commit-msg`: Hook POSIX sh que invoca `format_commit.py --validate-file <path> --strict`, exigiendo Conventional Commits y cuerpo explicativo $\ge 20$ caracteres.
   - Soporte para variable de bypass de emergencia `GIT_HOOKS_BYPASS=1` y estándar Git `--no-verify`.
2. **Instalador Idempotente (`scripts/ps1/`)**:
   - `install-git-hooks.ps1` y `install-git-hooks.sh` con instalación determinista y soporte para desinstalación limpia con `-Uninstall` / `--uninstall`.
3. **Documentación y Calidad**:
   - Manual operativo [`doc/manual/MANUAL_git_hooks.md`](04-operations/setup-guides/MANUAL_git_hooks.md).
   - Suite [`scripts/py/tests/test_git_hooks.py`](../scripts/py/tests/test_git_hooks.py) con 83/83 tests pasando (100%).
   - SonarQube Rating A (0 violaciones), markdownlint 100% compliant.

---

## 2026-11-20: Optimización de Prompt Caching de Gemini 3.8 y Reordenamiento Estático de Reglas

### Hitos y Decisiones Materiales

1. **Reestructuración Binaria de `AGENTS.md` y `rules/AGENTS.md`**:
   - Separación formal en Bloque Estático Invariable (Google 5-Pillar, SRE, Security, Quality, Multi-Stack Standards, Microservice SDK Parity) y Bloque Contextual / Dinámico (Lifecycle 4-fases, Commit PR automation, TODO lifecycle, Archival, Token Exhaustion).
   - Inclusión de marcador canónico `<!-- GEMINI CONTEXT CACHING: STATIC PREFIX INVARIANT -->`.
   - Sincronización exacta con el plugin global `~/.gemini/config/plugins/antigravity/rules/AGENTS.md`.
2. **Documentación Técnica**:
   - Creado [`doc/manual/MANUAL_gemini_prompt_caching.md`](04-operations/setup-guides/MANUAL_gemini_prompt_caching.md) detallando el mecanismo de coincidencia de prefijos determinista y directrices para desarrolladores.
3. **Calidad y Verificación**:
   - Test unitario `test_static_prompt_caching_prefix_invariance` incorporado en [`test_workspace_audit.py`](../scripts/py/tests/test_workspace_audit.py).
   - 79/79 tests superados (100%), SonarQube Rating A (0 violaciones), markdownlint 100% compliant.

---

## 2026-11-20: Hooks Nativos, Auditoría AgentShield e Instintos por Proyecto

### Hitos y Decisiones Materiales

1. **Hooks Nativos Deterministas (`hooks.json`)**:
   - Incorporado [`antigravity/hooks.json`](../aecb-agy/hooks.json) para intercepción de seguridad en `PreToolUse` (safety guard de comandos de riesgo vía `safety-check.ps1` / `.sh`) y formateo automático de Markdown en `PostToolUse` (`hook-post-write.ps1` / `.sh`).
2. **Suite de Seguridad AgentShield (`security_audit.py`)**:
   - Auditoría estática de sintaxis, timeouts ($\le 30\text{ s}$) y comandos de riesgo en `hooks.json`.
   - Detección de secretos en texto plano en `mcp_config.json` exigiendo `${ENV_VAR}`.
   - Prevención de patrones de *prompt injection* o jailbreaks en `skills/`.
3. **Motor de Instintos por Proyecto (`instinct_manager.py`)**:
   - CLI [`instinct_manager.py`](../scripts/py/instinct_manager.py) y wrappers `manage-instincts.ps1` / `.sh` para capturar y consultar directivas operacionales en `.agents/instincts/*.md` sin inflar `AGENTS.md`.
4. **Calidad y Tests**:
   - Suite [`test_agentshield_instincts.py`](../scripts/py/tests/test_agentshield_instincts.py) con 78/78 tests pasando (100%).
   - SonarQube Rating A (0 violaciones, Complejidad Cognitiva $\le 10$).

---

## 2026-11-20: Integración Zero-Overhead de Gemini MCP y Skill Gemini Deep Ops

### Hitos y Decisiones Materiales

1. **Plantilla Aislada con Guardrail en Reposo (`skills/gemini-deep-ops/templates/gemini-mcp/`)**:
   - Manifiestos `plugin.json` y `mcp_config.json` con `"disabled": true` por defecto para garantizar 0 tokens en reposo.
   - Parametrización segura de credenciales vía `${GEMINI_API_KEY}` sin claves en texto plano.
   - Utilidad de alternancia idempotente `toggle_gemini_mcp.py` y wrappers `.ps1` / `.sh`.
2. **Skill Tier 2 `gemini-deep-ops` y CLI Multimodal**:
   - Creada [`skills/gemini-deep-ops/SKILL.md`](../skills/gemini-deep-ops/SKILL.md) con descripción $\le 140$ caracteres y carga bajo demanda.
   - Implementado motor de diagnóstico [`gemini_deep_ops.py`](../scripts/py/gemini_deep_ops.py) y wrappers `.ps1` / `.sh` con análisis heurístico de caídas OOMKilled, bloqueos PostgreSQL y latencia.
   - Guía operacional en [`doc/manual/MANUAL_gemini_deep_ops_multimodal.md`](04-operations/runbooks/MANUAL_gemini_deep_ops_multimodal.md).
3. **Calidad y Tests Unitarios**:
   - Pruebas unitarias en [`test_gemini_deep_ops.py`](../scripts/py/tests/test_gemini_deep_ops.py) con 74/74 tests superados (100%).
   - SonarQube Quality Gate Rating A (0 violaciones).

---

## 2026-11-20: Hard Gate de Presupuesto de Contexto en Harness (Rules, Customizations y MCPs)

### Hitos y Decisiones Materiales

1. **Guardrail Bloqueante de Presupuesto (`feat/aecb/workspace-audit-budget-hard-gate`)**:
   - Extendido [`workspace_audit.py`](../scripts/py/workspace_audit.py) con funciones `audit_rules()` y `audit_mcps()`.
   - Límite por archivo de reglas: $\le 24.000$ bytes (24 KB) por archivo Markdown.
   - Techo seguro de reglas agregadas: $\le 16.000$ tokens (frente al defaultRulesBudget de 20.000 tokens de Antigravity).
   - Auditoría de configuración MCP: detección de servidores pesados (`gemini-mcp`) exigiendo `"disabled": true` para garantizar 0 tokens en reposo.
   - Presupuesto eager en plugins activos: $\le 3.000$ tokens en reposo para Tier 1.
   - Integración automática del plugin global `~/.gemini/config/plugins/antigravity` en la auditoría.
2. **Validación y Tests Unitarios (TDD)**:
   - Añadidos tests unitarios exhaustivos en [`test_workspace_audit.py`](../scripts/py/tests/test_workspace_audit.py) cubriendo archivos sobredimensionados, exceso de tokens de reglas, detección de MCPs pesados activos vs desactivados y desbordamiento eager.
   - Cobertura completa con 69/69 tests pasando al 100%.
   - SonarQube Quality Gate Rating A alcanzado (0 violaciones, Complejidad Cognitiva $\le 10$).

---

## 2026-11-20: Formalización del Workflow de Ingeniería de 4 Fases y Acoplamiento proyecto consumidor

### Hitos y Decisiones Materiales

1. **Plantillas Estandarizadas de 4 Fases (`doc/templates/`)**:
   - Fase 1: [`01_TOMA_REQUISITOS_E_IMPACTO.md`](00-governance/templates/01_TOMA_REQUISITOS_E_IMPACTO.md): Requisitos funcionales, criterios de aceptación (Given/When/Then), matriz de impacto en proyecto consumidor (paridad `<repo>-sdk`, PostgreSQL LTS lock safety, Ingress único `lb` y Split-DNS, SRE memory throttling) y política estricta de *Zero-Breaking Changes*.
   - Fase 2: [`02_PLAN_ACCION_ARQUITECTURA.md`](00-governance/templates/02_PLAN_ACCION_ARQUITECTURA.md): Inventario DRY de reutilización, sincronización previa del SDK, topología Mermaid, TDD (`RED` -> `GREEN` -> `REFACTOR` -> `VERIFY`) y plan de Fast-Rollback (<2 min: `git revert` y `down-migration.sql`).
   - Fase 3: [`03_DOCUMENTACION_Y_RELEASE_NOTES.md`](00-governance/templates/03_DOCUMENTACION_Y_RELEASE_NOTES.md): Generación previa de Notas de la Versión SemVer (`vX.Y.Z`), matriz de promoción multi-tier (`LOCAL` -> `SANDBOX` -> `LIVE`), actualización de espina documental (`STATUS.md`, `LOG.md`, ADRs) y autopsia 5W para incidentes.
   - Fase 4: [`04_PROPUESTA_COMMITS_PR.md`](00-governance/templates/04_PROPUESTA_COMMITS_PR.md): Commits atómicos convencionales `[type]-[projects]: <title>`, Pre-Flight Review Notice con diff completo de código + docs, compuertas de calidad SonarQube Rating A y orquestación de PR con squash-automerge.
2. **Skill `engineering-lifecycle` y Subagente `lifecycle-coordinator`**:
   - Creada skill [`skills/engineering-lifecycle/SKILL.md`](../skills/engineering-lifecycle/SKILL.md) e incorporada al catálogo Tier 1 (`generic`).
   - Creado subagente auditor [`agents/lifecycle-coordinator.md`](../agents/lifecycle-coordinator.md).
3. **Herramienta CLI de Scaffolding de Tareas (`new-lifecycle-task`)**:
   - Desarrollado [`scripts/py/new_lifecycle_task.py`](../scripts/py/new_lifecycle_task.py) y wrappers `new-lifecycle-task.ps1` / `new-lifecycle-task.sh`.
   - Incorporada suite de tests unitarios (`test_new_lifecycle_task.py`) alcanzando 66/66 tests passing (100%).
4. **Actualización de Reglas de Gobernanza (`rules/AGENTS.md`)**:
   - Incorporado el workflow de 4 fases como regla obligatoria en la sección 1 de `rules/AGENTS.md` y `AGENTS.md`.

---

## 2026-11-08: Consolidación Final, Harness de Gobernanza y Optimización Two-Tier

### Hitos y Decisiones Materiales

1. **Arquitectura Two-Tier y Reducción del 98.25% de Tokens** (PR #9, PR #10 | Commit `352c079`):
   - Adopción de la arquitectura Two-Tier: Tier 1 Global Plugin (`~/.gemini/config/plugins/antigravity`) con 21 skills nucleares transversales consumiendo ~701 tokens (reducido de 40.000 tokens iniciales).
   - Barrido y purgado del repositorio: eliminación de 147 skills y 27 agentes redundantes o no relacionados con los stacks autorizados (Java 25/Spring Boot 4, Angular 21/TS, Go/Microservices, Python/FastAPI, PyTorch/RecSys y automatización de oficina).
   - Normalización de 169 skills en Tier 2 con frontmatter $\le 140$ caracteres y 48 subagentes con $\le 120$ caracteres.

2. **Desacoplamiento Agnóstico y Saneamiento de Submódulos** (PR #11 | Commit `0106e39`):
   - Erradicación del subdirectorio anidado duplicado `aecb/` (530 archivos duplicados purgados).
   - Consolidación del plugin agnóstico `aecb` / `aecb` directamente en la raíz de `AECB75/aecb`.
   - Ajuste de `package.json` y `plugin.json` eliminando dependencias obsoletas.

3. **Pipeline Automatizado de Ingesta IDEAS -> TODO y CLI de Mapeo Documental** (PR #12 | Commit `8877291`):
   - Implementación del motor de ingesta [`sync_ideas_todo.py`](../scripts/py/sync_ideas_todo.py) con Meta-Prompt de 7 Fases.
   - Creación de la utilidad CLI [`map_docs.py`](../scripts/py/map_docs.py) y validación de enlaces relativos ignorando bloques de código.
   - Creación de plantilla canónica [`doc/IDEAS.md`](06-backlog/IDEAS.md).

4. **Estandarización de Política de Ramas de Incidencias en el Harness** (PR #13 | Commit `2bef381`):
   - Implementación de [`validate_branch.py`](../scripts/py/validate_branch.py) enforcing prefijos `fix/<id>`, `feat/*`, `refactor/*`, `infra/*`, `chore/*`, `docs/*`, `test/*`.
   - Bloqueo sistemático de commits y PRs directas en ramas protegidas (`main`, `master`).

5. **Generador Automatizado de Post-Mortem SRE 5W** (PR #14 | Commit `30b89e5`):
   - Creación de plantilla SRE [`doc/post-mortem/TEMPLATE_POSTMORTEM.md`](00-governance/templates/TEMPLATE_POSTMORTEM.md) con análisis Who, What, When, Where, Why/How.
   - Desarrollo del generador [`generate_postmortem.py`](../scripts/py/generate_postmortem.py) e integración automática en el cierre de ramas `fix/*`.

6. **Consolidación de Cierre Atómico, Auto-PR y Pre-Flight Review** (PR #15, PR #16 | Commits `ef04125`, `23c40d9`):
   - Fortalecimiento de `complete-task-pr.ps1` y `complete-task-pr.sh`.
   - Auto-archivo sincronizado de tareas completadas (`- [x]`) de `doc/TODO.md` a `doc/TODO_DONE/` a write-time con `lint-markdown.ps1 -Fix`.
   - Pre-merge Quality Gate estricto: markdownlint, suite `pytest` (61 tests) y SonarQube Rating A.
   - Manejo determinista de colecciones bajo `Set-StrictMode -Version Latest`.

7. **Normalización de la Espina Dorsal Documental y Limpieza Final**:
   - Reorganización de planes de trabajo sueltos hacia `doc/plan/`.
   - Registro de mapeo documental en [`.governance/docs-map.json`](../.governance/docs-map.json).
   - Creación de estado operativo [`doc/STATUS.md`](STATUS.md) e histórico [`doc/LOG.md`](LOG.md).
