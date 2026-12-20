# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `xdg_config_path_delegate`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_xdg_config_path_delegate.md` (Issue `#300`)

---

## 0. Estado actual

Se parte de un repositorio **100 % Python 3.12+ stdlib** (`0` dependencias externas, `0` archivos `.ps1`/`.sh`/`.js`/`.ts`):

- [`scripts/py/aecb_config.py`](../../../scripts/py/aecb_config.py) resuelve la capa de entorno únicamente desde `AECB_ENV_DIR` (y HKCU en Windows), sin fallback al directorio estándar del sistema operativo (`~/.config/aecb/env.json` en POSIX/macOS o `%APPDATA%\aecb\env.json` en Windows).
- [`aecb-llm/scripts/py/aecb_llm_ops.py`](../../../aecb-llm/scripts/py/aecb_llm_ops.py) exige `AECB_ENV_DIR` o `--env-dir` en `setup` para escribir `aecb/env.json`.
- [`aecb-llm/scripts/py/aecb_llm_only.py`](../../../aecb-llm/scripts/py/aecb_llm_only.py) resuelve `llm.delegate_script` y hace fallback directo a `$AECB_BENCH_DIR/gemma4/gemma_delegate.py` sin buscar primero el comando `gemma-delegate` en `PATH`.
- [`AGENTS.md`](../../../AGENTS.md), [`rules/AGENTS.md`](../../../rules/AGENTS.md), [`MANUAL_aecb_llm.md`](../../04-operations/runbooks/MANUAL_aecb_llm.md) y varios runbooks siguen presentando `AECB_ENV_DIR` y `AECB_BENCH_DIR` como vías principales en lugar de overrides opcionales.

## 1. Contexto y objetivos

- **Problema**: Depender de variables de entorno con rutas de usuario específicas de la máquina (`AECB_ENV_DIR`, `AECB_BENCH_DIR`) dificulta la portabilidad entre equipos y sistemas operativos.
- **Objetivo**: Resolver `aecb/env.json` desde el directorio estándar del SO (`$XDG_CONFIG_HOME/aecb/env.json`, `~/.config/aecb/env.json` o `%APPDATA%\aecb\env.json`) y localizar el delegador local como `gemma-delegate` en `PATH`, dejando `AECB_ENV_DIR`, `AECB_LLM_DELEGATE_SCRIPT` y `AECB_BENCH_DIR` como overrides opcionales.
- **Alcance**: `scripts/py/aecb_config.py` (y sus espejos vía `sync_harness.py`), `aecb-llm/scripts/py/aecb_llm_env.py`, `aecb-llm/scripts/py/aecb_llm_ops.py`, `aecb-llm/scripts/py/aecb_llm_only.py`, los 4 ficheros de pruebas indicados, `AGENTS.md`, `rules/AGENTS.md`, `aecb-llm/README.md`, `MANUAL_aecb_llm.md`, retoques de 1 línea en 6 runbooks/gobernanza, `TODO.md` y estos documentos de ciclo de vida.
- **Fuera de alcance**: Editar espejos manualmente, modificar postmortems históricos, ADRs, `doc/LOG.md` o los documentos previos `PLAN_portable_delegate_paths.md` / `DOCS_portable_delegate_paths.md`, o introducir rutas reales de usuario.

## 2. Diseño

```mermaid
flowchart LR
    ENVVAR["AECB_ENV_DIR (override)"] --> RES_ENV["aecb_config._resolve_env_dir()"]
    HKCU["HKCU (Windows)"] --> RES_ENV
    STD["XDG_CONFIG_HOME / ~/.config / %APPDATA%"] --> RES_ENV
    RES_ENV --> ENVJSON["aecb/env.json"]
    ENVJSON --> DOC17["DOC-17 / aecb_llm_env"]
    SCRIPT["llm.delegate_script / AECB_LLM_DELEGATE_SCRIPT"] --> RES_DEL["resolve_delegate_script()"]
    PATHCMD["gemma-delegate en PATH"] --> RES_DEL
    BENCH["$AECB_BENCH_DIR/gemma4/gemma_delegate.py"] --> RES_DEL
```

- **CA-01 (`scripts/py/aecb_config.py`)**: Añadir constantes (`XDG_CONFIG_VAR`, `APPDATA_VAR`, `HOME_VAR`, `USERPROFILE_VAR`, `DEFAULT_POSIX_SUBDIR`), `_first_env_path()`, `default_env_dir()`, `default_env_file()`, `_default_env_hint()` y `_default_existing_env_dir()` (con guarda `PYTEST_CURRENT_TEST` cuando `environ is None`). Mantener precedencia `AECB_ENV_DIR` > HKCU > directorio estándar si existe `aecb/env.json`; validar `ENV_KEYS`, `secret_like_values` y `.github/workflows` incluso sin `AECB_ENV_DIR`; preservar `ENV_DIR_VAR` en el mensaje `STATUS_SKIP` de `doctor_findings`.
- **CA-02 (`aecb-llm/scripts/py/aecb_llm_ops.py`)**: `setup` usa `aecb_config.env_file() or aecb_config.default_env_file()` cuando no se pasan ni `--env-dir` ni `AECB_ENV_DIR`.
- **CA-03 (`aecb-llm/scripts/py/aecb_llm_only.py`)**: `resolve_delegate_script()` resuelve `llm.delegate_script` > `shutil.which("gemma-delegate", path=search_path)` (hermético cuando se pasa `environ`) > `$AECB_BENCH_DIR/gemma4/gemma_delegate.py` > `""`.
- **CA-04 (Docs y reglas)**: Actualizar `AGENTS.md`, `rules/AGENTS.md`, `aecb-llm/README.md`, docstrings de `aecb_llm_env.py`, `MANUAL_aecb_llm.md` y retoques de 1 línea en los 6 documentos de gobernanza y runbooks usando solo placeholders (`~/.config/aecb/env.json`, `%APPDATA%\aecb\env.json`).
- **CA-05 (Paridad, pruebas y ciclo de vida)**: Sincronizar espejos con `sync_harness.py --repo-root .`, añadir pruebas TDD en los 4 ficheros de test, crear `DOCS_xdg_config_path_delegate.md`, archivar `#300` en `doc/06-backlog/done/` y pasar todos los gates en verde.

