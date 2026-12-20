# Fase 1: Toma de requisitos e impacto — Motor de `aecb` 100 % en Python y eliminación de lenguajes auxiliares

> **ID de Tarea**: `refactor/aecb/pure-python-engine`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / arquitecto`
> **Estado**: `APROBADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/REQ_aecb_pure_python_engine.md`

---

## 0. Estado actual

Auditoría en solo lectura de `aecb` `v6.0.0` sobre `main @ c3a3808` (`347` archivos `.py` frente a `3,646` líneas residuales en PowerShell, Bash/POSIX `sh`, JavaScript/Node, `package.json` y TypeScript). Esta toma de requisitos se coordina con [`REQ_aecb_antigravity_sdk_integration.md`](REQ_aecb_antigravity_sdk_integration.md) para que la evolución opcional del SDK de Antigravity se apoye sobre un motor único en Python y no incorpore nuevos wrappers `.ps1` ni `.sh`.

### Matriz de versiones de Python verificadas (2026-12-20)

| Entorno / Fuente | Versión | Notas relevantes para el motor `aecb` |
| :--- | :--- | :--- |
| VM activa (`/opt/pyenv/shims/python3`) | **`Python 3.12.16`** | Intérprete por defecto en ejecución y tests locales |
| Sistema VM (`/usr/bin/python3`) | **`Python 3.12.3`** | Intérprete base Ubuntu 24.04 |
| Secundario pyenv en VM | **`Python 3.10.22`** | Permite validar compatibilidad en el suelo mínimo |
| Upstream `python.org` (2026-12-08) | **`Python 3.15.3`** | UTF-8 por defecto multiplataforma (PEP 686), `lazy import` (PEP 810), `frozendict` (PEP 814), `profiling.sampling`, `abi3t` |
| Upstream `python.org` (2026-12-08) | **`Python 3.14.11`** | `compression.zstd` (PEP 784), anotaciones diferidas (PEP 649/749), t-strings (PEP 750) |
| **Contrato del motor `aecb`** | **`MIN_PYTHON = (3, 12, 0)`** (default **`Python 3.12`**, compatible `3.12..3.15.3`) | `.python-version = 3.12`, `pyproject.toml` `requires-python = ">=3.12"`, `from __future__ import annotations`, `encoding="utf-8"` explícito y `0` módulos stdlib deprecados |

| Pieza | Dónde | Hoy | Problema |
| :--- | :--- | :--- | :--- |
| Instaladores raíz duplicados | [`install.ps1`](../../../install.ps1) (`191` l.), [`install.sh`](../../../install.sh) (`200` l.) | Lógica duplicada para `aecb-agy`, `aecb-cc`, `aecb-llm` y `aecb-secdev`, copia de `project-template/` (`CLAUDE.md`, `REVIEW.md`, `.claude/settings.json`) | Deriva continua entre Windows y POSIX y mantenimiento doble en cada nueva plantilla o addon |
| Sincronizador y catálogo de perfiles acoplado a Bash (`ADR-0004`) | [`scripts/sh/aecb-sync.sh`](../../../scripts/sh/aecb-sync.sh) (`170` l.), [`scripts/ps1/aecb-sync.ps1`](../../../scripts/ps1/aecb-sync.ps1) (`299` l.) | [`scripts/py/sync_harness.py`](../../../scripts/py/sync_harness.py) (`PROFILES_SCRIPT`), [`scripts/py/doctor_agy.py`](../../../scripts/py/doctor_agy.py) (`expected_catalog`, `sync_fix`) y [`scripts/py/repo_profiles.py`](../../../scripts/py/repo_profiles.py) parsean por regex un script Bash como fuente de perfiles, mientras `.ps1` duplica las listas | El motor Python depende de la sintaxis de un script Bash para conocer sus propios perfiles de stack |
| Wrappers CLI, Git Flow y Git hooks en `.ps1`/`.sh` | [`scripts/ps1/aecb.ps1`](../../../scripts/ps1/aecb.ps1) (`32` l.), [`scripts/sh/aecb.sh`](../../../scripts/sh/aecb.sh) (`30` l.), [`scripts/ps1/git-flow-helper.ps1`](../../../scripts/ps1/git-flow-helper.ps1) (`239` l.), [`scripts/sh/git-flow-helper.sh`](../../../scripts/sh/git-flow-helper.sh) (`135` l.), [`scripts/ps1/install-git-hooks.ps1`](../../../scripts/ps1/install-git-hooks.ps1) (`73` l.), [`scripts/sh/install-git-hooks.sh`](../../../scripts/sh/install-git-hooks.sh) (`49` l.), [`scripts/py/hooks/pre-commit`](../../../scripts/py/hooks/pre-commit), [`scripts/py/hooks/commit-msg`](../../../scripts/py/hooks/commit-msg), [`scripts/py/hooks/pre-push`](../../../scripts/py/hooks/pre-push) (`138` l.), [`scripts/ps1/tests/test_scripts_ps1.py`](../../../scripts/ps1/tests/test_scripts_ps1.py), [`scripts/sh/tests/test_scripts_sh.py`](../../../scripts/sh/tests/test_scripts_sh.py) | Tres lenguajes de entrada para los mismos comandos Python; los 3 hooks Git son `/bin/sh` | `DOC-10` falla en Linux/macOS al exigir `pwsh >= 7.0` y genera tests en `SKIP` cruzado entre sistemas operativos |
| Linter Markdown y manifiestos Node (`npx` / `package.json`) | [`scripts/ps1/lint-markdown.ps1`](../../../scripts/ps1/lint-markdown.ps1) (`141` l.), [`scripts/sh/lint-markdown.sh`](../../../scripts/sh/lint-markdown.sh) (`156` l.), [`scripts/py/hook_post_write.py`](../../../scripts/py/hook_post_write.py), [`scripts/py/ci_local.py`](../../../scripts/py/ci_local.py), [`package.json`](../../../package.json) (`21` l.), [`aecb-cc/package.json`](../../../aecb-cc/package.json) (`17` l.) | Wrappers que invocan `markdownlint` o `npx markdownlint-cli` y scripts npm que delegan en `pwsh` | Latencia de `4–8 s` vía `npx`, dependencia externa de Node/npm y divergencia con el resto del motor stdlib |
| Scripts Node.js (`.js`) en `skills/` | [`skills/council-multi-model/scripts/review-with-codex.js`](../../../skills/council-multi-model/scripts/review-with-codex.js) (`305` l.), [`skills/frontend-design-direction/scripts/check-evidence.js`](../../../skills/frontend-design-direction/scripts/check-evidence.js) (`69` l.), [`skills/story-lifecycle/scripts/ledger.js`](../../../skills/story-lifecycle/scripts/ledger.js) (`526` l.), [`skills/terminal-opener/scripts/open-terminal.js`](../../../skills/terminal-opener/scripts/open-terminal.js) (`396` l.) | Cuatro utilidades en Node.js con `4` copias espejo en `aecb-cc/packs/extras/skills/` | Requieren `node` para CLI, validación JSON, bloqueos de archivo y subprocesos que Python stdlib ya cubre |
| Invocación inline a PowerShell y paquete opt-in TypeScript `aecb-mods` | [`scripts/py/aecb_notify.py`](../../../scripts/py/aecb_notify.py), [`aecb-cc/packs/mods/README.md`](../../../aecb-cc/packs/mods/README.md) (`register.ts`, `register.test.ts`, `types.d.ts`, `459` l. TS + `package.json` + `tsconfig.json`) | `aecb_notify.py` construye un snippet `powershell.exe` WinRT en Windows; `packs/mods` mantiene código TypeScript opt-in para Claude Code `v2.1.287+` | Requiere decisión explícita de frontera para conseguir un repositorio 100 % Python sin residuos `.ps1` ni `.ts` |

## 1. Contexto y objetivos

- **Problema**: Aunque el núcleo de `aecb` ya está construido en Python 3 stdlib pura, el repositorio conserva `3,646` líneas en PowerShell, Bash/POSIX `sh`, JavaScript y TypeScript. Esa fragmentación obliga a duplicar lógica de instalación, sincronización y lint entre sistemas operativos, provoca `DOC-10 FAIL` en Linux/macOS por exigir `pwsh`, ralentiza `PostToolUse`/`ci_local.py` con `npx` y genera fricción antes de integrar el adaptador opcional del SDK de Antigravity.
- **Objetivo**: Unificar el motor, instaladores, sincronizadores, hooks Git, linter Markdown y utilidades de skills de `aecb` en **100 % Python 3.10+ stdlib pura**, retirando `.ps1`, `.sh`, `.js`, `package.json`/`npx` y resolviendo explícitamente la frontera `.ts` de `aecb-cc/packs/mods/`.
- **Alcance**:
  - **Bloque 1**: `.python-version` (`3.12`), `scripts/py/stack_profiles.py`, `scripts/py/aecb_sync.py`, `install.py`, `scripts/py/aecb.py` (más `pyproject.toml` opcional sin dependencias de terceros) y retirada de `install.{ps1,sh}`, `scripts/{ps1,sh}/aecb-sync.*` y `scripts/{ps1,sh}/aecb.*`.
  - **Bloque 2**: `scripts/py/install_git_hooks.py`, hooks Git en Python puro (`scripts/py/hooks/{pre-commit,commit-msg,pre-push}`), `scripts/py/git_flow_helper.py`, motor nativo `scripts/py/markdown_lint.py` integrado en `hook_post_write.py` y `ci_local.py`, retirada de `install-git-hooks.{ps1,sh}`, `git-flow-helper.{ps1,sh}`, `lint-markdown.{ps1,sh}`, `package.json` y `aecb-cc/package.json`.
  - **Bloque 3**: portado 1-a-1 de los 4 scripts `.js` de `skills/` a Python stdlib, limpieza de `doctor_agy.py` (`DOC-10`) y `aecb_notify.py`, sustitución de `scripts/{ps1,sh}/tests/` por suites Python en `scripts/py/tests/`, resolución sobre `aecb-cc/packs/mods/` (`P-01`), guarda `check_language_purity` y actualización documental integral.
  - Coordinación de orden con [`REQ_aecb_antigravity_sdk_integration.md`](REQ_aecb_antigravity_sdk_integration.md) (este REQ se ejecuta primero).
- **Fuera de alcance**:
  - No se eliminan las *skills* documentales en Markdown que guían proyectos consumidores escritos en Go, Java, Angular, TypeScript o Bash; solo se retira código ejecutable no-Python del motor y de las utilidades internas de `aecb`.
  - No se eliminan fixtures/esquemas declarativos ni diagramas (`*.json`, `*.yaml`, `*.yml`, `*.toml`, `*.mmd`, `*.puml`, `*.bpmn`, `*.tmpl`, `*.sql` de referencia documental en `skills/operator-approval-loop/references/approval-ledger.sql`).
  - No se introducen dependencias externas de PyPI ni de npm (se preserva el presupuesto `0 $`).

## 2. Requisitos funcionales

- **RF-01 — Catálogo declarativo de perfiles y sincronizador Python (`scripts/py/stack_profiles.py`, `scripts/py/aecb_sync.py`)**:
  - Definir `stack_profiles.py` como fuente única de verdad en Python para los perfiles `generic`, `network-infra`, `java-spring`, `angular`, `go`, `python` y sus listas de skills y agentes (con validación de existencia contra `skills/` y `agents/`).
  - Implementar `aecb_sync.py` (CLI `--phase`, `--dest`, `--repo`, `--auto`, `--hard`, `--force`, `--dry-run`, `status`) reutilizando `install_manifest.py`, `repo_profiles.py`, `stack_detect.py` y `aecb_config.py` (respetando `paid-allowed` / `AECB_BUDGET=0` y el reemplazo de `${AECB_PLUGIN_ROOT}` en `hooks.json`).
  - Eliminar el parseo regex de `aecb-sync.sh` en [`scripts/py/sync_harness.py`](../../../scripts/py/sync_harness.py), [`scripts/py/doctor_agy.py`](../../../scripts/py/doctor_agy.py) y [`scripts/py/repo_profiles.py`](../../../scripts/py/repo_profiles.py); retirar `scripts/sh/aecb-sync.sh` y `scripts/ps1/aecb-sync.ps1`.
- **RF-02 — Instalador raíz único y lanzador CLI Python (`install.py`, `scripts/py/aecb.py`)**:
  - Implementar `install.py` en la raíz con soporte para `aecb-agy`, `aecb-cc`, `aecb-llm` y `aecb-secdev`, flags `--destination`, `--profile minimal|full`, `--no-plugin` y `--no-register-mcp`, copia idempotente y no destructiva de `project-template/` (preservando `.claude/settings.json` y `REVIEW.md` existentes), limpieza de `__pycache__`/`tests` en el destino y registro opcional del marketplace cuando `claude` está en el `PATH`.
  - Implementar `scripts/py/aecb.py` como lanzador único multiplataforma (`help`, `<comando> [args]` resolviendo `scripts/py/` y `aecb-cc/scripts/py/`) más un `pyproject.toml` mínimo opcional (sin dependencias de terceros) que exponga el entrypoint de consola `aecb` si el usuario decide instalarlo en editable.
  - Retirar `install.ps1`, `install.sh`, `scripts/ps1/aecb.ps1` y `scripts/sh/aecb.sh`.
- **RF-03 — Git hooks en Python puro, instalador y asistente Git Flow**:
  - Implementar `scripts/py/install_git_hooks.py` (`--uninstall`, `--force`) resolviendo la ruta efectiva vía `git rev-parse --git-path hooks` (compatible con worktrees y `core.hooksPath`), con backup opcional `.bak` y permisos ejecutables `0o755` en POSIX.
  - Reescribir `scripts/py/hooks/pre-commit`, `scripts/py/hooks/commit-msg` y `scripts/py/hooks/pre-push` en Python 3 puro (manteniendo soporte de `GIT_HOOKS_BYPASS=1` registrado en `security_events.py` en `pre-commit`, validación de `hook_manifest_guard.py --staged`, `markdown_lint.py --check`, `format_commit.py --validate-file --strict` y `ci_local.py run`).
  - Al instalar en `.git/hooks/`, `install_git_hooks.py` estampa la línea shebang con el ejecutable de Python activo (`#!<sys.executable>`) conforme a `P-04`.
  - Implementar `scripts/py/git_flow_helper.py` con paridad funcional frente a `git-flow-helper.{ps1,sh}`, usando `aecb_config.py` para `hosts.live` y `hosts.sandbox` sin valores hardcodeados ni `shell=True`.
  - Retirar `scripts/ps1/install-git-hooks.ps1`, `scripts/sh/install-git-hooks.sh`, `scripts/ps1/git-flow-helper.ps1` y `scripts/sh/git-flow-helper.sh`.
