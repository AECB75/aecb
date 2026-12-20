# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `feat-skill-router-local-llm-delegation`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `LISTO PARA EJECUCIÓN`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_skill_router_local_llm.md` (requisitos en `REQ_aecb_antigravity_sdk_integration.md`)

---

## 0. Estado actual

Tras la Issue `#273` (`PLAN_agent_runner_workflows_eval.md`), `aecb` cuenta con `agy_sdk_adapter.py`, `agy_sdk_hooks.py`, `agent_runner.py`, soporte `--runner` en `autonomous_loop.py` y `task_graph.py`, y modo *headless* en `aecb-llm/scripts/py/aecb_llm_only.py`. Sin embargo:

- No existe un enrutador ligero que indexe el frontmatter de `skills/*/SKILL.md` y `agents/*.md` para seleccionar skills, subagentes, guardas y elegibilidad `delegate_local` por tarea.
- Ni `aecb-agy/hooks.json` ni `aecb-cc/hooks/hooks.json` declaran el hook `UserPromptSubmit`.
- `pre_turn` (`agy_sdk_hooks.py`), `autonomous_loop.py` y `task_graph.py` no adjuntan decisiones de routing al contexto de cada turno o paso.
- `aecb-llm/scripts/py/aecb_llm_only.py` no permite delegar una skill (`--skill <nombre>`) con validación de path traversal, política `aecb_private`, bloqueo de tareas sensibles y segunda pasada validadora.

## 1. Contexto y objetivos

- **Problema**: Sin auto-routing determinista, el agente depende de selección manual de skills/subagentes/guardas y carece de puerta de seguridad única para delegar tareas acotadas al LLM local `gemma4:12b` (`$0`).
- **Objetivo**: Implementar `RF-09` y `CA-09` de `REQ_aecb_antigravity_sdk_integration.md` (Issue `#275`) en Python `3.12+` stdlib pura, `0` dependencias externas obligatorias y `0` archivos `.ps1`/`.sh`/`.js`/`.ts`.
- **Alcance**:
  - `scripts/py/skill_router.py` (espejado en `aecb-cc/scripts/py/` vía `sync_harness.py`).
  - Hooks `UserPromptSubmit` en `aecb-agy/hooks.json` y `aecb-cc/hooks/hooks.json`.
  - Integración *in-process* en `scripts/py/agy_sdk_hooks.py`, `scripts/py/autonomous_loop.py` y `scripts/py/task_graph.py`.
  - Helper `aecb-llm/scripts/py/aecb_llm_skill.py` e integración `--skill` / `--validate-pass` en `aecb-llm/scripts/py/aecb_llm_only.py`.
  - Suites TDD herméticas (`test_skill_router.py`, `test_aecb_llm_skill.py` y paridad `UserPromptSubmit`).
- **Fuera de alcance**: Modificar el prefijo estático Tier 1 de prompt caching, añadir dependencias externas o editar manualmente espejos en `aecb-cc/`.

## 2. Diseño

```mermaid
flowchart LR
    Prompt["Prompt / tarea / ficheros"] --> P1["Fase 1: Scorer determinista stdlib (<15 ms, $0)"]
    P1 --> P2["Fase 2 opcional: gemma4:12b (timeout <=3 s, fail-open)"]
    P2 --> Decision["RoutingDecision (skills, agents, hooks, delegate_local)"]
    Decision --> Hooks["UserPromptSubmit (claude / agy, exit 0)"]
    Decision --> InProc["pre_turn / autonomous_loop / task_graph"]
    Decision --> LocalSkill["aecb_llm_only.py --skill (aecb_llm_skill.py)"]
    LocalSkill --> Gate{"delegate_local & aecb_private & traversal"}
    Gate -->|"Bloqueado"| Exit2["exit 2 + traza redactada"]
    Gate -->|"Permitido"| Trace["gemma4:12b (+ --validate-pass) -> .agents/llm-calls/"]
```

- **Ranking en dos fases**: Fase 1 tokeniza con normalización sin acentos, palabras de dominio y pistas de extensión/ruta usando caché ligera por `mtime`. Fase 2 (`--use-local-llm`) llama con timeout `<= 3 s` y siempre degrada *fail-open* a Fase 1.
- **Política `delegate_local`**: Bloquea (`False`) ante secretos, credenciales, `.env`, rutas `aecb_private`, seguridad crítica/vulnerabilidades/RBAC/auth, operaciones destructivas (`rm -rf`, `DROP`, `force push`, producción) o firma final de arquitectura/ADR. Permite (`True`) para tareas acotadas de lectura, documentación, resumen, borrador, triaje o scaffolding sin bloqueos.
- **Higiene prompt caching**: `UserPromptSubmit` devuelve `additionalContext` conciso (`<= 2` líneas) sin alterar `rules/AGENTS.md` ni el prefijo Tier 1; siempre termina con `exit 0`.
- **Delegación de skills en `aecb-llm`**: `aecb_llm_skill.py` valida path traversal dentro de `skills/`, aplica `delegate_local`, `aecb_private` y `redact_secrets`, ejecuta en `gemma4:12b` con pasada validadora opcional (`--validate-pass`) y registra traza redactada con `triple_check_required: true`.

## 3. Pasos (TDD)

