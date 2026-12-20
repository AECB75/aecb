# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `portable_delegate_paths`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_portable_delegate_paths.md` (Issue `#297`)

---

## 0. Estado actual

Se parte de un repositorio **100 % Python 3.12+ stdlib** (`0` dependencias externas, `0` archivos `.ps1`/`.sh`/`.js`/`.ts`):

- [`AGENTS.md`](../../../AGENTS.md) (línea 15) contenía una ruta absoluta fija a una unidad local para `gemma_delegate.py`, que deja de funcionar al mover el workspace de directorio o de unidad.
- [`aecb-llm/scripts/py/aecb_llm_only.py`](../../../aecb-llm/scripts/py/aecb_llm_only.py) resuelve `llm.delegate_script` (`AECB_LLM_DELEGATE_SCRIPT` o `<AECB_ENV_DIR>/aecb/env.json`) sin fallback a `AECB_BENCH_DIR`.
- [`doc/04-operations/runbooks/MANUAL_aecb_llm.md`](../../04-operations/runbooks/MANUAL_aecb_llm.md) no lista `llm.delegate_script` ni `AECB_BENCH_DIR` en la tabla de la sección 3, ni documenta el carácter opcional de `AECB_ENV_DIR` y los pasos genéricos tras mover el workspace.
- [`doc/06-backlog/TODO.md`](../TODO.md) conserva pendiente la entrada de la issue `#237`, ya cerrada (`CLOSED`) en GitHub el `2026-12-20T14:31:21Z`.

## 1. Contexto y objetivos

- **Problema**: Tras reubicar los proyectos de workspace entre unidades de disco, la ruta fija de `gemma_delegate.py` en `AGENTS.md` queda obsoleta y no hay fallback portable mediante `AECB_BENCH_DIR`. Además, `AECB_ENV_DIR` puede no estar definida o apuntar a una carpeta movida, generando dudas sobre `DOC-16` y `DOC-17`.
- **Objetivo**: Eliminar cualquier ruta fijada a una unidad de disco local en `AGENTS.md`, añadir el fallback portable `AECB_BENCH_DIR` en `resolve_delegate_script()`, documentar `llm.delegate_script` y `AECB_ENV_DIR` en `MANUAL_aecb_llm.md`, y archivar `#237` en `TODO.md`.
- **Alcance**: `AGENTS.md`, `aecb-llm/scripts/py/aecb_llm_only.py`, `aecb-llm/scripts/py/tests/test_aecb_llm_only_headless.py`, `doc/04-operations/runbooks/MANUAL_aecb_llm.md`, `doc/06-backlog/TODO.md`, archivo en `doc/06-backlog/done/` y estos artefactos de ciclo de vida.
- **Fuera de alcance**: Introducir rutas con letra de unidad o nombres de usuario (`DOC-17`, `consumer_refs` `0`), modificar `scripts/py/aecb_config.py`, añadir scripts de shell o editar espejos manualmente.

## 2. Diseño

```mermaid
flowchart LR
    CFG["llm.delegate_script (AECB_LLM_DELEGATE_SCRIPT / env.json)"] --> RES["resolve_delegate_script()"]
    BENCH["$AECB_BENCH_DIR/gemma4/gemma_delegate.py"] --> RES
    EMPTY["'' (sin configurar)"] --> RES
    RES --> LOG[".agents/llm-calls/*.json"]
    AGENTS["AGENTS.md (sin rutas con letra de unidad)"] --> DOCS["MANUAL_aecb_llm.md (Sección 3)"]
```

- **CA-01 (`AGENTS.md`)**: Sustituir la ruta fija a unidad local de la línea 15 por la referencia a `AECB_LLM_DELEGATE_SCRIPT` (clave `llm.delegate_script` en `<AECB_ENV_DIR>/aecb/env.json`, o fallback `$AECB_BENCH_DIR/gemma4/gemma_delegate.py`), sin boosters prescriptivos (`prompt_audit` `0` HIGH) y sin rutas absolutas locales.
- **CA-02 (`aecb-llm/scripts/py/aecb_llm_only.py`)**: Definir `BENCH_DIR_ENV = "AECB_BENCH_DIR"` y ampliar `resolve_delegate_script(start, environ)` con precedencia `llm.delegate_script` > `Path(env[BENCH_DIR_ENV]) / "gemma4" / "gemma_delegate.py"` > `""`, usando `environ if environ is not None else os.environ` para aislar pruebas herméticas cuando se pasa `environ={}`.
- **CA-03 (`test_aecb_llm_only_headless.py`)**: Verificar (a) precedencia de `llm.delegate_script` (variable y `env.json`) sobre `AECB_BENCH_DIR`, (b) fallback a `AECB_BENCH_DIR/gemma4/gemma_delegate.py` cuando `llm.delegate_script` está vacío o ausente, (c) cadena vacía cuando ninguno está definido, y (d) ausencia de rutas con letra de unidad seguidas de `Workspace` en `AGENTS.md`.
- **CA-04 (`MANUAL_aecb_llm.md`)**: Añadir `llm.delegate_script` (`solo entorno` / `AECB_LLM_DELEGATE_SCRIPT`) y el fallback `AECB_BENCH_DIR` a la tabla de la sección 3; documentar que `AECB_ENV_DIR` es opcional (`DOC-16` en `SKIP` y `DOC-17` omite entorno cuando falta; `WARN` si apunta a una carpeta movida), incluir comandos genéricos en PowerShell y POSIX con placeholders `<WORKSPACE_ROOT>` y `<ENV_DIR>`, e indicar cómo dejar `DOC-16` en `PASS` con `gemma4:12b`.
- **CA-05 (`TODO.md` y archivo `#237`)**: Marcar `[x]` `#237`, cerrar la cabecera de su épica (`cerrada 2026-12-20`), ejecutar `archive_todo.py` y corregir cualquier aviso `MD007` en el fichero archivado de `doc/06-backlog/done/`.

