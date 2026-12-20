# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `refactor/aecb/pure-python-block-1`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `LISTO PARA EJECUCIÓN`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_pure_python_block_1.md` (requisitos en `REQ_aecb_pure_python_engine.md`)

---

## 0. Estado actual

En `main` conviven instaladores raíz duplicados (`install.ps1`, `install.sh`), sincronizadores duplicados (`scripts/ps1/aecb-sync.ps1`, `scripts/sh/aecb-sync.sh`) y lanzadores duplicados (`scripts/ps1/aecb.ps1`, `scripts/sh/aecb.sh`). Además, `scripts/py/sync_harness.py`, `scripts/py/doctor_agy.py` y `scripts/py/repo_profiles.py` parsean por regex `scripts/sh/aecb-sync.sh` para descubrir sus propios perfiles de stack.

Se reutilizan `scripts/py/install_manifest.py`, `scripts/py/repo_profiles.py`, `scripts/py/stack_detect.py`, `scripts/py/aecb_config.py` y `scripts/py/harness_registry.py` sin añadir dependencias externas.

## 1. Contexto y objetivos

- **Problema**: Cumplir `RF-01`, `RF-02`, `CA-01` y `CA-02` de [`REQ_aecb_pure_python_engine.md`](REQ_aecb_pure_python_engine.md), eliminando la duplicación `.ps1`/`.sh` y el acoplamiento regex a Bash.
- **Objetivo**: Introducir el contrato Python 3.12 (`.python-version`, `pyproject.toml` sin deps) y reemplazar instalador, sincronizador, catálogo de perfiles y lanzador CLI por módulos 100 % Python stdlib.
- **Alcance**: `.python-version`, `pyproject.toml`, `scripts/py/stack_profiles.py`, `scripts/py/aecb_sync.py`, `scripts/py/aecb.py`, `install.py`, refactorización de `sync_harness.py`/`doctor_agy.py`/`repo_profiles.py`/`stack_detect.py`, retirada de los 6 ficheros `.ps1`/`.sh` reemplazados, actualización de tests y sincronización de espejos.
- **Fuera de alcance**: Git hooks, `git_flow_helper.py`, `markdown_lint.py` y retirada de `package.json` (Bloque 2, `#269`); portado de `.js`, `packs/mods/` TS, `DOC-10` sin `pwsh`, `aecb_notify.py` y `language_purity.py` (Bloque 3, `#270`).

## 2. Diseño

```mermaid
flowchart LR
    CLI["install.py / aecb.py"] --> Sync["aecb_sync.py"]
    Sync --> Profiles["stack_profiles.py"]
    Sync --> Manifest["install_manifest.py"]
    Sync --> Config["aecb_config.py"]
    Sync --> RepoProfiles["repo_profiles.py"]
    RepoProfiles --> Profiles
    Doctor["doctor_agy.py"] --> Profiles
    Mirror["sync_harness.py"] --> Profiles
    RepoProfiles --> Detect["stack_detect.py"]
```

- **Patrones**: Fuente declarativa única (`stack_profiles.py`), staging temporal + aplicación atómica vía `install_manifest.py`, subprocesos en lista con `shell=False` y propagación literal de códigos de salida.
- **Tipado e inmutabilidad**: `@dataclass(frozen=True)` para `ProfileSpec`, `Tuple[str, ...]` inmutables, `from __future__ import annotations` y `encoding="utf-8"` explícito.

## 3. Pasos (TDD)

- [x] **RED**: definir pruebas de `stack_profiles.py`, `aecb_sync.py`, `install.py` y `aecb.py`, más la actualización de tests dependientes de `.sh`/`.ps1`.
- [x] **GREEN**: implementar los 4 módulos Python (`<= 400` líneas), `.python-version` y `pyproject.toml`, refactorizar consumidores y retirar los 6 scripts legacy.
- [x] **REFACTOR**: validar complejidad cognitiva `<= 15`, cero literales repetidos (`S1192 = 0`), cero bloques vacíos (`S108 = 0`) y `<= 7` parámetros (`S107 <= 7`).
- [x] **VERIFY**: `pytest`, `sonar_audit.py`, `map_docs.py`, `consumer_refs.py`, `doc_templates.py`, `sync_harness.py --check`, `audit_plugin_parity.py`, `harness_audit.py --check`, `markdownlint-cli` y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Fuente única en Python stdlib con paridad 1-a-1 entre SO y sin parseo regex de Bash | `F-01` |
| **Debilidades** | Ruptura intencionada de CLI para invocaciones directas a `install.{ps1,sh}` y `aecb-sync.*` (`P-02`) | `D-01` |
| **Oportunidades** | Desbloquea los Bloques 2 y 3 del motor 100 % Python y el adaptador SDK opcional | `O-01` |
| **Amenazas** | Enlaces rotos o tests acoplados a scripts borrados; mitigado con barrido grep y `map_docs.py` | `A-01` |

- **Veredicto**: `GO`.

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Catálogo en `stack_profiles.py` como `Dict[str, ProfileSpec]` | Parsear regex de `.sh` o añadir YAML externo | `0` dependencias, `< 1 ms` carga | Sincronizar `MIRRORED_PY_MODULES` |
| Corte limpio inmediato (`P-02`) | Shims temporales `.ps1`/`.sh` | `6` ficheros eliminados | Actualización inmediata de callers y tests |
| `pyproject.toml` mínimo con `dependencies = []` | Empaquetado complejo con extras | Entrypoint `aecb` opcional | Mantener versión alineada con `plugin.json` |

## 6. Riesgos y rollback

- **Riesgo**: Tests o scripts residuales de Bloque 2 que invoquen `aecb.sh`/`aecb.ps1` (`git-flow-helper.{sh,ps1}`). **Mitigación**: actualizar esas delegaciones mínimas para invocar `scripts/py/aecb.py` con `python3`/`python`.
- **Rollback**: `git revert <sha-del-squash>` restaura atómicamente los 6 scripts y consumidores.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [x] **CA-01**: `stack_profiles.py` es la única fuente de perfiles y `aecb_sync.py` instala/verifica `generic`, cada perfil de stack y `all` en un directorio temporal sin leer ningún `.sh` ni `.ps1`.
- [x] **CA-02**: `install.py` instala `aecb-agy`, `aecb-cc`, `aecb-llm` y `aecb-secdev` preservando `.claude/settings.json` y `REVIEW.md` existentes, y `aecb.py <comando>` propaga exit codes exactos (`0`, `1`, `2`).

## 8. Paridad antigravity ↔ claude

`stack_profiles.py`, `aecb_sync.py` y `aecb.py` se añaden a `MIRRORED_PY_MODULES` en `scripts/py/sync_harness.py` y se espejan automáticamente en `aecb-cc/scripts/py/`. `install.py` y `pyproject.toml` viven en la raíz y sirven a ambos harnesses por igual.

## 9. Preguntas abiertas

- **P-01**: Sin preguntas bloqueantes en Bloque 1; las decisiones `P-01`–`P-05` ya están resueltas en [`REQ_aecb_pure_python_engine.md`](REQ_aecb_pure_python_engine.md). Por defecto: `corte limpio`.

## 10. Referencias

- [`REQ_aecb_pure_python_engine.md`](REQ_aecb_pure_python_engine.md)
- [`DOCS_pure_python_block_1.md`](../../05-changelog/DOCS_pure_python_block_1.md)
- Issue `#268`
