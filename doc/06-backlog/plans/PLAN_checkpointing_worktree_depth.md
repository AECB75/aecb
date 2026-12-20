# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `checkpointing_worktree_depth`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_checkpointing_worktree_depth.md` (Issue `#259`)

---

## 0. Estado actual

Se parte de un repositorio **100 % Python 3.12+ stdlib** (`0` dependencias externas, `0` archivos `.ps1`/`.sh`/`.js`/`.ts`):

- [`scripts/py/harness_audit.py`](../../../scripts/py/harness_audit.py) (`290` L): audita hooks críticos, presupuestos de contexto, señales de tiempo de `autonomous_loop.py`, skills solapadas, `effort:` en `agents/*.md`, incidencias recurrentes y mods; no comprueba límites de profundidad de subagentes, `isolation: worktree`, `memory: project`, `sparsePaths` ni `baseRef`.
- [`scripts/py/agent_worktree_provision.py`](../../../scripts/py/agent_worktree_provision.py) (`175` L): copia ficheros ignorados según `copy` en `.governance/agent-worktrees.json` (`.env`, `.env.*` por defecto), sin soporte de `.worktreeinclude` ni validación explícita de *path traversal* o symlinks salientes.
- [`doc/04-operations/runbooks/MANUAL_agent_worktrees.md`](../../04-operations/runbooks/MANUAL_agent_worktrees.md) y [`doc/04-operations/runbooks/MANUAL_session_token_telemetry.md`](../../04-operations/runbooks/MANUAL_session_token_telemetry.md): no documentan `.worktreeinclude`, `sparsePaths`, `baseRef`, `isolation: worktree`, `memory: project`, `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH`, `--fork-session`, `/rewind`, `/branch`, `CLAUDE_CODE_TRANSCRIPT_LOCAL_GC` ni `CLAUDE_CODE_ENABLE_SDK_FILE_CHECKPOINTING`.

## 1. Contexto y objetivos

- **Problema**: La Issue `#259` solicita endurecer el arnés frente a recursividad descontrolada de subagentes, colisiones de agentes mutadores, fuga accidental de secretos en worktrees y pérdida de contexto/estado en sesiones largas.
- **Objetivo**: Implementar CA-01..CA-04 en Python 3.12+ stdlib puro, manteniendo `HIGH=0` en `harness_audit.py --check`, retrocompatibilidad total cuando no existe `.worktreeinclude`, SonarQube Rating A y paridad vía `sync_harness.py`.
- **Alcance**: `scripts/py/harness_audit.py`, `scripts/py/agent_worktree_provision.py`, `harnesses.json`, `MANUAL_agent_worktrees.md`, `MANUAL_session_token_telemetry.md`, `test_harness_audit.py`, `test_agent_worktree.py`, este plan y `DOCS_checkpointing_worktree_depth.md` (más espejos regenerados en `aecb-cc/`).
- **Fuera de alcance**: Ejecutar `git sparse-checkout` mutante desde `agent_worktree.py`; añadir `isolation: worktree` o `memory: project` masivamente a los 40+ agentes existentes; modificar `aecb-cc/` a mano.

## 2. Diseño

```mermaid
flowchart LR
    HA["scripts/py/harness_audit.py"] -->|"LOW/MEDIUM"| AG["agents/*.md (isolation/memory)"]
    HA -->|"LOW/MEDIUM"| CFG[".claude/settings*.json & .governance/*.json (max_depth/sparsePaths/baseRef)"]
    WT[".worktreeinclude"] -->|"allowlist + seguridad"| PRV["scripts/py/agent_worktree_provision.py"]
    PRV -->|"copia segura"| DEST["worktree destino"]
    DOC["MANUAL_agent_worktrees.md & MANUAL_session_token_telemetry.md"] -->|"asimetrías"| HJ["harnesses.json"]
```

