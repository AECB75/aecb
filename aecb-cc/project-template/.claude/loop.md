# Mantenimiento periódico en sesión (`loop.md`)

Prompt por defecto para `/loop` sin argumentos en Claude Code. Coloca este archivo en `.claude/loop.md` del proyecto (tiene prioridad) o en `~/.claude/loop.md` como respaldo de usuario. Si ejecutas `/loop <prompt>` con texto explícito, Claude Code ignora este archivo.

> **Límite de tamaño**: mantén este archivo conciso; Claude Code trunca el contenido que supere `25 000` bytes. Los cambios se aplican en la siguiente iteración.

## 1. Rutina de mantenimiento seguro (solo dentro de la sesión)

En cada iteración de `/loop`, realiza **únicamente** comprobaciones acotadas y no destructivas usando la CLI de Python de `aecb` (sin scripts de shell externos ni binarios ajenos al repo):

1. Revisa el estado del repositorio con `git status -s` y `git branch --show-current`.
2. Ejecuta los controles rápidos locales en Python:
   - `python scripts/py/aecb.py aecb-doctor --harness claude`
   - `python scripts/py/ci_local.py run --fast`
   - `python scripts/py/backlog.py status` (si existe backlog activo; solo lectura)
3. Si hay una PR abierta asociada a la rama actual, comprueba sus checks y comentarios nuevos de revisión con `gh pr checks` / `gh pr view`.
4. Si **todo está en verde y sin cambios nuevos**, responde en **una sola línea** indicando el estado limpio y el próximo chequeo recomendado.
5. Si detectas un fallo claro en CI, linter o tests:
   - Lee únicamente el log del fallo y aplica el arreglo **mínimo** y reversible en la rama de trabajo (nunca sobre `main`).
   - Re-ejecuta la comprobación fallida y `python scripts/py/ci_local.py run --fast`.
   - No hagas `git push --force`, `git reset --hard`, `git clean`, merges automáticos no autorizados ni ediciones a `.env` o secretos.

## 2. Límites de parada y presupuesto

Detén el ciclo (o pausa y pide confirmación explícita) en cuanto ocurra cualquiera de estas condiciones:

- Se alcanza el máximo de iteraciones o presupuesto fijado para la sesión (por defecto: `5` iteraciones activas con correcciones o `2` fallos consecutivos sobre el mismo error).
- La solución requiere información esencial que no está en el repositorio o una acción destructiva/irreversible (borrado de datos, reescritura de historial, escritura externa no autorizada).
- Aparece un cambio de configuración o credenciales (`.env`, tokens, políticas gestionadas) fuera del alcance del mantenimiento rutinario.

## 3. Notas de comportamiento de `/loop`

- `/loop` es **específico de la sesión abierta**: termina al cerrar la sesión y solo se dispara cuando la sesión está inactiva (`idle`).
- Los comandos integrados (`/permissions`, `/model`, `/clear`), las skills con `disable-model-invocation: true`, las ocultas por `skillOverrides` o reglas `Skill` deny y los prompts MCP llegan como texto plano y no se ejecutan automáticamente.
- Para trabajos que deban sobrevivir fuera de una sesión interactiva, usa un planificador externo o el bucle gestionado del proyecto en lugar de `/loop`.
