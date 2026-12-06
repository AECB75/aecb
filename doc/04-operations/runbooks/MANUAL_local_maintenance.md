# Mantenimiento local de la máquina de desarrollo

> **Versión**: `5.2.0` | **Fecha**: 2026-12-02 | **Origen**: #143 (P-08 del REQ de parcheo de seguridad y estabilidad)

---

## 1. Para qué sirve

Algunas tareas de cierre de una auditoría no cambian el repositorio: se hacen en la máquina de quien
desarrolla y no se pueden revisar en un PR. Este runbook las reúne como checklist. Ningún PR depende de
ellas, y los checks de entorno del doctor (`DOC-02`, `DOC-10`, `DOC-14`, `DOC-16`) solo cuentan en la
máquina de desarrollo con el plugin instalado, no en CI.

---

## 2. Checklist

Ejecuta los pasos desde la raíz del clon principal (no desde un worktree de agente).

### 2.1. Podar worktrees temporales huérfanos

Claude Code crea worktrees temporales en `.claude/worktrees/` (`EnterWorktree`, `claude --worktree`).
Si una sesión termina mal, la carpeta y su registro en git se quedan. `audit-docs.py` ya los ignora,
pero ocupan disco y confunden a `git worktree list`.

```bash
git worktree list                      # localiza los que cuelgan de .claude/worktrees/
git worktree remove .claude/worktrees/<nombre>   # uno a uno; añade --force solo si sabes que no hay cambios útiles
git worktree prune                     # borra del registro los que ya no existen en disco
```

Los worktrees fijos de agente (`<repo>-antigravity`, `<repo>-claude`) no se tocan aquí: se reciclan solos
tras el merge ([`MANUAL_agent_worktrees.md`](MANUAL_agent_worktrees.md)).

### 2.2. Instalar los git hooks del repositorio (`DOC-14`)

```powershell
pwsh -NoProfile -File scripts/ps1/install-git-hooks.ps1
```

```bash
sh scripts/sh/install-git-hooks.sh
```

Copian `scripts/py/hooks/{pre-commit,commit-msg,pre-push}` a `.git/hooks/`. El doctor da `DOC-14`
en `WARN` mientras falten.

### 2.3. Benchmark de los modelos locales (`DOC-16`)

Solo si usas el modelo local (Ollama). Ver [`MANUAL_aecb_llm.md`](MANUAL_aecb_llm.md).

```bash
python llm/scripts/py/aecb_llm.py bench            # todos los modelos configurados
python llm/scripts/py/aecb_llm.py bench --models <modelo>
```

### 2.4. Comprobar

```bash
python scripts/py/aecb_doctor.py                  # Antigravity
python aecb-cc/scripts/py/doctor_claude.py     # Claude Code
```

Sin `FAIL` en la máquina de desarrollo con el plugin instalado. En un entorno limpio (CI, contenedor)
`DOC-02` (plugin no instalado) y `DOC-10` (sin `pwsh`) fallan por diseño.
