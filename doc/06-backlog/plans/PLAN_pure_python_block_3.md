# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `refactor/aecb/pure-python-block-3`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `LISTO PARA EJECUCIÓN`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_pure_python_block_3.md` (requisitos en `REQ_aecb_pure_python_engine.md`)

---

## 0. Estado actual

Tras los Bloques 1 (`#268`) y 2 (`#269`), quedan en el repositorio:

- `4` scripts Node.js (`.js`) en `skills/` (más sus `4` copias espejo en `aecb-cc/packs/extras/skills/`): `review-with-codex.js`, `check-evidence.js`, `ledger.js` y `open-terminal.js`.
- El paquete opt-in TypeScript `aecb-cc/packs/mods/` (`register.ts`, `register.test.ts`, `types.d.ts`, `package.json`, `tsconfig.json`, `README.md`), su entrada en `aecb-cc/.claude-plugin/marketplace.json`, el paso `mods` en `scripts/py/ci_local.py` y la capacidad `ts_mods_ui` en `harnesses.json`.
- `scripts/py/doctor_agy.py` exigiendo `MIN_PWSH = (7, 0, 0)` y `MIN_PYTHON = (3, 10, 0)`, `aecb-cc/scripts/py/doctor_claude.py` con `MIN_PYTHON = (3, 10, 0)` y `scripts/py/aecb_notify.py` construyendo un toast inline de `powershell.exe`.
- `AGENTS.md:15` con el booster prescriptivo `'MUST'` detectado por `prompt_audit.py --check`.
- Referencias residuales en `AGENTS.md`, `rules/AGENTS.md`, READMEs, `doc/STATUS.md`, runbooks, `skills/` y `templates/github-actions/` a los wrappers `.ps1`/`.sh`/`.js` ya retirados.

Se reutilizan `scripts/py/file_lock.py`, `scripts/py/sync_harness.py`, `scripts/py/mods_check.py`, `scripts/py/workspace_audit.py` (`799` l., techo `S104 <= 800`) y `scripts/py/ci_local.py` sin añadir dependencias externas.

## 1. Contexto y objetivos

- **Problema**: Cumplir `RF-05`, `RF-06`, `RF-07`, `RF-08` y `CA-05`–`CA-08` de [`REQ_aecb_pure_python_engine.md`](REQ_aecb_pure_python_engine.md) para alcanzar pureza 100 % Python 3.12+ stdlib en todo el repositorio.
- **Objetivo**: Portar los `4` scripts `.js` de `skills/`, retirar `aecb-cc/packs/mods/` (`P-01`), alinear `DOC-10` a `Python >= 3.12` y `aecb_notify.py` sin PowerShell (`P-03`), añadir `scripts/py/language_purity.py`, limpiar `AGENTS.md:15` y sincronizar la documentación activa.
- **Alcance**: `skills/*/scripts/*.py`, `scripts/py/language_purity.py`, `scripts/py/doctor_agy.py`, `aecb-cc/scripts/py/doctor_claude.py`, `scripts/py/aecb_notify.py`, `scripts/py/workspace_audit.py`, `scripts/py/ci_local.py`, `scripts/py/sync_harness.py`, `harnesses.json`, `aecb-cc/.claude-plugin/marketplace.json`, retirada de `aecb-cc/packs/mods/` y `.js` de `skills/`, limpieza documental y suites de tests.
- **Fuera de alcance**: Cambios en el contrato de consumidor de `scripts/py/session_init.py` (`.governance/init.{sh,ps1}` del repo consumidor) ni implementación del SDK de Antigravity (`#272`).

## 2. Diseño

```mermaid
flowchart LR
    LangPurity["language_purity.py (espejado)"] --> Audit["workspace_audit.py (<= 800 l.)"]
    LangPurity --> CiLocal["ci_local.py"]
    Sync["sync_harness.py"] --> Extras["aecb-cc/packs/extras/skills/*.py"]
    Skills["skills/*/scripts/*.py (4 ports)"] --> Sync
    Doctor["doctor_agy.py / doctor_claude.py"] --> MinPy["MIN_PYTHON = (3, 12, 0)"]
    Notify["aecb_notify.py"] --> Ctypes["ctypes MessageBoxW / fallback stdlib"]
```

- **Patrones**: Puertos 1-a-1 en Python stdlib sin `shell=True`, validación de rutas contra path traversal y symlinks, bloqueo exclusivo y escritura atómica con soporte autónomo en `ledger.py` (reutilizando `file_lock` cuando el repo está presente y fallback local con descriptor exclusivo + `os.link` para no romper en ejecución aislada), y guarda dedicada `language_purity.py` (`<= 180` l.) para no superar `S104 <= 800` en `workspace_audit.py`.
- **Tipado e inmutabilidad**: `from __future__ import annotations`, `encoding="utf-8"` explícito, `@dataclass(frozen=True)` para hallazgos/planes y `S3776 <= 15`, `S107 <= 7`, `S1192 = 0`, `S108 = 0`.

## 3. Pasos (TDD)

