# Postmortem 5W: fix/aecb/sync-repo-default-install

> **ID de Tarea**: `fix/aecb/sync-repo-default-install`
> **Fecha**: `2026-12-03T21:54:15Z` | **Autor/Rol**: `mantenedor`
> **Estado**: `REVISADO`
> **Ubicación en el repo**: `doc/05-post-mortems/PM_fix_aecb_sync_repo_default_install_20261203_215415.md`

Sin culpables: el objetivo es reforzar sistemas, guardrails y procesos.

---

## 0. Estado actual

- **Entorno afectado**: `LOCAL / DEV` (Windows 11, PowerShell 7)
- **Severidad**: `SEV-2`
- **Cambios (git diff `#171`, commit `7fb820f`)**:
  - `scripts/ps1/aecb-sync.ps1`: comprobar `$PSBoundParameters.ContainsKey("Phase")` para que `-Repo` sin `-Phase` ejecute `install` (y lance `aecb_migrate.py` primero), reservando `status` solo para `-Phase status` explícito.
  - `scripts/ps1/tests/test_scripts_ps1.py`: test de regresión `test_sync_repo_without_phase_runs_migration_first`.

## 1. Contexto y objetivos

- **Problema**: Al ejecutar `scripts/ps1/aecb-sync.ps1 -Repo <ruta>` sin pasar `-Phase` sobre un repositorio consumidor que aún conservaba el fichero de perfiles de la generación anterior, el parámetro `-Phase` tomaba su valor por defecto (`"status"`), saltándose la ejecución previa de `aecb_migrate.py` y fallando al exigir `.governance/aecb-profiles.json`.
- **Objetivo**: Igualar el comportamiento de `aecb-sync.ps1 -Repo` con `aecb-sync.sh --repo` (instalar por defecto y ejecutar la comprobación de migración antes de leer `.governance/aecb-profiles.json`) y blindarlo con un test de regresión en PowerShell.
- **Alcance**: `scripts/ps1/aecb-sync.ps1` y `scripts/ps1/tests/test_scripts_ps1.py`.
- **Fuera de alcance**: `scripts/sh/aecb-sync.sh`, que ya adoptaba `install` por defecto al usar `--repo` sin `--status`.

## 2. Las 5W

- **Who**: Wrapper PowerShell `scripts/ps1/aecb-sync.ps1`, migrador `scripts/py/aecb_migrate.py` y usuarios en Windows que sincronizaban repositorios consumidores.
- **What**: `aecb-sync.ps1 -Repo <ruta>` abortaba indicando que faltaba `.governance/aecb-profiles.json` en lugar de ofrecer el plan interactivo de migración.
- **When**: Detectado y corregido el `2026-12-03` (resuelto en commit `7fb820f`, `2026-12-03T21:54:43Z` / `22:54:43+01:00`, PR `#171`).
- **Where**: Bloque `if ($Repo)` en `scripts/ps1/aecb-sync.ps1`.
- **Why / How**: `$Phase` tenía valor por defecto `"status"` en la cabecera `param(...)` y la condición `$action = if ($Phase -eq "status") { "status" } else { "install" }` no distinguía entre un `-Phase status` explícito y la omisión del parámetro.

## 3. Causa raíz (5 porqués)

1. ¿Por qué falló? -> `aecb-sync.ps1 -Repo <ruta>` se saltó `aecb_migrate.py` y falló buscando `.governance/aecb-profiles.json`.
2. ¿Por qué ocurrió esa condición? -> Calculó `$action = "status"` porque `$Phase` valía `"status"` por defecto.
3. ¿Por qué no lo detectaron los tests? -> `scripts/ps1/tests/test_scripts_ps1.py` aún no cubría la invocación de `aecb-sync.ps1 -Repo` sin `-Phase` sobre un repositorio pendiente de migración.
4. ¿Por qué no había un guardrail? -> No existía una prueba de paridad de argumentos por defecto entre `aecb-sync.ps1 -Repo` y `aecb-sync.sh --repo`.
5. ¿Por qué el diseño permitió que se propagara? -> El parámetro compartido `-Phase` (diseñado inicialmente para la sincronización global del plugin con defecto `"status"`) se reutilizó en el modo `-Repo` sin inspeccionar `$PSBoundParameters`.

## 4. Acciones

| Tipo | Acción | Responsable | Prioridad | Estado |
| :--- | :--- | :--- | :--- | :--- |
| Mitigación | Inspeccionar `$PSBoundParameters.ContainsKey("Phase")` en `aecb-sync.ps1` (`#171`, `7fb820f`) | `mantenedor` | P0 | Resuelto |
| Prevención | Test de regresión `test_sync_repo_without_phase_runs_migration_first` en `test_scripts_ps1.py` | `mantenedor` | P1 | Resuelto |

## 5. Criterios de aceptación

- [x] **CA-01**: `test_sync_repo_without_phase_runs_migration_first` falla sin la corrección y pasa con ella, verificando que se invoca `aecb_migrate.py` sin modificar nada ante ausencia de confirmación.

## 6. Paridad antigravity ↔ claude

El fallo afectaba al wrapper PowerShell de instalación de perfiles (`scripts/ps1/aecb-sync.ps1`). `scripts/sh/aecb-sync.sh` ya resolvía `--repo` como `install` por defecto, por lo que ambos wrappers quedan alineados tras `7fb820f`.

## 7. Preguntas abiertas

- **P-01**: ¿Construir el nombre del fichero heredado de forma dinámica en el test para no disparar `legacy_name_hits` en `audit_plugin_parity.py`? **Resuelta**: sí, aplicado en el mismo PR `#171`.

## 8. Referencias

- Commit `7fb820f` (`#171`)
- [`scripts/ps1/aecb-sync.ps1`](../../scripts/ps1/aecb-sync.ps1)
- [`scripts/ps1/tests/test_scripts_ps1.py`](../../scripts/ps1/tests/test_scripts_ps1.py)