## 3. Pasos (TDD)

- [x] **RED**: Inspeccionar la ruta obsoleta en `AGENTS.md`, la ausencia de fallback en `resolve_delegate_script()`, las omisiones en `MANUAL_aecb_llm.md` y la entrada abierta `#237` en `TODO.md`.
- [x] **GREEN**: Actualizar `AGENTS.md`, `aecb-llm/scripts/py/aecb_llm_only.py`, `aecb-llm/scripts/py/tests/test_aecb_llm_only_headless.py`, `doc/04-operations/runbooks/MANUAL_aecb_llm.md` y `doc/06-backlog/TODO.md`.
- [x] **REFACTOR**: Ejecutar `archive_todo.py` para archivar `#237`, sanear `MD007` si aplica y ejecutar `sync_harness.py --repo-root .`.
- [x] **VERIFY**: Ejecutar `pytest`, `language_purity.py`, `markdown_lint.py`, `sonar_audit.py`, `prompt_audit.py`, `harness_audit.py`, `map_docs.py`, `consumer_refs.py`, `doc_templates.py`, `sync_harness.py --check`, `audit_plugin_parity.py` y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Elimina rutas absolutas frágiles y reutiliza `aecb_config` y `pathlib.Path` 100 % stdlib | `F-01` |
| **Debilidades** | Requiere definir `AECB_LLM_DELEGATE_SCRIPT`, `AECB_BENCH_DIR` o `AECB_ENV_DIR` en cada máquina si se usa el delegado externo | `D-01` |
| **Oportunidades** | Mejora la portabilidad entre Windows, Linux y macOS y alinea `DOC-16`/`DOC-17` con la configuración real | `O-01` |
| **Amenazas** | Posibles reapariciones de rutas locales en `AGENTS.md`; mitigado con test automático de regresión | `A-01` |

- **Veredicto**: `GO`

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Usar `AECB_LLM_DELEGATE_SCRIPT` con fallback a `AECB_BENCH_DIR` | Cambiar la ruta fija a otra unidad de disco | Requiere variable de entorno en la máquina | Cero acoplamiento a letras de unidad y portabilidad total (`DOC-17`) |
| Usar `environ if environ is not None else os.environ` | Usar `environ or os.environ` | Una línea adicional | Evita fugas desde `os.environ` cuando un test pasa `environ={}` |
| Validar `AGENTS.md` mediante regex `[A-Za-z]:[\\/]+Workspace` | Comparar contra una cadena literal con letra de unidad | Ninguno | Cubre cualquier unidad y evita literales locales incluso en tests |

## 6. Riesgos y rollback

- **Riesgo**: Una instalación que dependía de la ruta fija en `AGENTS.md` sin configurar `AECB_LLM_DELEGATE_SCRIPT` ni `AECB_BENCH_DIR` recibirá cadena vacía en `delegate_script`. **Mitigación**: Documentación explícita en `MANUAL_aecb_llm.md` con comandos PowerShell y POSIX y degradación segura sin fallar.
- **Rollback**: `git revert <sha-del-squash>` y `python3 scripts/py/sync_harness.py --repo-root .`.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [x] **CA-01**: `AGENTS.md` sin rutas absolutas de unidad local ni boosters prescriptivos (`prompt_audit` `0` HIGH).
- [x] **CA-02**: `resolve_delegate_script()` respeta `llm.delegate_script` > `AECB_BENCH_DIR/gemma4/gemma_delegate.py` > `""`.
- [x] **CA-03**: Tests herméticos en `test_aecb_llm_only_headless.py` cubriendo precedencia, fallback, vacío y `AGENTS.md`.
- [x] **CA-04**: `MANUAL_aecb_llm.md` documenta `llm.delegate_script`, `AECB_BENCH_DIR`, `AECB_ENV_DIR` opcional, comandos tras mover workspace y `DOC-16 PASS` con `gemma4:12b`.
- [x] **CA-05**: `#237` marcada `[x]`, épica cerrada y archivada en `doc/06-backlog/done/`, con todos los gates en verde.

## 8. Paridad aecb-agy ↔ aecb-cc

`AGENTS.md` y `doc/04-operations/runbooks/MANUAL_aecb_llm.md` gobiernan ambos harnesses por igual; `aecb_llm_only.py` pertenece al addon compartido `aecb-llm` consumido desde `aecb-agy` y `aecb-cc` con un único servidor MCP y contrato idéntico. Se ejecuta `sync_harness.py --repo-root .` y `audit_plugin_parity.py` para confirmar paridad completa.

## 9. Preguntas abiertas

- **P-01**: Sin preguntas abiertas bloqueantes para `#297`.

## 10. Referencias

- [`DOCS_portable_delegate_paths.md`](../../05-changelog/DOCS_portable_delegate_paths.md)
- [`MANUAL_aecb_llm.md`](../../04-operations/runbooks/MANUAL_aecb_llm.md)
- [`AGENTS.md`](../../../AGENTS.md)
- [`aecb_llm_only.py`](../../../aecb-llm/scripts/py/aecb_llm_only.py)
- Issue `#297` e Issue `#237` (`CLOSED`)
