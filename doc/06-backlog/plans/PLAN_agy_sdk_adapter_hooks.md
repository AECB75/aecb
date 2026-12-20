# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `feat-agy-sdk-adapter-hooks`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `LISTO PARA EJECUCIÓN`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_agy_sdk_adapter_hooks.md` (requisitos en `REQ_aecb_antigravity_sdk_integration.md`)

---

## 0. Estado actual

Se reutilizan sin duplicar los motores stdlib existentes del repositorio:

- Configuración y presupuesto: `scripts/py/aecb_config.py` (`paid_allowed()`).
- Perfiles, reglas y skills: `scripts/py/stack_profiles.py` y `scripts/py/repo_profiles.py`.
- Guardas y ciclo de vida: `scripts/py/hook_pretool.py` (6 guardas), `scripts/py/hook_post_write.py`, `scripts/py/session_init.py`, `scripts/py/session_gate.py`, `scripts/py/env_issue_report.py`, `scripts/py/live_status.py`, `scripts/py/backlog.py`, `scripts/py/aecb_private.py`, `scripts/py/instinct_manager.py` y `scripts/py/self_improve.py`.
- Diagnóstico y paridad: `scripts/py/doctor_agy.py`, `scripts/py/sync_harness.py` y `harnesses.json`.

Faltaban el adaptador opcional Python para `google-antigravity` (`v0.1.24`), el puente *in-process* de los 10 hooks de ciclo de vida y la suite de pruebas hermética con doble en memoria.

## 1. Contexto y objetivos

- **Problema**: `aecb` solo usaba `google-antigravity` de forma puntual en `aecb-llm/scripts/py/aecb_llm_only.py`, sin políticas declarativas obligatorias, sin control `AECB_BUDGET=0`, sin aislamiento de subagentes en cuarentena y sin puente *in-process* para los 10 hooks de `google.antigravity.hooks`.
- **Objetivo**: Entregar `scripts/py/agy_sdk_adapter.py` y `scripts/py/agy_sdk_hooks.py` como módulos Python 3.12+ 100 % opcionales (*soft-dependency*), más sonda en `doctor_agy.py`, capacidad `programmatic_sdk_runner` en `harnesses.json` y tests herméticos sin red ni wheel binario.
- **Alcance**: `RF-01`, `RF-02`, `RF-06`, `RF-07`, `CA-01`, `CA-02`, `CA-03`, `CA-06` de `REQ_aecb_antigravity_sdk_integration.md` (Issue `#272`).
- **Fuera de alcance**: `AgentRunner` CLI/SDK en `autonomous_loop.py`, evolución headless de `aecb_llm_only.py`, `triggers.every`, `.eval()` / Kendall tau (Issue `#273`) y `skill_router.py` (Issue `#275`).

## 2. Diseño

```mermaid
flowchart LR
    Caller["Llamador / Loop Python"] --> Adapter["agy_sdk_adapter.py"]
    Adapter --> Policies["workspace_only + deny BypassSandbox + allow_all"]
    Adapter --> Budget["aecb_config.paid_allowed()"]
    Adapter --> Quarantine["quarantine-reader (VIEW_FILE + untrusted)"]
    Caller --> Hooks["agy_sdk_hooks.py (10 hooks)"]
    Hooks --> Guards["hook_pretool (6 guardas fail-closed)"]
    Hooks --> Lifecycle["session_init / session_gate / backlog / live_status"]
    Hooks --> Safety["aecb_private / redact_secrets / env_issue_report / self_improve"]
```

- **Patrones**: *soft-import* perezoso dentro de funciones, *fail-closed* en `pre_tool_call_decide`, *fail-open* en telemetría y `live_status`, *Quarantine-then-Act* en subagentes lectores y doble hermético en memoria (`agy_sdk_fakes.py`).
- **Tipado e inmutabilidad**: dataclasses `frozen=True` (`SDKStatus`, `AgentOptions`, `HookOptions`, `HookBundle`, `HookResult`) y jerarquía explícita `SessionContext` → `TurnContext` → `OperationContext`. Sin `Step.usage_metadata` (deprecado en `v0.1.24`).

## 3. Pasos (TDD)

