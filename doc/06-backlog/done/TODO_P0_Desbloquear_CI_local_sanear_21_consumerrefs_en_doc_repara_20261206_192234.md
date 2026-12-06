---
title: "**[P0] Desbloquear CI local: sanear 21 `consumer_refs` en `doc/`, reparar `doc/CONTEXT.md` y 14 `MD007`**"
status: COMPLETED
completed_at: "2026-12-06 19:22:34"
---

# TODO: **[P0] Desbloquear CI local: sanear 21 `consumer_refs` en `doc/`, reparar `doc/CONTEXT.md` y 14 `MD007`**

## 1. Descripción de la Tarea

- **Estado**: COMPLETED
- **Fecha de Finalización**: 2026-12-06 19:22:34

### Detalle Original

<!-- aecb-task: id=audit-p0-consumer-refs-context epic=auditoria-integral-2026-12-06 issue=214 -->
- **Motivación**: `ci_local.py run` (`workspace_audit`) y `consumer_refs.py` fallan (`EXIT 1`) por 21 apariciones de términos declarados en la capa de entorno dentro de 7 ficheros de `doc/`; `audit-docs.py --scope full` falla por referencia rota `claude/` en `doc/CONTEXT.md:11` y `markdownlint-cli` reporta 14 `MD007` en `doc/06-backlog/done/`.
- **Criterios de aceptación**: Rama sugerida `fix/doc/consumer-refs-and-context`; 0 hits en `consumer_refs.py --repo .`, `audit-docs.py --root . --scope full` sin errores deterministas de spine, 0 errores `MD007` en `doc/**/*.md` y `ci_local.py run` en verde (`EXIT 0`).
- **Paridad**: Aplica a la raíz documental y se refleja en los enlaces y guías compartidas con `aecb-agy` y `aecb-cc`.
- **Artefactos**: `doc/CONTEXT.md`, `doc/01-architecture/dgrms/DGRM_aecb_llm_connector_scaling_path.mmd`, `doc/01-architecture/dgrms/DGRM_aecb_llm_connector_target_b.mmd`, `doc/01-architecture/dgrms/DGRM_aecb_llm_connector_target_c.mmd`, `doc/02-adr/ADR_aecb_0008_aecb_llm_connector.md`, `doc/04-operations/runbooks/MANUAL_aecb_llm.md`, `doc/06-backlog/IDEAS.md`, `doc/06-backlog/plans/REQ_aecb_generic_llm_connector.md`, `doc/06-backlog/done/`.

## 2. Verificación y Criterios de Aceptación

- [x] Tarea implementada y verificada contra criterios de aceptación.

## 4. Metadatos de Integración y Commit

- **Rama / PR**: `fix/doc/consumer-refs-and-context`
- **Commit SHA**: `c4de1c6`
- **Fecha**: `2026-12-06 19:22:34`
- **Gobernanza**: Quality Gate A / markdownlint OK