- **CA-01 (`harness_audit.py`)**:
  - Añade `SEV_LOW = "LOW"` y contadores `medium`/`low` en el reporte JSON y resumen CLI (sin alterar `high` ni el código de salida de `--check` cuando `HIGH=0`).
  - `_audit_agents` valida `isolation:` (`worktree`) y `memory:` (`user`, `project`, `local`) como `MEDIUM` si son inválidos; avisa en `LOW` cuando un agente mutador (`Write`/`Edit`/`MultiEdit`/`NotebookEdit` no listado en `disallowedTools`) carece de `isolation: worktree`; emite `missing_agent_project_memory` (`LOW`) a nivel repo si hay `>= 2` agentes o agentes mutadores sin ningún `memory: project`.
  - `_audit_subagent_depth` valida `env.CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` en `.claude/settings*.json` / plantilla y `max_depth` / `subagents.max_depth` en `.governance/aecb.json` (entero `>= 1`; `> 5` avisa `excessive_subagent_depth` `MEDIUM`), emitiendo `missing_subagent_depth_limit` (`LOW`) cuando falta en repos con `>= 2` agentes o mutadores.
  - `_audit_worktree_config` valida `worktree.sparsePaths` / `sparsePaths` / `sparse_paths` (lista no vacía de rutas relativas seguras sin `/`, `\`, letra de unidad ni `..`) y `worktree.baseRef` (`fresh`/`head`).
- **CA-02 (`agent_worktree_provision.py`)**:
  - `load_worktreeinclude(main)` carga `.worktreeinclude` si existe (o es symlink). Si existe, actúa como *allowlist* autoritativa (no cae a `DEFAULT_CONFIG["copy"]`), evita copiar secretos no listados y soporta `#` comentarios y `!patrón` de exclusión.
  - Validación estricta: rechaza y avisa sobre rutas absolutas (`/`, `\`, `C:\...`), bytes nulos, `..` (*path traversal*), `.` / vacíos, directorios terminados en `/` y symlinks que escapen de `repo_root` o `target`.
  - Soporta literales explícitos bajo directorios ignorados completos mediante `git check-ignore -q` y avisa de patrones no coincidentes o fichero vacío.
  - Preserva 100 % las firmas `config_files_to_copy` y `copy_config` (con parámetro opcional `warnings`). `provision()` propaga todos los avisos en su lista de mensajes.
- **CA-03 (Runbooks y `harnesses.json`)**:
  - Amplía `MANUAL_agent_worktrees.md` y `MANUAL_session_token_telemetry.md` con todos los flags y directivas requeridas.
  - Registra las 3 asimetrías en `harnesses.json` bajo `asymmetries.agy`.

## 3. Pasos (TDD)

- [x] **RED**: Añadir pruebas de CA-01 en `scripts/py/tests/test_harness_audit.py` y de CA-02 en `scripts/py/tests/test_agent_worktree.py`; verificar fallos esperados (`9 failed`).
- [x] **GREEN**: Implementar helpers en `scripts/py/harness_audit.py` y `scripts/py/agent_worktree_provision.py`.
- [x] **REFACTOR**: Revisar complejidad cognitiva (`<= 15`), duplicación de literales (`S1192 = 0`), excepciones no vacías (`S108 = 0`) y límites de archivo (`S104 <= 800`).
- [x] **VERIFY**: Actualizar runbooks y `harnesses.json`, ejecutar `sync_harness.py`, archivar `#259` y correr todos los gates del repo.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Controles de seguridad y gobernanza 100 % Python stdlib, retrocompatibles y no bloqueantes en el repo actual | `F-01` |
| **Debilidades** | Emite avisos `LOW` en repos con agentes existentes sin `max_depth`/`isolation: worktree` hasta adoptarlos | `D-01` |
| **Oportunidades** | Previene fugas de `.env*` no declarados y recursividad infinita de subagentes en ambos harnesses | `O-01` |
| **Amenazas** | Patrones maliciosos o symlinks en `.worktreeinclude`; mitigado con validación estricta y defensa en profundidad en `copy_config` | `A-01` |

- **Veredicto**: `GO`

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| `.worktreeinclude` reemplaza `DEFAULT_CONFIG["copy"]` cuando existe | Combinarlo con `[".env", ".env.*"]` | Ninguno | Evita copiar `.env.prod` no listado |
| Hallazgos nuevos en `harness_audit.py` con severidad `LOW`/`MEDIUM` | Marcarlos `HIGH` | Avisos informativos hasta configurar | Ninguno (`HIGH=0`) |
| Validar `sparsePaths`/`baseRef` sin mutar `git sparse-checkout` | Activar sparse checkout automático | Solo auditoría + doc | Sin riesgo de romper checkouts |

## 6. Riesgos y rollback

- **Riesgo**: Un repo añade un `.worktreeinclude` vacío esperando mantener `.env`. **Mitigación**: aviso explícito `AVISO: .worktreeinclude vacío` y documentación clara en `MANUAL_agent_worktrees.md`.
- **Riesgo**: Falso positivo de `isolation: worktree` en agentes de solo lectura con `Bash`. **Mitigación**: solo se consideran mutadores `Write`, `Edit`, `MultiEdit` y `NotebookEdit` no excluidos en `disallowedTools`.
- **Rollback**: `git revert <sha-del-squash>` seguido de `python3 scripts/py/sync_harness.py --repo-root .`.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [x] **CA-01**: Validación no bloqueante (`LOW`/`MEDIUM`, `HIGH=0`) en `scripts/py/harness_audit.py` para `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH`/`max_depth`, `isolation: worktree`, `memory: project` y `sparsePaths`/`baseRef`.
- [x] **CA-02**: Soporte `.worktreeinclude` en `scripts/py/agent_worktree_provision.py` con allowlist explícita y rechazo estricto de rutas absolutas, `..`, symlinks salientes y patrones vacíos/sin coincidencias.
- [x] **CA-03**: Documentación actualizada en `MANUAL_agent_worktrees.md` y `MANUAL_session_token_telemetry.md` y asimetrías declaradas en `harnesses.json`.
- [x] **CA-04**: Pruebas en `test_agent_worktree.py` y `test_harness_audit.py` en verde, SonarQube Rating A y paridad `sync_harness.py --check`.

## 8. Paridad aecb-agy ↔ aecb-cc

`harness_audit.py` y `agent_worktree_provision.py` residen en la raíz y se espejan en `aecb-cc/scripts/py/` mediante `sync_harness.py`. Los flags exclusivos de Claude Code quedan declarados explícitamente en `harnesses.json` (`asymmetries.agy`).

## 9. Preguntas abiertas

- **P-01**: Sin preguntas abiertas bloqueantes para `#259`.

## 10. Referencias

- [`DOCS_checkpointing_worktree_depth.md`](../../05-changelog/DOCS_checkpointing_worktree_depth.md)
- [`scripts/py/harness_audit.py`](../../../scripts/py/harness_audit.py)
- [`scripts/py/agent_worktree_provision.py`](../../../scripts/py/agent_worktree_provision.py)
- [`harnesses.json`](../../../harnesses.json)
- Issue `#259`
