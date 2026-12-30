---
name: todo-lifecycle
description: "Shape TODO.md tasks with the common sections and archive completed items."
disable-model-invocation: true
metadata:
  origin: AECB
---

# todo-lifecycle

Formato de las tareas de `TODO.md` y archivado de las completadas en `todo_done` (ruta de `.governance/docs-map.json`, normalmente `doc/06-backlog/done/`).

## Cuándo usarlo

- Al añadir o refinar tareas en `TODO.md`.
- Al marcar una tarea como hecha (`- [x]`).
- Para dejar `TODO.md` solo con tareas pendientes.

## Uso

```bash
python <PLUGIN>/scripts/py/archive_todo.py --all-completed --notes "<cómo se verificó>"
python <PLUGIN>/scripts/py/archive_todo.py --complete "<título>" --notes "<entregable>"
python <PLUGIN>/scripts/py/backlog.py gh-sync --check
```

Envoltorios: `python3 <PLUGIN>/scripts/py/aecb.py archive-todo` y `<PLUGIN>/python3 scripts/py/aecb.py archive-todo`.

## Qué hacer

1. Una tarea es `- [ ] **Título**` seguida de `<!-- aecb-task: id=... epic=... issue=N deps=a,b -->`.
2. Su issue (o su nota `QUICK_`) lleva las secciones comunes: Motivación, Criterios de aceptación, Paridad y Artefactos.
3. Al terminar, marca `[x]` y archiva con `archive_todo.py`.

## Reglas

1. Nunca dejes tareas `[x]` en `TODO.md`.
2. Archiva siempre con el script (`TODO_<título>_<fecha>.md`), que resuelve las rutas con `docs_map.py`.
3. Toda issue abierta tiene su tarea y al revés (`gh-sync --check`).
4. **Una sesión nueva por tarea y repositorio**: cada tarea de `TODO.md` o issue se ejecuta en una sesión nueva abierta en su repositorio propietario (`<repo>`), sin encadenar varias tareas en la misma conversación ni mezclar repositorios.
5. **Archivado obligatorio de trabajo y sesiones completadas**: todo lo completado va al archivo — nunca dejes tareas `[x]`, worktrees ya fusionados ni sesiones terminadas abiertas. Solo cuando la PR esté fusionada en `main` y el worktree reciclado (`agent_worktree.py recycle`), archiva la sesión (Antigravity: `ConversationService/UpdateConversation` con `{"archived": true}`, nunca `DeleteConversation`; Claude Code: `backlog.py done` + `recycle` + cierre/limpieza `CLAUDE_CODE_TRANSCRIPT_LOCAL_GC`). Nunca archives con cambios sin commit, sin merge o con gates en rojo.

## Paridad

Claude Code: la skill se espeja en `claude`; `/aecb-todo` usa el mismo backlog. Mismos scripts (`archive_todo.py`, `backlog.py done`, `agent_worktree.py recycle`). Asimetría `session_archival` declarada en `harnesses.json`: Claude Code no expone API de archivado de conversación equivalente a `ConversationService/UpdateConversation` de Antigravity.
