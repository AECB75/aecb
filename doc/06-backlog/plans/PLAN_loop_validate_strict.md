# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `loop_validate_strict`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_loop_validate_strict.md` (Issue `#261`)

---

## 0. Estado actual

Se parte de un repositorio **100 % Python 3.12+ stdlib** (`0` dependencias externas, `0` archivos `.ps1`/`.sh`/`.js`/`.ts`):

- `aecb-cc/project-template/` incluye `CLAUDE.md`, `REVIEW.md` y `.claude/` (`settings.json`, `rules/`, `skills/steward/SKILL.md`), pero carece de una plantilla `.claude/loop.md` para mantenimiento periódico en sesión (`/loop`) y `install.py` no contempla su preservación.
- [`scripts/py/ci_local.py`](../../../scripts/py/ci_local.py) (`472` L) ejecuta `claude plugin validate <dir>` sin sondear ni activar `--strict` ni omitir de forma limpia si el binario `claude` no soporta el subcomando.
- [`scripts/py/mods_check.py`](../../../scripts/py/mods_check.py) (`457` L) ejecuta `claude plugin validate <dir>` sin `--strict` cuando `claude >= v2.1.287` está presente.
- [`doc/04-operations/runbooks/MANUAL_aecb_doctor.md`](../../04-operations/runbooks/MANUAL_aecb_doctor.md) no documenta el aislamiento `CLAUDE_CONFIG_DIR` + `--setting-sources user` ni `claude plugin configure <plugin>@<marketplace> --values-stdin`.
- [`harnesses.json`](../../../harnesses.json) no declara aún la asimetría de `/loop`, `claude plugin validate --strict`, `claude plugin configure --values-stdin` y `CLAUDE_CONFIG_DIR`.

## 1. Contexto y objetivos

- **Problema**: La Issue `#261` pide reducir fricción en mantenimiento local y CI con utilidades nativas de Claude Code (`/loop` + `loop.md`, `plugin validate --strict`, `plugin configure --values-stdin` y depuración aislada con `CLAUDE_CONFIG_DIR` + `--setting-sources user`).
- **Objetivo**: Implementar CA-01..CA-04 en Python 3.12+ stdlib puro, sin engordar `workspace_audit.py` (`793` L) ni `doctor_claude.py` (`791` L), manteniendo SonarQube Rating A y paridad de espejos en `aecb-cc/` vía `sync_harness.py`.
- **Alcance**: `aecb-cc/project-template/.claude/loop.md`, `install.py`, `aecb-cc/README.md`, `scripts/py/ci_local.py`, `scripts/py/mods_check.py`, `doc/04-operations/runbooks/MANUAL_aecb_doctor.md`, `harnesses.json`, tests y artefactos de ciclo de vida.
- **Fuera de alcance**: Modificar `workspace_audit.py` o `doctor_claude.py`; añadir scripts `.ps1`/`.sh`/`.js`/`.ts` o dependencias externas; editar espejos en `aecb-cc/scripts/py/` manualmente.

## 2. Diseño

```mermaid
flowchart LR
    TPL["aecb-cc/project-template/.claude/loop.md"] --> INST["install.py (PRESERVED_TEMPLATE_FILES)"]
    CI["scripts/py/ci_local.py (probe_claude_plugin_validate)"] --> MODS["scripts/py/mods_check.py"]
    CI --> SYNC["sync_harness.py -> aecb-cc/scripts/py/"]
    MODS --> SYNC
    DOC["MANUAL_aecb_doctor.md (Sección 8)"] --> PAR["harnesses.json (asymmetries.agy)"]
```

- **CA-01 (`aecb-cc/project-template/.claude/loop.md` + `install.py`)**:
  - Se ubica en `.claude/loop.md` (ruta real consultada por Claude Code a nivel de proyecto; respaldo `~/.claude/loop.md`).
  - Documenta mantenimiento seguro dentro de la sesión (`/loop`), límites de parada/presupuesto, tope de `25 000` bytes, notas sobre alcance de sesión e invocación exclusiva de `python scripts/py/aecb.py ...` y `python scripts/py/ci_local.py run --fast`.
  - Se añade `FILE_LOOP_MD = "loop.md"` a `PRESERVED_TEMPLATE_FILES` en `install.py` para no sobrescribir personalizaciones existentes.
- **CA-02 (`scripts/py/ci_local.py` + `scripts/py/mods_check.py`)**:
  - `probe_claude_plugin_validate(binary, root)` ejecuta `[binary, "plugin", "validate", "--help"]` (`timeout=5`) y devuelve `(soporta_validate, soporta_strict)` usando `_STRICT_FLAG_RE` (evita falsos positivos como `--strictly`).
  - `ci_local._validate_single_target` ejecuta `claude plugin validate <dir> --strict` si se soporta, hace fallback sin `--strict` si solo soporta `validate`, y emite `SKIP` limpio (`exit 0`) si el binario falta, falla con error de E/S o no soporta el subcomando.
  - `mods_check._claude_plugin_steps` reutiliza `ci_local.probe_claude_plugin_validate` (DRY) para aplicar el mismo comportamiento sin duplicar lógica.
