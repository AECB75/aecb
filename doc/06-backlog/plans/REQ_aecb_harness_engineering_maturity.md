# Fase 1: Toma de requisitos e impacto

> **ID de Tarea**: `feat/aecb/harness-engineering-maturity`
> **Fecha**: `2026-12-05` | **Autor/Rol**: `Antigravity / arquitecto`
> **Estado**: `APROBADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/REQ_aecb_harness_engineering_maturity.md`

---

## 0. Estado actual

Auditoría de `aecb` (`v6.0.0`, `main @ 5044d6d`) frente a dos marcos de referencia de la industria:
*Harness engineering for coding agent users* (Birgitta Böckeler, Martin Fowler, abril 2026 — 8/12 cumplidos, 4 parciales) y
*Learn Harness Engineering* (WalkingLabs — 4/12 lecciones prácticas cumplidas, 7 parciales, 1 ausente).

| Pieza | Dónde | Hoy | Problema |
| :--- | :--- | :--- | :--- |
| Contrato de sesión (`init`) | [`antigravity/hooks.json`](../../../antigravity/hooks.json), [`claude/hooks/hooks.json`](../../../claude/hooks/hooks.json) | `SessionStart` inyecta reglas y `aecb-doctor` audita el plugin | No existe un contrato `init.sh` / `init.ps1` por proyecto que arranque o valide el entorno y ejecute un *smoke test* antes de editar |
| Lista verificable de funciones (`feature_list.json`) | [`scripts/py/backlog.py`](../../../scripts/py/backlog.py), [`doc/06-backlog/TODO.md`](../TODO.md) | Backlog en Markdown y estado de claims en `.git/aecb-backlog/` | Falta un manifiesto JSON estructurado (`passes: false\|true`) por requisito/criterio que impida al agente editar o saltar criterios |
| Compuerta anti-victoria prematura y *handoff* | [`scripts/py/self_improve.py`](../../../scripts/py/self_improve.py), [`scripts/py/ci_local.py`](../../../scripts/py/ci_local.py) | `ci_local.py` corre en `pre-push`; `Stop` captura instintos; `HANDOFF_<id>.md` es manual | El agente puede cerrar turno/sesión declarando victoria con criterios `passes: false` o tests rotos y sin actualizar un `progress.md` limpio |
| Behaviour & Architecture fitness | [`scripts/py/ci_local.py`](../../../scripts/py/ci_local.py), [`scripts/py/repo_profiles.py`](../../../scripts/py/repo_profiles.py) | `pytest`, `sonar_audit.py`, `security_audit.py`, `audit_plugin_parity.py` | Sin *mutation testing* opcional, sin patrón *approved fixtures*, sin tests estructurales por perfil (ArchUnit / import-linter / dep-cruiser) ni compuerta E2E |
| Guides computacionales y deriva continua | [`scripts/py/workspace_audit.py`](../../../scripts/py/workspace_audit.py), [`scripts/py/session_token_monitor.py`](../../../scripts/py/session_token_monitor.py) | Auditoría estática bajo demanda y telemetría de tokens de sesión | Sin integración opcional de LSP/codemods, sin captura de feedback de runtime de la app (logs/CLI/SLOs) ni barrido periódico de deriva (*garbage collection*) |
| Loops autónomos y Grafos (DAG) | [`scripts/py/workflow_mode.py`](../../../scripts/py/workflow_mode.py), [`scripts/py/agent_worktree.py`](../../../scripts/py/agent_worktree.py) | Modos `auto`/`manual`, skills de orquestación y worktrees fijos | Sin runner CLI determinista acotado (`init -> feature -> verify -> handoff`) ni ejecutor declarativo de DAG de tareas con dependencias |

## 1. Contexto y objetivos