- [x] **RED**: Inspeccionar hooks, motores Python, frontmatter de skills/agentes y tests de paridad existentes.
- [ ] **GREEN**: Implementar `scripts/py/skill_router.py`, actualizar `sync_harness.py`, `hooks.json` (`aecb-agy` y `aecb-cc`), `agy_sdk_hooks.py`, `autonomous_loop.py`, `task_graph.py`, `aecb_llm_skill.py`, `aecb_llm_only.py` y suites TDD.
- [ ] **REFACTOR**: Confirmar módulos nuevos `<= 380` líneas y SonarQube Rating A (`S3776 <= 15`, `S107 <= 7`, `S1192 = 0`, `S108 = 0`, cero `shell=True`/`os.system`).
- [ ] **VERIFY**: Ejecutar `sync_harness.py`, `archive_todo.py`, `pytest`, `language_purity.py`, `markdown_lint.py`, `sonar_audit.py`, `prompt_audit.py`, `harness_audit.py`, `map_docs.py`, `consumer_refs.py`, `doc_templates.py`, `audit_plugin_parity.py` y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Scorer offline `< 15 ms`, stdlib pura, caché por `mtime`, paridad total `UserPromptSubmit` y guardas fail-closed en delegación local. | `F-01` |
| **Debilidades** | El scorer léxico puede empatar en prompts muy breves o ambiguos. Mitigado con desempate opcional `gemma4:12b` fail-open. | `D-02` |
| **Oportunidades** | Reduce contexto cargado y permite offloading seguro `$0` a `gemma4:12b` con trazabilidad `triple_check_required`. | `O-01` |
| **Amenazas** | Delegar accidentalmente tareas sensibles o sufrir path traversal en `--skill`. Mitigado con bloqueo estricto `exit 2` y confinamiento en `skills/`. | `A-01` |

- **Veredicto**: `GO`.

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Helper `aecb_llm_skill.py` separado | Expandir `aecb_llm_only.py` por encima de `450` líneas | Mantiene ambos módulos compactos y bajo `S104` | Un fichero adicional en `aecb-llm/scripts/py/` |
| Bloqueo local estricto por política determinista | Dejar que el LLM local decida si debe ejecutarse | Cero riesgo de fuga o bypass por prompt injection | Posibles falsos positivos conservadores |
| Desempate LLM opcional y fail-open | Hacer llamada LLM obligatoria en cada prompt | `< 15 ms` offline y `$0` por defecto | Menor comprensión semántica sin `--use-local-llm` |

## 6. Riesgos y rollback

- **Riesgo**: Latencia en `UserPromptSubmit` si el catálogo crece. **Mitigación**: lectura acotada al frontmatter y caché por `mtime`, timeout de hook `5 s`.
- **Riesgo**: Exposición de secretos en trazas de `--skill`. **Mitigación**: `aecb_private` + `redact_secrets` antes de persistir en `.agents/llm-calls/`.
- **Rollback**: `git revert <sha-del-squash>` seguido de `python3 scripts/py/sync_harness.py --repo-root .`.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [ ] **CA-01**: `scripts/py/skill_router.py` (`<= 380` l.) en `MIRRORED_PY_MODULES` con ranking en dos fases (`< 15 ms` determinista + `--use-local-llm` fail-open), `RoutingDecision.to_dict()`, bloqueo `delegate_local` y modo `--hook --format claude|agy` (`exit 0`, sin mutar Tier 1).
- [ ] **CA-02**: `UserPromptSubmit` presente en `aecb-agy/hooks.json` y `aecb-cc/hooks/hooks.json` con paridad verificada.
- [ ] **CA-03**: Integración *in-process* en `agy_sdk_hooks.py` (`pre_turn`), `autonomous_loop.py` y `task_graph.py` sin romper tests existentes ni exceder `< 15 ms`.
- [ ] **CA-04**: `aecb_llm_only.py --skill` (helper `aecb_llm_skill.py`) rechaza path traversal, bloquea tareas sensibles con `exit 2`, aplica `aecb_private` + `redact_secrets`, soporta `--validate-pass` y guarda traza con `triple_check_required: true`.
- [ ] **CA-05**: Todas las pruebas, linters, auditorías y `ci_local.py run --fast` finalizan en verde (`exit 0`).

## 8. Paridad aecb-agy ↔ aecb-cc

- `scripts/py/skill_router.py` se registra en `MIRRORED_PY_MODULES` y se espeja en `aecb-cc/scripts/py/` mediante `sync_harness.py`.
- Ambos `hooks.json` registran `UserPromptSubmit` invocando `skill_router.py --hook --format <agy|claude>` con `timeout: 5`.
- `aecb-agy` mantiene el intérprete `python` sin sintaxis POSIX; `aecb-cc` mantiene el wrapper POSIX canónico.

## 9. Preguntas abiertas

- **P-01**: Ninguna bloqueante; `skill_router.py` cubre `RF-09` y `CA-09` de `REQ_aecb_antigravity_sdk_integration.md`.

## 10. Referencias

- `doc/06-backlog/plans/REQ_aecb_antigravity_sdk_integration.md`
- `scripts/py/agy_sdk_hooks.py`
- `scripts/py/autonomous_loop.py`
- `scripts/py/task_graph.py`
- `scripts/py/sync_harness.py`
- `aecb-llm/scripts/py/aecb_llm_only.py`
- `aecb-agy/hooks.json`
- `aecb-cc/hooks/hooks.json`