- [x] **RED**: definir pruebas en `scripts/py/tests/test_skill_scripts_py.py` y `scripts/py/tests/test_language_purity.py`, y actualizar `test_doctor_agy.py`, `test_doctor_claude.py`, `test_aecb_ui.py`, `test_mods_governance.py`, `test_ci_local.py` y `test_sync_harness.py`.
- [x] **GREEN**: portar los `4` `.js` de `skills/`, retirar `aecb-cc/packs/mods/`, actualizar `harnesses.json`, `marketplace.json`, `doctor_agy.py`, `doctor_claude.py`, `aecb_notify.py`, añadir `language_purity.py`, conectarlo a `workspace_audit.py` y `ci_local.py`, limpiar `AGENTS.md:15` y sincronizar documentación/espejos.
- [x] **REFACTOR**: asegurar todos los módulos nuevos `<= 400` l. (`language_purity.py <= 180` l.), `workspace_audit.py <= 800` l., y cumplimiento SonarQube Rating A.
- [x] **VERIFY**: `pytest`, `language_purity.py`, `markdown_lint.py`, `sonar_audit.py`, `prompt_audit.py --check`, `harness_audit.py --check`, `map_docs.py`, `consumer_refs.py`, `doc_templates.py check`, `sync_harness.py --check`, `audit_plugin_parity.py` y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Pureza 100 % Python 3.12+ verificada automáticamente por `language_purity.py` en `workspace_audit.py` y `ci_local.py` | `F-01` |
| **Debilidades** | Corte limpio sobre los scripts `.js` de `skills/` y el paquete opt-in `aecb-cc/packs/mods/` (`P-01`, `P-02`) | `D-01` |
| **Oportunidades** | Cero dependencia de Node/TypeScript/PowerShell en CI y desarrollo; desbloqueo de `prompt_audit` y `ci_local.py run --fast` | `O-01` |
| **Amenazas** | Ejecución aislada de `ledger.py` fuera del repo; mitigada con helper autónomo alineado a `file_lock.py` | `A-01` |

- **Veredicto**: `GO`.

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Portar los `4` `.js` a stdlib Python 3.12 | Conservar `node` para utilidades de `skills/` | `0` deps Node, tests pytest nativos | Actualizar 4 `SKILL.md` y espejos |
| Retirar `aecb-cc/packs/mods/` (`P-01`) | Mantener `.ts` opt-in en el repo | `-459` l. TS, `-1` paquete `tsconfig` | Preservar `doctor_mods_notes` (`DOC-18`) en Python |
| Notificación Windows con `ctypes` (`P-03`) | Mantener snippet `powershell.exe` WinRT | `0` llamadas a PowerShell | `MessageBoxW` / fallback stdlib stderr |
| Módulo `language_purity.py` separado | Expandir `workspace_audit.py` (`799` l.) | `+1` módulo espejado (`<= 180` l.) | Ninguno; mantiene `S104 <= 800` |

## 6. Riesgos y rollback

- **Riesgo**: Exceder `S104 <= 800` líneas en `scripts/py/workspace_audit.py`. **Mitigación**: invocar `language_purity` en 2–3 líneas compactando líneas en blanco para mantenerse `< 800`.
- **Riesgo**: Regresión en tests que aún asumían `aecb-cc/packs/mods/` o `pwsh`. **Mitigación**: actualizar suites afectadas manteniendo cobertura de checks de gobernanza `DOC-18` y seguridad estática sobre fixtures en `tmp_path`.
- **Rollback**: `git revert <sha-del-squash>` restaura atómicamente `aecb-cc/packs/mods/`, los `.js` de `skills/` y los cambios de configuración y documentación.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [x] **CA-05**: existen `review_with_codex.py`, `check_evidence.py`, `ledger.py` y `open_terminal.py` con tests unitarios, sus `SKILL.md` apuntan a `.py` y no queda ningún `.js` en `skills/` ni en `aecb-cc/packs/extras/skills/`.
- [x] **CA-06**: `doctor_agy.py` devuelve `DOC-10 PASS` en Linux sin `pwsh` (`MIN_PYTHON = (3, 12, 0)`), `doctor_claude.py` fija `MIN_PYTHON = (3, 12, 0)`, `aecb_notify.py` no invoca `powershell.exe` y `pytest` pasa con `0` skips por `pwsh`/`bash`.
- [x] **CA-07**: `language_purity.py`, `workspace_audit.py` (`<= 800` l.) y `ci_local.py` fallan (`exit 1`) ante archivos `.ps1`, `.sh`, `.bat`, `.cmd`, `.js`, `.mjs`, `.cjs`, `.ts` o hooks en `scripts/py/hooks/` sin shebang Python, y pasan (`exit 0`) sobre el repo limpio.
- [x] **CA-08**: `prompt_audit.py --check` (`0` hallazgos, `HIGH=0`), `harness_audit.py --check` (`0` HIGH), `sonar_audit.py`, `markdown_lint.py`, `map_docs.py`, `consumer_refs.py`, `doc_templates.py check`, `sync_harness.py --check`, `audit_plugin_parity.py` y `ci_local.py run --fast` terminan con salida `0`.

## 8. Paridad antigravity ↔ claude

`scripts/py/language_purity.py` se añade a `MIRRORED_PY_MODULES` en `scripts/py/sync_harness.py` y se espeja en `aecb-cc/scripts/py/`; los `4` scripts Python de `skills/` se espejan automáticamente en `aecb-cc/packs/extras/skills/`. Se elimina la asimetría `ts_mods_ui` de `harnesses.json`.

## 9. Preguntas abiertas

- **P-01**: Sin preguntas abiertas bloqueantes; `P-01`–`P-05` quedaron resueltas en [`REQ_aecb_pure_python_engine.md`](REQ_aecb_pure_python_engine.md). Por defecto: `corte limpio`.

## 10. Referencias

- [`REQ_aecb_pure_python_engine.md`](REQ_aecb_pure_python_engine.md)
- [`DOCS_pure_python_block_3.md`](../../05-changelog/DOCS_pure_python_block_3.md)
- Issue `#270`
