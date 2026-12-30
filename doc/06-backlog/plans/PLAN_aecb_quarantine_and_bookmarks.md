# Fase 2: Plan de acción, diseño y TDD — Arquitectura Quarantine-then-Act y bookmarks atómicos

> **ID de Tarea**: `feat/aecb/issue-249`
> **Fecha**: `2026-12-14` | **Autor/Rol**: `Antigravity / arquitecto`
> **Estado**: `COMPLETADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_aecb_quarantine_and_bookmarks.md` (requisitos en [`REQ_aecb_quarantine_and_bookmarks.md`](REQ_aecb_quarantine_and_bookmarks.md))

---

## 0. Estado actual

- **Se reutiliza**:
  - [`scripts/py/file_lock.py`](../../../scripts/py/file_lock.py): `file_lock`, `write_atomic`, `LockTimeout`.
  - [`scripts/py/instinct_manager.py`](../../../scripts/py/instinct_manager.py): `redact_secrets` para sanitizar cursores/metadatos antes de persistir.
  - [`scripts/py/drift_gc.py`](../../../scripts/py/drift_gc.py) y [`scripts/py/backlog_gh.py`](../../../aecb-factory/scripts/py/backlog_gh.py): fuentes reales para persistencia de cursores.
  - [`scripts/py/workspace_audit.py`](../../../scripts/py/workspace_audit.py), [`scripts/py/workflow_skeleton.py`](../../../scripts/py/workflow_skeleton.py), [`scripts/py/sync_harness.py`](../../../scripts/py/sync_harness.py) y [`harnesses.json`](../../../harnesses.json).
- **Falta**:
  - Módulo `scripts/py/bookmarks.py` y su espejado en `aecb-cc/scripts/py/`.
  - Integración de cursores en `drift_gc.py` y `backlog_gh.py` / `backlog.py`.
  - Subagentes en cuarentena `agents/quarantine-reader.md` y `aecb-secdev/agents/secdev-quarantine-reader.md`, más validación estricta en `workspace_audit.py` y declaración en `harnesses.json` / `aecb-secdev/`.
  - Documentación en `rules/AGENTS.md`, `aecb-secdev/skills/secdev-appsec-controls/` y pruebas TDD.

## 1. Contexto y objetivos

- **Problema**: Procesar contenido externo no confiable con un agente que tiene herramientas de escritura o shell expone el repositorio a *prompt injection*; repetir rutinas sin cursores persistentes reprocesa elementos ya tratados.
- **Objetivo**: Separar lectura en cuarentena (resúmenes `untrusted` sin escritura ni shell) de la actuación validada, respaldado por `bookmarks.py` atómico e idempotente en `.agents/bookmarks.json`.
- **Alcance**: `bookmarks.py`, `drift_gc.py`, `backlog_gh.py`, `backlog.py`, `agents/quarantine-reader.md`, `aecb-secdev/`, `workspace_audit.py`, `workflow_skeleton.py`, `sync_harness.py`, `aecb-sync.{sh,ps1}`, `harnesses.json`, `rules/AGENTS.md`, tests y docs.
- **Fuera de alcance**: Cambios ajenos a `#249` en `AGENTS.md` raíz o `aecb-cc/packs/mods/`.

## 2. Diseño

```mermaid
flowchart LR
    Ext["Entrada externa no confiable"] --> Reader["Subagente en cuarentena (Read, Grep, Glob)"]
    Reader -->|"Resumen untrusted: true"| Act["Orquestador actuador"]
    Act -->|"Valida esquema, rutas e invariantes"| Check{"¿Cursor o ID nuevo?"}
    Book[(".agents/bookmarks.json")] <-->|"file_lock + write_atomic"| Check
    Check -->|"Ya visto"| Skip["No-op idempotente"]
    Check -->|"Nuevo"| Exec["Acción segura + advance_bookmark"]
```

- **Patrones**:
  - *Quarantine-then-Act*: aislamiento estricto de herramientas en frontmatter (`tools: Read, Grep, Glob` + `disallowedTools`) verificado por `workspace_audit.py` sin falsos positivos sobre `disallowedTools`.
  - *Escritura atómica y doble bloqueo*: `threading.Lock` intra-proceso por ruta resuelta + `file_lock` inter-procesos (con reintento acotado en `win32` ante `PermissionError` transitorio durante borrado NTFS) + `write_atomic`.
  - *Idempotencia y recuperación*: `advance_bookmark` compara `(cursor, seen_ids, metadata)` y evita reescrituras innecesarias; ante `.agents/bookmarks.json` corrupto, rescata entradas válidas o reinicia limpio sin lanzar excepciones no controladas.
- **Tipado e inmutabilidad**:
  - `@dataclass(frozen=True)` para `BookmarkEntry`, `StoreLoadResult`, `AdvanceResult`.
  - Constantes de módulo (`S1192`), funciones cortas (`S3776 <= 15`, `S107 <= 7`), `<= 400` líneas.

## 3. Pasos (TDD)

