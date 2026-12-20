# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `refactor/aecb/pure-python-block-2`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_pure_python_block_2.md` (versión `v6.0.0`)

---

## 0. Estado actual

Tras el Bloque 2 (`#269`), desaparecen `scripts/ps1/`, `scripts/sh/`, `package.json`, `aecb-cc/package.json` y la dependencia de `npx markdownlint-cli` en hooks, CI local y la plantilla `templates/github-actions/ci-quality-gate.yml`. La limpieza documental exhaustiva de runbooks y menciones de texto plano corresponde al Bloque 3 (`#270`), pero en este PR se actualizan los enlaces relativos que quedarían rotos en `map_docs.py`.

## 1. Contexto y objetivos

- **Problema**: Eliminar `npx`, Node/`package.json` y los últimos wrappers `.ps1`/`.sh` de linting, instalación de hooks y Git Flow.
- **Objetivo**: Documentar los reemplazos 100 % Python del Bloque 2 y mantener `map_docs.py` y `markdown_lint.py` en verde.
- **Alcance**: Estas notas de versión, el plan de Bloque 2, enlaces históricos en `README.md`, `doc/01-architecture/api-contracts/README.md`, `doc/05-post-mortems/PM_fix_aecb_sync_repo_default_install_20261203_215415.md`, `doc/LOG.md` y `REQ_aecb_pure_python_engine.md`, más correcciones menores de formato Markdown detectadas por el nuevo linter.
- **Fuera de alcance**: Limpieza documental completa de runbooks y `rules/AGENTS.md` (asignada a `#270`).

## 2. Notas de versión (`v6.0.0`)

- **refactor**:
  - `scripts/py/markdown_lint.py`: linter y auto-formateador Markdown en Python stdlib pura (`--check`, `--fix`, `--config`, `--root`, `--target` y archivos posicionales) con soporte de frontmatter YAML, bloques *fenced code*, directivas `markdownlint-disable` y reglas activas de `.markdownlint.json` (`MD007`, `MD009`, `MD010`, `MD012`, `MD018`–`MD025` con `siblings_only`, `MD031`/`MD032`, `MD042`, `MD047` y `MD056`).
  - `scripts/py/install_git_hooks.py`: instalador/desinstalador multiplataforma (`--uninstall`, `--force`, `--repo`) usando `git rev-parse --git-path hooks`, backup `.bak`, permisos `0o755` en POSIX y estampado `#!<sys.executable>` (`P-04`).
  - `scripts/py/hooks/{pre-commit,commit-msg,pre-push}`: reescritos en Python 3 puro con `GIT_HOOKS_BYPASS=1` registrado vía `security_events.py` en `pre-commit`, `hook_manifest_guard.py --staged`, `markdown_lint` *in-process*, `format_commit.py --validate-file --strict` y `ci_local.py run`.
  - `scripts/py/git_flow_helper.py`: paridad funcional para `status`, `new-branch`, `promote`, `create-pr` y `complete-task` usando `aecb_config.py` (`projects`, `hosts.live`, `hosts.sandbox`) sin valores hardcodeados ni `shell=True`.
  - Integración *in-process* de `markdown_lint` en `hook_post_write.py` y uso nativo en `ci_local.py`, retirando `setup-node` y `npm install -g markdownlint-cli` de `templates/github-actions/ci-quality-gate.yml`.
  - Retirada completa de `scripts/ps1/`, `scripts/sh/`, `package.json` y `aecb-cc/package.json`.
  - Actualización de `audit_plugin_parity.py`, `doctor_core.py`, `sync_harness.py` (`MIRRORED_PY_MODULES`) y suites de tests (`test_markdown_lint.py`, `test_git_hooks_py.py`, `test_git_flow_helper.py`, etc.).
- **Retrocompatibilidad**: corte limpio inmediato (`P-02`). Las invocaciones pasan a `python3 scripts/py/markdown_lint.py`, `python3 scripts/py/install_git_hooks.py` y `python3 scripts/py/git_flow_helper.py`.

## 3. Espina documental

- [x] Sin nuevo ADR requerido: implementa el corte ya aprobado en [`REQ_aecb_pure_python_engine.md`](../06-backlog/plans/REQ_aecb_pure_python_engine.md).
- [x] Enlaces relativos a los ficheros retirados actualizados o convertidos a texto histórico (`map_docs.py` con `0` enlaces rotos).
- [x] Diagrama de flujo incluido en [`PLAN_pure_python_block_2.md`](../06-backlog/plans/PLAN_pure_python_block_2.md).
- [x] Tarea `#269` marcada `[x]` y archivada con `scripts/py/archive_todo.py`.
- [x] No aplica postmortem (rama `refactor/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: ningún enlace Markdown relativo apunta a `scripts/ps1/`, `scripts/sh/`, `package.json` ni `aecb-cc/package.json` (`map_docs.py` con `0` enlaces rotos).

## 5. Paridad antigravity ↔ claude

`markdown_lint.py`, `install_git_hooks.py` y `git_flow_helper.py` están registrados en `MIRRORED_PY_MODULES` y espejados automáticamente en `aecb-cc/scripts/py/`.

## 6. Preguntas abiertas

- **P-01**: La limpieza completa de referencias textuales en runbooks y `rules/AGENTS.md` se realizará en `#270`. Por defecto: `Bloque 3`.

## 7. Referencias

- [`REQ_aecb_pure_python_engine.md`](../06-backlog/plans/REQ_aecb_pure_python_engine.md)
- [`PLAN_pure_python_block_2.md`](../06-backlog/plans/PLAN_pure_python_block_2.md)
- Issue `#269`
