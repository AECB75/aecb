# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `xdg_config_path_delegate`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_xdg_config_path_delegate.md` (Issue `#300`)

---

## 0. Estado actual

Esta entrega incorpora la resolución de `aecb/env.json` desde el directorio estándar del sistema operativo (`$XDG_CONFIG_HOME/aecb/env.json` / `~/.config/aecb/env.json` en POSIX/macOS y `%APPDATA%\aecb\env.json` en Windows) en [`scripts/py/aecb_config.py`](../../scripts/py/aecb_config.py) (espejado en `aecb-cc/scripts/py/` y `aecb-llm/scripts/py/` mediante `sync_harness.py`), actualiza `setup` en [`aecb_llm_ops.py`](../../aecb-llm/scripts/py/aecb_llm_ops.py) para escribir allí por defecto, añade la búsqueda hermética de `gemma-delegate` en `PATH` dentro de [`aecb_llm_only.py`](../../aecb-llm/scripts/py/aecb_llm_only.py), amplía las pruebas TDD en los 4 ficheros de test y actualiza las reglas y runbooks (`100 % Python 3.12+ stdlib`).

## 1. Contexto y objetivos

- **Problema**: Exigir variables de entorno con rutas de usuario (`AECB_ENV_DIR`, `AECB_BENCH_DIR`) para localizar `env.json` y el delegador local genera fricción al cambiar de máquina o reorganizar el workspace.
- **Objetivo**: Documentar la resolución automática XDG/AppData y el descubrimiento de `gemma-delegate` en `PATH`, dejando `AECB_ENV_DIR`, `AECB_LLM_DELEGATE_SCRIPT` y `AECB_BENCH_DIR` como overrides opcionales para la Issue `#300`.
- **Alcance**: Plan [`PLAN_xdg_config_path_delegate.md`](../06-backlog/plans/PLAN_xdg_config_path_delegate.md), estas notas de versión, [`aecb_config.py`](../../scripts/py/aecb_config.py) (y espejos), [`aecb_llm_env.py`](../../aecb-llm/scripts/py/aecb_llm_env.py), [`aecb_llm_ops.py`](../../aecb-llm/scripts/py/aecb_llm_ops.py), [`aecb_llm_only.py`](../../aecb-llm/scripts/py/aecb_llm_only.py), los 4 ficheros de test, [`AGENTS.md`](../../AGENTS.md), [`rules/AGENTS.md`](../../rules/AGENTS.md), [`aecb-llm/README.md`](../../aecb-llm/README.md), [`MANUAL_aecb_llm.md`](../04-operations/runbooks/MANUAL_aecb_llm.md), los 6 retoques de 1 línea en gobernanza/runbooks y [`TODO.md`](../06-backlog/TODO.md).
- **Fuera de alcance**: Editar espejos manualmente, modificar documentos históricos (`PLAN_portable_delegate_paths.md`, `DOCS_portable_delegate_paths.md`, ADRs, postmortems, `doc/LOG.md`) o incluir rutas absolutas reales de usuario.

## 2. Notas de versión (`#300`)

- **feat (`aecb`)**:
  - `scripts/py/aecb_config.py` (espejado a `aecb-cc/scripts/py/` y `aecb-llm/scripts/py/`): añade `XDG_CONFIG_VAR`, `APPDATA_VAR`, `HOME_VAR`, `USERPROFILE_VAR`, `DEFAULT_POSIX_SUBDIR`, `_first_env_path()`, `default_env_dir()`, `default_env_file()`, `_default_env_hint()` y `_default_existing_env_dir()` (con guarda `PYTEST_CURRENT_TEST` cuando `environ is None`). Preserva precedencia `AECB_ENV_DIR` > HKCU (Windows) > directorio estándar si existe `aecb/env.json`, mantiene `ENV_ONLY_KEYS` / `DOC-17`, valida `ENV_KEYS`, `secret_like_values` y `.github/workflows` incluso sin `AECB_ENV_DIR` (mediante `_env_root_problem()`), y conserva `ENV_DIR_VAR` en el mensaje `STATUS_SKIP` de `doctor_findings`.
- **feat (`aecb-llm`)**:
  - `aecb-llm/scripts/py/aecb_llm_ops.py`: `_cmd_setup` usa `aecb_config.env_file() or aecb_config.default_env_file()` cuando no se pasan ni `--env-dir` ni `AECB_ENV_DIR`; actualiza la ayuda de `setup` y `--env-dir`.
  - `aecb-llm/scripts/py/aecb_llm_only.py`: añade `DELEGATE_CMD = "gemma-delegate"` y resuelve `llm.delegate_script` > `shutil.which("gemma-delegate", path=search_path)` (hermético cuando se pasa `environ`) > `$AECB_BENCH_DIR/gemma4/gemma_delegate.py` > `""`.
  - `aecb-llm/scripts/py/aecb_llm_env.py`: actualiza docstrings para reflejar el directorio estándar del SO y `AECB_ENV_DIR` opcional.