- [x] **RED**: Crear `scripts/py/tests/test_bookmarks.py` y `scripts/py/tests/test_quarantine_and_bookmarks.py` cubriendo `CA-01`..`CA-04`, concurrencia multi-hilo/multi-proceso y datos corruptos; ejecutar `pytest` para confirmar fallo RED esperado.
- [x] **GREEN**: Implementar `scripts/py/bookmarks.py`, `agents/quarantine-reader.md`, `aecb-secdev/agents/secdev-quarantine-reader.md`, integración en `drift_gc.py` y `backlog_gh.py`/`backlog.py`, endurecimiento en `workspace_audit.py`/`workflow_skeleton.py`/`harnesses.json`/`aecb-sync.{sh,ps1}` y documentación en `rules/AGENTS.md` + `secdev-appsec-controls`.
- [x] **REFACTOR**: Sincronizar espejos con `sync_harness.py`, comprobar `sonar_audit.py` Rating A, `prompt_audit.py` y `claude plugin validate`.
- [x] **VERIFY**: Completar Fase 3 (`DOCS_aecb_quarantine_and_bookmarks.md`, `doc/STATUS.md`, `doc/LOG.md`, `MANUAL_WORKFLOW.md`), ejecutar `lint-markdown.ps1 -Fix`, `map_docs.py`, `pytest`, `audit_plugin_parity.py` y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Reutiliza `file_lock.py`, `instinct_manager.py`, `workspace_audit.py` y `sync_harness.py` con Python stdlib `$0`. | `F-01`, `F-02`, `F-03` |
| **Debilidades** | Los subagentes en cuarentena dependen del respeto de `tools`/`disallowedTools` por el runtime; mitigado con auditoría estática en `workspace_audit.py` y contrato `untrusted`. | `D-01`, `D-03` |
| **Oportunidades** | Base reutilizable para rutinas recurrentes (`drift_gc`, `backlog gh-sync`, triaje AppSec) sin reprocesamiento. | `O-01`, `O-02` |
| **Amenazas** | Contención en NTFS (`PermissionError` transitorio) o corrupción de `.agents/bookmarks.json`; mitigado con bloqueo intra-proceso + reintentos acotados + recuperación resiliente. | `A-01`, `A-02` |

- **Veredicto**: `GO`.

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| JSON atómico único `.agents/bookmarks.json` | Un fichero por fuente | Bloqueo único corto con `file_lock` | Límite `max_seen` configurable para evitar crecimiento ilimitado |
| Bloqueo por hilos + `file_lock` + reintento NTFS | Usar solo `file_lock` sin mutex en memoria | ~25 líneas extra en `bookmarks.py` | Ninguno relevante |
| Validar `tools:` aislado en `workspace_audit.py` | Regex sobre todo el frontmatter | Evita falsos positivos al declarar `disallowedTools` | Mantiene retrocompatibilidad con tests YAML existentes |

## 6. Riesgos y rollback

- **Riesgo — Regresión en `workspace_audit.py` o tests existentes**: **Mitigación**: respetar las reglas actuales para agentes no `quarantine*` y conservar la detección en YAML multilínea.
- **Riesgo — Exceder tope `2048 B` de `SessionStart` al editar `rules/AGENTS.md`**: **Mitigación**: ampliar de forma concisa una viñeta existente o usar etiqueta corta y verificar `test_token_caps.py`.
- **Rollback**: `git revert <sha-del-squash>` + `python scripts/py/sync_harness.py` en `< 2` minutos.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [x] **CA-01**: Subagentes en cuarentena validados en `agents/` y `aecb-secdev/agents/` con aislamiento de herramientas y salida `untrusted`.
- [x] **CA-02**: `scripts/py/bookmarks.py` con `.agents/bookmarks.json` atómico e idempotente integrado en `drift_gc` y `backlog gh-sync`.
- [x] **CA-03**: Documentación en `rules/AGENTS.md` / `secdev-appsec-controls` y tests de concurrencia y corrupción en verde.
- [x] **CA-04**: `sonar_audit.py` Rating A, `sync_harness.py --check` `IN_SYNC` y paridad verificada.

## 8. Paridad antigravity ↔ claude

- **Espejados vía `sync_harness.py`**: `bookmarks.py`, `drift_gc.py`, `backlog_gh.py`, `backlog.py`, `workspace_audit.py`, `workflow_skeleton.py`, `agents/quarantine-reader.md`, `rules/AGENTS.md`.
- **Addon `aecb-secdev`**: `aecb-secdev/agents/secdev-quarantine-reader.md` y `aecb-secdev/skills/secdev-appsec-controls/` compartidos por ambos harnesses.

## 9. Preguntas abiertas

- Sin preguntas abiertas pendientes (`P-01` cerrada en el `REQ`).

## 10. Referencias

- [`REQ_aecb_quarantine_and_bookmarks.md`](REQ_aecb_quarantine_and_bookmarks.md)
- [`doc/00-governance/DAFO.md`](../../00-governance/DAFO.md)
- [`doc/00-governance/templates/02_PLAN_ACCION_ARQUITECTURA.md`](../../00-governance/templates/02_PLAN_ACCION_ARQUITECTURA.md)
