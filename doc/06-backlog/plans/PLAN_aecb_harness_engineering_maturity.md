# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `feat/aecb/harness-engineering-maturity`
> **Fecha**: `2026-12-05` | **Autor/Rol**: `Antigravity / arquitecto`
> **Estado**: `COMPLETADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_aecb_harness_engineering_maturity.md` (requisitos en [`REQ_aecb_harness_engineering_maturity.md`](REQ_aecb_harness_engineering_maturity.md))

---

## 0. Estado actual

- **Se reutiliza**:
  - [`scripts/py/aecb_config.py`](../../../scripts/py/aecb_config.py): lectura de capas `AECB_*` > `.governance/aecb.json` > `<AECB_ENV_DIR>/aecb/env.json`.
  - [`scripts/py/workflow_mode.py`](../../../scripts/py/workflow_mode.py): resolución confiable del modo `manual` vs `auto` (las capas no confiables solo endurecen).
  - [`scripts/py/file_lock.py`](../../../scripts/py/file_lock.py): `file_lock` con PID + `write_atomic` para escritura segura entre procesos.
  - [`scripts/py/hook_safety.py`](../../../scripts/py/hook_safety.py): `deny_reason` para rechazar comandos peligrosos sin duplicar reglas.
  - [`scripts/py/hook_manifest_guard.py`](../../../scripts/py/hook_manifest_guard.py): despachador `manifest` de `PreToolUse` (`hook_pretool.py`) y emisión de `security_events`.
  - [`scripts/py/aecb_private.py`](../../../scripts/py/aecb_private.py): validación `within(path, root)` para evitar path-traversal.
  - [`scripts/py/backlog.py`](../../../scripts/py/backlog.py): detección de tareas/épicas activas en `.git/aecb-backlog/state.json`.
  - [`scripts/py/sync_harness.py`](../../../scripts/py/sync_harness.py): espejado de `MIRRORED_PY_MODULES` hacia `claude/scripts/py/`.
- **Qué falta (por bloques incrementales)**:
  - **Bloque A (PR 1, este plan de ejecución)**: `scripts/py/feature_list.py`, `scripts/py/session_init.py`, `scripts/py/session_gate.py`, extensión de `hook_manifest_guard.py` e integración en `antigravity/hooks.json` y `claude/hooks/hooks.json`.
  - **Bloques B–D (PRs 2–4)**: compuerta E2E / *mutation testing* / *approved fixtures* / *architecture fitness* (PR 2), LSP / codemods / `runtime_probe.py` / `--gc` (PR 3) y `autonomous_loop.py` / `task_graph.py` (PR 4).

## 1. Contexto y objetivos

- **Problema**: [`REQ_aecb_harness_engineering_maturity.md`](REQ_aecb_harness_engineering_maturity.md) identifica brechas frente a *Harness engineering for coding agent users* y *Learn Harness Engineering*: ausencia de lista estructurada e inmutable en definición (`feature_list.json`), sin contrato `init` en `SessionStart`, sin compuerta anti-victoria prematura en `Stop` y sin `progress.md` automático al cierre de sesión (además de los bloques B–D).
- **Objetivo**: Implementar el **Bloque A (PR 1 — Ciclo de sesión cerrado)** con paridad 100 % `antigravity` ↔ `claude`, presupuesto `0 $`, Python 3 stdlib pura y SonarQube Rating A, dejando diseñada la hoja de ruta de los Bloques B–D.
- **Alcance**:
  - `RF-01`..`RF-04`, `CA-01`..`CA-03` y `CA-09` en rama `feat/aecb/harness-session-loop`.
  - Motores Python, hooks `SessionStart`/`PreToolUse`/`Stop`, espejo `claude/`, pruebas `pytest` y validación documental.
- **Fuera de alcance**:
  - Implementación de los bloques B, C y D (irán en PR 2, PR 3 y PR 4 independientes).
  - Servicios cloud de pago o comandos interactivos bloqueantes en sesiones `manual` sin épica activa.

