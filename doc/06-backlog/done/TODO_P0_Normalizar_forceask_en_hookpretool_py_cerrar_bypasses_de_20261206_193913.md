---
title: "**[P0] Normalizar `force_ask` en `hook_pretool.py`, cerrar bypasses de `hook_supply_guard.py` y ampliar matchers AGY**"
status: COMPLETED
completed_at: "2026-12-06 19:39:13"
---

# TODO: **[P0] Normalizar `force_ask` en `hook_pretool.py`, cerrar bypasses de `hook_supply_guard.py` y ampliar matchers AGY**

## 1. Descripción de la Tarea

- **Estado**: COMPLETED
- **Fecha de Finalización**: 2026-12-06 19:39:13

### Detalle Original

  <!-- aecb-task: id=audit-p0-pretool-ask-bypasses epic=auditoria-integral-2026-12-06 issue=215 -->
- **Motivación**: `hook_supply_guard.py:184` y `hook_manifest_guard.py:129` emiten `"ask"` en lugar de `"force_ask"` en `--format agy`; `_git_no_verify` (`git -C ... commit --no-verify`) y `_scannable` (comillas tras `&&`) permiten evadir el guarda; y `aecb-agy/hooks.json` omite matchers de herramientas Antigravity (`write_to_file`, `replace_file_content`, `multi_replace_file_content`, `find_by_name`, `list_dir`).
- **Criterios de aceptación**: Rama sugerida `fix/scripts/pretool-ask-and-bypasses`; `hook_pretool.py` traduce `"ask"` → `"force_ask"` en `FMT_AGY`, `_git_no_verify` y `_scannable` bloquean las variantes con flags/segmentos encadenados, `aecb-agy/hooks.json` cubre todos los matchers y los tests unitarios pasan en `aecb-agy` y su espejo `aecb-cc`.
- **Paridad**: Mismo motor `scripts/py/hook_pretool.py` y guardas espejadas en `aecb-cc/scripts/py/` mediante `sync_harness.py`.
- **Artefactos**: `scripts/py/hook_pretool.py`, `scripts/py/hook_supply_guard.py`, `scripts/py/hook_manifest_guard.py`, `aecb-agy/hooks.json`, `scripts/py/tests/test_hook_pretool.py`, `scripts/py/tests/test_hook_supply_guard.py`.

## 2. Verificación y Criterios de Aceptación

- [x] Tarea implementada y verificada contra criterios de aceptación.

## 4. Metadatos de Integración y Commit

- **Rama / PR**: `fix/scripts/pretool-ask-and-bypasses`
- **Commit SHA**: `36f64e7`
- **Fecha**: `2026-12-06 19:39:13`
- **Gobernanza**: Quality Gate A / markdownlint OK
