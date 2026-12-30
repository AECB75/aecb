# Guía de Flujo Manual y Paridad 1-a-1 (`MANUAL_WORKFLOW.md`)

> **Principio Operativo**: Cualquier flujo automatizado por el plugin (`aecb` / `aecb`) puede ejecutarse de forma determinista desde terminal (`pwsh`, `bash` o `python`) sin depender del agente.  
> **Contrato de Rutas**: [`.governance/docs-map.json`](../../.governance/docs-map.json) | **Estándar**: [`DOC_STANDARDS.md`](DOC_STANDARDS.md)

---

## 0. Ciclo de ingeniería común `[Ideas -> To-Do -> Testing -> Feature -> Bug Hunting -> Doc]`

Todos los proyectos recorren el mismo ciclo (regla en [`rules/AGENTS.md`](../../rules/AGENTS.md), diagrama en el
[`README.md`](../../README.md#2-ciclo-de-ingeniería-de-todos-los-proyectos)). Los puntos de entrada de la sección 1
deciden en qué etapa empieza una tarea; el resto de etapas no se salta:

| Etapa | Entrada manual | Salida verificable |
| :--- | :--- | :--- |
| **Ideas** | `new-lifecycle-task --phase IDEAS` | Bloque `## Idea ...` en `IDEAS.md` |
| **To-Do** | `sync-ideas-todo`, `--phase REQ`/`PLAN`/`TODO` | Issue etiquetada + tarea en `TODO.md` |
| **Testing** | Tests de contrato o TDD antes del código | Tests nuevos en rojo |
| **Feature** | Implementación | Tests en verde, `ci_local.py run` exit 0 |
| **Bug Hunting** | `verification-loop`, E2E funcional y visual/responsive | Sin fallos abiertos; tras desplegar, todas las cards responden |
| **Doc** | `--phase DOCS`/`REVIEW`, `complete-task-pr` | Docs, `LOG.md`, PR |

Las issues se ordenan `feat` -> `others` -> `security` -> `docs`. Tras cualquier despliegue en `sandbox` o
`live` se validan todas las cards de la interfaz; una card que falla bloquea el despliegue hasta arreglar la
causa raíz de su endpoint.

---

## 1. Puntos de Entrada Flexibles `[IDEAS -> REQUISITOS -> PLAN -> TODO]`

El ciclo de vida no impone burocracia lineal rígida cuando el alcance ya está claro. Puedes iniciar el trabajo desde cualquiera de los 4 puntos de entrada usando `new-lifecycle-task`:

| Punto de Entrada | Flag CLI (`-Phase` / `--phase`) | Artefactos Generados | Cuándo Usarlo |
| :--- | :---: | :--- | :--- |
| **1. Ideas** | `IDEAS` | Registra bloque `## Idea ...` en `IDEAS.md` | Propuesta exploratoria pendiente de maduración o priorización. |
| **2. Requisitos** | `REQ` / `ALL` | `REQ_`, `PLAN_`, `DOCS_`, `REVIEW_` en `plans/` | Features complejas, cambios transversales o impacto proyecto consumidor/SDK. |
| **3. Plan Técnico** | `PLAN` | `PLAN_`, `DOCS_`, `REVIEW_` en `plans/` (omite `REQ_`) | Requisitos ya aprobados externamente o refactors acotados. |
| **4. Tarea Directa** | `TODO` | Tarea 7-fases en `TODO.md` + `quick/QUICK_<slug>.md` | Cambios atómicos, hotfixes pequeños o tareas ya definidas sin ceremonia. |
| **Docs / Review** | `DOCS` / `REVIEW` | `DOCS_`+`REVIEW_` o solo `REVIEW_` | Cierre de documentación y preparación de PR tras implementación previa. |

### Ejemplos de Inicio por Punto de Entrada

Con el paquete `aecb` instalado (`pip install -e .` o desde wheel):

```bash
# Entrada 1: Registrar idea en doc/06-backlog/IDEAS.md
aecb new-lifecycle-task --task-id "feat/aecb/mi-idea" --phase IDEAS

# Transformar ideas Approved -> TODO.md (metodología 7 fases)
aecb sync-ideas-todo

# Entrada 2: Ciclo completo 4 fases (REQ + PLAN + DOCS + REVIEW)
aecb new-lifecycle-task --task-id "feat/app/export-csv" --phase REQ

# Entrada 3: Saltar REQ e iniciar directo en PLAN
aecb new-lifecycle-task --task-id "refactor/scripts/cache" --phase PLAN

# Entrada 4: Tarea rápida directa a TODO.md + quick/
aecb new-lifecycle-task --task-id "fix/doc/broken-anchor" --phase TODO
```

Desde un checkout del repositorio sin instalar el paquete (`python3`):

```bash
python3 scripts/py/aecb.py new-lifecycle-task --task-id "refactor/scripts/cache" --phase PLAN
python3 scripts/py/aecb.py sync-ideas-todo
```

---

## 2. Matriz de Paridad 1-a-1 Manual $\leftrightarrow$ Plugin (`aecb` / `aecb`)

| Capacidad del Plugin / Agente | Windows 11 (`pwsh`) | Linux / WSL (`bash`) | Núcleo Python (`scripts/py/`) |
| :--- | :--- | :--- | :--- |
| **Resolver rutas (`docs-map.json`)** | `python scripts/py/docs_map.py --key <k>` | `python3 scripts/py/docs_map.py --key <k>` | [`docs_map.py`](../../scripts/py/docs_map.py) |
| **Validar nombre de rama** | `python scripts/py/validate_branch.py` | `python3 scripts/py/validate_branch.py` | [`validate_branch.py`](../../scripts/py/validate_branch.py) |
| **Instanciar ciclo de vida** | `python scripts/py/aecb.py new-lifecycle-task` | `python3 scripts/py/aecb.py new-lifecycle-task` | [`new_lifecycle_task.py`](../../aecb-factory/scripts/py/new_lifecycle_task.py) |
| **Ingerir `IDEAS.md` $\rightarrow$ `TODO.md`** | `python scripts/py/aecb.py sync-ideas-todo` | `python3 scripts/py/aecb.py sync-ideas-todo` | [`sync_ideas_todo.py`](../../aecb-factory/scripts/py/sync_ideas_todo.py) |
| **Archivar TODOs `[x]` $\rightarrow$ `done/`** | `python scripts/py/aecb.py archive-todo` | `python3 scripts/py/aecb.py archive-todo` | [`archive_todo.py`](../../aecb-factory/scripts/py/archive_todo.py) |
| **Backlog compartido Claude $\leftrightarrow$ Antigravity** | `python scripts/py/aecb.py backlog` | `python3 scripts/py/aecb.py backlog` | [`backlog.py`](../../scripts/py/backlog.py) |
| **Generar Post-Mortem 5W (`fix/*`)** | `python scripts/py/aecb.py generate-postmortem` | `python3 scripts/py/aecb.py generate-postmortem` | [`generate_postmortem.py`](../../scripts/py/generate_postmortem.py) |
| **Auditar enlaces y `docs-map.json`** | `python scripts/py/aecb.py map-docs` | `python3 scripts/py/aecb.py map-docs` | [`map_docs.py`](../../aecb-factory/scripts/py/map_docs.py) |
| **Lint/Fix Markdown (stdlib)** | `python scripts/py/markdown_lint.py --check` | `python3 scripts/py/markdown_lint.py --check` | [`markdown_lint.py`](../../scripts/py/markdown_lint.py) |
| **Auditoría Workspace & Budget** | `python scripts/py/aecb.py workspace-audit` | `python3 scripts/py/aecb.py workspace-audit` | [`workspace_audit.py`](../../scripts/py/workspace_audit.py) |
| **SonarQube Rating A Gate** | `python scripts/py/aecb.py sonar-audit` | `python3 scripts/py/aecb.py sonar-audit` | [`sonar_audit.py`](../../aecb-factory/scripts/py/sonar_audit.py) |
| **Seguridad y AgentShield** | `python scripts/py/aecb.py security-audit` | `python3 scripts/py/aecb.py security-audit` | [`security_audit.py`](../../scripts/py/security_audit.py) |
| **Validar formato de commit** | `python scripts/py/aecb.py format-commit` | `python3 scripts/py/aecb.py format-commit` | [`format_commit.py`](../../aecb-factory/scripts/py/format_commit.py) |
| **Paridad `aecb-agy` $\leftrightarrow$ `aecb-cc`** | `python scripts/py/aecb.py audit-plugin-parity` | `python3 scripts/py/aecb.py audit-plugin-parity` | [`audit_plugin_parity.py`](../../scripts/py/audit_plugin_parity.py) |
| **Autodescubrimiento y automejora** | `python scripts/py/aecb.py self-improve` | `python3 scripts/py/aecb.py self-improve` | [`self_improve.py`](../../scripts/py/self_improve.py) |
| **Gestión de instintos doble nivel** | `python scripts/py/aecb.py instinct-manager` | `python3 scripts/py/aecb.py instinct-manager` | [`instinct_manager.py`](../../scripts/py/instinct_manager.py) |
| **Revisión previa e integración PR** | `python scripts/py/aecb.py complete-task-pr` | `python3 scripts/py/aecb.py complete-task-pr` | [`complete_task_pr.py`](../../scripts/py/complete_task_pr.py) |
| **Seguimiento y remediación post-PR** | `python scripts/py/aecb.py pr-steward` | `python3 scripts/py/aecb.py pr-steward` | [`pr_steward.py`](../../aecb-factory/scripts/py/pr_steward.py) |
| **Cursores atómicos para automatizaciones** | `python scripts/py/aecb.py bookmarks` | `python3 scripts/py/aecb.py bookmarks` | [`bookmarks.py`](../../scripts/py/bookmarks.py) |
| **Promoción Multi-Tier / CD** | `python scripts/py/aecb.py git-flow-helper` | `python3 scripts/py/aecb.py git-flow-helper` | [`git_flow_helper.py`](../../aecb-factory/scripts/py/git_flow_helper.py) |

---

## 3. Runbook End-to-End en Terminal (Sin Dependencia del Agente)

Secuencia recomendada para completar una tarea manualmente desde línea de comandos en Windows 11 (`pwsh`):

```powershell
# 1. Crear rama aislada desde main actualizado y validar gobernanza
git checkout main; git pull origin main
git checkout -b feat/aecb/mi-cambio
python scripts/py/validate_branch.py

# 2. (Opcional) Instanciar plantilla del punto de entrada elegido
python scripts/py/aecb.py new-lifecycle-task --task-id "feat/aecb/mi-cambio" --phase PLAN

# 3. Implementar siguiendo TDD (RED -> GREEN -> REFACTOR) y verificar suites completas
python -m pytest scripts/py/tests aecb-llm/scripts/py/tests aecb-secdev/scripts/py/tests aecb-factory/scripts/py/tests skills/skill-comply/tests -q

# 4. Gate de calidad (el mismo que corre en pre-push)
python scripts/py/ci_local.py run

# 5. Revisión previa y PR (fusión según workflow.mode)
python scripts/py/complete_task_pr.py --review-only --title "[feat]-[aecb]: descripcion concisa"
python scripts/py/complete_task_pr.py --yes --title "[feat]-[aecb]: descripcion concisa"
```

### Modos de operación (`workflow.mode`, #175)

| Modo | Guardarraíl (`hook_mode_guard.py`) | Fase 4 (`complete_task_pr.py`) |
| :--- | :--- | :--- |
| `manual` (por defecto) | Pregunta antes de cada `git commit`, `git push`, `gh pr create`, fusión o acción destructiva | Pregunta antes de publicar; fusiona solo con `--merge` |
| `auto` | Commit, push y PR sin preguntar; sigue preguntando ante fusiones directas y acciones destructivas | No pregunta y fusiona solo si el gate de esa ejecución sale en verde; con `--skip-gate` no fusiona |

- `auto` solo se activa desde la capa de entorno (`~/.config/aecb/env.json` / `%APPDATA%\aecb\env.json`, override opcional `AECB_ENV_DIR`, `{"workflow": {"mode": "auto"}}`)
  o con `AECB_WORKFLOW_MODE=auto`. En `.governance/aecb.json` un repo solo puede endurecer a `manual`; el doctor
  avisa si pide `auto`.
- Las denegaciones de `hook_safety` (comandos catastróficos, ramas mal nombradas) se aplican en los dos modos.
- En `auto`, `self_improve.py --promote` no necesita `--confirm`: las otras 3 compuertas siguen siendo obligatorias.
- Comprobar el modo efectivo: `python scripts/py/workflow_mode.py`.