## 2. Diseño

### Flujo del Bloque A (Ciclo de Sesión Cerrado) y Hoja de Ruta (B–D)

```mermaid
flowchart LR
    Start["SessionStart"] --> Init["session_init.py (.governance/init.* o session.init_cmd)"]
    Init --> Work["Edición / Tareas"]
    Work -->|"PreToolUse"| Guard["hook_manifest_guard.py (anti-manipulación feature_list.json)"]
    Work -->|"Verificación"| Verify["feature_list.py verify (verify_cmd -> passes: true)"]
    Verify --> Stop["Stop hook"]
    Stop --> Gate["session_gate.py"]
    Gate -->|"Escribe atómicamente"| Prog[".agents/progress.md"]
    Gate -->|"auto / épica activa + pendientes"| Block["block (instrucciones accionables)"]
    Gate -->|"manual sin épica o todo en true"| Pass["warn / allow"]
```

Hoja de ruta incremental de los siguientes bloques (PR 2..PR 4):
- **PR 2 (Bloque B)**: `ci.e2e_cmd`, `quality_gates.arch_cmd`, `scripts/py/mutation_gate.py` y protección de *approved fixtures* en `hook_manifest_guard.py`.
- **PR 3 (Bloque C)**: diagnóstico LSP, `ci.codemod_cmd`, `scripts/py/runtime_probe.py` (`<= 4 KB` redactado) y `execute_sweep.py --gc` (`.agents/gc-report.json`).
- **PR 4 (Bloque D)**: `scripts/py/autonomous_loop.py` (con *circuit breaker*) y `scripts/py/task_graph.py` (`.agents/task_graph.json` integrado con `backlog.py` + `agent_worktree.py`).

- **Patrones**:
  - *Fail-open* en hooks de sesión (`SessionStart`, `PreToolUse` por guarda, `Stop` ante `stop_hook_active` o ausencia de `feature_list.json`).
  - *Command validation* sin `shell=True`: argv explícito validado con `hook_safety.deny_reason`.
  - *Atomic write + file locking*: reutilización de `file_lock.py` para `feature_list.json` y `.agents/progress.md`.
- **Tipado e inmutabilidad**:
  - Dataclasses inmutables `@dataclass(frozen=True)`: `FeatureItem`, `FeatureList`, `VerifyResult` (`feature_list.py`), `InitResult` (`session_init.py`) y `GateResult` (`session_gate.py`).
  - Colecciones inmutables (`Tuple[...]`) y tipos explícitos en todas las firmas públicas (sin `Any` abierto salvo deserialización JSON acotada).

## 3. Pasos (TDD)

- [x] **RED**: Crear `test_feature_list.py`, `test_session_init.py`, `test_session_gate.py` y ampliar `test_hook_manifest_guard.py` cubriendo `RF-01`..`RF-04`, `CA-01`..`CA-03` y casos límite (JSON corrupto, path-traversal, timeout de `init`, `stop_hook_active`, modo `auto` vs `manual`).
- [x] **GREEN**: Implementar `scripts/py/feature_list.py`, `scripts/py/session_init.py`, `scripts/py/session_gate.py`, extender `scripts/py/hook_manifest_guard.py`, cablear `antigravity/hooks.json` y `claude/hooks/hooks.json`, actualizar `scripts/py/sync_harness.py` y stubs en `test_doctor_claude.py`, y ejecutar `sync_harness.py`.
- [x] **REFACTOR**: Verificar complejidad cognitiva `<= 15`, módulos `<= 350` líneas, constantes para evitar `S1192` y cero `shell=True`.
- [x] **VERIFY**: Ejecutar `pytest scripts/py/tests llm/scripts/py/tests scripts/sh/tests -q`, `doc_templates.py check`, `map_docs.py`, `workspace_audit.py` (SonarQube A + seguridad), `audit_plugin_parity.py` y `sync_harness.py --check`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Fuente única Python espejada en `claude/`, reutilizando `file_lock.py`, `aecb_config.py`, `workflow_mode.py` y `hook_safety.py` con presupuesto `$0`. | `F-01`, `F-02`, `F-03` |
| **Debilidades** | Añade un nuevo archivo de contrato en `.agents/` (`feature_list.json`, `progress.md`) y un comando en `SessionStart`/`Stop` que debe mantenerse `< 500 ms` cuando no aplica. | `D-01` |
| **Oportunidades** | Sienta las bases verificables (`feature_list.json` + `progress.md`) para los bloques B–D (fitness, runtime y loops autónomos/DAG). | `O-02` |
| **Amenazas** | Posible fricción en sesiones rápidas si `Stop` bloqueara siempre o bucle infinito en `Stop`; mitigado con política estricta solo en `auto`/épica y corte por `stop_hook_active`. | `A-01`, `A-02` |

