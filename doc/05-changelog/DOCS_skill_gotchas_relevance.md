# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `skill_gotchas_relevance`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_skill_gotchas_relevance.md` (Issue `#256`)

---

## 0. Estado actual

Esta entrega implementa la recomendación opcional `## Gotchas`, la sugerencia de gotchas tras fallos repetidos, el aviso informativo de *progressive disclosure* (`> 250` líneas sin `references/`) y las señales `relevance.signals` en los 5 packs `aecb-<perfil>` (**100 % Python 3.12+ stdlib**) conforme a la Issue `#256`.

## 1. Contexto y objetivos

- **Problema**: Las skills extensas no emitían aviso de *progressive disclosure*, el esqueleto de workflows no contemplaba `## Gotchas`, `self_improve.py` no proponía gotchas a partir de fallos repetidos y los packs `aecb-<perfil>` carecían de señales `relevance.signals` para sugerencia local en el marketplace de Claude Code.
- **Objetivo**: Documentar los cambios aplicados, la regeneración vía `sync_harness.py` y la asimetría declarada en `harnesses.json`.
- **Alcance**: Plan [`PLAN_skill_gotchas_relevance.md`](../06-backlog/plans/PLAN_skill_gotchas_relevance.md) y estas notas de versión.
- **Fuera de alcance**: Reescribir skills heredadas para dividirlas en `references/` o editar espejos en `aecb-cc/` a mano.

## 2. Notas de versión (`#256`)

- **feat**:
  - `scripts/py/workflow_skeleton.py` (espejado en `aecb-cc/scripts/py/`): añade `SECTION_GOTCHAS`, `OPTIONAL_ALIASES`, `has_gotchas_section()`, `recommended_findings()` (avisos `WARN` no bloqueantes solo para skills) y `--include-recommended`. `audit()` conserva únicamente errores `FAIL`.
  - `scripts/py/self_improve.py` (espejado en `aecb-cc/scripts/py/`): añade `GotchaCandidate`, `suggest_gotcha_candidates()` y la opción CLI `--suggest-gotchas` (solo lectura) para proponer viñetas listas para `## Gotchas` tras fallos repetidos.
  - `scripts/py/optimize_catalog_tokens.py`: añade `MAX_SKILL_LINES = 250`, `REFERENCES_DIR = "references"`, `SKILL_SOURCE_GLOBS` y `progressive_disclosure_warnings()`. `--check` muestra `[WARN]` informativo y mantiene `exit 0` cuando no hay `description` por encima del límite.
  - `scripts/py/stack_profiles.py` (espejado en `aecb-cc/scripts/py/`): añade `PACK_RELEVANCE` alineado con `stack_detect.MARKERS` para `network-infra`, `java-spring`, `angular`, `go` y `python`, más `pack_relevance()` y `validate_relevance()` (integrada en `validate_profiles()`).
  - `scripts/py/sync_harness.py`: `pack_manifest()` propaga `relevance` a los `plugin.json` y entradas de `marketplace.json` de los 5 packs de stack (excluyendo `extras` y `shared`).
  - `harnesses.json`: declara `asymmetries.agy.plugin_relevance_signals`.
- **Retrocompatibilidad**: `100 % retrocompatible`. Tanto la recomendación `## Gotchas` como el aviso de `> 250` líneas sin `references/` son informativos (no bloqueantes), y `suggest_gotcha_candidates()` no escribe en `skills/`.

## 3. Espina documental

- [x] Sin ADR nuevo: extensión incremental sobre el esqueleto de workflows (`#94`), perfiles de stack (`ADR-0004`) y registro de harnesses.
- [x] Docstrings actualizados en los módulos modificados.
- [x] Diagrama Mermaid incluido en `PLAN_skill_gotchas_relevance.md`.
- [x] `TODO.md` y archivo en `doc/06-backlog/done/` actualizados con `archive_todo.py`.
- [x] Postmortem no requerido (rama `feat/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: ningún documento cita scripts, rutas o flujos inexistentes (validado con `map_docs.py` y `consumer_refs.py`).

## 5. Paridad aecb-agy ↔ aecb-cc

`workflow_skeleton.py`, `self_improve.py`, `optimize_catalog_tokens.py` y `stack_profiles.py` son motores agnósticos compartidos. La asimetría propia del marketplace de Claude Code (`relevance.signals` en los packs `aecb-<perfil>`) queda registrada en `harnesses.json` bajo `asymmetries.agy.plugin_relevance_signals`.

## 6. Preguntas abiertas

- **P-01**: Sin preguntas abiertas para `#256`.

## 7. Referencias

- [`PLAN_skill_gotchas_relevance.md`](../06-backlog/plans/PLAN_skill_gotchas_relevance.md)
- [`harnesses.json`](../../harnesses.json)
- Issue `#256`
