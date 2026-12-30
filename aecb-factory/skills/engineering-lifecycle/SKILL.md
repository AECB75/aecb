---
name: engineering-lifecycle
description: "Run the 4-phase lifecycle (requirements, plan, docs, PR) from the generic base templates."
metadata:
  origin: AECB
---

# engineering-lifecycle

Ciclo de vida de 4 fases para cualquier cambio no trivial:
`1. Requisitos e impacto` -> `2. Plan y TDD` -> `3. Documentación y notas de versión` -> `4. Commits y PR`.

## Cuándo usarlo

- Una funcionalidad, un arreglo no trivial, una refactorización o un cambio de infraestructura.
- Un cambio que toca contratos compartidos, esquemas de datos o fronteras del sistema.
- Preparar una versión y sus notas.

## Uso

```bash
python <PLUGIN>/scripts/py/new_lifecycle_task.py --task-id "feat/<proyecto>/<id>" --phase REQ
python <PLUGIN>/scripts/py/new_lifecycle_task.py --issue <N> --phase REQ --attach-issue
python <PLUGIN>/scripts/py/new_lifecycle_task.py --task-id "feat/<proyecto>/<id>" --phase DAFO_PLAN
python <PLUGIN>/scripts/py/new_lifecycle_task.py --task-id "feat/<proyecto>/<id>" --phase TODO   # sin ceremonia
```

Envoltorios: `python3 <PLUGIN>/scripts/py/aecb.py new-lifecycle-task` y `<PLUGIN>/python3 scripts/py/aecb.py new-lifecycle-task`. Las rutas salen de `.governance/docs-map.json`.

## Qué hacer

1. **Requisitos** (`01_TOMA_REQUISITOS_E_IMPACTO.md`): RF, CA verificables (dado/cuando/entonces), impacto y retrocompatibilidad. Sin cambios que rompan contratos salvo aprobación.
2. **Plan** (`02_PLAN_ACCION_ARQUITECTURA.md`): reutiliza antes de escribir código nuevo, diseño, análisis DAFO de la propuesta (`--phase DAFO_PLAN` si compiten alternativas), TDD (`RED` -> `GREEN` -> `REFACTOR` -> `VERIFY`) y rollback.
3. **Documentación** (`03_DOCUMENTACION_Y_RELEASE_NOTES.md`): notas de versión, ADR si la decisión es difícil de revertir, `DAFO.md` (`--phase DAFO`), manuales, `STATUS.md`, `LOG.md` y postmortem en ramas `fix/*`. Va antes de la fase 4 para que viaje en el mismo squash.
4. **PR** (`04_PROPUESTA_COMMITS_PR.md`): rama `<tipo>/<proyecto>/<nombre>`, título `[type]-[projects]: <título>`, `python <PLUGIN>/scripts/py/ci_local.py run` en verde y `complete-task-pr`.

## Reglas

1. Todas las plantillas heredan `TEMPLATE_BASE.md` (`doc_templates.py check`).
2. Lo propio de un proyecto va en sus extensiones (`template_extensions` en `docs-map.json`), nunca en el plugin.
3. Fusión según `workflow.mode`: en `manual` (por defecto) la PR la fusiona una persona; en `auto` la fusiona `complete-task-pr` solo con el gate en verde.

## Paridad

Claude Code: la skill se espeja en `claude` y las plantillas viajan en `templates/lifecycle/`. Mismo motor (`new_lifecycle_task.py`).

## Ciclo de ingeniería (todos los proyectos)

Toda tarea recorre `Ideas -> To-Do -> Testing -> Feature -> Bug Hunting -> Doc`. Las 4 fases de arriba
producen los documentos de cada etapa:

| Etapa | Qué se hace | Artefacto o herramienta |
| :--- | :--- | :--- |
| **Ideas** | Propuesta sin compromiso | `IDEAS.md` (`--phase IDEAS`, `sync-ideas-todo`) |
| **To-Do** | Issue priorizada, requisitos y plan | Issue + `TODO.md`, fases 1 y 2 (`REQ_`, `PLAN_`) |
| **Testing** | Contratos y tests primero, en rojo | TDD `RED` (`tdd-workflow`) |
| **Feature** | Implementar hasta verde y refactorizar | `GREEN` -> `REFACTOR` |
| **Bug Hunting** | Caza funcional y visual/responsive; tras desplegar, gate de cards | `verification-loop`, E2E |
| **Doc** | Documentación, notas de versión y PR | Fases 3 y 4 |

- **Prioridad de issues**: `1. feat` -> `2. others` -> `3. security` -> `4. docs`.
- **Gate de despliegue**: tras cualquier despliegue en `sandbox` o `live`, todas las cards de la interfaz
  deben responder. Si una falla, se diagnostica y se arregla la causa raíz de su endpoint antes de dar el
  despliegue por válido.

## Bucle Diseño ↔ Código (Stitch / `DESIGN.md`, `$0`)

Integración opcional sin coste (`cost: free`, plantilla `design/DESIGN.md.tmpl`):

- **Ideas**: `explore-designs`, `visual-boards`, `slide-decks` para explorar opciones antes de codificar.
- **To-Do (`REQ`/`PLAN`)**: `design-md` ancla el trabajo en `DESIGN.md`; `design-critique` fija hallazgos.
- **Testing / Feature**: tests de tokens/contraste en rojo; `design-to-code` reutiliza el sistema de tokens existente.
- **Bug Hunting / Doc**: `code-to-design` + `edit-design`, verificación responsive/accesibilidad y sincronía de `DESIGN.md`.
- **Seguridad y control**: `design.stitch.allow_upload` solo en capa de entorno (confirmación previa por archivo); salidas de Stitch Loop se tratan como datos `untrusted` y solo entran como propuestas en `IDEAS.md` o `To-Do`, nunca como PR/merge autónomo.
