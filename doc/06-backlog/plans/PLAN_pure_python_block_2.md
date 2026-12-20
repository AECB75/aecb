# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `refactor/aecb/pure-python-block-2`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `LISTO PARA EJECUCIÓN`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_pure_python_block_2.md` (requisitos en `REQ_aecb_pure_python_engine.md`)

---

## 0. Estado actual

Tras el Bloque 1 (`#268`), los scripts residuales de Bloque 2 siguen repartidos entre PowerShell (`scripts/ps1/{lint-markdown,install-git-hooks,git-flow-helper}.ps1`), Bash/POSIX `sh` (`scripts/sh/{lint-markdown,install-git-hooks,git-flow-helper}.sh`), los 3 hooks Git en `/bin/sh` (`scripts/py/hooks/*`) y los manifiestos Node (`package.json`, `aecb-cc/package.json`) que delegan en `pwsh` o `npx markdownlint-cli`.

Se reutilizan `scripts/py/aecb_config.py`, `scripts/py/hook_manifest_guard.py`, `scripts/py/security_events.py`, `scripts/py/format_commit.py`, `scripts/py/ci_local.py` y `scripts/py/aecb.py` sin añadir dependencias externas.

## 1. Contexto y objetivos

- **Problema**: Cumplir `RF-03`, `RF-04`, `CA-03` y `CA-04` de [`REQ_aecb_pure_python_engine.md`](REQ_aecb_pure_python_engine.md), eliminando `npx markdownlint-cli`, `package.json` y todos los wrappers `.ps1`/`.sh` restantes.
- **Objetivo**: Entregar un linter Markdown nativo stdlib (`markdown_lint.py`), un instalador y hooks Git 100 % Python 3 y `git_flow_helper.py` sin `shell=True`.
- **Alcance**: `scripts/py/markdown_lint.py`, `scripts/py/install_git_hooks.py`, `scripts/py/hooks/{pre-commit,commit-msg,pre-push}`, `scripts/py/git_flow_helper.py`, integración *in-process* en `hook_post_write.py`/`ci_local.py`/`pre-commit`, retirada de `scripts/ps1/`, `scripts/sh/`, `package.json` y `aecb-cc/package.json`, actualización de `audit_plugin_parity.py`, `doctor_core.py`, `sync_harness.py`, `templates/github-actions/ci-quality-gate.yml`, enlaces rotos y tests.
- **Fuera de alcance**: Portado de los 4 `.js` de `skills/`, retirada de `aecb-cc/packs/mods/` TS, `DOC-10` sin `pwsh`, `aecb_notify.py`, `language_purity.py` y limpieza documental exhaustiva (Bloque 3, `#270`).

## 2. Diseño

```mermaid
flowchart LR
    PostWrite["hook_post_write.py"] --> Lint["markdown_lint.py (stdlib)"]
    CiLocal["ci_local.py"] --> Lint
    PreCommit["hooks/pre-commit (Python 3)"] --> Lint
    PreCommit --> Guard["hook_manifest_guard.py"]
    PreCommit --> SecEv["security_events.py"]
    CommitMsg["hooks/commit-msg (Python 3)"] --> Fmt["format_commit.py"]
    PrePush["hooks/pre-push (Python 3)"] --> CiLocal
    Installer["install_git_hooks.py"] --> PreCommit
    Installer --> CommitMsg
    Installer --> PrePush
    GitFlow["git_flow_helper.py"] --> Config["aecb_config.py"]
    GitFlow --> Aecb["aecb.py"]
```

- **Patrones**: Integración *in-process* del linter en `hook_post_write.py` y `pre-commit` (`< 10 ms/fichero` frente a `4–8 s` de `npx`), estampado `#!<sys.executable>` al instalar hooks (`P-04`), resolución efectiva con `git rev-parse --git-path hooks` (worktrees y `core.hooksPath`) y subprocesos en lista con `shell=False`.
- **Tipado e inmutabilidad**: `@dataclass(frozen=True)` para `LintIssue`, `LineState` y `ListFrame`, `from __future__ import annotations` y `encoding="utf-8"` explícito.

## 3. Pasos (TDD)

