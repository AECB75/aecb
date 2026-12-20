# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `feat-effort-first-advisor`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `LISTO PARA EJECUCIÓN`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_effort_first_advisor.md`

---

## 0. Estado actual

- `#241` calibró `effort:` en los subagentes del repositorio, pero `aecb-cc/commands/model-route.md`, `skills/cost-aware-llm-pipeline/SKILL.md` y `doc/00-governance/LLM_GOVERNANCE.md` aún no formalizan la regla *effort-first* (`low` -> `medium` -> `high` -> `xhigh`/`max` antes de escalar de modelo) ni el ciclo `entrevista -> implementación (low/medium) -> revisión -> verificación (high)`.
- `aecb-cc/project-template/CLAUDE.md` no incluye la regla concisa de parada segura para evitar interrupciones innecesarias sin comprometer acciones destructivas.
- `aecb-llm/README.md` no documenta el patrón *Advisor* (ejecutor local `gemma4:12b` + escalado al modelo principal ante bloqueo o truncación), y `scripts/py/prompt_audit.py` no advierte cuando un subagente de búsqueda o lectura masiva declara un modelo no ligero.

## 1. Contexto y objetivos

- **Problema**: Sin una guía operativa *effort-first*, reglas explícitas de parada ni advertencias automáticas sobre subagentes de lectura masiva, las sesiones escalan de modelo prematuramente, interrumpen al usuario sin necesidad o consumen modelos pesados en búsquedas deterministas.
- **Objetivo**: Formalizar el protocolo *effort-first* y su ciclo de fases, añadir la regla de parada segura al `CLAUDE.md` de plantilla, documentar el patrón *Advisor* en `aecb-llm`, `LLM_GOVERNANCE.md` y `cost-aware-llm-pipeline`, y añadir una advertencia no bloqueante (`SEV_MEDIUM`) en `prompt_audit.py`.
- **Alcance**: `CA-01`, `CA-02`, `CA-03`, `CA-04` de la GitHub Issue `#252`.
- **Fuera de alcance**: Cambios en el `effort:` de los 48 agentes existentes, nuevos comandos slash, dependencias externas o ficheros fuera de Python 3.12+ stdlib.

## 2. Diseño

```mermaid
flowchart LR
    Task["Tarea"] --> Effort["Effort-first: low -> medium -> high -> xhigh/max"]
    Effort -->|"insuficiente"| Model["Escalar tier de modelo"]
    Effort --> Local["Patrón Advisor: ejecutor local (gemma4:12b)"]
    Local -->|"bloqueo / output_truncated=true"| Advisor["Escalado al modelo principal"]
    Agent["agents/*.md (búsqueda/lectura masiva)"] --> Audit["prompt_audit.py (SEV_MEDIUM)"]
```

- **CA-01 (effort-first y ciclo)**:
  - `aecb-cc/commands/model-route.md`: añadir sección `## Effort-First y ciclo de fases` con la progresión `low` -> `medium` -> `high` -> `xhigh`/`max` antes de subir de tier, el ciclo `entrevista -> implementación (low/medium) -> revisión -> verificación (high)`, la nota de que `/effort` es propio de Claude Code y un apunte breve al patrón *Advisor*.
  - `skills/cost-aware-llm-pipeline/SKILL.md`: añadir `### 5. Effort-First Routing & Lifecycle Cycle` y `### 6. Advisor Pattern (Local Executor + Strong Advisor)`, manteniendo la `description` existente dentro del tope de tokens.
  - `doc/00-governance/LLM_GOVERNANCE.md`: añadir `## 8. Protocolo effort-first y patrón Advisor` preservando la numeración `1..7`.
- **CA-02 (regla de parada segura)**:
  - `aecb-cc/project-template/CLAUDE.md`: añadir `## Stopping rule` en 3 líneas (detenerse solo cuando falte información imprescindible o antes de una acción destructiva), sin `rules/AGENTS.md`, sin `Branch`, sin boosters y dentro del prefijo estático limpio.
- **CA-03 (patrón Advisor + regla en `prompt_audit.py`)**:
  - `aecb-llm/README.md`: añadir `## Patrón Advisor` describiendo la delegación acotada al ejecutor local (`gemma4:12b` configurable por `llm.tool` / `llm.only`) y el escalado al modelo principal cuando hay error, bloqueo o `output_truncated=true` insuficiente.
  - `scripts/py/prompt_audit.py`: nueva familia `FAM_SUBAGENT_MODEL = "subagent_model_tier"` con severidad `SEV_MEDIUM` (no rompe `--check` ni `audit_eval.py`). Inspecciona el frontmatter YAML de ficheros `*.md` bajo `agents/` (excepto `README.md`): si `name` o `description` encajan con un perfil de búsqueda/lectura masiva (`search`, `bulk-read`, `explore`, `lookup`, `grep`, `glob`, `scan`, `crawl`, `index`, `scout`, `triage`, `búsqueda`, `lectura masiva`, `explorador`, `rastreador`) y `model` no está en el conjunto ligero (`flash`, `flash_lite`, `flash-lite`, `haiku`, `mini`, `nano`, `lite`, `small`, `fast`), emite un hallazgo `MEDIUM`.
- **CA-04 (verificación)**:
  - Tests TDD en `scripts/py/tests/test_prompt_audit.py`, ejecución de `sync_harness.py`, `archive_todo.py` y todos los gates del repositorio.

## 3. Pasos (TDD)

