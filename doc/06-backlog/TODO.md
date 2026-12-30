# PROTOCOLO DE EJECUCIÓN Y BACKLOG MAESTRO | AECB ECOSYSTEM

> **Directiva de Agente Autónomo:**
>
> 1. **Orden Topológico:** Resuelve las tareas en el orden de este fichero y respeta `deps=` (números de issue que tienen que estar cerrados antes). Las épicas #103, #80 y #91 están cerradas, igual que #122 y la auditoría #141-#143.
> 2. **Flujo Git:** Una rama `<type>/<project>/<name>` y un PR por tarea, con tests unitarios/e2e en verde. Sin `auto-merge` por defecto: el merge lo hace una persona. Única excepción: el modo `auto` opcional (#175), con todos los gates en verde.
> 3. **Tarea Final Obligatoria:** Cada ronda de épicas termina con una tarea que revisa toda la documentación y borra lo desfasado (como #97). Depende de todas las demás: cualquier épica o tarea nueva se añade a su `deps=`.
> 4. **Paridad issues ↔ TODO:** Toda issue abierta tiene aquí su tarea con `issue=<N>`, y toda tarea con `issue=` apunta a una issue abierta. Las ideas en `Draft` de `IDEAS.md` no necesitan issue. Lo comprueba `python scripts/py/backlog.py gh-sync --check`; issues, PR y tareas comparten secciones (Motivación, Criterios de aceptación, Paridad, Artefactos).

---

## 1. Backlog Activo

- [ ] **[docs]-[aecb]: regla transversal de archivado de trabajo y sesiones completadas (aecb-agy y aecb-cc)**
  <!-- aecb-task: id=archive-completed-work-rule issue=358 -->
  Añadir `Archive Completed Work` en `rules/AGENTS.md` (espejado a `aecb-cc/rules/AGENTS.md`), `aecb-factory/rules/WORKFLOW_RULES.md`, `aecb-factory/skills/todo-lifecycle/SKILL.md` y `asymmetries.claude.session_archival` en `harnesses.json`.

## Épica: Protección de ramas a coste $0 en clones nuevos (`ADR-0010`) (cerrada 2026-12-27)

> `#324` entregada: plantilla global de Git, `DOC-22` en `aecb-doctor`, aviso en `SessionStart` y bloqueo en `PreToolUse`. Google Stitch Loops (`#332`) entregada el mismo día: [`PLAN_google_stitch_loops.md`](plans/PLAN_google_stitch_loops.md).

## Épica: `SECURITY.md` en todos los proyectos (`DOC-21`) (cerrada 2026-12-20)

> Fases 1–2 completadas (`aecb #239/#240`, `AECB75/fractal#57`, `AECB75/home-lab#488`) y *Private vulnerability reporting* activado en `AECB75/aecb`. Manifiesto y `SECURITY.md` de `aecb` refrescados el `2026-12-20` al motor 100 % Python `3.12+`.

## Épica: Motor 100 % Python, alineación Dic-2026 (Antigravity v2.42 / Claude v2.1.353) e integración opcional Antigravity SDK (cerrada 2026-12-20 por agy)

> REQs aprobados: [`REQ_aecb_pure_python_engine.md`](plans/REQ_aecb_pure_python_engine.md) y [`REQ_aecb_antigravity_sdk_integration.md`](plans/REQ_aecb_antigravity_sdk_integration.md). Python por defecto: **`3.12`** (VM `3.12.16` / sistema `3.12.3` / compatible `3.12..3.15.3`). Ejecución secuencial: 1 issue = 1 PR = 1 sesión nueva (`#268`–`#273`, `#275`).

## Épica: Mejoras derivadas de `claude.dev`, `claude.dev/mods/`, `claude.dev/terminal/` y `code.claude.com/docs/en/` (cerrada 2026-12-20 por agy)

> Tareas generadas a partir del inventario completo (257 documentos canónicos auditados con `gemma4:12b` en doble pasada y triple verificación; `0` alucinaciones residuales). Deduplicadas frente a Bloques A–D (`#235`, `#241`, `#244`, `#245`) y ciclo `#243`. Completadas `#247`–`#261`.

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