- [x] **RED**: definir pruebas unitarias e integración en `test_markdown_lint.py`, `test_git_hooks_py.py`, `test_git_flow_helper.py` y actualizar `test_git_hooks.py`, `test_git_flow_deploy.py`, `test_ci_local.py`, `test_sync_harness.py`, `test_sonar_audit.py` y `test_hook_manifest_guard.py`.
- [x] **GREEN**: implementar `markdown_lint.py`, `install_git_hooks.py`, los 3 hooks Python 3 y `git_flow_helper.py`, integrar en `hook_post_write.py` y `ci_local.py`, y retirar `scripts/ps1/`, `scripts/sh/`, `package.json` y `aecb-cc/package.json`.
- [x] **REFACTOR**: modularizar `_ListTracker`, `_check_list_step` y `_fix_list_step` en `markdown_lint.py` para cumplir SonarQube Rating A (`S3776 <= 15`, `S1192 = 0`, `S108 = 0`, `S107 <= 7`).
- [x] **VERIFY**: `pytest`, `markdown_lint.py --check`, `sonar_audit.py`, `map_docs.py`, `consumer_refs.py`, `doc_templates.py`, `sync_harness.py --check`, `audit_plugin_parity.py`, `harness_audit.py --check` y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Elimina la dependencia de Node/`npx`, `pwsh` y `bash` en hooks, CI local y linting | `F-01` |
| **Debilidades** | Corte limpio sobre rutas `scripts/ps1/*`, `scripts/sh/*` y `package.json` (`P-02`) | `D-01` |
| **Oportunidades** | Linting *in-process* en milisegundos y `0` tests omitidos por falta de `pwsh`/`bash` | `O-01` |
| **Amenazas** | Falsos positivos en reglas Markdown; mitigado validando `--check` sobre todo el repo | `A-01` |

- **Veredicto**: `GO`.

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Linter nativo `markdown_lint.py` en stdlib | Mantener `npx markdownlint-cli` o `markdownlint` global | `0` deps npm, ~`5 ms/fichero` | Mantener subconjunto de reglas activas |
| Hooks Python 3 + estampado `#!<sys.executable>` (`P-04`) | Hooks `/bin/sh` con resolución dinámica de `python` | Funciona en worktrees y `core.hooksPath` | Reinstalar si cambia el virtualenv |
| Retirada de `package.json` y `aecb-cc/package.json` | Mantener manifiestos Node vacíos | `-2` manifiestos redundantes | Actualizar `audit_plugin_parity.py` y docs |

## 6. Riesgos y rollback

- **Riesgo**: Reglas Markdown con casos borde (listas anidadas bajo listas ordenadas, comentarios HTML antes de listas/bloques de código, cabeceras dentro de ítems ordenados). **Mitigación**: soporte explícito en `_ListTracker`, `_meaningful_blank` y tests unitarios dedicados.
- **Rollback**: `git revert <sha-del-squash>` restaura atómicamente `scripts/ps1/`, `scripts/sh/`, `package.json`, `aecb-cc/package.json` y los consumidores previos.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [x] **CA-03**: `install_git_hooks.py` instala hooks Python ejecutables en la ruta efectiva de Git (incluyendo worktrees y `core.hooksPath`) estampando `#!<sys.executable>`; `pre-commit`/`commit-msg`/`pre-push` ejecutan sus guardas reales y `git_flow_helper.py` opera sin `shell=True`.
- [x] **CA-04**: `markdown_lint.py` valida y corrige las reglas activas de `.markdownlint.json` respetando bloques de código en `< 100 ms` por fichero; `hook_post_write.py` y `ci_local.py` lo usan sin `npx`; no existen `package.json` ni `aecb-cc/package.json`.

## 8. Paridad antigravity ↔ claude

`markdown_lint.py`, `install_git_hooks.py` y `git_flow_helper.py` se añaden a `MIRRORED_PY_MODULES` en `scripts/py/sync_harness.py` y se espejan automáticamente en `aecb-cc/scripts/py/`.

## 9. Preguntas abiertas

- **P-01**: Sin preguntas bloqueantes en Bloque 2; las decisiones `P-01`–`P-05` están resueltas en [`REQ_aecb_pure_python_engine.md`](REQ_aecb_pure_python_engine.md). Por defecto: `corte limpio`.

## 10. Referencias

- [`REQ_aecb_pure_python_engine.md`](REQ_aecb_pure_python_engine.md)
- [`DOCS_pure_python_block_2.md`](../../05-changelog/DOCS_pure_python_block_2.md)
- Issue `#269`
