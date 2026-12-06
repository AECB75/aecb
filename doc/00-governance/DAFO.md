# DAFO de Proyecto: aecb

> **ID de Tarea**: `feat/aecb/dafo-system-templates`
> **Fecha**: `2026-11-29` | **Autor/Rol**: `Arquitectura y Gobernanza`
> **Estado**: `APROBADO`
> **Ubicación en el repo**: `doc/00-governance/DAFO.md`

---

## 0. Estado actual

`aecb` opera como plugin agnóstico de ingeniería multi-harness (`Antigravity` ↔ `claude` en `Claude Code`), con reglas acotadas por presupuesto de tokens, worktrees fijos por agente (`agent_worktree.py`), backlog compartido (`backlog.py`), servidor MCP local con Ollama (`llm`) y CI local bajo presupuesto `$0` (`ci_local.py`).

## 1. Contexto y objetivos

- **Problema**: consolidar la paridad multi-harness, la seguridad de los hooks y el aislamiento agnóstico (`DOC-17`) mientras crece el catálogo de skills, scripts y telemetría.
- **Objetivo**: guiar las prioridades de hardening, paridad y automatización con trazabilidad CAME hacia `doc/06-backlog/TODO.md`.
- **Alcance**: núcleo del plugin (`scripts/py/`, `skills/`, `rules/`), distribución espejo `claude/`, hooks y servidor MCP local.
- **Fuera de alcance**: configuración o credenciales propias de repositorios consumidores.

## 2. Matriz DAFO del proyecto

| Cuadrante | ID | Factor | Impacto | Evidencia / Ruta |
| :--- | :--- | :--- | :---: | :--- |
| **Fortalezas (Interno +)** | `F-01` | Paridad automatizada con fuente única Python y verificación en `sync_harness.py --check` | `Alto` | `scripts/py/sync_harness.py` |
| **Fortalezas (Interno +)** | `F-02` | Separación estricta de configuración en 3 capas sin secretos ni costes por defecto (`$0`) | `Alto` | `scripts/py/aecb_config.py` |
| **Fortalezas (Interno +)** | `F-03` | Aislamiento por worktree y backlog compartido con locking atómico y telemetría local | `Medio` | `scripts/py/agent_worktree.py`, `scripts/py/backlog.py` |
| **Debilidades (Interno -)** | `D-01` | Escapes puntuales en guardrails de hooks (`aecb_llm_private_guard.py`, `hook_safety.py`) y confinamiento MCP | `Alto` | `doc/06-backlog/TODO.md` (`#141`) |
| **Debilidades (Interno -)** | `D-02` | Fugas residuales `DOC-17` en docs/tests y escritura sin lock en telemetría JSON/JSONL | `Alto` | `doc/06-backlog/TODO.md` (`#142`) |
| **Debilidades (Interno -)** | `D-03` | Desajuste menor en manifiestos (`package.json`) y scripts legacy en `audit-docs.py` | `Medio` | `doc/06-backlog/TODO.md` (`#143`) |
| **Oportunidades (Externo +)** | `O-01` | Descarga de tareas mecánicas y privadas a modelos locales Ollama vía `llm` | `Alto` | `doc/00-governance/LLM_GOVERNANCE.md` |
| **Oportunidades (Externo +)** | `O-02` | Estandarización estratégica con plantillas DAFO y perfiles `stack` bajo demanda (`aecb-sync`) | `Medio` | `doc/00-governance/templates/` |
| **Amenazas (Externo -)** | `A-01` | Saturación de ventana de contexto y consumo excesivo de tokens en sesiones largas | `Alto` | `rules/AGENTS.md` |
| **Amenazas (Externo -)** | `A-02` | Deriva silenciosa entre harnesses al evolucionar hooks, skills o manifiestos | `Medio` | `scripts/py/audit_plugin_parity.py` |

## 3. Mapa visual de vectores

```mermaid
flowchart TB
    subgraph Interno["Factores Internos"]
        direction LR
        F["Fortalezas<br/>F-01: Paridad Python única<br/>F-02: Config 3 capas $0<br/>F-03: Worktrees y backlog"]
        D["Debilidades<br/>D-01: Bypasses en guardrails<br/>D-02: Fugas DOC-17 y locks<br/>D-03: Desajuste manifiestos"]
    end
    subgraph Externo["Factores Externos"]
        direction LR
        O["Oportunidades<br/>O-01: Routing Ollama local<br/>O-02: DAFO y perfiles stack"]
        A["Amenazas<br/>A-01: Presupuesto de tokens<br/>A-02: Deriva multi-harness"]
    end
    F -->|"Apalancar"| O
    D -->|"Corregir"| A
```

## 4. Matriz CAME (Plan de acción estratégico)

| Estrategia CAME | IDs origen | Acción concreta | Destino (`TODO` / `PLAN` / `ADR` / `Issue`) |
| :--- | :--- | :--- | :--- |
| **Corregir** (Debilidades) | `D-01` | Confinar `root`/`url` en MCP local y endurecer guardas `PreToolUse` | Issue `#141` (`TODO.md`) |
| **Corregir** (Debilidades) | `D-02` | Purgar referencias locales `DOC-17` y añadir file-locking + rotación | Issue `#142` (`TODO.md`) |
| **Corregir** (Debilidades) | `D-03` | Alinear `package.json`, `hooks.json` y soporte `projects` en `audit-docs.py` | Issue `#143` (`TODO.md`) |
| **Afrontar** (Amenazas) | `A-01`, `A-02` | Mantener topes de tokens en `workspace_audit.py` y `sync_harness.py --check` | `scripts/py/ci_local.py` |
| **Mantener** (Fortalezas) | `F-01`..`F-03` | Conservar fuente única en `scripts/py/` y ejecución `doc_templates.py check` | `scripts/py/tests/` |
| **Explotar** (Oportunidades) | `O-01`, `O-02` | Adoptar `TEMPLATE_DAFO_*` en todo plan de acción y delegar `extract`/`summarize` locales | `doc/00-governance/templates/` |

## 5. Cadencia de revisión

- **Periodicidad**: en cada release menor/mayor de `aecb` o tras completar una épica de auditoría.
- **Disparadores extraordinarios**: fallo en `DOC-16`/`DOC-17` o cambios en la API de hooks de `Antigravity` / `Claude Code`.
- **Responsable**: mantenedor del plugin en rama dedicada dentro del worktree `aecb-antigravity`.

<!-- aecb-extensions -->

## 6. Criterios de aceptación

- [x] **CA-01**: Cada factor (`F-*`, `D-*`, `O-*`, `A-*`) cita rutas reales dentro del repositorio sin `consumer_refs`.
- [x] **CA-02**: Las debilidades críticas (`D-01`..`D-03`) están vinculadas a las issues `#141`..`#143` en `TODO.md`.

## 7. Paridad antigravity ↔ claude

Documento de gobernanza propio del repositorio `aecb`; las plantillas base y su motor se espejan en `aecb-cc/templates/lifecycle/` y `aecb-cc/scripts/py/`.

## 8. Preguntas abiertas

- **P-01**: ¿Incorporar métrica automática de vigencia del `DAFO.md` en `workspace_audit.py`? Por defecto: revisión manual en cierre de épica.

## 9. Referencias

- `doc/STATUS.md`, `doc/06-backlog/TODO.md`, `doc/00-governance/LLM_GOVERNANCE.md`