- **RF-04 — Linter Markdown nativo en Python y retirada de `package.json`/`npx`**:
  - Implementar `scripts/py/markdown_lint.py` (Python stdlib pura, modos `--check`, `--fix`, `--config .markdownlint.json`, `--root`, `--target`) respetando bloques *fenced code*, frontmatter YAML y configuración booleana/por objeto de `.markdownlint.json`.
  - Soportar las reglas activas del repositorio: `MD009` (espacios finales), `MD010` (tabs), `MD012` (múltiples líneas vacías), `MD018`–`MD025` (cabeceras ATX, salto de nivel, duplicados con `siblings_only` y título único), `MD031`/`MD032` (líneas en blanco alrededor de bloques de código y listas), `MD042` (enlaces vacíos) y `MD047` (salto de línea final).
  - Integrar `markdown_lint.py` *in-process* en [`scripts/py/hook_post_write.py`](../../../scripts/py/hook_post_write.py), [`scripts/py/ci_local.py`](../../../scripts/py/ci_local.py) y `scripts/py/hooks/pre-commit`.
  - Retirar `scripts/ps1/lint-markdown.ps1`, `scripts/sh/lint-markdown.sh`, `package.json` y `aecb-cc/package.json` (actualizando la validación de [`scripts/py/audit_plugin_parity.py`](../../../scripts/py/audit_plugin_parity.py) y sus tests si inspeccionan `aecb-cc/package.json`).
