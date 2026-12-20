# Manual: Un Worktree Fijo por Agente (`MANUAL_agent_worktrees.md`)

> **Decisión**: [ADR-0006](../../02-adr/ADR_aecb_0006_agent_worktrees.md) | **Motor**: [`agent_worktree.py`](../../../scripts/py/agent_worktree.py)
> **Claude Code**: `/aecb-worktree` | **Antigravity**: skill `agent-worktrees`

---

## 1. Disposición

| Carpeta | Quién | Estado en reposo |
| :--- | :--- | :--- |
| `<padre>\app` | La persona | `main` |
| `<padre>\app-aecb` | Antigravity | desacoplado en `origin/main` |
| `<padre>\app-claude` | Claude Code | desacoplado en `origin/main` |

Lo mismo para `aecb` (`aecb-antigravity`, `aecb-claude`) y cualquier repo. Los tres
checkouts son el mismo clon: comparten ramas, `git fetch` y el estado del backlog.

## 2. Puesta en marcha (una vez por repo)

```powershell
cd <padre>\app
python3 scripts/py/aecb.py agent-worktree init
python3 scripts/py/aecb.py agent-worktree status
```

Antes, cierra o entrega (`backlog.py handoff`) las sesiones de agente que estén
trabajando en el principal. Después abre `app-aecb` en Antigravity y
`app-claude` en Claude Code.

## 3. Ciclo de una tarea

1. El agente hace `backlog.py claim <id>` en su worktree: se crea la rama `feat/<proyecto>/<id>` desde `origin/main`.
2. Trabaja y cierra con `python scripts/py/complete_task_pr.py` (abre la PR; la fusiona una persona).
3. Tras el merge, `agent_worktree.py recycle`:
   1. Comprueba con `gh` que la PR está `MERGED`.
   2. Comprueba que no hay trabajo sin guardar. Si lo hay, **se para y lo lista**.
   3. Limpia el worktree en sitio (`switch --detach origin/main`, `reset --hard`, `clean -ffdx`), o lo recrea si algún fichero está bloqueado.
   4. Borra la rama local y libera la entrada del backlog.
   5. Copia los `.env` del principal y regenera `node_modules` / `.venv`.
   6. Actualiza tu principal con `--ff-only` si está en `main` y limpio.

El reciclado se lanza solo al final de `complete_task_pr.py --merge`, en el siguiente
`claim`/`done` y, en Claude Code, al iniciar sesión. A mano:

```powershell
python3 scripts/py/aecb.py agent-worktree recycle --agent claude
python3 scripts/py/aecb.py agent-worktree recycle --agent agy --hard-recreate
```

| Código | Significado |
| :--- | :--- |
| `0` | Reciclado, o no había nada que hacer |
| `3` | Bloqueado: trabajo sin guardar |
| `4` | La PR no está fusionada |
| `5` | Falta `gh` |

## 4. Configuración por repo (opcional)

`.governance/agent-worktrees.json`:

```json
{
  "base": "main",
  "copy": [".env", ".env.*"],
  "copy_exclude": ["node_modules", ".venv", "venv"],
  "install": "auto",
  "install_timeout_s": 900,
  "extra_install": [{"cwd": "web", "argv": ["npm", "run", "codegen"]}]
}
```

- `install: "auto"` regenera solo lo que el principal tiene (`node_modules` con `npm ci`, `pnpm`, `yarn` o `bun` según el lockfile; `.venv` con `uv sync`, `poetry install` o `pip install -r requirements.txt`). Maven, Gradle y Go usan cachés globales y no hace falta regenerarlos.
- `install: "none"` no regenera nada; una lista `[{cwd, argv}]` sustituye la detección.

## 5. Guarda

Con el marcador `.git/aecb-worktrees.json` (lo crea `init`), los hooks PreToolUse deniegan:

- Escribir ficheros en el principal o en el worktree del otro agente.
- Comandos que modifican (git que no sea de lectura, `rm`, `>`, `Set-Content`…) con `cwd`, `cd` o `git -C` hacia esas carpetas.
- `git worktree add|remove|move` a mano y el worktree nativo de Claude Code (`EnterWorktree`, `claude --worktree`).

Leer sí está permitido, también con redirecciones inocuas (`2>&1`, `>$null`). Los worktrees que crea la propia app de Claude Code dentro de `<repo>/.claude/worktrees/` (sesiones de escritorio y Remote Control) son checkouts aislados y la guarda no los bloquea. Para desactivarla en un repo, borra el marcador.

## 6. Relevo

`backlog.py handoff` suelta la rama (`git switch --detach`) si el worktree está
limpio; el otro agente hace `claim` en el suyo y continúa la misma rama. Si hay
cambios sin commit, la nota de relevo lo indica y la rama sigue abierta en el
worktree original hasta que alguien haga commit.