- [ ] **RED**: Añadir pruebas unitarias en `scripts/py/tests/test_prompt_audit.py` verificando que `subagent_model_tier` detecta subagentes de búsqueda/lectura masiva con `model` pesado o ausente (severidad `MEDIUM`, exit `0` en `--check`) y respeta subagentes con modelo ligero o arquitectos/revisores.
- [ ] **GREEN**: Implementar cambios en `aecb-cc/commands/model-route.md`, `aecb-cc/project-template/CLAUDE.md`, `doc/00-governance/LLM_GOVERNANCE.md`, `skills/cost-aware-llm-pipeline/SKILL.md`, `aecb-llm/README.md` y `scripts/py/prompt_audit.py`.
- [ ] **REFACTOR**: Revisar complejidad ciclomática (`S3776 <= 15`), literales duplicados (`S1192 = 0`), pureza Python 3.12+ stdlib y `markdown_lint.py`.
- [ ] **VERIFY**: Ejecutar `sync_harness.py`, archivar `#252` en `TODO.md` / `done/` y verificar `pytest`, `language_purity.py`, `markdown_lint.py`, `sonar_audit.py`, `prompt_audit.py --check`, `harness_audit.py --check`, `map_docs.py`, `consumer_refs.py`, `doc_templates.py`, `audit_plugin_parity.py` y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Formalización mínima, determinista y sin dependencias externas; 100 % retrocompatible con `prompt_audit.py --check`. | `F-01` |
| **Debilidades** | La heurística de subagente de búsqueda/lectura masiva depende de palabras clave en `name`/`description`. | `D-02` |
| **Oportunidades** | Reduce coste de tokens al escalar `effort` antes que modelo y usar ejecutores locales/ligeros en lectura masiva. | `O-01` |
| **Amenazas** | Posibles falsos positivos en futuros agentes con descripciones ambiguas; mitigado emitiendo `SEV_MEDIUM` informativo. | `A-01` |

- **Veredicto**: `GO`.

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Emitir `SEV_MEDIUM` para `subagent_model_tier` | Emitir `SEV_HIGH` bloqueante | Ninguno para agentes existentes ni CI | Los avisos no detienen el merge automáticamente |
| Añadir sección `## 8.` en `LLM_GOVERNANCE.md` | Renumerar secciones `1..7` | Mínimo diff sin enlaces rotos | Ninguno |
| Mantener `Stopping rule` en 3 líneas en `CLAUDE.md` | Duplicar reglas globales en plantilla | Preserva `test_token_caps.py` | Ninguno |

## 6. Riesgos y rollback

- **Riesgo**: Desincronización de espejos entre raíz y `aecb-cc/` tras modificar `prompt_audit.py` o `skills/cost-aware-llm-pipeline/SKILL.md`. **Mitigación**: ejecutar `python3 scripts/py/sync_harness.py --repo-root .` y comprobar `--check`.
- **Riesgo**: Romper `test_token_caps.py` en `aecb-cc/project-template/CLAUDE.md`. **Mitigación**: evitar `rules/AGENTS.md` y `Branch` y ejecutar `pytest scripts/py/tests/test_token_caps.py`.
- **Rollback**: `git revert <sha-del-squash>` seguido de `python3 scripts/py/sync_harness.py --repo-root .`.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [ ] **CA-01**: `aecb-cc/commands/model-route.md`, `skills/cost-aware-llm-pipeline/SKILL.md` y `doc/00-governance/LLM_GOVERNANCE.md` documentan la regla *effort-first* (`low` -> `medium` -> `high` -> `xhigh`/`max` antes de escalar de modelo) y el ciclo `entrevista -> implementación (low/medium) -> revisión -> verificación (high)`.
- [ ] **CA-02**: `aecb-cc/project-template/CLAUDE.md` incluye la regla concisa de parada segura sin exceso de interrupciones y pasa `prompt_audit.py --check` y `test_token_caps.py`.
- [ ] **CA-03**: `aecb-llm/README.md`, `skills/cost-aware-llm-pipeline/SKILL.md` y `doc/00-governance/LLM_GOVERNANCE.md` documentan el patrón *Advisor*, y `scripts/py/prompt_audit.py` advierte (`SEV_MEDIUM`) si un subagente de búsqueda/lectura masiva no usa modelo ligero.
- [ ] **CA-04**: `prompt_audit.py --check`, `test_token_caps.py`, `sync_harness.py --check` y tests unitarios en `test_prompt_audit.py` en verde.

## 8. Paridad aecb-agy ↔ aecb-cc

- `scripts/py/prompt_audit.py` y `skills/cost-aware-llm-pipeline/SKILL.md` se espejan en `aecb-cc/` mediante `sync_harness.py`.
- `doc/00-governance/LLM_GOVERNANCE.md` y `aecb-llm/README.md` son compartidos por ambos harness.
- Asimetría declarada existente: `aecb-cc/commands/model-route.md`, `/effort` y `aecb-cc/project-template/CLAUDE.md` son propios de Claude Code; Antigravity consume `rules/AGENTS.md` y el frontmatter `effort:` de los subagentes.

## 9. Preguntas abiertas

- **P-01**: Severidad de `subagent_model_tier`. Por defecto: `SEV_MEDIUM` (informativa, no bloquea `--check`).
- **P-02**: Lista de modelos considerados ligeros en `prompt_audit.py`. Por defecto: `flash`, `flash_lite`, `flash-lite`, `haiku`, `mini`, `nano`, `lite`, `small`, `fast`.

## 10. Referencias

- GitHub Issue `#252`
- `aecb-cc/commands/model-route.md`
- `aecb-cc/project-template/CLAUDE.md`
- `doc/00-governance/LLM_GOVERNANCE.md`
- `skills/cost-aware-llm-pipeline/SKILL.md`
- `aecb-llm/README.md`
- `scripts/py/prompt_audit.py`