- **Veredicto**: `GO` (entrega incremental empezando por el Bloque A; Bloques B–D quedan acotados a PRs independientes).

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Política estricta de `session_gate.py` solo en `auto` o épica activa (`manual` = `warn`) | Bloquear siempre en `Stop` aunque no sea una épica ni modo `auto` | Ninguno en sesiones rápidas (`< 5 ms` no-op); bloqueo real cuando hay épica o modo `auto` | Requiere activar `workflow.mode=auto` o `AECB_EPIC_ACTIVE=1` / claim en backlog para bloqueo estricto |
| Proteger `feature_list.json` dentro de `hook_manifest_guard.py` | Crear un nuevo subproceso/hook `PreToolUse` separado | `0` procesos adicionales por herramienta | Reutiliza el despachador `manifest` existente manteniendo latencia `< 500 ms` |
| Entrega incremental en 4 PRs (Bloques A, B, C, D) | PR monolítico con los 4 bloques juntos | Revisiones acotadas, rollback trivial por bloque | Requiere abrir 3 PRs sucesivos tras PR 1 |

## 6. Riesgos y rollback

- **Riesgo — Bucle infinito en hook `Stop`**: si el agente reintenta cerrar y `Stop` sigue bloqueando indefinidamente. **Mitigación**: respetar `stop_hook_active` en el payload para degradar a `warn` tras el primer bloqueo, y vía de escape verificable (`feature_list.py verify`).
- **Riesgo — Regresión en `test_hook_parity.py` o `test_doctor_claude.py`**: desalineación entre `antigravity/hooks.json` y `claude/hooks/hooks.json`. **Mitigación**: añadir los mismos motores a ambos ficheros y a `MIRRORED_PY_MODULES` + stubs en `test_doctor_claude.py`.
- **Rollback**: `git revert <sha-del-squash>` en `< 2` minutos; los ficheros de `.agents/` están ignorados por Git y no afectan al repo si se eliminan.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [x] **CA-01**: `test_feature_list.py` y `test_hook_manifest_guard.py` validan creación, `verify` con `verify_cmd`, redacción de secretos, bloqueo de edición directa/auto-aprobación en modo `auto` o épica activa, y `ask`/`force_ask` en modo `manual`.
- [x] **CA-02**: `test_session_gate.py` valida generación atómica de `.agents/progress.md`, bloqueo con instrucciones accionables en `auto`/épica activa cuando hay criterios `passes: false`, aviso (`warn`) en `manual` sin épica, y degradación con `stop_hook_active`.
- [x] **CA-03**: `test_session_init.py` y `test_session_gate.py` validan que sin `init` ni `feature_list.json` ambos terminan en `allow`/`skip` con salida `0` y sin escribir ficheros en `.agents/`.
- [x] **CA-04**: `test_mutation_gate.py`, `test_arch_fitness.py` y `test_ci_local.py` validan `ci.e2e_cmd`, `quality_gates.arch_cmd` y `mutation_gate.py` con `SKIP` limpio si faltan herramientas opcionales.
- [x] **CA-05**: `test_hook_manifest_guard.py` valida protección de *approved fixtures* (`ask` en `manual`, `deny` en `auto`/épica, override `AECB_APPROVE_FIXTURES=1`).
- [x] **CA-06**: `test_runtime_probe.py` y `test_drift_gc.py` validan claves `ENV_ONLY_KEYS` para `runtime.*`, redacción de secretos, tope `<= 4 KB` y `.agents/gc-report.json` sin mutar código (`execute_sweep.py --gc`).
- [x] **CA-07**: `test_autonomous_loop.py` valida loop acotado (`--max-iters`, `--max-minutes`), expansión segura de `--agent-cmd`, verificación por `feature_list.py`, actualización de `.agents/progress.md` y corte por *circuit breaker* tras fallos repetidos.
- [x] **CA-08**: `test_task_graph.py` valida detección de ciclos (`A -> B -> A`), rechazo de JSON malformado o *path traversal*, orden topológico determinista, *fan-out* en worktrees y *fan-in* con `verify_node`.
- [x] **CA-09**: `pytest` completo, `doc_templates.py check`, `map_docs.py`, `workspace_audit.py` (SonarQube A + seguridad), `audit_plugin_parity.py` y `sync_harness.py --check` terminan en verde con `0` `consumer_refs`.