- **RF-05 — Portado 1-a-1 de los 4 scripts `.js` de `skills/` a Python stdlib**:
  - `skills/council-multi-model/scripts/review-with-codex.js` → `review_with_codex.py` (validación de consentimiento, límites de timeout/prompt, lista `REQUIRED_TOOLLESS_FEATURES` y subproceso sin `shell=True`).
  - `skills/frontend-design-direction/scripts/check-evidence.js` → `check_evidence.py` (validación de contrato JSON, viewports, `accessibility`, `responsive`, `contentStates` y `renderedEvidence`).
  - `skills/story-lifecycle/scripts/ledger.js` → `ledger.py` (reutilizando `scripts/py/file_lock.py` y `write_atomic` para `init|allocate|apply|status|reconcile|recover` en `.stories/`).
  - `skills/terminal-opener/scripts/open-terminal.js` → `open_terminal.py` (`--detect`, `--dry-run`, `--launch`, `--json`, validación estricta de nombre y argumentos tras `--` sin shell).
  - Actualizar los 4 `SKILL.md` correspondientes, eliminar los `.js` originales y regenerar las copias espejo en `aecb-cc/packs/extras/skills/` mediante `sync_harness.py`.
- **RF-06 — Limpieza de `doctor_agy.py`, `aecb_notify.py` y suites de test**:
  - Actualizar [`scripts/py/doctor_agy.py`](../../../scripts/py/doctor_agy.py) y `aecb-cc/scripts/py/doctor_claude.py`: `DOC-10` valida únicamente `Python >= 3.12` (`MIN_PYTHON = (3, 12, 0)`, eliminando `MIN_PWSH` y el fallo ambiental en Linux/macOS); `sync_fix` apunta a `scripts/py/aecb_sync.py`; `_INSTALLED_SCRIPTS` incluye solo `.py` (`SCRIPT_EXTENSIONS = (".py",)`).
  - Sustituir el snippet inline de `powershell.exe` en [`scripts/py/aecb_notify.py`](../../../scripts/py/aecb_notify.py) por notificación nativa Windows mediante `ctypes` (Win32 `MessageBoxW` / globo tray o salida stderr/log controlada) con fallback stdlib seguro según `P-03`.
  - Sustituir `scripts/ps1/tests/` y `scripts/sh/tests/` por suites Python puras en `scripts/py/tests/` (`test_aecb_cli.py`, `test_aecb_sync.py`, `test_install.py`, `test_markdown_lint.py`, `test_git_hooks_py.py`, `test_skill_scripts_py.py`) eliminando los skips por ausencia de `pwsh`/`bash`.
