# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `docs/aecb/req-secure-dev-plugin`
> **Fecha**: `2026-12-06` | **Autor/Rol**: `Equipo AECB / Arquitecto de Seguridad`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/06-backlog/plans/DOCS_aecb_req_secure_dev_plugin.md` (documentación de arquitectura previa a la implementación)

---

## 0. Estado actual

- Documentación generada y validada antes de ejecutar el código de las Etapas 1–4 en rama `docs/aecb/req-secure-dev-plugin`:
  - `README.md` raíz actualizado con la arquitectura de motor agnóstico y los 4 plugins (`aecb-agy`, `aecb-cc`, `aecb-llm`, `aecb-secdev`), manteniendo enlaces a las rutas físicas actuales mientras dure la transición previa a Etapa 1.
  - `LICENSE` raíz actualizada bajo MIT conservando la atribución de `Everything Claude Code (ECC)` y añadiendo autoría `AECB (Anything Everything Can Believe) Contributors`.
  - `doc/02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md` (estado `proposed`) y registro en `doc/02-adr/README.md`.
  - 4 diagramas Mermaid en `doc/01-architecture/dgrms/`: `DGRM_aecb_multi_plugin_architecture.mmd`, `DGRM_aecb_secdev_frontier_and_flow.mmd`, `DGRM_aecb_secdev_verification_gate_sequence.mmd` y `DGRM_aecb_plugin_migration_lifecycle.mmd`.
  - Runbook `doc/04-operations/runbooks/MANUAL_aecb_secdev.md` y actualización de `doc/INDEX.md`.
- Documentos que permanecen pendientes para la **Etapa 4** (tras ejecutar `git mv`, código, tests y CI): `STATUS.md`, `LOG.md`, cierre de Idea 4 en `IDEAS.md`, cambio de `ADR-0009` a `accepted`, actualización de rutas físicas en `README.md`/`MANUAL_*`/ADRs antiguos y paso de este documento a `COMPLETO`.

## 1. Contexto y objetivos

- **Problema**: Documentar la arquitectura objetivo aprobada en [REQ](REQ_aecb_req_secure_dev_plugin.md), [DAFO_PLAN](DAFO_PLAN_aecb_req_secure_dev_plugin.md) y [PLAN](PLAN_aecb_req_secure_dev_plugin.md) junto con la licencia actualizada, dejando trazabilidad visual y manuales listos antes de iniciar el renombrado e implementación en un único PR.
- **Objetivo**: Garantizar que la espina documental (`/doc` v2, `README.md`, `LICENSE` y diagramas `.mmd`) refleje fielmente el diseño aprobado sin enlaces rotos hacia rutas todavía no renombradas ni fugas `DOC-17`.
- **Alcance**: `LICENSE`, `README.md`, `doc/INDEX.md`, `doc/02-adr/README.md`, `ADR-0009`, `MANUAL_aecb_secdev.md` y 4 diagramas `.mmd`.
- **Fuera de alcance**: Marcar como desplegados `STATUS.md`/`LOG.md` o modificar rutas físicas (`antigravity/`, `claude/`, `llm/`) antes de completar las Etapas 1–4 de implementación.

## 2. Notas de versión

- **feat (planificado en `PLAN_aecb_req_secure_dev_plugin.md`)**: diseño de nomenclatura unificada `aecb-*` (`aecb-agy`, `aecb-cc` + 7 packs `aecb-<perfil>`, `aecb-llm` con MCP `aecb-llm`, `aecb-secdev`), contrato multi-addon con `agents/` nativos y check `DOC-20`, preparación de los 4 plugins para distribución propia y modo autónomo degradado de `aecb-secdev`.
- **fix (planificado en núcleo `P-02`)**: actualización de `agents/security-reviewer.md` a OWASP Top 10:2025, armonización de `production-audit` frente a `release-gate`, conexión de `security_governance.py` en `ci_local.py`, `require_vex_or_reachability_for_waiver` y sincronización de `doc/00-governance/templates/security/`.
- **perf / sec**: carga eager controlada en `aecb-secdev` (`~303,2` tokens, `+0` bytes en `rules/AGENTS.md` global), scripts Python stdlib `$0` y auditor HTTP 100 % pasivo fail-closed.
- **Retrocompatibilidad**: transición guiada mediante `aecb_migrate.py` + `aecb_migrate_llm.py` (`--restore`) y detección en `DOC-19`.

## 3. Espina documental

- [x] `ADR-0009` redactado en `doc/02-adr/` e índice `doc/02-adr/README.md` actualizado *(pasa a `accepted` en Etapa 4)*.
- [x] Manual operativo inicial (`MANUAL_aecb_secdev.md`), `README.md`, `LICENSE` y `doc/INDEX.md` actualizados sin enlaces rotos.
- [x] Diagramas creados en `doc/01-architecture/dgrms/` (`DGRM_aecb_multi_plugin_architecture.mmd`, `DGRM_aecb_secdev_frontier_and_flow.mmd`, `DGRM_aecb_secdev_verification_gate_sequence.mmd`, `DGRM_aecb_plugin_migration_lifecycle.mmd`).
- [ ] Actualizar `STATUS.md` (métricas reales post-CI), `LOG.md`, `IDEAS.md` (cierre Idea 4) y enlaces post-`git mv` al completar la Etapa 4 del código.
- [ ] Postmortem: No aplica (`N/A`, rama `docs/*` / evolución planificada, no `fix/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: Ningún documento modificado cita enlaces Markdown relativos inexistentes (`map_docs.py` y validación de `README.md` con `0` rotos).
- [x] **CA-02**: `lint-markdown.ps1 -CheckOnly`, `doc_templates.py check` y `consumer_refs.py` (`0` hallazgos en archivos nuevos/editados) pasan tras la edición final.

## 5. Paridad aecb-agy ↔ aecb-cc

- `README.md`, `MANUAL_aecb_secdev.md` y los diagramas documentan de forma simétrica la distribución `aecb-agy` (`plugin.json` + skills/agentes) y `aecb-cc` (`.claude-plugin/` + comandos `/secdev-*` + packs `aecb-<perfil>`), declarando explícitamente las asimetrías de superficie slash frente a triggers de skill.

## 6. Preguntas abiertas

- Sin preguntas abiertas pendientes; las actualizaciones finales de métricas en `STATUS.md`, `LOG.md` y rutas tras `git mv` quedan ligadas al cierre de la Etapa 4 de implementación.

## 7. Referencias

- [REQ_aecb_req_secure_dev_plugin.md](REQ_aecb_req_secure_dev_plugin.md)
- [DAFO_PLAN_aecb_req_secure_dev_plugin.md](DAFO_PLAN_aecb_req_secure_dev_plugin.md)
- [PLAN_aecb_req_secure_dev_plugin.md](PLAN_aecb_req_secure_dev_plugin.md)
- [ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md](../../02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md)
- [MANUAL_aecb_secdev.md](../../04-operations/runbooks/MANUAL_aecb_secdev.md)
- [doc/INDEX.md](../../INDEX.md)
- [README.md](../../../README.md)
- [LICENSE](../../../LICENSE)
