# Postmortem 5W: fix/scripts/hook-post-write-npx-fallback

> **ID de Tarea**: `fix/scripts/hook-post-write-npx-fallback`
> **Fecha**: `2026-12-03T21:55:14Z` | **Autor/Rol**: `mantenedor`
> **Estado**: `REVISADO`
> **Ubicación en el repo**: `doc/05-post-mortems/PM_fix_scripts_hook_post_write_npx_fallback_20261203_215514.md`

Sin culpables: el objetivo es reforzar sistemas, guardrails y procesos.

---

## 0. Estado actual

- **Entorno afectado**: `LOCAL / DEV` (Windows 11 y entornos sin `markdownlint` global en `PATH`)
- **Severidad**: `SEV-2`
- **Cambios (git diff `#183`, commit `4286c65`)**:
  - `scripts/py/hook_post_write.py` y su espejo en el harness de Claude Code (`aecb-cc/scripts/py/hook_post_write.py`): nueva función `resolve_linter_cmd(start)` con prioridad global → `node_modules/.bin` → `npx --yes markdownlint-cli`.
  - `scripts/py/tests/test_sync_harness.py`: test de regresión `test_post_write_resolve_linter_cmd_fallbacks` cubriendo los 4 casos de resolución.

## 1. Contexto y objetivos

- **Problema**: En equipos Windows donde `markdownlint` no estaba instalado de forma global en `PATH`, `scripts/py/hook_post_write.py` llamaba únicamente a `shutil.which("markdownlint")` y salía silenciosamente sin formatear los ficheros `.md` recién escritos o editados.
- **Objetivo**: Garantizar que el hook `PostToolUse` de linting Markdown resuelva `markdownlint` global, local en `node_modules/.bin` o mediante `npx --yes markdownlint-cli`, manteniendo el modo *fail-open* y la paridad entre harnesses.
- **Alcance**: `scripts/py/hook_post_write.py`, espejo de Claude Code (`aecb-cc/scripts/py/hook_post_write.py`) y `scripts/py/tests/test_sync_harness.py`.
- **Fuera de alcance**: Instalación automática de Node.js/npm (si tampoco existe `npx`, el hook sigue siendo no bloqueante).

## 2. Las 5W

- **Who**: Hook compartido `scripts/py/hook_post_write.py` (invocado en `PostToolUse` por `aecb-agy` y `aecb-cc`) y desarrolladores/agentes que editan documentación Markdown en entornos sin `markdownlint` global.
- **What**: Al guardar o editar `.md`, el hook no ejecutaba `--fix`, acumulando infracciones de `.markdownlint.json` que solo afloraban más tarde en `ci_local.py` o `pre-push`.
- **When**: Detectado y corregido el `2026-12-03` (resuelto en commit `4286c65`, `2026-12-03T21:55:34Z` / `22:55:34+01:00`, PR `#183`).
- **Where**: Función `lint_markdown()` en `scripts/py/hook_post_write.py`.
- **Why / How**: `lint_markdown()` solo consultaba `shutil.which("markdownlint")` sin explorar `node_modules/.bin` ascendente ni recurrir a `npx --yes markdownlint-cli`.

## 3. Causa raíz (5 porqués)

1. ¿Por qué falló? -> El hook `PostToolUse` no autoformateó los `.md` editados en Windows.
2. ¿Por qué ocurrió esa condición? -> `shutil.which("markdownlint")` devolvió `None` al no estar instalado globalmente.
3. ¿Por qué no lo detectaron los tests? -> `test_post_write_lint_cli_never_fails` solo verificaba que el CLI devolviera `exit 0`, no cómo resolvía el binario cuando faltaba la instalación global.
4. ¿Por qué no había un guardrail? -> Faltaba una función dedicada y testeable (`resolve_linter_cmd`) con orden de precedencia explícito.
5. ¿Por qué el diseño permitió que se propagara? -> El comportamiento *fail-open* ocultaba la ausencia del binario global en entornos donde `markdownlint-cli` solo estaba disponible vía `node_modules/.bin` o `npx`.

## 4. Acciones

| Tipo | Acción | Responsable | Prioridad | Estado |
| :--- | :--- | :--- | :--- | :--- |
| Mitigación | Añadir `resolve_linter_cmd` con fallback local y `npx` en `hook_post_write.py` y espejo (`#183`, `4286c65`) | `mantenedor` | P0 | Resuelto |
| Prevención | Test unitario `test_post_write_resolve_linter_cmd_fallbacks` en `test_sync_harness.py` | `mantenedor` | P1 | Resuelto |

## 5. Criterios de aceptación

- [x] **CA-01**: `test_post_write_resolve_linter_cmd_fallbacks` valida la precedencia global > local `node_modules/.bin` > `npx --yes markdownlint-cli` > `None`.
- [x] **CA-02**: `sync_harness.py --check` confirma que el espejo de Claude Code está sincronizado con `scripts/py/hook_post_write.py`.

## 6. Paridad antigravity ↔ claude

Resuelto en ambos harnesses en el mismo commit `4286c65` (`scripts/py/hook_post_write.py` y su espejo en Claude Code, hoy `aecb-cc/scripts/py/hook_post_write.py`).

## 7. Preguntas abiertas

- **P-01**: ¿Aplicar el mismo fallback `npx --yes markdownlint-cli` en `ci_local.py`? **Resuelta**: sí, implementado posteriormente en PR `#229` (`f60f57e`).

## 8. Referencias

- Commit `4286c65` (`#183`)
- [`scripts/py/hook_post_write.py`](../../scripts/py/hook_post_write.py)
- [`scripts/py/tests/test_sync_harness.py`](../../scripts/py/tests/test_sync_harness.py)