- **RF-07 — Resolución sobre `aecb-cc/packs/mods/` y guarda `check_language_purity`**:
  - Resolver el destino de `aecb-cc/packs/mods/` (`register.ts`, `register.test.ts`, `types.d.ts`, `package.json`, `tsconfig.json`) y `scripts/py/mods_check.py` según `P-01` (**resuelta**: retirada completa del paquete TypeScript, de su entrada en `aecb-cc/.claude-plugin/marketplace.json`, del paso TS `mods` en `ci_local.py` y de la capacidad `ts_mods_ui` en `harnesses.json`, preservando en Python los checks administrativos de gobernanza `DOC-18` y las alternativas CLI/statusline).
  - Implementar `check_language_purity(repo_root)` en un módulo dedicado `scripts/py/language_purity.py` (`<= 180` líneas, añadido a `MIRRORED_PY_MODULES`), invocado en `2–3` líneas desde [`scripts/py/workspace_audit.py`](../../../scripts/py/workspace_audit.py) (actualmente en **`798` líneas**, techo Sonar `S104 <= 800`) y desde [`scripts/py/ci_local.py`](../../../scripts/py/ci_local.py), para fallar (`exit 1`) si aparece cualquier archivo ejecutable prohibido (`.ps1`, `.sh`, `.bat`, `.cmd`, `.js`, `.mjs`, `.cjs`, `.ts`) o un hook en `scripts/py/hooks/` sin shebang Python.