- **Problema**: `aecb` ya cubre muy bien la capa de reglas, paridad multi-harness, seguridad estática y mantenimiento del propio plugin, pero presenta brechas en el ciclo cerrado de ejecución de sesiones largas, la verificación funcional/estructural (*behaviour* y *architecture fitness*), el feedback computacional de runtime y la ejecución autónoma acotada por grafos de tareas.
- **Objetivo**: Elevar `aecb` a cobertura completa (12/12 frente a Martin Fowler y 12/12 frente a *Learn Harness Engineering*) mediante 4 bloques incrementales (1 PR por bloque), manteniendo presupuesto `0 $`, Python 3 stdlib pura y paridad `antigravity` ↔ `claude`.
- **Alcance**:
  - **Bloque A (PR 1) — Ciclo de sesión cerrado**: `feature_list.json` (`passes: false|true`), contrato `init` por proyecto, compuerta anti-victoria prematura en `Stop` (estricta en modo `auto`/épica activa; `warn` en sesiones normales) y *handoff* automático (`progress.md`).
  - **Bloque B (PR 2) — Behaviour & Architecture fitness**: *mutation testing* opcional por perfil, plantilla/guía de *approved fixtures*, tests estructurales de fronteras por perfil y compuerta E2E en `ci_local.py`.
  - **Bloque C (PR 3) — Guides computacionales y deriva continua**: integración opcional de LSP y recetas de codemods/autofix por perfil, captura de feedback de runtime (CLI/logs/SLOs) y motor periódico de *garbage collection* de deriva.
  - **Bloque D (PR 4) — Loops autónomos y Grafos (DAG)**: runner CLI acotado (`init -> feature -> verify -> handoff`) con tope de iteraciones/coste y grafo declarativo (DAG) de tareas sobre `backlog.py` + `agent_worktree.py`.
- **Fuera de alcance**:
  - Servicios cloud de pago o SaaS de observabilidad/CI (presupuesto estricto `0 $`).
  - Configuración concreta de repositorios consumidores (cada repo declara sus perfiles y comandos en `.governance/aecb.json`).
  - Modificación de motores internos del modelo o cambios incompatibles con el flujo rápido en sesiones `manual`.

## 2. Requisitos funcionales

### Bloque A — Ciclo de sesión cerrado (PR 1)

- **RF-01 — Manifiesto `feature_list.json` verificable**:
  - Nuevo motor `scripts/py/feature_list.py` (CLI `aecb feature-list init|add|status|verify|pass|check`) que gestiona `.agents/feature_list.json` (o ruta declarada en `.governance/aecb.json`) con esquema: `epic_id`, `schema_version`, `features[]` (`id`, `description`, `acceptance_criteria[]`, `verify_cmd`, `passes: bool`, `verified_at`, `evidence`).
  - Guard `PreToolUse` (extensión de `hook_manifest_guard.py`): en modo `auto` o épica activa, bloquea editar o borrar definiciones de `features[]` ya fijadas; solo permite transicionar `passes: false -> true` a través de `feature_list.py verify` (que ejecuta `verify_cmd` y exige salida `0`).
- **RF-02 — Contrato de inicialización de sesión (`init`)**:
  - Convención `.governance/init.sh` / `.governance/init.ps1` (o clave `session.init_cmd` en `.governance/aecb.json`) con *smoke check* idempotente y timeout acotado (`<= 30s`).
  - Ejecutable vía `aecb session-init` y comprobado en `SessionStart` (aviso compacto si falla o si el entorno no está listo; no bloquea sesiones sin contrato declarado).
- **RF-03 — Compuerta anti-victoria prematura (`Stop` / cierre)**:
  - Nuevo check en `Stop` (`scripts/py/session_gate.py`): comprueba si existe `feature_list.json` con elementos `passes: false` o si los checks rápidos configurados fallan.
  - **Política decidida**: estricta (`block`/exit no-cero con instrucciones accionables de autocorrección) solo cuando `workflow.mode == "auto"` o hay una épica activa declarada; en sesiones normales (`manual` sin épica activa), emite solo un aviso compacto (`warn`) para no frenar tareas rápidas.
- **RF-04 — Handoff automático de fin de sesión (`progress.md`)**:
  - Al finalizar sesión (`Stop`) o vía `aecb handoff`, actualiza atómicamente `.agents/progress.md` (y sincroniza con `HANDOFF_<id>.md` en `backlog.py` si hay tarea reclamada) con: rama actual, último commit, `git status` resumido, progreso de `feature_list.json` (`X/Y passing`) y siguiente acción concreta.

### Bloque B — Behaviour & Architecture fitness (PR 2)

- **RF-05 — Compuerta E2E en `ci_local.py` y `verification-loop`**:
  - Clave opcional `ci.e2e_cmd` en `.governance/aecb.json`; `ci_local.py` añade el paso `e2e` (se ejecuta en `pre-push` si está configurado o bajo `--e2e`; `SKIP` si el repo no lo declara).