- **test**:
  - `scripts/py/tests/test_aecb_config.py`: `default_env_dir`/`default_env_file` en POSIX y Windows, carga y precedencia XDG/`HOME`/`AECB_ENV_DIR`, `STATUS_SKIP` con `XDG_CONFIG_HOME` vacío, `STATUS_WARN` por JSON roto y secretos en `XDG_CONFIG_HOME`, `ENV_ONLY_KEYS` y guarda `PYTEST_CURRENT_TEST`.
  - `aecb-llm/scripts/py/tests/test_aecb_llm_env.py`: `env_file` y `registry_path` desde `XDG_CONFIG_HOME` sin `AECB_ENV_DIR`.
  - `aecb-llm/scripts/py/tests/test_aecb_llm_ops.py`: `setup` sin `--env-dir` ni `AECB_ENV_DIR` escribiendo en `XDG_CONFIG_HOME/aecb/env.json`.
  - `aecb-llm/scripts/py/tests/test_aecb_llm_only_headless.py`: precedencia completa de `resolve_delegate_script()` (`AECB_LLM_DELEGATE_SCRIPT` > `env.json` en `AECB_ENV_DIR`/`XDG_CONFIG_HOME` > `gemma-delegate` en `PATH` > `AECB_BENCH_DIR` > `""`), aislamiento `environ={}` y aserción de `gemma-delegate` en `AGENTS.md`.
- **docs**:
  - Actualiza `AGENTS.md`, `rules/AGENTS.md`, `aecb-llm/README.md`, `doc/04-operations/runbooks/MANUAL_aecb_llm.md` (secciones 3, 8 y 10, reemplazando los bloques de `SetEnvironmentVariable` / `export` por `env.json` estándar + `gemma-delegate` en `PATH` vía `pipx install` / `uv tool install`) y retoques de 1 línea en `LLM_GOVERNANCE.md`, `MANUAL_WORKFLOW.md`, `MANUAL_ui.md`, `MANUAL_multitier_deployment.md`, `MANUAL_ci_local.md` y `MANUAL_security_md.md`.
- **Retrocompatibilidad**: `100 % retrocompatible` (`AECB_ENV_DIR`, `AECB_LLM_DELEGATE_SCRIPT` y `AECB_BENCH_DIR` siguen funcionando como overrides; `ENV_DIR_VAR` permanece en el mensaje `STATUS_SKIP` de `doctor_findings`).

## 3. Espina documental

- [x] Sin ADR nuevo: extensión alineada con `DOC-17`, [ADR-0008](../02-adr/ADR_aecb_0008_aecb_llm_connector.md) y [ADR-0009](../02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md).
- [x] `AGENTS.md`, `rules/AGENTS.md`, `aecb-llm/README.md`, `MANUAL_aecb_llm.md` y 6 documentos de gobernanza/runbooks actualizados.
- [x] Diagrama Mermaid incluido en `PLAN_xdg_config_path_delegate.md`.
- [x] `TODO.md` y archivo de `#300` en `doc/06-backlog/done/` actualizados con `archive_todo.py`.
- [x] Postmortem no requerido (rama `feat/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: `aecb_config.py` resuelve y valida `aecb/env.json` desde XDG/AppData sin romper `ENV_ONLY_KEYS`, `DOC-17` ni el aislamiento en pytest.
- [x] **CA-02**: `aecb_llm.py setup` escribe en `default_env_file()` sin `--env-dir` ni `AECB_ENV_DIR`.
- [x] **CA-03**: `resolve_delegate_script()` resuelve `gemma-delegate` en `PATH` de forma hermética antes del fallback `AECB_BENCH_DIR`.
- [x] **CA-04**: Docs y reglas actualizadas solo con placeholders (`~/.config/aecb/env.json`, `%APPDATA%\aecb\env.json`).
- [x] **CA-05**: Espejos sincronizados, pruebas TDD y todos los gates en verde.

## 5. Paridad aecb-agy ↔ aecb-cc

`scripts/py/aecb_config.py` se espeja hacia `aecb-cc/scripts/py/` y `aecb-llm/scripts/py/` con `sync_harness.py --repo-root .`. Ambos doctores (`doctor_agy.py` y `doctor_claude.py`) comparten `doctor_checks.py` -> `aecb_config.doctor_findings()`, y `aecb-llm` sirve con paridad idéntica a ambos harnesses. Verificado con `sync_harness.py --check --repo-root .` y `audit_plugin_parity.py`.

## 6. Preguntas abiertas

- **P-01**: Sin preguntas abiertas para `#300`.

## 7. Referencias

- [`PLAN_xdg_config_path_delegate.md`](../06-backlog/plans/PLAN_xdg_config_path_delegate.md)
- [`MANUAL_aecb_llm.md`](../04-operations/runbooks/MANUAL_aecb_llm.md)
- [`AGENTS.md`](../../AGENTS.md)
- [`rules/AGENTS.md`](../../rules/AGENTS.md)
- [`aecb_config.py`](../../scripts/py/aecb_config.py)
- Issue `#300`