- **RF-08 — Sincronización documental y de referencias**:
  - Actualizar `AGENTS.md`, `rules/AGENTS.md`, `README.md`, los READMEs de `aecb-agy/`, `aecb-cc/`, `aecb-llm/`, `aecb-secdev/`, `doc/STATUS.md`, los runbooks en `doc/04-operations/runbooks/` (`MANUAL_ci_local.md`, `MANUAL_aecb_doctor.md`, `MANUAL_local_maintenance.md`, `MANUAL_multitier_deployment.md`, `MANUAL_scripts_and_token_optimization.md`, etc.), `skills/` y `aecb-cc/commands/` para sustituir invocaciones a `install.{ps1,sh}` y `scripts/{ps1,sh}/` por `python install.py` y `python scripts/py/aecb.py`.
  - Mantener `0` enlaces rotos en `map_docs.py` y `0` referencias muertas en `prompt_audit.py`.

## 3. Requisitos no funcionales

- **Rendimiento**:
  - `markdown_lint.py` sobre un fichero Markdown típico: `< 100 ms` en `PostToolUse` (frente a `4–8 s` cuando `npx` descarga o resuelve `markdownlint-cli`).
  - Despacho del lanzador `scripts/py/aecb.py`: `< 80 ms`.
  - Sincronización `scripts/py/aecb_sync.py` (perfil `generic`): `< 2 s`.