## 3. Pasos (TDD)

- [x] **RED**: Añadir pruebas en `test_aecb_config.py`, `test_aecb_llm_env.py`, `test_aecb_llm_ops.py` y `test_aecb_llm_only_headless.py` y confirmar fallos iniciales.
- [x] **GREEN**: Implementar cambios en `scripts/py/aecb_config.py` (y espejar con `sync_harness.py --repo-root .`), `aecb_llm_env.py`, `aecb_llm_ops.py` y `aecb_llm_only.py`.
- [x] **REFACTOR**: Actualizar `AGENTS.md`, `rules/AGENTS.md`, `aecb-llm/README.md`, `MANUAL_aecb_llm.md`, los 6 retoques de 1 línea, `DOCS_xdg_config_path_delegate.md` y `TODO.md` (`archive_todo.py` + `markdown_lint.py --fix`).
- [x] **VERIFY**: Ejecutar `pytest`, `language_purity.py`, `markdown_lint.py`, `sonar_audit.py`, `prompt_audit.py`, `harness_audit.py`, `map_docs.py`, `consumer_refs.py`, `doc_templates.py`, `sync_harness.py --check`, `audit_plugin_parity.py` y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Usa estándares del SO (`XDG_CONFIG_HOME`/`~/.config`, `%APPDATA%`) y `PATH` con 100 % stdlib | `F-01` |
| **Debilidades** | Los usuarios con `AECB_ENV_DIR` obsoleto seguirán viendo `WARN` hasta limpiar o actualizar la variable | `D-01` |
| **Oportunidades** | Reduce fricción de arranque en máquinas nuevas y elimina rutas específicas de usuario en documentación | `O-01` |
| **Amenazas** | Posible fuga de `~/.config/aecb/env.json` real en pruebas; mitigado con guarda `PYTEST_CURRENT_TEST` y aislamiento `environ={}` | `A-01` |

- **Veredicto**: `GO`

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Guardar `PYTEST_CURRENT_TEST` solo cuando `environ is None` | Bloquear siempre en pytest | Ninguno | Permite probar `default_env_dir()`/`env_file({"XDG_CONFIG_HOME": ...})` sin leer el host |
| Comprobar `shutil.which("gemma-delegate", path=search_path)` solo si `search_path or environ is None` | Llamar siempre a `shutil.which("gemma-delegate")` | Dos líneas extra | `environ={}` queda totalmente hermético y nunca cae al `PATH` del host |
| Mantener `ENV_DIR_VAR` en el mensaje `STATUS_SKIP` de `doctor_findings` | Sustituir `ENV_DIR_VAR` por completo | Ninguno | Mantiene retrocompatibilidad con contratos existentes y `test_aecb_config.py` |

## 6. Riesgos y rollback

- **Riesgo**: Un `AECB_ENV_DIR` definido con ruta rota sigue devolviendo `WARN` (comportamiento intencionado para no ocultar configuraciones obsoletas). **Mitigación**: Documentado en `MANUAL_aecb_llm.md` recomendando eliminar la variable obsoleta.
- **Rollback**: `git revert <sha-del-squash>` y `python3 scripts/py/sync_harness.py --repo-root .`.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [x] **CA-01**: `default_env_dir()`, `default_env_file()`, resolución estándar, validación `DOC-17`, `ENV_ONLY_KEYS` y guarda `PYTEST_CURRENT_TEST` en `scripts/py/aecb_config.py`.
- [x] **CA-02**: `aecb_llm.py setup` escribe en `default_env_file()` sin `--env-dir` ni `AECB_ENV_DIR`.
- [x] **CA-03**: `resolve_delegate_script()` aplica precedencia `llm.delegate_script` > `gemma-delegate` en `PATH` > `$AECB_BENCH_DIR/gemma4/gemma_delegate.py` > `""`.
- [x] **CA-04**: Reglas y documentación actualizadas sin rutas reales de usuario y con `prompt_audit` `0` HIGH.
- [x] **CA-05**: Espejos sincronizados, pruebas TDD, ciclo de vida completo y todos los gates en verde.

## 8. Paridad aecb-agy ↔ aecb-cc

`scripts/py/aecb_config.py` se espeja en `aecb-cc/scripts/py/` y `aecb-llm/scripts/py/` mediante `sync_harness.py --repo-root .`. Ambos doctores (`doctor_agy.py`, `doctor_claude.py`) comparten `doctor_checks.py` -> `aecb_config.doctor_findings()`, y el addon opcional `aecb-llm` sirve de forma idéntica a ambos harnesses.

## 9. Preguntas abiertas

- **P-01**: Sin preguntas abiertas bloqueantes para `#300`.

## 10. Referencias

- [`DOCS_xdg_config_path_delegate.md`](../../05-changelog/DOCS_xdg_config_path_delegate.md)
- [`MANUAL_aecb_llm.md`](../../04-operations/runbooks/MANUAL_aecb_llm.md)
- [`AGENTS.md`](../../../AGENTS.md)
- [`rules/AGENTS.md`](../../../rules/AGENTS.md)
- [`aecb_config.py`](../../../scripts/py/aecb_config.py)
- Issue `#300`
