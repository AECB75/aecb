# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `feat-effort-first-advisor`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_effort_first_advisor.md`

---

## 0. Estado actual

Antes de esta entrega, el protocolo *effort-first*, el ciclo `entrevista -> implementación (low/medium) -> revisión -> verificación (high)`, la regla concisa de parada segura en `CLAUDE.md`, el patrón *Advisor* en `aecb-llm` y la advertencia de modelos pesados en subagentes de búsqueda/lectura masiva no estaban formalizados en el repositorio.

## 1. Contexto y objetivos

- **Problema**: Faltaba documentación operativa *effort-first* y del patrón *Advisor*, una regla explícita y concisa de parada segura en la plantilla `CLAUDE.md` y una comprobación automatizada no bloqueante en `prompt_audit.py`.
- **Objetivo**: Documentar y auditar el protocolo *effort-first*, el patrón *Advisor* y las reglas de parada explícitas para la GitHub Issue `#252`.
- **Alcance**: `CA-01`, `CA-02`, `CA-03`, `CA-04` (`PLAN_effort_first_advisor.md`).
- **Fuera de alcance**: Modificaciones en el frontmatter de agentes existentes, nuevas dependencias externas o ficheros fuera de Python 3.12+ stdlib.

## 2. Notas de versión

- **feat**:
  - `aecb-cc/commands/model-route.md`: añade sección `## Effort-First y ciclo de fases` (`low` -> `medium` -> `high` -> `xhigh`/`max` antes de escalar modelo; ciclo `entrevista -> implementación (low/medium) -> revisión -> verificación (high)`), referencia breve al patrón *Advisor* y nota de paridad sobre `/effort`.
  - `skills/cost-aware-llm-pipeline/SKILL.md`: añade `### 5. Effort-First Routing & Lifecycle Cycle` y `### 6. Advisor Pattern (Local Executor + Strong Advisor)`.
  - `doc/00-governance/LLM_GOVERNANCE.md`: añade `## 8. Protocolo effort-first y patrón Advisor` manteniendo intacta la numeración `1..7`.
  - `aecb-cc/project-template/CLAUDE.md`: añade `## Stopping rule` en 3 líneas (detenerse solo cuando falte información imprescindible o antes de una acción destructiva).
  - `aecb-llm/README.md`: añade `## Patrón Advisor` (ejecutor local `gemma4:12b` + escalado al modelo principal ante bloqueo/error/`output_truncated=true`).
  - `scripts/py/prompt_audit.py`: añade `FAM_SUBAGENT_MODEL = "subagent_model_tier"` (`SEV_MEDIUM`, no bloqueante en `--check`), `LIGHTWEIGHT_MODELS`, `_parse_frontmatter()` y `_scan_agent_model()` para advertir si un subagente de búsqueda/lectura masiva no declara modelo ligero.
- **fix**: Ninguno.
- **perf / sec**: Cero dependencias nuevas (Python 3.12+ stdlib pura); mantiene salidas locales marcadas como `untrusted: true` y evita escalados de modelo prematuros.
- **Retrocompatibilidad**: `100 % retrocompatible`. La regla `subagent_model_tier` emite `SEV_MEDIUM` y no altera `prompt_audit.py --check` (`0` hallazgos `HIGH`).

## 3. Espina documental

- [x] Plan y documentación de entrega creados (`PLAN_effort_first_advisor.md` y `DOCS_effort_first_advisor.md`).
- [x] Espejos de `aecb-cc/` regenerados con `python3 scripts/py/sync_harness.py --repo-root .`.
- [x] `doc/06-backlog/TODO.md` y archivo en `doc/06-backlog/done/` actualizados al cierre de la tarea.
- [x] No aplica postmortem (rama `feat/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: `aecb-cc/commands/model-route.md`, `skills/cost-aware-llm-pipeline/SKILL.md` y `doc/00-governance/LLM_GOVERNANCE.md` actualizados con *effort-first* y el ciclo de fases.
- [x] **CA-02**: `aecb-cc/project-template/CLAUDE.md` actualizado con la regla concisa de parada segura, pasando `prompt_audit.py --check` y `test_token_caps.py`.
- [x] **CA-03**: Patrón *Advisor* documentado en `aecb-llm/README.md`, `skills/cost-aware-llm-pipeline/SKILL.md` y `doc/00-governance/LLM_GOVERNANCE.md`, y advertencia `subagent_model_tier` (`SEV_MEDIUM`) añadida en `scripts/py/prompt_audit.py`.
- [x] **CA-04**: `prompt_audit.py --check`, `test_token_caps.py`, `sync_harness.py --check` y tests unitarios en `test_prompt_audit.py` verificados en verde.

## 5. Paridad aecb-agy ↔ aecb-cc

- `scripts/py/prompt_audit.py` y `skills/cost-aware-llm-pipeline/SKILL.md` se espejan en `aecb-cc/` mediante `sync_harness.py`.
- `doc/00-governance/LLM_GOVERNANCE.md` y `aecb-llm/README.md` son comunes a ambos harness.
- Asimetría declarada existente: `/model-route`, `/effort` y `aecb-cc/project-template/CLAUDE.md` son propios de Claude Code.

## 6. Preguntas abiertas

- Ninguna pendiente para el alcance de la Issue `#252`.

## 7. Referencias

- GitHub Issue `#252`
- `doc/06-backlog/plans/PLAN_effort_first_advisor.md`
- `aecb-cc/commands/model-route.md`
- `aecb-cc/project-template/CLAUDE.md`
- `doc/00-governance/LLM_GOVERNANCE.md`
- `skills/cost-aware-llm-pipeline/SKILL.md`
- `aecb-llm/README.md`
- `scripts/py/prompt_audit.py`