- **Seguridad**:
  - Ejecución de subprocesos exclusivamente como listas de argumentos con `shell=False`; prohibición de `os.system`, `eval`, `exec` e `Invoke-Expression`.
  - Preservación de `hook_safety.py`, `hook_manifest_guard.py --staged`, registro de bypass en `security_events.py`, `file_lock.py` + `write_atomic` y permisos `0o755` en hooks instalados en `.git/hooks/`.
  - Validación estricta de rutas (prevención de path traversal) en `install.py`, `aecb_sync.py` y `ledger.py`.
- **Coste**:
  - Presupuesto estricto **`0 $`**: `100 %` Python 3.10+ stdlib pura; `0` dependencias externas obligatorias de PyPI o npm.
- **Calidad**:
  - SonarQube Quality Gate Rating A (`sonar_audit.py`: `S104 <= 800` l. / objetivo `<= 400`, `S3776 <= 15`, `S107 <= 7`, `S1192 = 0`, `S108 = 0`).
  - Cobertura `pytest >= 80 %` en los módulos nuevos y `0` tests omitidos por falta de `pwsh` o `bash`.
  - `sync_harness.py --check` en `IN_SYNC`, `audit_plugin_parity.py` en `PASS`, `map_docs.py` con `0` enlaces rotos y `consumer_refs.py` con `0` apariciones.

## 4. Impacto y retrocompatibilidad

- **Contratos afectados**:
  - Eliminados: `install.ps1`, `install.sh`, `scripts/ps1/*`, `scripts/sh/*`, `package.json`, `aecb-cc/package.json`, `skills/*/scripts/*.js` (y sus espejos en `aecb-cc/packs/extras/skills/`), y `aecb-cc/packs/mods/*` (según `P-01`).
  - Nuevos: `install.py`, `scripts/py/aecb.py`, `scripts/py/stack_profiles.py`, `scripts/py/aecb_sync.py`, `scripts/py/install_git_hooks.py`, `scripts/py/git_flow_helper.py`, `scripts/py/markdown_lint.py`, `pyproject.toml` (opcional, sin deps), y los 4 scripts `.py` portados en `skills/*/scripts/`.
  - Modificados: `scripts/py/hooks/{pre-commit,commit-msg,pre-push}`, `scripts/py/sync_harness.py`, `scripts/py/doctor_agy.py`, `scripts/py/repo_profiles.py`, `scripts/py/hook_post_write.py`, `scripts/py/ci_local.py`, `scripts/py/workspace_audit.py`, `scripts/py/audit_plugin_parity.py`, `scripts/py/aecb_notify.py`, `harnesses.json`, `AGENTS.md`, `rules/AGENTS.md` y documentación `/doc`.
- **¿Rompe algo?**: **`SÍ`** (en la interfaz CLI externa para automatismos o usuarios que invoquen directamente `install.ps1`, `install.sh`, `scripts/ps1/*` o `scripts/sh/*`).
  - **Ruta de transición**: conforme a `P-02` (por defecto corte limpio inmediato), se actualizan en el mismo bloque las plantillas `templates/github-actions/`, los runbooks, los `README.md`, `doctor_core.py` y los mensajes de ayuda para dirigir a `python install.py`, `python scripts/py/aecb.py` y `python scripts/py/aecb_sync.py`. Si se elige mantener shims temporales en `P-02`, deberán delegar únicamente a Python durante un release antes de borrarse.
- **Rollback**:
  - Cada bloque (Bloques 1, 2 y 3) se entrega en su propio PR independiente, reversible atómicamente con `git revert <sha>` en `< 2` minutos.

<!-- aecb-extensions -->

## 5. Criterios de aceptación

