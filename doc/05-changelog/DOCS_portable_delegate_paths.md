# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `portable_delegate_paths`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_portable_delegate_paths.md` (Issue `#297`)

---

## 0. Estado actual

Esta entrega elimina la ruta fija a una unidad de disco local en [`AGENTS.md`](../../AGENTS.md), incorpora el fallback portable `AECB_BENCH_DIR` en [`aecb-llm/scripts/py/aecb_llm_only.py`](../../aecb-llm/scripts/py/aecb_llm_only.py) con cobertura unitaria en [`test_aecb_llm_only_headless.py`](../../aecb-llm/scripts/py/tests/test_aecb_llm_only_headless.py), documenta `llm.delegate_script`, `AECB_BENCH_DIR` y el carácter opcional de `AECB_ENV_DIR` en [`MANUAL_aecb_llm.md`](../04-operations/runbooks/MANUAL_aecb_llm.md), y archiva la épica `#237` (ya cerrada en GitHub) desde [`TODO.md`](../06-backlog/TODO.md) hacia `doc/06-backlog/done/` (`100 % Python 3.12+ stdlib`).

## 1. Contexto y objetivos

- **Problema**: Tras mover los proyectos del workspace entre unidades, la referencia absoluta de `gemma_delegate.py` en `AGENTS.md` quedó obsoleta y no existía fallback mediante `AECB_BENCH_DIR` ni guía en `MANUAL_aecb_llm.md` sobre `AECB_ENV_DIR` opcional o la actualización de variables tras mover el directorio de trabajo.
- **Objetivo**: Documentar los cambios portables (`DOC-17`), las nuevas pruebas herméticas y el archivo de `#237` para la Issue `#297`.
- **Alcance**: Plan [`PLAN_portable_delegate_paths.md`](../06-backlog/plans/PLAN_portable_delegate_paths.md), estas notas de versión, [`AGENTS.md`](../../AGENTS.md), [`MANUAL_aecb_llm.md`](../04-operations/runbooks/MANUAL_aecb_llm.md), [`aecb_llm_only.py`](../../aecb-llm/scripts/py/aecb_llm_only.py), sus tests y [`TODO.md`](../06-backlog/TODO.md).
- **Fuera de alcance**: Añadir rutas con letra de unidad o nombres de usuario, cambiar `aecb_config.py` o añadir scripts externos.

## 2. Notas de versión (`#297`)

- **docs**:
  - `AGENTS.md` (línea 15): sustituye la ruta fija a unidad local de `gemma_delegate.py` por `AECB_LLM_DELEGATE_SCRIPT` (clave `llm.delegate_script` en `<AECB_ENV_DIR>/aecb/env.json`, o fallback `$AECB_BENCH_DIR/gemma4/gemma_delegate.py`), sin boosters prescriptivos ni rutas de usuario (`prompt_audit` `0` HIGH, `consumer_refs` `0`).
  - `doc/04-operations/runbooks/MANUAL_aecb_llm.md`: añade `llm.delegate_script` (`solo entorno` / `AECB_LLM_DELEGATE_SCRIPT`) y el fallback `AECB_BENCH_DIR` en la tabla de configuración de la sección 3; explica que `AECB_ENV_DIR` es opcional (`DOC-16` en `SKIP` y `DOC-17` omite entorno cuando falta, `WARN` si apunta a una carpeta movida); incluye comandos genéricos PowerShell y POSIX con placeholders `<WORKSPACE_ROOT>` y `<ENV_DIR>`, y los pasos para dejar `DOC-16` en `PASS` con `gemma4:12b`.
  - `doc/06-backlog/TODO.md` y `doc/06-backlog/done/`: cierra la cabecera de la épica `SECURITY.md` (`DOC-21`), marca `[x]` `#237` (cerrada en GitHub el `2026-12-20T14:31:21Z`) y la archiva mediante `archive_todo.py` respetando `markdownlint`.
- **feat (`aecb-llm`)**:
  - `aecb-llm/scripts/py/aecb_llm_only.py`: añade `BENCH_DIR_ENV = "AECB_BENCH_DIR"` y amplía `resolve_delegate_script()` con fallback a `Path(env["AECB_BENCH_DIR"]) / "gemma4" / "gemma_delegate.py"` cuando `llm.delegate_script` está vacío (precedencia `llm.delegate_script` > `AECB_BENCH_DIR` > `""`, usando `environ if environ is not None else os.environ`).
  - `aecb-llm/scripts/py/tests/test_aecb_llm_only_headless.py`: pruebas de precedencia de `llm.delegate_script`, fallback a `AECB_BENCH_DIR`, retorno vacío sin variables y regresión de `AGENTS.md` sin rutas absolutas de workspace.
- **Retrocompatibilidad**: `100 % retrocompatible` (`llm.delegate_script` y `AECB_LLM_DELEGATE_SCRIPT` siguen teniendo máxima precedencia; sin variables configuradas devuelve cadena vacía como antes).

## 3. Espina documental

- [x] Sin ADR nuevo: mejora de portabilidad alineada con `DOC-17` y [ADR-0008](../02-adr/ADR_aecb_0008_aecb_llm_connector.md).
- [x] Runbook `MANUAL_aecb_llm.md` y `AGENTS.md` actualizados.
- [x] Diagrama Mermaid incluido en `PLAN_portable_delegate_paths.md`.
- [x] `TODO.md` y archivo de `#237` en `doc/06-backlog/done/` actualizados con `archive_todo.py`.
- [x] Postmortem no requerido (rama `docs/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: ningún documento cita rutas absolutas con letra de unidad ni nombres de usuario (`consumer_refs.py` `0`, `map_docs.py` `0` rotos).

## 5. Paridad aecb-agy ↔ aecb-cc

Tanto `AGENTS.md` como `MANUAL_aecb_llm.md` y el addon compartido `aecb-llm` aplican por igual a `aecb-agy` y `aecb-cc`. La paridad se verifica con `sync_harness.py --check --repo-root .` (`[IN_SYNC]`) y `audit_plugin_parity.py` (`[PASS]`).

## 6. Preguntas abiertas

- **P-01**: Sin preguntas abiertas para `#297`.

## 7. Referencias

- [`PLAN_portable_delegate_paths.md`](../06-backlog/plans/PLAN_portable_delegate_paths.md)
- [`MANUAL_aecb_llm.md`](../04-operations/runbooks/MANUAL_aecb_llm.md)
- [`AGENTS.md`](../../AGENTS.md)
- [`aecb_llm_only.py`](../../aecb-llm/scripts/py/aecb_llm_only.py)
- Issue `#297` e Issue `#237` (`CLOSED`)
