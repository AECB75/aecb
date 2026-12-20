# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `admin_governance_python`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `LISTO PARA EJECUCIÓN`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_admin_governance_python.md` (Issue `#253`)

---

## 0. Estado actual

Se parte de un repositorio **100 % Python 3.12+ stdlib** (`aecb-cc/packs/mods/` retirado en `P-01`, `0` archivos `.ts`):

- [`scripts/py/mods_check.py`](../../../scripts/py/mods_check.py): ya audita estáticamente restos TS/JS y comprueba únicamente `allowManagedModsOnly` + `cc-plugin-sec-default` en `doctor_mods_notes()`. Carece de validación de las otras 5 claves admin y de un flag CLI `--settings`.
- [`aecb-cc/scripts/py/doctor_claude.py`](../../../aecb-cc/scripts/py/doctor_claude.py) (`773` L, límite `S104 <= 800`): `ADMIN_RECOMMENDED_KEYS` solo comprueba 3 de las 6 claves (`allowManagedHooksOnly`, `disableCommandPluginSources`, `pluginRedirects`). Faltan `allowManagedModsOnly`, `disableSideloadFlags` y `prependPlugins`.
- [`harnesses.json`](../../../harnesses.json): `asymmetries.agy` no declara la asimetría `admin_plugin_governance` para las claves admin exclusivas de Claude Code.
- No existe un helper CLI/statusline compacto 100 % Python que combine sugerencias de siguiente paso (`backlog.py` + `skill_router.py`) y resumen de `git diff --shortstat` con riesgo (`complete_task_pr.classify_pr_risk`).

## 1. Contexto y objetivos

- **Problema**: Issue `#253` exige ampliar la gobernanza administrativa de plugins/mods de Claude Code a las 6 claves canónicas (`allowManagedModsOnly`, `allowManagedHooksOnly`, `disableSideloadFlags`, `disableCommandPluginSources`, `pluginRedirects`, `prependPlugins`) y exponer equivalentes CLI/statusline 100 % Python sin reintroducir TypeScript.
- **Objetivo**: Unificar la validación de las 6 claves admin en `mods_check.py` / `doctor_claude.py`, declarar la asimetría en `harnesses.json`, añadir `scripts/py/next_steps.py` (`<= 200` L, espejado en `MIRRORED_PY_MODULES`) y cubrir todo con tests unitarios y gates en verde.
- **Alcance**: `scripts/py/mods_check.py`, `aecb-cc/scripts/py/doctor_claude.py`, `scripts/py/next_steps.py`, `scripts/py/sync_harness.py`, `harnesses.json`, `scripts/py/tests/test_mods_governance.py`, `scripts/py/tests/test_doctor_claude.py`, `scripts/py/tests/test_next_steps.py`.
- **Fuera de alcance**: Reintroducción de archivos `.ts` o `aecb-cc/packs/mods/`; cambios en hooks de Antigravity (`#254`).

## 2. Diseño

```mermaid
flowchart LR
    Settings["settings.json"] --> MC["scripts/py/mods_check.py"]
    MC -->|"6 claves admin (tipos + recs)"| DOC18["doctor_claude.py (DOC-18)"]
    Settings --> DOC13["doctor_claude.py (DOC-13)"]
    BL["backlog.py (op_next)"] --> NS["scripts/py/next_steps.py"]
    SR["skill_router.py (route_task)"] --> NS
    GD["git diff (shell=False)"] --> NS
    CR["complete_task_pr.classify_pr_risk"] --> NS
    NS --> OUT["CLI / --oneline / --json"]
```

- **Patrones**: Fuente única de esquema (`ADMIN_POLICY_SCHEMA` en `mods_check.py`), validación no bloqueante de claves ausentes (solo recomendaciones en repos plantilla mínimos; `WARN` únicamente ante tipos inválidos o mods instalados sin `allowManagedModsOnly`), y composición pura en `next_steps.py` reutilizando `backlog_ops`, `skill_router` y `complete_task_pr`.
- **Seguridad**: Cero `shell=True` y cero `os.system`; `next_steps.py` valida que `--base` no empiece por `-` para evitar inyección de flags en `git diff`.

## 3. Pasos (TDD)