- [ ] **CA-01 (Catálogo y sync Python)**: `scripts/py/stack_profiles.py` es la única fuente de perfiles y `scripts/py/aecb_sync.py` instala/verifica `generic`, cada perfil de stack y `all` en un directorio temporal en Linux/macOS/Windows sin leer ningún archivo `.sh` ni `.ps1`.
- [ ] **CA-02 (Instalador y lanzador únicos)**: `python install.py` instala los 4 targets (`aecb-agy`, `aecb-cc`, `aecb-llm`, `aecb-secdev`) preservando `.claude/settings.json` y `REVIEW.md` existentes, y `python scripts/py/aecb.py <comando>` despacha con los mismos códigos de salida que el motor destino (`0`, `1`, `2`).
- [ ] **CA-03 (Git hooks y Git Flow en Python)**: `scripts/py/install_git_hooks.py` instala hooks Python ejecutables en `.git/hooks/` (incluyendo worktrees y `core.hooksPath`) estampando `#!<sys.executable>`, `pre-commit`/`commit-msg`/`pre-push` ejecutan sus guardas reales y `git_flow_helper.py` opera sin `shell=True`.
- [ ] **CA-04 (Linter Markdown stdlib y retirada de Node)**: `scripts/py/markdown_lint.py` detecta y corrige las reglas activas de `.markdownlint.json` respetando bloques de código en `< 100 ms` por fichero; `hook_post_write.py` y `ci_local.py` lo usan sin `npx`; no existen `package.json` ni `aecb-cc/package.json`.
- [ ] **CA-05 (Scripts de skills portados)**: existen los 4 reemplazos Python (`review_with_codex.py`, `check_evidence.py`, `ledger.py`, `open_terminal.py`) con sus tests unitarios, sus `SKILL.md` apuntan a `.py`, no queda ningún `.js` en `skills/` ni en `aecb-cc/packs/extras/skills/`.
- [ ] **CA-06 (`DOC-10` multiplataforma y `0` skips de shell)**: `doctor_agy.py` devuelve `DOC-10 PASS` en Linux sin `pwsh` instalado; `aecb_notify.py` no invoca `powershell.exe`; la suite completa `pytest` pasa con `0` tests omitidos por falta de `pwsh` o `bash`.
- [ ] **CA-07 (Guarda de pureza de lenguaje)**: `workspace_audit.py` (`check_language_purity`) y `ci_local.py` devuelven `exit 1` si detectan un archivo temporal `.ps1`, `.sh`, `.bat`, `.cmd`, `.js`, `.mjs`, `.cjs` (o `.ts` según `P-01`) o un hook Git no-Python, y devuelven `0` sobre el repositorio limpio.
- [ ] **CA-08 (Calidad y paridad transversal)**: `ci_local.py run`, `sonar_audit.py` (Rating A, `0` violaciones), `map_docs.py` (`0` enlaces rotos), `prompt_audit.py --check` (`0` hallazgos `HIGH`), `consumer_refs.py` (`0`), `sync_harness.py --check` (`IN_SYNC`) y `audit_plugin_parity.py` (`PASS`) finalizan con salida `0`.

## 6. Paridad aecb-agy ↔ aecb-cc

| Capacidad | `aecb-agy` | `aecb-cc` | Paridad / Asimetría |
| :--- | :--- | :--- | :--- |
| Instalador raíz | `python install.py aecb-agy` | `python install.py aecb-cc` | **Paridad 100 %** (un solo archivo fuente). |
| Lanzador CLI | `python scripts/py/aecb.py` | `python scripts/py/aecb.py` (espejo en `aecb-cc/scripts/py/`) | **Paridad 100 %** (sin `.ps1`/`.sh`). |
| Catálogo y sincronizador de perfiles | `stack_profiles.py` + `aecb_sync.py` | `stack_profiles.py` + `sync_harness.py` | **Paridad 100 %** (misma fuente declarativa Python). |
| Linter Markdown y hooks Git | `markdown_lint.py` + `hooks/` en Python puro | `markdown_lint.py` + `hooks/` en Python puro (espejado) | **Paridad 100 %** (`< 100 ms`, sin `npx`). |
| Scripts de skills (`skills/*/scripts/`) | `*.py` en `skills/` | `*.py` espejados en `aecb-cc/packs/extras/skills/` | **Paridad 100 %** (sin `.js`). |
| Diagnóstico de intérpretes (`DOC-10`) | Solo `Python >= 3.12` (`doctor_agy.py`) | Solo `Python >= 3.12` (`doctor_claude.py`) | **Paridad 100 %** (elimina fallo `pwsh` en Linux/macOS). |
| Mods TypeScript (`ts_mods_ui`) | No soportado (fallback CLI/statusline) | **Resuelta (`P-01`)**: se retira `aecb-cc/packs/mods/` para pureza 100 % Python (conservando checks admin Python `DOC-18` y alternativas CLI/statusline) | **Paridad 100 %** (sin `.ts` en el repo). |