- **RF-06 — Mutation testing opcional por perfil**:
  - Adaptadores ligeros en `scripts/py/mutation_gate.py` que invocan herramientas locales gratuitas ya instaladas según perfil (`mutmut` en `python`, `pitest` en `java-spring`, `stryker` en `angular`, `go-mutesting` en `go`) con umbral configurable (`quality_gates.mutation_min_score`), modo `SKIP` limpio si la herramienta no está instalada.
- **RF-07 — Patrón *Approved Fixtures* para Behaviour Harness**:
  - Plantilla y skill/referencia de *approved fixtures* (capturas/salidas doradas aprobadas por humano y verificadas deterministamente en tests) integrada en `tdd-workflow` y `verification-loop`, más validador en `ci_local.py` que avisa si un agente modifica fixtures aprobados sin confirmación explícita (`hook_manifest_guard.py`).
- **RF-08 — Tests estructurales (*Architecture Fitness*) por perfil**:
  - Clave `quality_gates.arch_cmd` en `.governance/aecb.json` + recetas por perfil (`import-linter` en `python`, `ArchUnit` en `java-spring`, `dependency-cruiser` en `angular`, reglas de paquetes en `go`) ejecutables como paso `arch` en `ci_local.py` y auditadas en `aecb-doctor`.

### Bloque C — Guides computacionales y deriva continua (PR 3)

- **RF-09 — Guides computacionales (LSP y codemods deterministas)**:
  - Diagnóstico de disponibilidad LSP por perfil en `aecb-doctor` y guía operativa de uso en `rules/AGENTS.md` / skills de stack.
  - Catálogo declarativo de codemods/autofix deterministas (`ruff check --fix`, `gofmt`, `eslint --fix`, OpenRewrite) configurable en `.governance/aecb.json` (`ci.codemod_cmd`) y ejecutable vía `aecb codemod --check|--apply`.
- **RF-10 — Observabilidad de runtime (logs, CLI, SLOs)**:
  - Motor `scripts/py/runtime_probe.py` configurable en capa de entorno/proyecto (`runtime.health_urls`, `runtime.log_paths`, `runtime.slo_budget`) que extrae un resumen compacto y redactado (reutilizando `aecb_private.py` para secretos/PII) consumible por el agente para depuración sin inundar el contexto.
- **RF-11 — Barrido continuo de deriva (*Garbage Collection*)**:
  - Extensión de `scripts/py/execute_sweep.py` y `workspace_audit.py` con modo `--gc` (detección de código muerto, enlaces rotos, drift de manifiestos, dependencias obsoletas, fixtures huérfanos y post-mortems sin rellenar), generando un informe accionable en `.agents/gc-report.json` / backlog sin mutar código sin confirmación.

### Bloque D — Loops autónomos acotados y Grafos (DAG) (PR 4)

- **RF-12 — Runner CLI de loop autónomo acotado**:
  - Nuevo motor `scripts/py/autonomous_loop.py` (`aecb loop run --max-iters N --max-minutes M`) que encadena de forma determinista: `session-init` → siguiente feature `passes: false` de `feature_list.json` → invocación de agente/comando configurado → `feature_list.py verify` → actualización de `progress.md`.
  - Se detiene ante: todos los criterios en `true`, tope de iteraciones/tiempo alcanzado, fallo repetido en el mismo criterio (`circuit breaker` tras 2 intentos fallidos) o violación de seguridad.
- **RF-13 — Grafo declarativo de tareas (DAG) multi-agente**:
  - Esquema `.agents/task_graph.json` (`nodes[]` con `id`, `feature_id`, `depends_on[]`, `agent`, `worktree`, `verify_cmd`, `status`) con motor `scripts/py/task_graph.py` que valida aciclicidad (detección de ciclos), calcula nodos listos (*fan-out* en worktrees aislados de `agent_worktree.py`), sincroniza resultados (*fan-in* con verificación) y publica el estado en `backlog.py` y `live_status.py`.

## 3. Requisitos no funcionales

- **Rendimiento**:
  - Hooks `SessionStart`, `PreToolUse` y `Stop`: `< 500 ms` en el caso común (timeout duro `<= 5s`; `session-init` acotado a `<= 30s`).
  - `rules/AGENTS.md` se mantiene `<= 12 KB`; descripciones de skills `<= 140` caracteres y comandos `<= 200` caracteres (`workspace_audit.py` y `optimize_catalog_tokens.py`).
  - `runtime_probe.py` acota salida a `<= 4 KB` para no inflar el contexto.