## 8. Paridad antigravity ↔ claude

- **Espejados vía [`scripts/py/sync_harness.py`](../../../scripts/py/sync_harness.py)**: `feature_list.py`, `session_init.py`, `session_gate.py`, `mutation_gate.py`, `arch_fitness.py`, `ci_local.py`, `hook_manifest_guard.py`, `codemod_gate.py`, `runtime_probe.py`, `drift_gc.py`, `execute_sweep.py`, `aecb_config.py`, `autonomous_loop.py`, `task_graph.py`.
- **Hooks en paridad**:
  - `SessionStart`: `session_init.py --hook --format agy|claude` (`timeout: 30`) en [`antigravity/hooks.json`](../../../antigravity/hooks.json) y [`claude/hooks/hooks.json`](../../../claude/hooks/hooks.json).
  - `PreToolUse`: `hook_pretool.py` incluye guarda `manifest` (`hook_manifest_guard.py`) para `feature_list.json`.
  - `Stop`: `session_gate.py --hook --format agy|claude` (`timeout: 5`) en ambos `hooks.json`.
- **Asimetría**: En `SessionStart`, `claude` puede devolver `additionalContext` JSON en `stdout`; `antigravity` emite avisos de fallo por `stderr` (asimetría ya declarada en el protocolo `SessionStart` del harness).

## 9. Preguntas abiertas

- Todas resueltas en [`REQ_aecb_harness_engineering_maturity.md`](REQ_aecb_harness_engineering_maturity.md) (`P-01`: 4 bloques, `P-02`: bloqueo estricto solo en `auto`/épica activa, `P-03`: 4 PRs incrementales empezando por Bloque A).

## 10. Referencias

- [`REQ_aecb_harness_engineering_maturity.md`](REQ_aecb_harness_engineering_maturity.md)
- [`doc/00-governance/DAFO.md`](../../00-governance/DAFO.md)
- [`doc/00-governance/templates/02_PLAN_ACCION_ARQUITECTURA.md`](../../00-governance/templates/02_PLAN_ACCION_ARQUITECTURA.md)
- [`scripts/py/workflow_mode.py`](../../../scripts/py/workflow_mode.py)
- [`scripts/py/hook_manifest_guard.py`](../../../scripts/py/hook_manifest_guard.py)
- [`scripts/py/file_lock.py`](../../../scripts/py/file_lock.py)
- [`scripts/py/backlog.py`](../../../scripts/py/backlog.py)
- [`scripts/py/sync_harness.py`](../../../scripts/py/sync_harness.py)
