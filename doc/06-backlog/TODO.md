# PROTOCOLO DE EJECUCIÓN Y BACKLOG MAESTRO | AECB ECOSYSTEM

> **Directiva de Agente Autónomo:**
>
> 1. **Orden Topológico:** Resuelve las tareas en el orden de este fichero y respeta `deps=` (números de issue que tienen que estar cerrados antes). Las épicas #103, #80 y #91 están cerradas, igual que #122 y la auditoría #141-#143.
> 2. **Flujo Git:** Una rama `<type>/<project>/<name>` y un PR por tarea, con tests unitarios/e2e en verde. Sin `auto-merge` por defecto: el merge lo hace una persona. Única excepción: el modo `auto` opcional (#175), con todos los gates en verde.
> 3. **Tarea Final Obligatoria:** Cada ronda de épicas termina con una tarea que revisa toda la documentación y borra lo desfasado (como #97). Depende de todas las demás: cualquier épica o tarea nueva se añade a su `deps=`.
> 4. **Paridad issues ↔ TODO:** Toda issue abierta tiene aquí su tarea con `issue=<N>`, y toda tarea con `issue=` apunta a una issue abierta. Las ideas en `Draft` de `IDEAS.md` no necesitan issue. Lo comprueba `python scripts/py/backlog.py gh-sync --check`; issues, PR y tareas comparten secciones (Motivación, Criterios de aceptación, Paridad, Artefactos).

---

## 1. Backlog Activo

## Épica: Auditoría integral 2026-12-06 (integridad, legacy, paridad, docs y rendimiento)

> Remediación integral P0–P3 derivada de la auditoría solo lectura sobre `origin/main @ 4380896` (post-PR #212): desbloqueo de `ci_local.py`, cierre de bypasses en guardas y wrappers multi-OS, paridad real `aecb-agy` ↔ `aecb-cc` ↔ `aecb-llm` ↔ `aecb-secdev`, eliminación de código muerto/duplicado, optimización de tests/endpoints y sincronización documental.

- [ ] **[P0] Desbloquear CI local: sanear 21 `consumer_refs` en `doc/`, reparar `doc/CONTEXT.md` y 14 `MD007`**
  <!-- aecb-task: id=audit-p0-consumer-refs-context epic=auditoria-integral-2026-12-06 issue=214 -->
  - **Motivación**: `ci_local.py run` (`workspace_audit`) y `consumer_refs.py` fallan (`EXIT 1`) por 21 apariciones de términos declarados en la capa de entorno dentro de 7 ficheros de `doc/`; `audit-docs.py --scope full` falla por referencia rota `claude/` en `doc/CONTEXT.md:11` y `markdownlint-cli` reporta 14 `MD007` en `doc/06-backlog/done/`.
  - **Criterios de aceptación**: Rama sugerida `fix/doc/consumer-refs-and-context`; 0 hits en `consumer_refs.py --repo .`, `audit-docs.py --root . --scope full` sin errores deterministas de spine, 0 errores `MD007` en `doc/**/*.md` y `ci_local.py run` en verde (`EXIT 0`).
  - **Paridad**: Aplica a la raíz documental y se refleja en los enlaces y guías compartidas con `aecb-agy` y `aecb-cc`.
  - **Artefactos**: `doc/CONTEXT.md`, `doc/01-architecture/dgrms/DGRM_aecb_llm_connector_scaling_path.mmd`, `doc/01-architecture/dgrms/DGRM_aecb_llm_connector_target_b.mmd`, `doc/01-architecture/dgrms/DGRM_aecb_llm_connector_target_c.mmd`, `doc/02-adr/ADR_aecb_0008_aecb_llm_connector.md`, `doc/04-operations/runbooks/MANUAL_aecb_llm.md`, `doc/06-backlog/IDEAS.md`, `doc/06-backlog/plans/REQ_aecb_generic_llm_connector.md`, `doc/06-backlog/done/`.

- [ ] **[P0] Normalizar `force_ask` en `hook_pretool.py`, cerrar bypasses de `hook_supply_guard.py` y ampliar matchers AGY**
  <!-- aecb-task: id=audit-p0-pretool-ask-bypasses epic=auditoria-integral-2026-12-06 issue=215 -->
  - **Motivación**: `hook_supply_guard.py:184` y `hook_manifest_guard.py:129` emiten `"ask"` en lugar de `"force_ask"` en `--format agy`; `_git_no_verify` (`git -C ... commit --no-verify`) y `_scannable` (comillas tras `&&`) permiten evadir el guarda; y `aecb-agy/hooks.json` omite matchers de herramientas Antigravity (`write_to_file`, `replace_file_content`, `multi_replace_file_content`, `find_by_name`, `list_dir`).
  - **Criterios de aceptación**: Rama sugerida `fix/scripts/pretool-ask-and-bypasses`; `hook_pretool.py` traduce `"ask"` → `"force_ask"` en `FMT_AGY`, `_git_no_verify` y `_scannable` bloquean las variantes con flags/segmentos encadenados, `aecb-agy/hooks.json` cubre todos los matchers y los tests unitarios pasan en `aecb-agy` y su espejo `aecb-cc`.
  - **Paridad**: Mismo motor `scripts/py/hook_pretool.py` y guardas espejadas en `aecb-cc/scripts/py/` mediante `sync_harness.py`.
  - **Artefactos**: `scripts/py/hook_pretool.py`, `scripts/py/hook_supply_guard.py`, `scripts/py/hook_manifest_guard.py`, `aecb-agy/hooks.json`, `scripts/py/tests/test_hook_pretool.py`, `scripts/py/tests/test_hook_supply_guard.py`.

- [ ] **[P1] Reparar lanzadores `aecb.{ps1,sh}`, instaladores/hooks `aecb-llm`, wrappers POSIX y tests WSL/pwsh**
  <!-- aecb-task: id=audit-p1-wrappers-install-wsl-tests epic=auditoria-integral-2026-12-06 issue=216 -->
  - **Motivación**: `aecb.{ps1,sh}` fallan en `doctor-claude` por apuntar a `../../claude/scripts/py/`; `install.{ps1,sh}` ignora `-Destination` en `aecb-agy`, no expande `${AECB_PLUGIN_ROOT}` en `aecb-llm/hooks.json` y este carece de `SessionStart`; `lint-markdown.sh` corrompe `--root` por `shift` en `for`, `git-flow-helper.sh` vacía `$@` antes de delegar y carece de rollback completo; `scripts/sh/hooks/` está huérfano/roto; y `test_sh_wrapper_review_only_runs_engine` / `test_hard_sync.py` enmascaran fallos de WSL/`pwsh` en Windows.
  - **Criterios de aceptación**: Rama sugerida `fix/scripts/wrappers-install-and-wsl-tests`; `aecb doctor-claude` funciona en `.ps1`/`.sh`, `python` precede a `python3` en Windows, `aecb-llm` expande `${AECB_PLUGIN_ROOT}` y parity-align `SessionStart`, `lint-markdown.sh` y `git-flow-helper.sh` funcionan con sus tests sin enmascarar exit `127`, y se retira `scripts/sh/hooks/`.
  - **Paridad**: Paridad Windows (`pwsh`) ↔ POSIX (`.sh` / Git Bash) y paridad de hooks en `aecb-llm` (`hooks.json` ↔ `hooks/hooks.json`).
  - **Artefactos**: `scripts/ps1/aecb.ps1`, `scripts/sh/aecb.sh`, `install.ps1`, `install.sh`, `scripts/ps1/aecb-sync.ps1`, `scripts/sh/aecb-sync.sh`, `scripts/sh/lint-markdown.sh`, `scripts/sh/git-flow-helper.sh`, `aecb-llm/hooks.json`, `scripts/sh/hooks/`, `scripts/py/tests/test_complete_task_pr.py`, `scripts/py/tests/test_hard_sync.py`.

- [ ] **[P1] Corregir `DOC-04`/`DOC-15`/`DOC-16` en doctors y latencia `localhost` IPv6 / `AECB_ENV_DIR` en `aecb-llm`**
  <!-- aecb-task: id=audit-p1-doctor-llm-latency epic=auditoria-integral-2026-12-06 issue=217 -->
  - **Motivación**: `doctor_claude.py:253` busca `plugin.json` en raíz (anulando el cruce de versión `DOC-04`), ambos doctors pasan `ctx.repo_root` en lugar de `ctx.project_dir` en `DOC-15`, `DOC-07` en `doctor_agy.py` omite `scripts/`/`templates/` y `DOC-16` ignora `--home`; además `http://localhost:11434/v1` sufre ~864–2,134 ms de espera IPv6 `::1` frente a ~44 ms en `127.0.0.1` y `aecb_config.py` no recurre a HKCU si `AECB_ENV_DIR` de proceso apunta a un directorio inexistente.
  - **Criterios de aceptación**: Rama sugerida `fix/scripts/doctor-and-aecb-llm-latency`; `DOC-04`, `DOC-07`, `DOC-15` y `DOC-16` verificados con tests unitarios en ambos doctors, probe de `aecb-llm` bajo `<100 ms` por defecto y fallback seguro de `AECB_ENV_DIR` cuando la ruta de proceso no existe.
  - **Paridad**: Mismo comportamiento de `DOC-04`/`DOC-07`/`DOC-15`/`DOC-16` en `doctor_agy.py`, `doctor_claude.py` y `doctor_core.py`, y resolución homogénea en `aecb_config.py` / `aecb_llm_env.py`.
  - **Artefactos**: `scripts/py/doctor_agy.py`, `aecb-cc/scripts/py/doctor_claude.py`, `scripts/py/doctor_core.py`, `aecb-llm/scripts/py/aecb_llm.py`, `scripts/py/aecb_config.py`, `aecb-llm/scripts/py/aecb_llm_env.py`, `scripts/py/tests/test_doctor_agy.py`, `scripts/py/tests/test_doctor_claude.py`.

- [ ] **[P1] Alinear `aecb-secdev` con `release-gate` (`DOC-18`), integrar `detect_core()` y endurecer guardas/portabilidad**
  <!-- aecb-task: id=audit-p1-secdev-release-gate-guards epic=auditoria-integral-2026-12-06 issue=218 -->
  - **Motivación**: `TEMPLATE_VERIFICATION_REPORT_AND_ACTA.md` no cumple el esquema de columnas de `security_governance.py release-gate`, los 5 scripts de `aecb-secdev` no invocan `detect_core()`, `secdev_privacy_audit.py` desactiva emails con palabras clave en los primeros 400 bytes, `secdev_report_scaffold.py` acepta `{{CONTAINMENT_MEASURE}}` sin rellenar, `_core_candidates` ignora `CLAUDE_CONFIG_DIR` y los comandos slash de `aecb-secdev` usan `python` sin fallback `python3`.
  - **Criterios de aceptación**: Rama sugerida `fix/aecb-secdev/release-gate-and-guards`; actas generadas por `aecb-secdev` pasan `security_governance.py release-gate`, modo degradado autónomo emite aviso desde sus scripts, regresiones cubiertas en `aecb-secdev/scripts/py/tests/` y `claude plugin validate` en verde.
  - **Paridad**: Comportamiento consistente en `aecb-agy` y `aecb-cc` con y sin núcleo `DOC-18`.
  - **Artefactos**: `aecb-secdev/templates/TEMPLATE_VERIFICATION_REPORT_AND_ACTA.md`, `aecb-secdev/scripts/py/secdev_core_bridge.py`, `aecb-secdev/scripts/py/secdev_privacy_audit.py`, `aecb-secdev/scripts/py/secdev_report_scaffold.py`, `aecb-secdev/scripts/py/secdev_supply_hygiene.py`, `aecb-secdev/scripts/py/secdev_log_schema_check.py`, `aecb-secdev/scripts/py/secdev_http_audit.py`, `aecb-secdev/commands/`.

- [ ] **[P1/P3] Eliminar bloqueo DNS `127.0.0.2` (~50 s) en `test_aecb_llm_http.py` y dar fidelidad real a `ci_local.py`**
  <!-- aecb-task: id=audit-p1-http-dns-ci-accuracy deps=audit-p0-consumer-refs-context epic=auditoria-integral-2026-12-06 issue=219 -->
  - **Motivación**: `test_aecb_llm_http.py` usa `HTTPServer(("127.0.0.2", 0))` y provoca `socket.getfqdn('127.0.0.2')` (~4.95 s x 10 tests = ~50 s en `pytest`); `test_doctor_agy.py` y `test_git_hooks.py` saltan en Windows pese a existir Git Bash; `skills/skill-comply/tests` (87 tests) queda fuera de `ci_local.py`; y `ci_local.py` reporta `OK` cuando pasos como `sast`/`arch`/`mutation` devuelven `SKIP` además de omitir fallback `npx` para `markdownlint`.
  - **Criterios de aceptación**: Rama sugerida `perf/tests/http-dns-and-ci-accuracy`; tiempo de `pytest` reducido en >=45 s sin relajar aserciones de redirección cross-origin, tests POSIX ejecutándose con `posix_shell` en Windows, `skill-comply/tests` integrado y `ci_local.py` diferenciando `SKIP` real y validando `markdownlint`.
  - **Paridad**: Ejecución fiel y homogénea en Windows 11 y Linux/macOS.
  - **Artefactos**: `aecb-llm/scripts/py/tests/test_aecb_llm_http.py`, `scripts/py/tests/test_doctor_agy.py`, `scripts/py/tests/test_git_hooks.py`, `scripts/py/ci_local.py`, `scripts/py/tests/test_ci_local.py`.

- [ ] **[P2] Actualizar exclusiones y paridad (`sonar`/`security`/`audit_plugin_parity`), eliminar código muerto y reparar `live_status_render.py`**
  <!-- aecb-task: id=audit-p2-parity-exclusions-dead-code deps=audit-p0-pretool-ask-bypasses,audit-p1-wrappers-install-wsl-tests,audit-p1-doctor-llm-latency epic=auditoria-integral-2026-12-06 issue=220 -->
  - **Motivación**: `sonar_audit.py` y `security_audit.py` excluyen carpetas antiguas (`claude`, `aecb`) en vez de `aecb-cc`; `audit_plugin_parity.py` no invoca `addon_compare()`, ignora `scripts/hooks/`, omite packs en conteos y solo vigila `aagy`/`aecb-local` en legado; `format_commit.py:32,278`, `backlog_issue_body.py:41`, `toggle_gemini_mcp.py:107`, `self_improve.py:816`, `gemini_deep_ops.py` y `workspace_audit.py:550` tienen bugs/código muerto; `aecb-cc/package.json` conserva `"name": "claude"` y `live_status_render.py` genera etiquetas antiguas en `STATUS.md`.
  - **Criterios de aceptación**: Rama sugerida `chore/scripts/parity-exclusions-and-dead-code`; exclusiones y guardas actualizadas a `aecb-*`, `live_status.py sync --check` al día sin degradar `STATUS.md`, `aecb-cc/package.json` y prefijos `[aecb-llm]` alineados, código muerto retirado y todos los gates en verde.
  - **Paridad**: Espejo en `aecb-cc/scripts/py/` y addons sincronizados por `sync_harness.py`.
  - **Artefactos**: `scripts/py/sonar_audit.py`, `scripts/py/security_audit.py`, `scripts/py/supply_chain_audit.py`, `scripts/py/audit_plugin_parity.py`, `scripts/py/sync_harness.py`, `scripts/py/format_commit.py`, `scripts/py/backlog_issue_body.py`, `scripts/py/toggle_gemini_mcp.py`, `scripts/py/workspace_audit.py`, `scripts/py/live_status_render.py`, `scripts/py/self_improve.py`, `scripts/py/gemini_deep_ops.py`, `scripts/py/optimize_catalog_tokens.py`, `aecb-cc/package.json`, `aecb-llm/scripts/py/`.

- [ ] **[P2/P3] Extraer utilidades Python duplicadas y modularizar ficheros >400/800 líneas (`backlog.py`, `self_improve.py`, `audit-docs.py`)**
  <!-- aecb-task: id=audit-p2-dedup-split-oversized deps=audit-p2-parity-exclusions-dead-code epic=auditoria-integral-2026-12-06 issue=221 -->
  - **Motivación**: `backlog.py` (1,435 L), `self_improve.py` (933 L) y `audit-docs.py` (814 L) superan el límite máximo de 800 líneas (`rules/AGENTS.md:16`) y otros 15 módulos superan 400 líneas; además existen 10 `repo_root()`, 16 helpers JSON, 6 parsers de frontmatter, 4 regex de secretos, duplicados directos en `aecb-llm` respecto a módulos ya espejados (`aecb_config.py`, `aecb_private.py`) y duplicidad de perfiles entre `.ps1`/`.sh`.
  - **Criterios de aceptación**: Rama sugerida `refactor/py/dedup-and-split-oversized`; cero módulos por encima de 800 L (objetivo <=400 L), `sonar_audit.py` verificando tamaño de fichero, utilidades compartidas consolidadas (incluyendo reuso en `aecb-llm` y `doctor_core.py`) y suite completa en verde.
  - **Paridad**: Módulos divididos declarados en `MIRRORED_PY_MODULES` de `sync_harness.py` y verificados en `aecb-cc`.
  - **Artefactos**: `scripts/py/backlog.py`, `scripts/py/self_improve.py`, `skills/docs-governance/scripts/audit-docs.py`, `scripts/py/doctor_core.py`, `scripts/py/doctor_agy.py`, `aecb-cc/scripts/py/doctor_claude.py`, `aecb-llm/scripts/py/aecb_llm_env.py`, `aecb-llm/scripts/py/aecb_llm_tools.py`, `scripts/py/sync_harness.py`.

- [ ] **[P2/P3] Rellenar post-mortems activos y sincronizar toda la documentación, ADRs, manifiestos y `.gitignore`**
  <!-- aecb-task: id=audit-p2-sync-active-docs-postmortems deps=audit-p0-consumer-refs-context,audit-p0-pretool-ask-bypasses,audit-p1-wrappers-install-wsl-tests,audit-p1-doctor-llm-latency,audit-p1-secdev-release-gate-guards,audit-p1-http-dns-ci-accuracy,audit-p2-parity-exclusions-dead-code,audit-p2-dedup-split-oversized epic=auditoria-integral-2026-12-06 issue=222 -->
  - **Motivación**: Persisten 2 post-mortems activos sin rellenar (`doc/05-post-mortems/PM_fix_*`), contradicciones de métricas/límites en `README.md`, `rules/AGENTS.md` (`12 KB` vs `24 KB`), `doc/STATUS.md` (telemetría `2026-11-25`, 10 vs 14 pasos CI), `doc/INDEX.md` (`ADR-0009 proposed`, `DOC-01..19`, typo `aecb y aecb`), `ADR-0009` (`5` scripts vs `6`), `aecb-cc/README.md` (`166` skills vs `164`, `/tdd`, `/llm`), `.git/llm/` en manuales/diagramas, referencias antiguas en `AGENTS.md`, `CLAUDE.md`, `MANUAL_*`, footers `claude-*` en skills/agentes/comandos, `harnesses.json` (`asymmetries`) y `.gitignore` (`.pytest_cache/`).
  - **Criterios de aceptación**: Rama sugerida `docs/aecb/sync-active-docs-and-postmortems`; post-mortems 5W completados, todas las métricas/conteos/rutas consistentes entre docs y código, `map_docs.py`, `audit-docs.py --scope full`, `lint-markdown.ps1 -CheckOnly`, `audit_plugin_parity.py`, `claude plugin validate` y `ci_local.py run` en verde.
  - **Paridad**: Documentación de `aecb-agy`, `aecb-cc` (+ packs), `aecb-llm` y `aecb-secdev` totalmente alineada.
  - **Artefactos**: `README.md`, `AGENTS.md`, `CLAUDE.md`, `rules/AGENTS.md`, `harnesses.json`, `.gitignore`, `doc/INDEX.md`, `doc/STATUS.md`, `doc/00-governance/`, `doc/01-architecture/`, `doc/02-adr/`, `doc/04-operations/`, `doc/05-post-mortems/`, `aecb-agy/`, `aecb-cc/`, `aecb-llm/`, `skills/`, `agents/`.

## Épica: Rename del proyecto a `aecb` (raíz genérica + `aecb-<harness>`) (cerrada 2026-12-03 por claude)

> El proyecto pasa a llamarse `aecb` (*Anything Everything Can Believe*). La raíz es genérica y cada harness tiene su implementación en `aecb-<harness>/` (`antigravity`, `claude`), declarada en `harnesses.json`. Rename completo, sin compatibilidad con los nombres anteriores.

## Épica: UI de Claude Code y Antigravity (#116) (cerrada 2026-12-03 por claude)

> Status line, avisos de escritorio, `ccusage` opcional y extensiones de VS Code (#116, PR #119), con paridad hasta donde Antigravity lo permite. Runbook: doc/04-operations/runbooks/MANUAL_ui.md

## Épica: Plugin autónomo, automejora coste/rendimiento y modos de operación (cerrada 2026-12-04 por claude)

> Evolución del plugin agnóstico para auto-detectar el stack del repo, optimizar tareas según historial de sesiones (coste/rendimiento) y soportar modo `auto` vs `manual`.

## Épica: Auditoría integral 2026-11-29 (seguridad, DOC-17, paridad y calidad) (cerrada 2026-12-03 por claude)

> Remediación derivada de la auditoría integral sobre el plugin, manteniendo agnosticismo estricto (`DOC-17`) y paridad entre ambos harnesses.

## Épica: Flujo GitHub Issues y Projects v2 (cerrada 2026-11-21 por agy)

## Épica: Plugin aislado llm: conector LLM genérico (cerrada 2026-12-04 por claude)

> Plugin opcional llm (opción C) con un solo servidor MCP para los dos harness: núcleo /v1 compatible con OpenAI, conector local y remoto, y proxy MCP opcional apagado por defecto. REQ: doc/06-backlog/plans/REQ_aecb_generic_llm_connector.md