- **Seguridad**:
  - Cero secretos en `.agents/feature_list.json`, `.agents/progress.md`, `.agents/task_graph.json` o `gc-report.json`; redacción automática con `aecb_private.py`.
  - Comandos de `init`, `verify_cmd`, `e2e_cmd`, `arch_cmd` y `codemod_cmd` validados contra inyección y ejecutados sin `shell=True` o bajo la política de `security_policy.py` / `hook_safety.py`; las URLs/rutas de runtime sensibles solo se aceptan desde la capa de entorno (`ENV_ONLY_KEYS` en `aecb_config.py`).
  - Protección de integridad de `feature_list.json` y *approved fixtures* mediante `hook_manifest_guard.py`.
- **Coste**:
  - `0 $` por defecto: 100 % Python 3 stdlib pura, herramientas locales opcionales gratuitas y degradación limpia (`SKIP`) cuando no estén instaladas.
- **Calidad**:
  - SonarQube Quality Gate Rating A (`sonar_audit.py` sin violaciones, módulos `<= 400` líneas objetivo / `800` máx., complejidad `<= 15`), `pytest` en verde, `map_docs.py` `0` rotos y `audit_plugin_parity.py` en `PASS`.

## 4. Impacto y retrocompatibilidad

- **Contratos afectados**:
  - `.governance/aecb.json`: nuevas secciones opcionales (`session`, `quality_gates.mutation_min_score`, `quality_gates.arch_cmd`, `ci.e2e_cmd`, `ci.codemod_cmd`, `runtime`).
  - `.agents/`: nuevos ficheros efímeros/ignorados por Git (`feature_list.json`, `progress.md`, `task_graph.json`, `gc-report.json`).
  - Hooks: `antigravity/hooks.json` y `claude/hooks/hooks.json` (integración de `session_gate.py` en `Stop` y guarda de `feature_list.json`/fixtures en `PreToolUse`).
  - Espejo `claude/scripts/py/`: nuevos módulos añadidos a `MIRRORED_PY_MODULES` en [`scripts/py/sync_harness.py`](../../../scripts/py/sync_harness.py).
- **¿Rompe algo?**: `NO`. Todas las claves, ficheros y compuertas son aditivos y opt-in; sin `feature_list.json` ni `workflow.mode == "auto"`, el flujo actual permanece intacto.
- **Rollback**: Cada bloque entra en su propio PR independiente (PR 1..PR 4). Cualquier bloque puede revertirse con `git revert <sha>` en `< 2` minutos o desactivarse en caliente vía `.governance/aecb.json`.

<!-- aecb-extensions -->

## 5. Criterios de aceptación

- [x] **CA-01 (Bloque A)**: Dado un proyecto con `.agents/feature_list.json` en modo `auto`, cuando el agente intenta marcar `passes: true` manualmente o editar la definición de un criterio, entonces `hook_manifest_guard.py` lo bloquea; cuando ejecuta `feature_list.py verify` y `verify_cmd` devuelve `0`, entonces `passes` pasa a `true` con `verified_at` y evidencia.
- [x] **CA-02 (Bloque A)**: Dado un `feature_list.json` con criterios en `passes: false`, cuando se dispara `Stop`, entonces en modo `auto`/épica activa `session_gate.py` bloquea con instrucciones de autocorrección y actualiza `.agents/progress.md`; en modo `manual` sin épica activa solo emite aviso y actualiza `progress.md`.
- [x] **CA-03 (Bloque A)**: Dado un repo sin `init` ni `feature_list.json` (caso vacío/nulo), cuando corre `SessionStart` o `Stop`, entonces ambos terminan con salida `0` en `< 500 ms` sin errores.
- [x] **CA-04 (Bloque B)**: Dado `ci.e2e_cmd`, `quality_gates.arch_cmd` o `mutation_gate.py` configurados, cuando corre `ci_local.py run`, entonces ejecuta cada compuerta y falla si alguna no cumple; si la herramienta opcional no está instalada o no está declarada, reporta `SKIP` limpio.
- [x] **CA-05 (Bloque B)**: Dado un fichero dentro de `approved_fixtures`, cuando un agente intenta modificarlo sin confirmación, entonces `hook_manifest_guard.py` solicita confirmación/bloquea según política.
- [x] **CA-06 (Bloque C)**: Dado `runtime_probe.py` con logs que contienen secretos o líneas que superan el límite, cuando se ejecuta, entonces redacta secretos y acota la salida a `<= 4 KB`; cuando `execute_sweep.py --gc` corre sobre el repo, genera `.agents/gc-report.json` sin modificar archivos de código.
- [x] **CA-07 (Bloque D)**: Dado `autonomous_loop.py` con `--max-iters 2` y un criterio que falla repetidamente, entonces el *circuit breaker* detiene el loop sin bucle infinito y deja un `progress.md` trazable.
- [x] **CA-08 (Bloque D)**: Dado un `.agents/task_graph.json` con un ciclo `A -> B -> A` o JSON malformado, cuando corre `task_graph.py validate`, entonces falla con error claro; dado un DAG válido, resuelve el orden topológico y los nodos ejecutables en paralelo.
- [x] **CA-09 (Transversal)**: Al cerrar cada PR (Bloques A–D), `pytest`, `map_docs.py`, `workspace_audit.py` (SonarQube A + seguridad), `audit_plugin_parity.py` y `sync_harness.py --check` terminan en verde con `0` `consumer_refs`.

