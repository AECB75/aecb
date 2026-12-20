# Manual: Backlog Compartido entre Claude Code y Antigravity (`MANUAL_shared_backlog.md`)

> **Decisión**: [ADR-0005](../../02-adr/ADR_aecb_0005_shared_backlog_multi_harness.md) | **Motor**: [`backlog.py`](../../../scripts/py/backlog.py)
> **Claude Code**: `/aecb-todo`, `/epic-decompose`, `/epic-claim`, `/epic-sync`, `/epic-close` | **Antigravity**: skill `shared-backlog`

---

## 1. Qué se comparte

| Qué | Dónde |
| :--- | :--- |
| Tareas y épicas | `TODO.md` (ruta de `.governance/docs-map.json`) |
| Dueño, estado, rama, último commit, nota | `.git/aecb-backlog/state.json` (común a todos los worktrees, fuera de git) |
| Notas de relevo | `doc/06-backlog/quick/HANDOFF_<id>.md` |
| Tareas terminadas | `doc/06-backlog/done/` (vía `archive_todo.py`) |

Estados: `todo`, `in_progress`, `review`, `handoff`, `blocked`, `done`. Un claim en
`in_progress`/`review` sin actualizar durante 4 h queda libre (`AECB_BACKLOG_TTL_HOURS`).

---

## 2. Órdenes

Ejecuta desde la carpeta del repo en el que trabajas. Indica el agente con `--agent claude|agy|human` o `AECB_AGENT`.

```powershell
python3 scripts/py/aecb.py backlog init                              # repo nuevo del app
python3 scripts/py/aecb.py backlog list                              # en curso, relevos y pendientes
python3 scripts/py/aecb.py backlog next --agent agy --claim          # siguiente libre (relevos primero)
python3 scripts/py/aecb.py backlog claim mi-tarea --agent claude --worktree
python3 scripts/py/aecb.py backlog checkpoint --agent claude --note "tests en verde, falta doc"
python3 scripts/py/aecb.py backlog handoff --agent claude --note "falta X; siguiente: pytest -k y"
python3 scripts/py/aecb.py backlog done mi-tarea --agent agy --note "verificado con pytest"
python3 scripts/py/aecb.py backlog release mi-tarea --agent human --force   # liberar a mano
```

```bash
python3 scripts/py/aecb.py backlog list --brief
python3 scripts/py/backlog.py --json list --all
```

### Épicas

```bash
python3 scripts/py/backlog.py epic add "Backup nocturno" --objective "Copias diarias verificadas"
python3 scripts/py/backlog.py add "Script de backup" --epic backup-nocturno --detail "**01 - ROLE:** SRE ..."
python3 scripts/py/backlog.py next --agent agy --epic backup-nocturno --claim
python3 scripts/py/backlog.py epic sync backup-nocturno
python3 scripts/py/backlog.py epic close backup-nocturno --agent claude
python3 scripts/py/backlog.py gh-sync --create-missing --close-done   # vuelca 4 secciones + enlaces; usa --no-sync-bodies para omitir placeholders <rutas>
python3 scripts/py/backlog.py gh-sync --check                         # solo lectura: paridad issues ↔ TODO.md
```

---

## 3. Flujos

### 3.1. Relevo por tokens (uno detrás de otro)

1. Claude trabaja con `claim` y hace `checkpoint --note` tras cada paso.
2. Al quedarse sin presupuesto: commit de lo que compile y `handoff --note "hecho / pendiente / siguiente comando"`. Si la sesión se cierra, el hook `SessionEnd` hace el relevo con la última nota; si se corta sin aviso, queda el checkpoint del último turno y, a las 4 h, la tarea se libera.
3. Agy abre la misma carpeta, ejecuta `list --brief` (los relevos salen primero), lee `quick/HANDOFF_<id>.md`, hace `claim` y sigue en la rama indicada.

### 3.2. Trabajo simultáneo (tareas distintas)

Si el repo usa worktrees fijos por agente ([`MANUAL_agent_worktrees.md`](MANUAL_agent_worktrees.md)), cada agente reclama en su worktree (`<repo>-antigravity` / `<repo>-claude`) sin `--worktree`: la rama se crea allí y `handoff` la suelta para el otro agente. Lo que sigue es para tareas extra en paralelo:

1. Cada agente reclama su tarea con `--worktree`: se crea `<repo>.wt/<id>` en la rama `feat/<proyecto>/<id>` (o `--branch fix/...`).
2. Abre esa carpeta en el agente correspondiente. El estado es común, así que `claim` impide que los dos cojan la misma tarea.
3. `done` marca `[x]`, archiva y borra el worktree si no tiene cambios sin commit.

---

## 4. Hooks

| Harness | Evento | Acción |
| :--- | :--- | :--- |
| Claude Code | `SessionStart` | Añade el resumen `list --brief` al contexto |
| Claude Code | `Stop`, `PreCompact` | `checkpoint --auto` (rama, commit, ficheros sin commit) |
| Claude Code | `SessionEnd` | `handoff --auto` de las tareas en curso |
| Antigravity | `Stop` | `checkpoint --auto` (dentro del repo aecb) |

`--auto` nunca falla ni escribe nada si el repo no tiene backlog o el agente no tiene tareas en curso.

---

## 5. Problemas frecuentes

- **"La tarea la tiene claude/agy"**: no la toques; usa `next`. El mantenedor puede liberarla con `release --agent human --force`.
- **"El backlog está bloqueado"**: otro proceso está escribiendo. El lock (`file_lock.py`) solo se rompe pasados 60 s si el proceso que lo tiene ya no existe; `done` actualiza el estado, la marca `[x]` de `TODO.md` y el archivado bajo ese mismo lock.
- **Estado perdido**: borrar `.git/aecb-backlog/` deja todas las tareas en `todo`; `TODO.md` no cambia.
