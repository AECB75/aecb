# PROTOCOLO DE EJECUCIÓN Y BACKLOG MAESTRO | AECB ECOSYSTEM

> **Directiva de Agente Autónomo:**
>
> 1. **Orden Topológico:** Resuelve las tareas en el orden de este fichero y respeta `deps=` (números de issue que tienen que estar cerrados antes). Las épicas #103, #80 y #91 están cerradas, igual que #122 y la auditoría #141-#143.
> 2. **Flujo Git:** Una rama `<type>/<project>/<name>` y un PR por tarea, con tests unitarios/e2e en verde. Sin `auto-merge` por defecto: el merge lo hace una persona. Única excepción: el modo `auto` opcional (#175), con todos los gates en verde.
> 3. **Tarea Final Obligatoria:** Cada ronda de épicas termina con una tarea que revisa toda la documentación y borra lo desfasado (como #97). Depende de todas las demás: cualquier épica o tarea nueva se añade a su `deps=`.
> 4. **Paridad issues ↔ TODO:** Toda issue abierta tiene aquí su tarea con `issue=<N>`, y toda tarea con `issue=` apunta a una issue abierta. Las ideas en `Draft` de `IDEAS.md` no necesitan issue. Lo comprueba `python scripts/py/backlog.py gh-sync --check`; issues, PR y tareas comparten secciones (Motivación, Criterios de aceptación, Paridad, Artefactos).

---

## 1. Backlog Activo

## Épica: Motor 100 % Python, alineación Dic-2026 (Antigravity v2.42 / Claude v2.1.353) e integración opcional Antigravity SDK

> REQs aprobados: [`REQ_aecb_pure_python_engine.md`](plans/REQ_aecb_pure_python_engine.md) y [`REQ_aecb_antigravity_sdk_integration.md`](plans/REQ_aecb_antigravity_sdk_integration.md). Python por defecto: **`3.12`** (VM `3.12.16` / sistema `3.12.3` / compatible `3.12..3.15.3`). Ejecución secuencial: 1 issue = 1 PR = 1 sesión nueva.

- [ ] **[refactor]-[aecb,scripts]: Motor 100 % Python (Bloque 1) — stack_profiles.py, aecb_sync.py, install.py, aecb.py y pyproject.toml** (`P1 (Alto / M)`)
  <!-- aecb-task: id=refactor-pure-python-b1 issue=268 -->
  - Issue: [#268](https://github.com/AECB75/aecb/issues/268)
  - Etiquetas: `type:refactor`, `harness:both`, `area:scripts`, `priority:1`, `agent:agy`
- [ ] **[refactor]-[aecb,scripts]: Motor 100 % Python (Bloque 2) — markdown_lint.py stdlib, Git hooks Python y git_flow_helper.py** (`P1 (Alto / M)`)
  <!-- aecb-task: id=refactor-pure-python-b2 issue=269 deps=268 -->
  - Issue: [#269](https://github.com/AECB75/aecb/issues/269)
  - Etiquetas: `type:refactor`, `harness:both`, `area:scripts`, `priority:1`, `agent:agy`
- [ ] **[refactor]-[aecb,scripts]: Motor 100 % Python (Bloque 3) — portado de scripts .js, retirada de packs/mods TS, DOC-10/notify y language_purity.py** (`P1 (Alto / M-L)`)
  <!-- aecb-task: id=refactor-pure-python-b3 issue=270 deps=269 -->
  - Issue: [#270](https://github.com/AECB75/aecb/issues/270)
  - Etiquetas: `type:refactor`, `harness:both`, `area:scripts`, `priority:1`, `agent:agy`
- [ ] **[feat]-[aecb,aecb-agy,aecb-cc]: Alineación Antigravity v2.42 / CLI 1.6 y Claude v2.1.353 — Stop continue, overwriteResult, PowerShell matcher, effort xhigh/max y doctor** (`P1 (Alto / M)`)
  <!-- aecb-task: id=feat-dec2026-hooks-cli-doctor-alignment issue=271 deps=270 -->
  - Issue: [#271](https://github.com/AECB75/aecb/issues/271)
  - Etiquetas: `type:feat`, `harness:both`, `area:infra`, `priority:1`, `agent:agy`
- [ ] **[feat]-[aecb,aecb-agy]: Adaptador opcional Google Antigravity SDK (agy_sdk_adapter.py) y puente in-process de los 10 hooks (agy_sdk_hooks.py)** (`P1 (Alto / M)`)
  <!-- aecb-task: id=feat-agy-sdk-adapter-hooks issue=272 deps=271 -->
  - Issue: [#272](https://github.com/AECB75/aecb/issues/272)
  - Etiquetas: `type:feat`, `harness:both`, `area:scripts`, `priority:1`, `agent:agy`
- [ ] **[feat]-[aecb,aecb-llm]: AgentRunner multi-harness (agy-sdk, agy -p stream-json, claude -p json), Dynamic Workflows, aecb_llm_only headless y DuoDiscover eval** (`P1 (Alto / M)`)
  <!-- aecb-task: id=feat-agent-runner-workflows-eval issue=273 deps=272 -->
  - Issue: [#273](https://github.com/AECB75/aecb/issues/273)
  - Etiquetas: `type:feat`, `harness:both`, `area:scripts`, `priority:1`, `agent:agy`
- [ ] **[feat]-[aecb,aecb-agy,aecb-cc,aecb-llm]: Auto-routing de skills/agentes/hooks por tarea y delegación segura de skills al LLM local (gemma4:12b)** (`P1 (Alto / M)`)
  <!-- aecb-task: id=feat-skill-router-local-llm-delegation issue=275 deps=273 -->
  - Issue: [#275](https://github.com/AECB75/aecb/issues/275)
  - Etiquetas: `type:feat`, `harness:both`, `area:skills`, `priority:1`, `agent:agy`

## Épica: Mejoras derivadas de `claude.dev`, `claude.dev/mods/`, `claude.dev/terminal/` y `code.claude.com/docs/en/`

> Tareas generadas a partir del inventario completo (257 documentos canónicos auditados con `gemma4:12b` en doble pasada y triple verificación; `0` alucinaciones residuales). Deduplicadas frente a Bloques A–D (`#235`, `#241`, `#244`, `#245`) y ciclo `#243`.

- [ ] **[feat]-[aecb,claude]: Evals con split train/held-out, consistencia de grader y soporte claude plugin eval** (`P1 (Alto / M)`)
  <!-- aecb-task: id=feat-iss-04-evals-con-split-train-held-out-consistencia-de-g issue=250 -->
  - Issue: [#250](https://github.com/AECB75/aecb/issues/250)
  - Etiquetas: `type:feat`, `harness:both`, `area:scripts`, `priority:1`
- [ ] **[feat]-[aecb,claude]: Higiene de prompt caching, <system-reminder>, cache-safe forking y defer_loading MCP** (`P1 (Alto / S-M)`)
  <!-- aecb-task: id=feat-iss-05-higiene-de-prompt-caching-system-reminder-cache issue=251 -->
  - Issue: [#251](https://github.com/AECB75/aecb/issues/251)
  - Etiquetas: `type:feat`, `harness:both`, `area:scripts`, `priority:1`
- [ ] **[feat]-[aecb,claude]: Protocolo effort-first (low -> high), patrón Advisor y reglas de parada explícitas** (`P1 (Alto / S)`)
  <!-- aecb-task: id=feat-iss-06-protocolo-effort-first-low-high-patr-n-advisor-y issue=252 -->
  - Issue: [#252](https://github.com/AECB75/aecb/issues/252)
  - Etiquetas: `type:feat`, `harness:both`, `area:skills`, `priority:1`
- [ ] **[feat]-[aecb-cc]: Gobernanza admin de plugins/mods (allowManagedModsOnly, allowManagedHooksOnly, disableCommandPluginSources, pluginRedirects) y utilidades CLI Python** (`P2 (Medio / M)`)
  <!-- aecb-task: id=feat-iss-07-ampliaci-n-aecb-mods-next-steps-diff-store-y-gob issue=253 -->
  - Issue: [#253](https://github.com/AECB75/aecb/issues/253)
  - Etiquetas: `type:feat`, `harness:claude`, `area:infra`, `security`, `priority:2`
- [ ] **[feat]-[aecb,claude]: Hooks avanzados — SessionStart compact, ConfigChange, CwdChanged/$CLAUDE_ENV_FILE y TeammateIdle/TaskCompleted** (`P2 (Medio / M)`)
  <!-- aecb-task: id=feat-iss-08-hooks-avanzados-sessionstart-compact-configchang issue=254 -->
  - Issue: [#254](https://github.com/AECB75/aecb/issues/254)
  - Etiquetas: `type:feat`, `harness:both`, `area:infra`, `priority:2`
- [ ] **[feat]-[aecb-cc]: Seguridad declarativa — .claude/security-patterns.yaml, threat-model SARIF y autoMode hard_deny/soft_deny** (`P2 (Medio / M)`)
  <!-- aecb-task: id=feat-iss-09-seguridad-declarativa-claude-security-patterns-y issue=255 -->
  - Issue: [#255](https://github.com/AECB75/aecb/issues/255)
  - Etiquetas: `type:feat`, `harness:claude`, `area:infra`, `security`, `priority:2`
- [ ] **[feat]-[aecb,claude]: Sección ## Gotchas en skills, progressive disclosure (>250L) y plugin relevance signals** (`P2 (Medio / S)`)
  <!-- aecb-task: id=feat-iss-10-secci-n-gotchas-en-skills-progressive-disclosure issue=256 -->
  - Issue: [#256](https://github.com/AECB75/aecb/issues/256)
  - Etiquetas: `type:feat`, `harness:both`, `area:skills`, `priority:2`
- [ ] **[feat]-[aecb,claude]: Tests diferenciales, property-based testing y modo chaos loop en autonomous_loop.py** (`P2 (Medio / M)`)
  <!-- aecb-task: id=feat-iss-11-tests-diferenciales-property-based-testing-y-mod issue=257 -->
  - Issue: [#257](https://github.com/AECB75/aecb/issues/257)
  - Etiquetas: `type:feat`, `harness:both`, `area:scripts`, `priority:2`
- [ ] **[feat]-[aecb,claude]: 6 patrones de Dynamic Workflows, presupuesto de tokens y respaldo SQLite opcional para backlog.py** (`P2 (Medio / M-L)`)
  <!-- aecb-task: id=feat-iss-12-6-patrones-de-dynamic-workflows-presupuesto-de-t issue=258 -->
  - Issue: [#258](https://github.com/AECB75/aecb/issues/258)
  - Etiquetas: `type:feat`, `harness:both`, `area:scripts`, `priority:2`
- [ ] **[feat]-[aecb,claude]: Checkpointing/rewind, memoria de subagentes, worktree sparsePaths y tope de profundidad** (`P2 (Medio / M)`)
  <!-- aecb-task: id=feat-iss-13-checkpointing-rewind-memoria-de-subagentes-workt issue=259 -->
  - Issue: [#259](https://github.com/AECB75/aecb/issues/259)
  - Etiquetas: `type:feat`, `harness:both`, `area:scripts`, `priority:2`
- [ ] **[feat]-[aecb,claude]: Telemetría OpenTelemetry enriquecida, statusline OSC 8/refreshInterval y flag --html en auditores** (`P3 (Bajo / S-M)`)
  <!-- aecb-task: id=feat-iss-14-telemetr-a-opentelemetry-enriquecida-statusline issue=260 -->
  - Issue: [#260](https://github.com/AECB75/aecb/issues/260)
  - Etiquetas: `type:feat`, `harness:both`, `area:scripts`, `priority:3`
- [ ] **[feat]-[aecb-cc]: Automatización recurrente (/loop con loop.md), plugin validate --strict en CI y configuración por stdin** (`P3 (Bajo / S)`)
  <!-- aecb-task: id=feat-iss-15-automatizaci-n-recurrente-loop-con-loop-md-plugi issue=261 -->
  - Issue: [#261](https://github.com/AECB75/aecb/issues/261)
  - Etiquetas: `type:feat`, `harness:claude`, `area:infra`, `priority:3`

## Épica: Auditoría integral 2026-12-06 (integridad, legacy, paridad, docs y rendimiento) (cerrada 2026-12-06 por agy)

> Remediación integral P0–P3 derivada de la auditoría solo lectura sobre `origin/main @ 4380896` (post-PR #212): desbloqueo de `ci_local.py`, cierre de bypasses en guardas y wrappers multi-OS, paridad real `aecb-agy` ↔ `aecb-cc` ↔ `aecb-llm` ↔ `aecb-secdev`, eliminación de código muerto/duplicado, optimización de tests/endpoints y sincronización documental.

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