## 6. Paridad antigravity ↔ claude

| Capacidad | `antigravity` | `claude` | Paridad / Asimetría |
| :--- | :--- | :--- | :--- |
| Motores Python (`feature_list.py`, `session_gate.py`, `mutation_gate.py`, `runtime_probe.py`, `autonomous_loop.py`, `task_graph.py`) | Fuente en `scripts/py/` | Espejado en `claude/scripts/py/` vía `sync_harness.py` | Paridad 100 % |
| Compuerta `Stop` y guarda `PreToolUse` | `antigravity/hooks.json` | `claude/hooks/hooks.json` | Paridad 100 % usando los mismos motores con `--format agy\|claude` |
| Diagnóstico `aecb-doctor` (init, LSP, arch, E2E) | Skill `aecb-doctor` (`doctor_agy.py`) | Comando `/aecb-doctor` (`doctor_claude.py`) | Paridad 100 % vía `doctor_core.py` |
| Aviso de `SessionStart` (`init` / estado de `progress.md`) | CLI `aecb session-init` + `DOC-*` | Inyección `additionalContext` en `SessionStart` + CLI | Asimetría ya declarada en `harnesses.json`: Antigravity no expone `additionalContext` en `SessionStart` |

## 7. Preguntas abiertas

Todas las decisiones de alcance y política de Fase 1 han quedado resueltas con el usuario (`2026-12-05`):

- **P-01 (Bloques incluidos)**: **RESUELTA**. Se incluyen los 4 bloques completos (**A, B, C y D**).
- **P-02 (Política de la compuerta anti-victoria prematura)**: **RESUELTA**. Estricta solo en modo `auto` o épica activa; en sesiones normales (`manual`) se queda en modo `warn`/opcional para no frenar tareas rápidas.
- **P-03 (Estrategia de entrega)**: **RESUELTA**. Entrega incremental en **4 PRs independientes** (1 PR por bloque, empezando por el **Bloque A**).

## 8. Referencias

- *Harness engineering for coding agent users* — Birgitta Böckeler, Martin Fowler (2026-04-02): `https://martinfowler.com/articles/harness-engineering.html`
- *Learn Harness Engineering* — WalkingLabs: `https://walkinglabs.github.io/learn-harness-engineering/es/`
- [`doc/00-governance/templates/01_TOMA_REQUISITOS_E_IMPACTO.md`](../../00-governance/templates/01_TOMA_REQUISITOS_E_IMPACTO.md)
- [`scripts/py/ci_local.py`](../../../scripts/py/ci_local.py)
- [`scripts/py/workflow_mode.py`](../../../scripts/py/workflow_mode.py)
- [`scripts/py/backlog.py`](../../../scripts/py/backlog.py)
- [`scripts/py/agent_worktree.py`](../../../scripts/py/agent_worktree.py)
- [`scripts/py/self_improve.py`](../../../scripts/py/self_improve.py)
- [`scripts/py/workspace_audit.py`](../../../scripts/py/workspace_audit.py)
- [`harnesses.json`](../../../harnesses.json)
