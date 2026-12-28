# Postmortem 5W: `fix/aecb-llm/workspace-roots-windows`

> **ID de Tarea**: `fix/aecb-llm/workspace-roots-windows`
> **Fecha**: `2026-12-29T00:30:00Z` | **Autor/Rol**: `Antigravity / Mantenedor`
> **Estado**: `REVISADO`
> **Ubicación en el repo**: `doc/05-post-mortems/PM_fix_aecb_llm_workspace_roots_20261229.md`

Sin culpables: el objetivo es reforzar sistemas, guardrails y procesos.

---

## 0. Estado actual

- **Entorno afectado**: `servidor MCP local aecb-llm en Windows`
- **Severidad**: `SEV-3`
- **Cambios (git diff)**: `scripts/py/aecb_private.py`, `aecb-llm/scripts/py/aecb_llm_tools.py`, `aecb-llm/scripts/py/aecb_llm_ops.py`, espejos `aecb-cc/` y pruebas unitarias.

## 1. Contexto y objetivos

- **Problema**: al invocar `llm_status` pasando `root` de un repositorio del workspace, el servidor MCP `aecb-llm` respondía `Raíz fuera del workspace autorizado`.
- **Objetivo**: aceptar configuraciones de `paths.workspace` en lista o separadas por `os.pathsep`, normalizar rutas en Windows (`normcase` + `resolve`), exponer `setup --workspace` y emitir un mensaje de error accionable.
- **Alcance**: resolución de raíces autorizadas en `aecb-llm` y configuración `paths.workspace` en la capa de entorno (`ENV_ONLY_KEYS`).
- **Fuera de alcance**: ampliar privilegios desde `.governance/aecb.json` del repo consumidor (sigue estrictamente bloqueado).

## 2. Las 5W

- **Who**: servidor MCP `aecb-llm` (`CoreTools`), `aecb_private.within`, `aecb_llm_ops.py setup`.
- **What**: `llm_status(root=...)` y `llm_run(root=...)` rechazaban repositorios locales válidos cuando el proceso MCP se iniciaba desde otro `cwd`.
- **When**: detectado y corregido el `2026-12-29` (UTC).
- **Where**: `scripts/py/aecb_private.py`, `aecb-llm/scripts/py/aecb_llm_tools.py` y `aecb-llm/scripts/py/aecb_llm_ops.py`.
- **Why / How**: `paths.workspace` no estaba configurado en `env.json`, `setup` no ofrecía `--workspace`, `allowed_roots()` solo aceptaba una única cadena y el error no indicaba cómo corregirlo.

## 3. Causa raíz (5 porqués)

1. ¿Por qué falló `llm_status(root=...)`? -> La ruta del repo no estaba dentro de `allowed_roots()`.
2. ¿Por qué no estaba en `allowed_roots()`? -> Solo contenía el `cwd` del servidor MCP porque `paths.workspace` no estaba definido en `env.json`.
3. ¿Por qué no estaba definido? -> `aecb_llm.py setup` no ofrecía un flag `--workspace` para configurarlo al instalar.
4. ¿Por qué no lo resolvía rápido quien lo usaba? -> El mensaje de error omitía el nombre de la clave (`paths.workspace` / `AECB_PATHS_WORKSPACE`).
5. ¿Por qué también requería endurecer `within()` y el parseo? -> `within()` no normalizaba `resolve()`/`normcase()` y `allowed_roots()` no admitía múltiples raíces (lista o `os.pathsep`).

## 4. Acciones

| Tipo | Acción | Responsable | Prioridad | Estado |
| :--- | :--- | :--- | :--- | :--- |
| Mitigación | Normalizar `within()`, soportar lista/`os.pathsep` en `allowed_roots()`, mensaje accionable y `setup --workspace` | `Antigravity` | P0 | Resuelto |
| Prevención | Pruebas de regresión TDD en `test_aecb_llm_ops.py` | `Antigravity` | P1 | Resuelto |

## 5. Criterios de aceptación

- [x] **CA-01**: los tests de regresión fallan sin la corrección (`RED`) y pasan con ella (`GREEN`).
- [x] **CA-02**: `llm_status(root=...)` responde correctamente sobre repositorios bajo `paths.workspace`.

## 6. Paridad antigravity ↔ claude

`scripts/py/aecb_private.py` se espeja en `aecb-cc/scripts/py/` y `aecb-llm/scripts/py/` mediante `sync_harness.py`; ambos harnesses comparten el mismo servidor MCP `aecb-llm`.

## 7. Preguntas abiertas

- **P-01**: ¿Pedir `--workspace` interactivamente durante `install.py aecb-llm`? Por defecto: no, mantener flag explícito `--workspace` en `setup` para ejecuciones no interactivas.

## 8. Referencias

- `aecb-llm/scripts/py/aecb_llm_tools.py`
- `aecb-llm/scripts/py/aecb_llm_ops.py`
- `scripts/py/aecb_private.py`