## 7. Problemas

| Síntoma | Causa | Solución |
| :--- | :--- | :--- |
| `No se puede borrar ...` | IDE, terminal o servidor con la carpeta abierta | Ciérralo y repite `recycle --hard-recreate` |
| `HEAD desacoplado con commits ...` | Commits hechos sin rama | Crea una rama y empújala |
| El principal no se actualiza | Tienes cambios o estás en otra rama | `git pull` cuando quieras |
| `DOC-15 WARN` | Falta un worktree o quedan `<repo>.wt/` | `agent-worktree init` / `backlog.py done` |

## 8. `.worktreeinclude` (lista explícita segura)

Si el checkout principal contiene `.worktreeinclude` en la raíz, [`agent_worktree_provision.py`](../../../scripts/py/agent_worktree_provision.py) lo trata como lista explícita autoritativa (*allowlist*) para copiar ficheros ignorados por git (por ejemplo `.env.local`) y **no aplica** el `copy` por defecto (`.env`, `.env.*`), evitando copiar secretos no declarados:

```text
# Comentarios y líneas vacías se ignoran
.env.local
config/*.local
!.env.prod
private/dev.cfg
```

Política de validación estricta:

- **Rutas relativas únicamente**: rechaza rutas absolutas (`/`, `\`, `C:\...`), bytes nulos y segmentos `..` (*path traversal*).
- **Symlinks contenidos en el repo**: omite y avisa ante enlaces simbólicos (en `.worktreeinclude`, en origen o en destino) que resuelvan fuera de la raíz del repositorio/worktree.
- **Exclusiones y literales en carpetas ignoradas**: soporta `!patrón` (validado con las mismas reglas) y comprueba literales explícitos bajo carpetas ignoradas completas con `git check-ignore -q`.
- **Avisos explícitos**: emite `AVISO:` si `.worktreeinclude` queda vacío, si un patrón es rechazado o si no coincide con ningún fichero ignorado. Las carpetas generadas de `copy_exclude` (`node_modules`, `.venv`, `venv`) siguen excluidas.
- Sin `.worktreeinclude`, se mantiene el comportamiento heredado basado en `copy` de `.governance/agent-worktrees.json`.

## 9. `sparsePaths`, `baseRef` y aislamiento de subagentes (`Claude Code`)

En repositorios grandes o monorepos, Claude Code permite acotar la creación de sus propios worktrees en `.claude/settings.json`:

```json
{
  "env": {
    "CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH": "2"
  },
  "worktree": {
    "sparsePaths": ["scripts/py", "doc"],
    "baseRef": "fresh"
  }
}
```

- **`worktree.sparsePaths`**: lista de directorios relativos seguros a materializar mediante *sparse checkout* (también puede auditarse desde `sparsePaths` en `.governance/agent-worktrees.json`). Úsalo en monorepos extensos; ten en cuenta que un worktree con *sparse checkout* no puede subirse directamente en flujos cloud de Claude Code (parte del checkout principal).
- **`worktree.baseRef`**: acepta `"fresh"` (por defecto, rama remota principal limpia) o `"head"` (`HEAD` local actual para subagentes que necesiten operar sobre commits locales no subidos). No admite nombres arbitrarios de rama.
- **`isolation: worktree`** (frontmatter de `agents/*.md`): aísla subagentes mutadores (`Write`, `Edit`, `MultiEdit`, `NotebookEdit`) en su propio worktree para evitar colisiones en paralelo.
- **`memory: project`** (frontmatter de `agents/*.md`): habilita memoria persistente de ámbito de proyecto (frente a `user` o `local`).
- **`CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH`**: tope de capas de subagentes bajo la conversación principal (valor por defecto de Claude Code: `3`; `1` impide subagentes anidados; recomendado `1..3`). En `.governance/aecb.json` también puede documentarse `subagents.max_depth` o `max_depth`.

[`scripts/py/harness_audit.py`](../../../scripts/py/harness_audit.py) audita de forma **no bloqueante** (`LOW`/`MEDIUM`, manteniendo `HIGH=0`) la presencia y validez de `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH`/`max_depth`, `isolation: worktree` en agentes mutadores, `memory: project`, `sparsePaths` y `baseRef`.

> **Asimetría `aecb-agy ↔ aecb-cc`**: `worktree.sparsePaths`, `worktree.baseRef`, `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH`, `isolation: worktree` y `memory: project` son directivas nativas de Claude Code (declaradas en [`harnesses.json`](../../../harnesses.json)). En cambio, `.worktreeinclude` y las validaciones de `harness_audit.py` aplican de forma compartida a ambos harnesses.