## 7. Preguntas abiertas

- **P-01 (Frontera de `aecb-cc/packs/mods/` en TypeScript)** — **RESUELTA**: eliminar también `aecb-cc/packs/mods/` (`459` l. TS + `tsconfig.json` + `package.json`), su entrada en `marketplace.json` y `ts_mods_ui` en `harnesses.json`, conservando en Python los checks administrativos de gobernanza (`DOC-18`) y alternativas CLI/statusline.
- **P-02 (Corte limpio vs shims temporales)** — **RESUELTA**: eliminación directa inmediata de `install.{ps1,sh}` y `scripts/{ps1,sh}/*` sin shims legacy (actualizando docs y mensajes en los mismos PRs).
- **P-03 (Notificación Windows en `aecb_notify.py`)** — **RESUELTA**: sustituir la llamada inline a `powershell.exe` WinRT por `ctypes` Win32 / fallback Python stdlib.
- **P-04 (Shebang multiplataforma de `.git/hooks/*`)** — **RESUELTA**: mantener `#!/usr/bin/env python3` en `scripts/py/hooks/*` y que `install_git_hooks.py` estampe `#!<sys.executable>` (ruta POSIX normalizada) al instalar en `.git/hooks/`.
- **P-05 (Estrategia de entrega y orden frente al SDK)** — **RESUELTA**: 3 PRs secuenciales primero (Bloque 1: perfiles/sync/install/CLI → Bloque 2: hooks/git-flow/markdown-lint → Bloque 3: scripts JS/doctor/notify/pureza/docs) antes de iniciar [`REQ_aecb_antigravity_sdk_integration.md`](REQ_aecb_antigravity_sdk_integration.md).

## 8. Referencias

- [`REQ_aecb_antigravity_sdk_integration.md`](REQ_aecb_antigravity_sdk_integration.md)
- [`doc/00-governance/templates/01_TOMA_REQUISITOS_E_IMPACTO.md`](../../00-governance/templates/01_TOMA_REQUISITOS_E_IMPACTO.md)
- [`doc/02-adr/ADR_aecb_0001_two_tier_global_plugin_and_project_scaffolding.md`](../../02-adr/ADR_aecb_0001_two_tier_global_plugin_and_project_scaffolding.md)
- [`doc/02-adr/ADR_aecb_0004_stack_profiles_declared_by_consumer_repo.md`](../../02-adr/ADR_aecb_0004_stack_profiles_declared_by_consumer_repo.md)
- [`doc/02-adr/ADR_aecb_0007_rename_and_harness_registry.md`](../../02-adr/ADR_aecb_0007_rename_and_harness_registry.md)
- [`doc/02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md`](../../02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md)
- [`install.ps1`](../../../install.ps1) | [`install.sh`](../../../install.sh) | [`package.json`](../../../package.json) | [`aecb-cc/package.json`](../../../aecb-cc/package.json)
- [`scripts/sh/aecb-sync.sh`](../../../scripts/sh/aecb-sync.sh) | [`scripts/ps1/aecb-sync.ps1`](../../../scripts/ps1/aecb-sync.ps1)
- [`scripts/py/sync_harness.py`](../../../scripts/py/sync_harness.py) | [`scripts/py/doctor_agy.py`](../../../scripts/py/doctor_agy.py) | [`scripts/py/repo_profiles.py`](../../../scripts/py/repo_profiles.py)
- [`scripts/py/hook_post_write.py`](../../../scripts/py/hook_post_write.py) | [`scripts/py/ci_local.py`](../../../scripts/py/ci_local.py) | [`scripts/py/workspace_audit.py`](../../../scripts/py/workspace_audit.py)
- [`scripts/py/audit_plugin_parity.py`](../../../scripts/py/audit_plugin_parity.py) | [`scripts/py/aecb_notify.py`](../../../scripts/py/aecb_notify.py)