- [x] **RED**: Crear `scripts/py/tests/agy_sdk_fakes.py`, `test_agy_sdk_adapter.py` y `test_agy_sdk_hooks.py` cubriendo soft-dependency, `AECB_BUDGET=0`, políticas de seguridad, `sandbox_status`, `extract_usage`, cuarentena y los 10 hooks.
- [ ] **GREEN**: Implementar `scripts/py/agy_sdk_adapter.py`, `scripts/py/agy_sdk_hooks.py`, sonda en `doctor_agy.py`, `harnesses.json` y registro en `MIRRORED_PY_MODULES`.
- [ ] **REFACTOR**: Verificar módulos `<= 380` líneas y SonarQube Rating A (`S3776 <= 15`, `S107 <= 7`, `S1192 = 0`, `S108 = 0`).
- [ ] **VERIFY**: Ejecutar `sync_harness.py`, `pytest`, `language_purity.py`, `markdown_lint.py`, `sonar_audit.py`, `prompt_audit.py`, `harness_audit.py`, `map_docs.py`, `consumer_refs.py`, `doc_templates.py`, `audit_plugin_parity.py` y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Reutiliza las 6 guardas y motores stdlib existentes sin añadir dependencias obligatorias ni wrappers `.ps1`/`.sh`/`.js`/`.ts`. | `F-01` |
| **Debilidades** | El paquete `google-antigravity` es Alpha `0.1.x` y requiere adaptación defensiva por introspección ligera (`getattr`). | `D-02` |
| **Oportunidades** | Habilita la ejecución programática *in-process* de la Issue `#273` (`AgentRunner`) con latencia `< 5 ms` por guarda. | `O-01` |
| **Amenazas** | Uso accidental de backends cloud de pago o herramientas mutables en subagentes en cuarentena. Mitigado con `BudgetBlockedError` y `enabled_tools=[VIEW_FILE]`. | `A-01` |

- **Veredicto**: `GO`.

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Soft-import perezoso stdlib | Dependencia obligatoria en `pyproject.toml` | `0` bytes extra / `0` instalaciones | Mantener fake hermético alineado al SDK |
| `AgentOptions` y `HookOptions` | Firmas con `> 7` argumentos sueltos | Dataclasses mínimas | Ninguno relevante (mejora `S107`) |
| Sonda SDK en `DOC-01` (evidencia extra) | Nuevo ID `DOC-22` en `doctor_core.py` | Cero cambios en `doctor_claude.py` | Solo visible dentro del detalle de `DOC-01` |

## 6. Riesgos y rollback

- **Riesgo**: Excepción en una guarda durante `pre_tool_call_decide`. **Mitigación**: captura global y retorno *fail-closed* `allow=False` con motivo redactado.
- **Riesgo**: Bloqueo indefinido por `ask_question` en modo desatendido. **Mitigación**: `on_interaction` devuelve `QuestionResponse(skipped=True)`.
- **Rollback**: `git revert <sha-del-squash>` seguido de `python3 scripts/py/sync_harness.py --repo-root .`.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [ ] **CA-01**: `scripts/py/agy_sdk_adapter.py` (`<= 380` l.) con soft-import, `sdk_status()`, constructores `LocalOpenAIAgentConfig`, `LiteRTAgentConfig` y `LocalAgentConfig` (bloqueado sin `paid_allowed()`).
- [ ] **CA-02**: Políticas `[workspace_only, deny(BypassSandbox), allow_all]`, `RunCommandConfig(enable_sandbox=True, enable_daemons=False)`, `read_sandbox_status` y `extract_usage` sin `Step.usage_metadata`.
- [ ] **CA-03**: `scripts/py/agy_sdk_hooks.py` (`<= 380` l.) mapeando los 10 hooks *in-process* con `HookContext` jerárquico, 6 guardas *fail-closed*, `modified_args`, `on_tool_error` redactado, `on_interaction` skipped, `on_compaction(120_000)` y `stop` acotado por cap `8`.
- [ ] **CA-04**: `build_quarantine_subagent_config` fija `SubagentCapabilities(enabled_tools=[BuiltinTools.VIEW_FILE])` y etiqueta salidas como `untrusted: True`.
- [ ] **CA-05**: Sonda en `doctor_agy.py`, capacidad `programmatic_sdk_runner` en `harnesses.json` y suite hermética en verde sin red.

## 8. Paridad antigravity ↔ claude

- Se añaden `agy_sdk_adapter.py` y `agy_sdk_hooks.py` a `MIRRORED_PY_MODULES` en `scripts/py/sync_harness.py` (espejo automático en `aecb-cc/scripts/py/`).
- Se declara la capacidad `programmatic_sdk_runner` en `harnesses.json` con asimetría declarada para `aecb-cc` (hooks declarativos en `aecb-cc/hooks/hooks.json`; el SDK de Antigravity es específico del runtime Antigravity).

## 9. Preguntas abiertas

- **P-01**: ¿Versión mínima de Python reportada en `sdk_status()`? Por defecto: `"3.12"` (alineada con `pyproject.toml` y `doctor_agy.py`).

## 10. Referencias

- `doc/06-backlog/plans/REQ_aecb_antigravity_sdk_integration.md`
- `doc/05-changelog/DOCS_agy_sdk_adapter_hooks.md`
- GitHub Issue `#272`
