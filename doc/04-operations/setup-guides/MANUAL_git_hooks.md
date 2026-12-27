# Manual de Operación: Git Hooks Nativos e Infraestructura de Calidad

> **Referencia de Gobernanza**: Automatización y Aseguramiento de Calidad en Git ([ADR-0010](../../02-adr/ADR_aecb_0010_branching_strategy_archetypes.md))  
> **Ámbito**: Repositorio `AECB75/aecb` y repositorios consumidores  
> **Fecha de Publicación**: `2026-12-25`  

---

## 1. Propósito y Arquitectura de Hooks

Para garantizar que ningún desarrollador o agente introduzca commits mal formateados, secretos, ramas fuera de convención o pushes directos sobre ramas protegidas (especialmente en repos privados bajo presupuesto `$0`), el arnés provee hooks nativos en Python 3 puro.

### 1.1. Hooks Implementados

1. **`pre-commit`**:
   - Ejecuta `hook_manifest_guard.py --staged` para bloquear fugas de seguridad.
   - Inspecciona los archivos Markdown (`.md`) en *staging* y ejecuta `markdown_lint.py` *in-process*.
   - Si se detectan violaciones de formato, aborta el commit indicando `python scripts/py/markdown_lint.py --fix <archivo>`.

2. **`commit-msg`**:
   - Ejecuta `format_commit.py --validate-file <path> --strict`.
   - Exige formato `[type]-[projects]: <title>` (incluyendo `infra` y `patch`) y cuerpo explicativo de al menos 20 caracteres.

3. **`pre-push`**:
   - Bloquea el borrado o push directo a las ramas declaradas en `git.protected_branches` de `.governance/aecb.json` (por defecto `main` y `master`), permitiendo únicamente promociones fast-forward verificadas con `AECB_PROMOTE_FF=1`.
   - Valida el nombre de las ramas publicadas con `validate_branch.py` (exención para `dependabot/*`).
   - Ejecuta `scripts/py/ci_local.py run` antes de subir cambios al remoto.

---

## 2. Instalación y Desinstalación

Los hooks viven en `scripts/py/hooks/` y se instalan mediante `scripts/py/install_git_hooks.py` (compatible con worktrees y `core.hooksPath`).

### 2.1. Instalación

```bash
python scripts/py/install_git_hooks.py --force
```

### 2.2. Clones nuevos sin pasos manuales

Una vez por máquina:

```bash
python scripts/py/install_git_hooks.py --global-template
```

Desde entonces, cada `git clone` o `git init` nace con un `pre-push` ligero. Ese hook busca `.githooks/pre-push`, `scripts/hooks/git/pre-push` o `scripts/py/hooks/pre-push` en el repositorio y lo ejecuta; si no hay ninguno, no hace nada. Si ya tienes un `init.templateDir` propio, se añade ahí, y un `pre-push` ajeno no se toca.

Un push ejecuta entonces el `pre-push` que traiga el repositorio clonado. Revísalo antes de hacer push a un repositorio que no sea tuyo.

Para un clon que ya existe, usa `aecb-doctor --fix` o este comando:

```bash
python scripts/py/install_git_hooks.py --shim --repo <ruta>
```

Para retirar la plantilla global, `--uninstall-global-template`.

### 2.3. Desinstalación

```bash
python scripts/py/install_git_hooks.py --uninstall
```

---

## 3. Mecanismos de Bypass en Emergencias

Estos mecanismos son para personas. A los agentes, el hook `PreToolUse` les rechaza `--no-verify` y el push directo a una rama protegida.

En situaciones excepcionales (por ejemplo, resolución de conflictos en vivo, rebases interactivos complejos o parches urgentes de infraestructura):

1. **Bypass Nativo de Git**:

   ```sh
   git commit --no-verify -m "[hotfix]-[net]: correccion de gateway"
   ```

2. **Variable de Entorno de Bypass**:

   ```sh
   GIT_HOOKS_BYPASS=1 git commit -m "..."
   ```

---

## 4. Métricas de Rendimiento y Rendimiento SRE

- **Overhead sin Markdown**: $< 50\text{ ms}$ (ejecución POSIX sh inmediata).
- **Overhead con Markdown Staged**: $< 600\text{ ms}$ (invocación dirigida a un solo archivo).
- **Aislamiento**: Zero dependencias externas; utiliza el entorno local de Python y herramientas ya instaladas en el repositorio.