- **CA-03 (`MANUAL_aecb_doctor.md` + `harnesses.json`)**:
  - Añade la sección `8. Depuración aislada de configuración y plugins por stdin (#261)` con la receta `claude --safe-mode` + `CLAUDE_CONFIG_DIR` + `--setting-sources user` (Bash/Zsh y PowerShell, restauración incluida) y `claude plugin configure <plugin>@<marketplace> --values-stdin` (sin secretos en `argv` ni historial).
  - Declara `loop_and_plugin_validate_strict` en `harnesses.json` bajo `asymmetries.agy`.
- **CA-04 (Tests TDD y gates)**:
  - Pruebas en `test_ci_local.py`, `test_install_py.py` y `test_mods_governance.py`.

## 3. Pasos (TDD)

- [x] **RED**: Añadir pruebas en `test_ci_local.py`, `test_install_py.py` y `test_mods_governance.py`; confirmar los 4 fallos esperados.
- [x] **GREEN**: Crear `.claude/loop.md`, actualizar `install.py`, `aecb-cc/README.md`, `scripts/py/ci_local.py`, `scripts/py/mods_check.py`, `MANUAL_aecb_doctor.md` y `harnesses.json`.
- [x] **REFACTOR**: Extraer `_validate_single_target` en `ci_local.py` y `_claude_plugin_steps` en `mods_check.py` reutilizando la sonda sin duplicación.
- [x] **VERIFY**: Sincronizar espejos con `sync_harness.py`, archivar `#261` con `archive_todo.py` y ejecutar todos los gates del repositorio.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Reutiliza `probe_claude_plugin_validate`, `PRESERVED_TEMPLATE_FILES` y contratos existentes, 100 % stdlib | `F-01` |
| **Debilidades** | Las utilidades `/loop`, `--strict`, `--values-stdin` y `CLAUDE_CONFIG_DIR` no existen en Antigravity (asimetría declarada) | `D-01` |
| **Oportunidades** | Detecta avisos de manifiesto de plugins en CI antes de publicar y evita secretos en `argv`/historial | `O-01` |
| **Amenazas** | Cambios en la salida de `--help` de Claude Code; mitigado con fallback sin `--strict` y `SKIP` limpio `exit 0` | `A-01` |

- **Veredicto**: `GO`

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Ubicar la plantilla en `aecb-cc/project-template/.claude/loop.md` | Ponerla en la raíz de `project-template/loop.md` | Ruta anidada bajo `.claude/` | Coincide con la ruta real que lee Claude Code y reutiliza `PRESERVED_TEMPLATE_FILES` sin cambios extra |
| Reutilizar `ci_local.probe_claude_plugin_validate` en `mods_check.py` | Duplicar la sonda en ambos scripts | Import local diferido en `_claude_plugin_steps` | Mantiene DRY y evita deriva entre validadores |
| Usar `~/claude-clean/config` en `MANUAL_aecb_doctor.md` | Hardcodear rutas temporales compartidas | Ninguno | Alinea con la documentación oficial y evita avisos de seguridad |

## 6. Riesgos y rollback

- **Riesgo**: Versiones antiguas de `claude` que no soportan `--strict` o `plugin validate`. **Mitigación**: Sonda `--help` con timeout de `5 s`, fallback sin `--strict` y `SKIP` limpio `exit 0`.
- **Riesgo**: Sobrescribir un `.claude/loop.md` ya personalizado por el usuario al reinstalar `aecb-cc`. **Mitigación**: Inclusión en `PRESERVED_TEMPLATE_FILES` verificada por test.
- **Rollback**: `git revert <sha-del-squash>` seguido de `python3 scripts/py/sync_harness.py --repo-root .`.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [x] **CA-01**: Plantilla `aecb-cc/project-template/.claude/loop.md` (límite `< 25 000` B, paradas/presupuesto, solo CLI Python `aecb.py`) y preservación en `install.py`.
- [x] **CA-02**: `ci_local.py` y `mods_check.py` sondean `claude plugin validate --help` para usar `--strict` cuando esté soportado, con fallback sin `--strict` y `SKIP` limpio `exit 0`.
- [x] **CA-03**: Receta `CLAUDE_CONFIG_DIR` + `--setting-sources user` y `claude plugin configure --values-stdin` documentadas en `MANUAL_aecb_doctor.md`; asimetría declarada en `harnesses.json`.
- [x] **CA-04**: Pruebas unitarias, `map_docs.py`, `ci_local.py run --fast` y todos los gates en verde.

## 8. Paridad aecb-agy ↔ aecb-cc

`ci_local.py` y `mods_check.py` residen en `scripts/py/` y se espejan en `aecb-cc/scripts/py/` vía `sync_harness.py`. `/loop` (`.claude/loop.md`), `claude plugin validate --strict`, `claude plugin configure --values-stdin` y `CLAUDE_CONFIG_DIR` + `--setting-sources user` son específicos de Claude Code y quedan declarados en `harnesses.json` (`asymmetries.agy.loop_and_plugin_validate_strict`).

## 9. Preguntas abiertas

- **P-01**: Sin preguntas abiertas bloqueantes para `#261`.

## 10. Referencias

- [`DOCS_loop_validate_strict.md`](../../05-changelog/DOCS_loop_validate_strict.md)
- [`MANUAL_aecb_doctor.md`](../../04-operations/runbooks/MANUAL_aecb_doctor.md)
- [`aecb-cc/project-template/.claude/loop.md`](../../../aecb-cc/project-template/.claude/loop.md)
- [`scripts/py/ci_local.py`](../../../scripts/py/ci_local.py)
- [`scripts/py/mods_check.py`](../../../scripts/py/mods_check.py)
- Issue `#261`
