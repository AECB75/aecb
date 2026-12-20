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

```powershell
# Entrada 1: Registrar idea en doc/06-backlog/IDEAS.md
pwsh -NoProfile -File scripts/ps1/aecb.ps1 new-lifecycle-task --task-id "feat/aecb/mi-idea" --phase IDEAS

# Transformar ideas Approved -> TODO.md (metodología 7 fases)
pwsh -NoProfile -File scripts/ps1/aecb.ps1 sync-ideas-todo

# Entrada 2: Ciclo completo 4 fases (REQ + PLAN + DOCS + REVIEW)
pwsh -NoProfile -File scripts/ps1/aecb.ps1 new-lifecycle-task --task-id "feat/app/export-csv" --phase REQ

# Entrada 3: Saltar REQ e iniciar directo en PLAN
pwsh -NoProfile -File scripts/ps1/aecb.ps1 new-lifecycle-task --task-id "refactor/scripts/cache" --phase PLAN

# Entrada 4: Tarea rápida directa a TODO.md + quick/
pwsh -NoProfile -File scripts/ps1/aecb.ps1 new-lifecycle-task --task-id "fix/doc/broken-anchor" --phase TODO
```

En Linux / WSL / macOS (`bash`):

```bash
bash scripts/sh/aecb.sh new-lifecycle-task --task-id "refactor/scripts/cache" --phase PLAN
bash scripts/sh/aecb.sh sync-ideas-todo
```

---

## 2. Matriz de Paridad 1-a-1 Manual $\leftrightarrow$ Plugin (`aecb` / `aecb`)

| Capacidad del Plugin / Agente | Windows 11 (`pwsh`) | Linux / WSL (`bash`) | Núcleo Python (`scripts/py/`) |
| :--- | :--- | :--- | :--- |
| **Resolver rutas (`docs-map.json`)** | `python scripts/py/docs_map.py --key <k>` | `python3 scripts/py/docs_map.py --key <k>` | [`docs_map.py`](../../scripts/py/docs_map.py) |
| **Validar nombre de rama** | `python scripts/py/validate_branch.py` | `python3 scripts/py/validate_branch.py` | [`validate_branch.py`](../../scripts/py/validate_branch.py) |
| **Instanciar ciclo de vida** | `scripts/ps1/aecb.ps1 new-lifecycle-task` | `scripts/sh/aecb.sh new-lifecycle-task` | [`new_lifecycle_task.py`](../../scripts/py/new_lifecycle_task.py) |
| **Ingerir `IDEAS.md` $\rightarrow$ `TODO.md`** | `scripts/ps1/aecb.ps1 sync-ideas-todo` | `scripts/sh/aecb.sh sync-ideas-todo` | [`sync_ideas_todo.py`](../../scripts/py/sync_ideas_todo.py) |
| **Archivar TODOs `[x]` $\rightarrow$ `done/`** | `scripts/ps1/aecb.ps1 archive-todo` | `scripts/sh/aecb.sh archive-todo` | [`archive_todo.py`](../../scripts/py/archive_todo.py) |
| **Backlog compartido Claude $\leftrightarrow$ Antigravity** | `scripts/ps1/aecb.ps1 backlog` | `scripts/sh/aecb.sh backlog` | [`backlog.py`](../../scripts/py/backlog.py) |
| **Generar Post-Mortem 5W (`fix/*`)** | `scripts/ps1/aecb.ps1 generate-postmortem` | `scripts/sh/aecb.sh generate-postmortem` | [`generate_postmortem.py`](../../scripts/py/generate_postmortem.py) |
| **Auditar enlaces y `docs-map.json`** | `scripts/ps1/aecb.ps1 map-docs` | `scripts/sh/aecb.sh map-docs` | [`map_docs.py`](../../scripts/py/map_docs.py) |
| **Lint/Fix Markdown (DavidAnson)** | `scripts/ps1/lint-markdown.ps1` | `scripts/sh/lint-markdown.sh` | *(Invoca `npx markdownlint-cli`)* |
| **Auditoría Workspace & Budget** | `scripts/ps1/aecb.ps1 workspace-audit` | `scripts/sh/aecb.sh workspace-audit` | [`workspace_audit.py`](../../scripts/py/workspace_audit.py) |
| **SonarQube Rating A Gate** | `scripts/ps1/aecb.ps1 sonar-audit` | `scripts/sh/aecb.sh sonar-audit` | [`sonar_audit.py`](../../scripts/py/sonar_audit.py) |
| **Seguridad y AgentShield** | `scripts/ps1/aecb.ps1 security-audit` | `scripts/sh/aecb.sh security-audit` | [`security_audit.py`](../../scripts/py/security_audit.py) |
| **Validar formato de commit** | `scripts/ps1/aecb.ps1 format-commit` | `scripts/sh/aecb.sh format-commit` | [`format_commit.py`](../../scripts/py/format_commit.py) |
| **Paridad `aecb` $\leftrightarrow$ `aecb`** | `scripts/ps1/aecb.ps1 audit-plugin-parity` | `scripts/sh/aecb.sh audit-plugin-parity` | [`audit_plugin_parity.py`](../../scripts/py/audit_plugin_parity.py) |
| **Autodescubrimiento y automejora** | `scripts/ps1/aecb.ps1 self-improve` | `scripts/sh/aecb.sh self-improve` | [`self_improve.py`](../../scripts/py/self_improve.py) |
| **Gestión de instintos doble nivel** | `scripts/ps1/aecb.ps1 instinct-manager` | `scripts/sh/aecb.sh instinct-manager` | [`instinct_manager.py`](../../scripts/py/instinct_manager.py) |
| **Revisión previa e integración PR** | `scripts/ps1/aecb.ps1 complete-task-pr` | `scripts/sh/aecb.sh complete-task-pr` | [`complete_task_pr.py`](../../scripts/py/complete_task_pr.py) |
| **Seguimiento y remediación post-PR** | `scripts/ps1/aecb.ps1 pr-steward` | `scripts/sh/aecb.sh pr-steward` | [`pr_steward.py`](../../scripts/py/pr_steward.py) |
| **Cursores atómicos para automatizaciones** | `scripts/ps1/aecb.ps1 bookmarks` | `scripts/sh/aecb.sh bookmarks` | [`bookmarks.py`](../../scripts/py/bookmarks.py) |
| **Promoción Multi-Tier / CD** | `scripts/ps1/git-flow-helper.ps1` | `scripts/sh/git-flow-helper.sh` | *(Tags `vX.Y.Z-sandbox` / `vX.Y.Z`)* |

---

## 3. Runbook End-to-End en Terminal (Sin Dependencia del Agente)

Secuencia recomendada para completar una tarea manualmente desde línea de comandos en Windows 11 (`pwsh`):

```powershell
# 1. Crear rama aislada desde main actualizado y validar gobernanza
git checkout main; git pull origin main
git checkout -b feat/aecb/mi-cambio
python scripts/py/validate_branch.py

# 2. (Opcional) Instanciar plantilla del punto de entrada elegido
pwsh -NoProfile -File scripts/ps1/aecb.ps1 new-lifecycle-task --task-id "feat/aecb/mi-cambio" --phase PLAN

# 3. Implementar siguiendo TDD (RED -> GREEN -> REFACTOR) y verificar suites completas
python -m pytest scripts/py/tests scripts/ps1/tests scripts/sh/tests -q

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