- [x] **RED**: Inspeccionar contratos y tests existentes (`test_mods_governance.py`, `test_doctor_claude.py`).
- [ ] **GREEN**: Implementar las 6 claves admin en `mods_check.py` y `doctor_claude.py`, declarar asimetría en `harnesses.json`, crear `scripts/py/next_steps.py` (`<= 200` L) y añadirlo a `MIRRORED_PY_MODULES`.
- [ ] **REFACTOR**: Ejecutar `sync_harness.py --repo-root .` y comprobar SonarQube Rating A (`S104 <= 800`, `S3776 <= 15`, `S107 <= 7`, `S1192 = 0`, `S108 = 0`).
- [ ] **VERIFY**: Ejecutar `pytest`, `language_purity.py`, `markdown_lint.py`, `sonar_audit.py`, `prompt_audit.py --check`, `harness_audit.py --check`, `map_docs.py`, `consumer_refs.py`, `doc_templates.py check`, `sync_harness.py --check`, `audit_plugin_parity.py` y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Cierra la brecha de gobernanza admin de Claude Code en Python puro reutilizando `backlog_ops`, `skill_router` y `complete_task_pr` sin añadir dependencias | `F-01` |
| **Debilidades** | Duplicación mínima de la tabla de tipos en `doctor_claude.py` para evitar acoplamiento duro si falta `mods_check.py` en instalaciones standalone | `D-01` |
| **Oportunidades** | `next_steps.py` ofrece salida `--oneline` lista para statusline y consumo directo por `aecb next-steps` | `O-01` |
| **Amenazas** | Falsos positivos en repos plantilla mínimos si se avisa como `WARN` por claves admin opcionales ausentes; mitigado emitiendo solo notas de recomendación | `A-01` |

- **Veredicto**: `GO`

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Crear `scripts/py/next_steps.py` (`<= 200` L) espejado en `MIRRORED_PY_MODULES` | Inflar `mods_check.py` con lógica de git/backlog | Un módulo nuevo pequeño y autodescubierto por `aecb.py` | Ninguno |
| Emitir `infos`/notas para claves admin ausentes y `WARN` solo ante tipo inválido | Fallar o emitir `WARN` en plantillas vacías | Compatibilidad total con repos mínimos | Ninguno |
| Declarar `admin_plugin_governance` en `harnesses.json` bajo `asymmetries.agy` | Ocultar la especificidad de Claude Code | Paridad documental explícita | Ninguno |

## 6. Riesgos y rollback

- **Riesgo**: Superar el límite `S104 <= 800` en `aecb-cc/scripts/py/doctor_claude.py` (`773` L actuales). **Mitigación**: sustituir el branching actual por un mapa compacto de tipos (`<= 780` L).
- **Riesgo**: Inyección de flags vía `--base` en `git diff`. **Mitigación**: rechazar refs que comiencen por `-` o contengan caracteres de control.
- **Rollback**: `git revert <sha-del-squash>` seguido de `python3 scripts/py/sync_harness.py --repo-root .`.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [ ] **CA-01**: `scripts/py/mods_check.py` y `aecb-cc/scripts/py/doctor_claude.py` (`DOC-13` y `DOC-18`, con `doctor_claude.py <= 800` L) validan tipos y recomiendan las 6 claves admin: `allowManagedModsOnly`, `allowManagedHooksOnly`, `disableSideloadFlags`, `disableCommandPluginSources`, `pluginRedirects` y `prependPlugins`, sin romper repos plantilla mínimos.
- [ ] **CA-02**: `scripts/py/next_steps.py` (`<= 200` L, espejado en `MIRRORED_PY_MODULES` y expuesto vía `aecb next-steps`) ofrece sugerencias de siguiente paso (backlog + `skill_router`) y resumen compacto de `git diff --shortstat` / riesgo sin `shell=True`.
- [ ] **CA-03**: Tests unitarios Python (`test_mods_governance.py`, `test_doctor_claude.py`, `test_next_steps.py`) y `ci_local.py run --fast` en verde con `0` archivos `.ts`.

## 8. Paridad antigravity ↔ claude

`scripts/py/mods_check.py` y `scripts/py/next_steps.py` se espejan en `aecb-cc/scripts/py/` mediante `sync_harness.py` y quedan disponibles para ambos harnesses. Las 6 claves admin de `settings.json` son específicas de Claude Code y quedan declaradas en `harnesses.json` (`asymmetries.agy.admin_plugin_governance`).

## 9. Preguntas abiertas

- **P-01**: Sin preguntas abiertas bloqueantes para `#253`.

## 10. Referencias

- [`DOCS_admin_governance_python.md`](../../05-changelog/DOCS_admin_governance_python.md)
- [`REQ_aecb_pure_python_engine.md`](REQ_aecb_pure_python_engine.md)
- Issue `#253`
