# Manual del Doctor: `/aecb-doctor`

> **Versión**: `6.0.0` | **Fecha**: 2026-12-06

---

## 1. Qué Es

Un solo comando de diagnóstico para todos los harnesses, con el **mismo catálogo de 21 checks** (`DOC-01` a `DOC-22`; `DOC-19` retirado).
El punto de entrada [`aecb_doctor.py`](../../../scripts/py/aecb_doctor.py) elige la implementación de cada harness:

| Harness | Punto de entrada | Implementación |
| :--- | :--- | :--- |
| Antigravity / Gemini (`agy`) | Skill [`aecb-doctor`](../../../aecb-agy/skills/aecb-doctor/SKILL.md) | [`scripts/py/doctor_agy.py`](../../../scripts/py/doctor_agy.py) |
| Claude Code (`claude`) | Comando [`/aecb-doctor`](../../../aecb-cc/commands/aecb-doctor.md) | [`aecb-cc/scripts/py/doctor_claude.py`](../../../aecb-cc/scripts/py/doctor_claude.py) |

Sin `--harness`, revisa el harness en el que se ejecuta (Claude Code si hay `CLAUDE_PLUGIN_ROOT` o `CLAUDECODE`;
si no, Antigravity). `--harness <id>` revisa ese harness y `--harness all` todos los de
[`harnesses.json`](../../../harnesses.json); con `--json` devuelve `{harness: informe}` y el código de salida es el peor.

El catálogo vive una sola vez en [`doctor_core.py`](../../../scripts/py/doctor_core.py). Cada implementación tiene que
cubrir todos sus IDs: si falta o sobra alguno, el doctor no arranca y
[`audit_plugin_parity.py`](../../../scripts/py/audit_plugin_parity.py) falla. Un harness nuevo añade su
`doctor_<id>.py` y su entrada en `harnesses.json`.

---

## 2. Uso

```powershell
python3 scripts/py/aecb.py aecb-doctor                    # harness actual, informe legible
python3 scripts/py/aecb.py aecb-doctor --harness claude   # un harness concreto
python3 scripts/py/aecb.py aecb-doctor --harness all --json
python3 scripts/py/aecb.py aecb-doctor --fix              # arreglos con confirmación
```

```bash
python3 scripts/py/aecb.py aecb-doctor [--harness agy|claude|all] [--json] [--fix] [--yes] [--strict] [--only DOC-05,DOC-09]
```

Dentro de Claude Code basta con `/aecb-doctor` (o `/aecb-doctor --fix`).

| Opción | Efecto |
| :--- | :--- |
| `--harness` | `agy`, `claude` o `all` (por defecto, el harness actual). |
| `--json` | Salida JSON: `target`, `plugin_dir`, `version`, `summary` y `checks[]` (`id`, `name`, `scope`, `status`, `message`, `evidence`, `fix`). |
| `--strict` | Un WARN cuenta como fallo. |
| `--only` / `--skip` | Filtra por IDs. |
| `--fix` | Propone los arreglos de los WARN/FAIL y los aplica uno a uno tras confirmarlos. Sin terminal interactiva no aplica nada. |
| `--yes` | Con `--fix`, aplica sin preguntar. |
| `--repo-root`, `--project`, `--home` | Rutas alternativas (repo de origen, proyecto, home). |
| `--plugin-dir` | Plugin a revisar. `doctor_claude.py` acepta además `--claude-home`. |
| `--list-checks` | Imprime el catálogo y sale. |

**Códigos de salida**: `0` sin FAIL, `1` con algún FAIL (o WARN con `--strict`), `2` error interno del doctor.

---

## 3. Catálogo de Checks

| ID | Check | `--harness agy` | `--harness claude` |
| :- | :--- | :--- | :--- |
| `DOC-01` | Runtime del harness | `antigravity` en el PATH (`SKIP` si no está) | `claude --version` |
| `DOC-02` | Plugin instalado | Existe `~/.gemini/config/plugins/aecb-agy` | Marketplace registrado, plugin `aecb-cc` instalado y habilitado |
| `DOC-03` | Manifiestos | `plugin.json` con `name: aecb-agy` | `plugin.json` y `marketplace.json` coherentes (`aecb-cc`) |
| `DOC-04` | Versión y manifiesto | `.aecb-install.json`, versión igual al repo y ficheros sin editar, borrar ni huérfanos | Lo mismo sobre la copia en caché |
| `DOC-05` | Reglas Tier 1 | `rules/AGENTS.md` ≤ 24 KB / ≤ 16.000 tokens e igual al repo | Las reglas que inyecta `SessionStart` |
| `DOC-06` | Skills y agentes | Frontmatter y recuento frente a la fase instalada | Frontmatter y recuento frente a `aecb-cc/` |
| `DOC-07` | Deriva frente al repo | Contenido instalado frente al repo | Copia en caché frente a `aecb-cc/` |
| `DOC-08` | Puntos de entrada | Skill `aecb-doctor` instalada | Comandos con `description`, sin colisiones con otros plugins |
| `DOC-09` | Destinos de los hooks | Intérpretes y scripts de `hooks.json` | Destinos `${CLAUDE_PLUGIN_ROOT}/...` |
| `DOC-10` | Intérpretes | Python ≥ 3.12 (sin `pwsh`) | `bash` y un Python real ≥ 3.12 (no el alias de la Store) |
| `DOC-11` | Smoke test de hooks | `aecb hook-safety` con entrada sintética | Los tres hooks Python con stdin sintético |
| `DOC-12` | Datos y legado | `.data` escribible, sin plugins `ecc` ni huérfanos | Directorio de datos escribible, sin plugins `ecc` |
| `DOC-13` | Proyecto | `.agents/` del proyecto | `CLAUDE.md` / `.claude/` frente a `project-template/` |
| `DOC-14` | Repo | Paridad y git hooks | Espejo `IN_SYNC` y paridad |
| `DOC-15` | Worktrees de agente | `<repo>-antigravity` y `<repo>-claude` presentes, sin `main` en checkout (si el repo los usa) | Igual |
| `DOC-16` | Modelo local | Ollama y modelos de `env.json` (`aecb_llm.py`) | Igual |
| `DOC-17` | Configuración externa | Capas `AECB_*` / `.governance/aecb.json` / `env.json` válidas | Igual |
| `DOC-18` | Política de seguridad | `.governance/aecb-security.json` válido | Igual |
| `DOC-20` | Addons opcionales (`aecb-*`) | Manifiestos, versión, `README.md`, `icon.png` y contenido de `aecb-llm` / `aecb-secdev` (`SKIP` si ausentes) | Igual |
| `DOC-21` | `SECURITY.md` del repo | `security_md.py check`: presencia, deriva frente a `.governance/security-surface.json`, fugas, caducidad y cobertura (`WARN` si el repo aún no tiene manifiesto) | Igual |
| `DOC-22` | Hook `pre-push` del clon | `WARN` si el repo declara `git.protected_branches` y el clon no tiene `pre-push`; `--fix` lo activa | Igual |

Los smoke tests usan una cadena que coincide con el patrón bloqueado; nunca se ejecuta un comando destructivo.

Cada check tiene un límite de 5 s (`--timeout`). `DOC-14` recorre el repo entero (paridad, esqueleto y
`consumer_refs`), así que tiene como mínimo 30 s: en Windows tarda bastante más que en Linux.

---

## 4. Manifiesto de Instalación (`.aecb-install.json`)

Los instaladores lo escriben con [`install_manifest.py`](../../../scripts/py/install_manifest.py):

- `scripts/py/aecb_sync.py` en `~/.gemini/config/plugins/aecb-agy` (fase instalada).
- `python3 install.py aecb-cc` en `claude/` antes de `claude plugin install`, para que viaje a la caché (ignorado por Git).

Campos: `harness`, `profile`, `version`, `commit`, `installed_at`, `source_repo`, `schema` (2), `files`
(perfil → {ruta: sha256} de cada fichero instalado) y `orphans` (ficheros que el perfil ya no trae y se
conservaron). Si falta, `DOC-04` sale WARN y el doctor asume la fase `generic`. Escribirlo nunca aborta una
instalación. Un manifiesto de esquema 1 (sin `files`) se sigue leyendo.

`DOC-04` avisa si un fichero de la lista se editó a mano, se borró o quedó huérfano. En claude los
`packs/` no cuentan: son plugins aparte.

---

## 5. Sincronización dura (`aecb-sync --hard`)

`aecb-sync` prepara la copia nueva en un temporal y `install_manifest.py apply` la lleva al destino:

```text
python3 scripts/py/aecb_sync.py --phase generic      # copia y anota hashes; conserva huérfanos
python3 scripts/py/aecb_sync.py --phase generic --hard  # además borra lo que el perfil ya no trae
python3 scripts/py/aecb_sync.py --phase generic --hard --dry-run
python3 scripts/py/aecb_sync.py --phase generic --hard [--force] [--dry-run]
```

- Solo toca los ficheros de la lista. `.data/` y lo propio del proyecto no se tocan nunca.
- Un fichero editado a mano (hash distinto del manifiesto) se avisa y no se pisa, salvo con `--force`.
- Los ficheros comunes a varios perfiles (reglas, scripts) no se borran al sincronizar otro perfil.
- En un repo consumidor, los cambios del plugin llegan reinstalando, con `--hard` y pasando el doctor.

El doctor usa `source_repo` para encontrar el repo de origen y comparar versiones.

---

## 6. Avisos Conocidos

- **`DOC-09` en Antigravity**: el `hooks.json` de `aecb-agy/` llama a `scripts/py/*.py` con rutas
  relativas, que no se copian al plugin global. Solo funcionan en workspaces que contengan esos scripts. Se marca WARN
  porque no es un requisito que funcionen fuera del repo.
- **`antigravity/skills/aecb-doctor`** no se espeja en claude (`MIRROR_EXCLUDED` en `sync_harness.py`): por eso la raíz tiene una
  skill más que claude.
- **Formato interno de Claude Code**: `DOC-02` lee `~/.claude/plugins/installed_plugins.json` (v1 y v2),
  `known_marketplaces.json` y `settings.json`. Si el formato cambia, sale WARN, nunca FAIL por un error de lectura.

---

## 7. Actualizar desde `4.4.0` (caché con hooks rotos)

**Síntoma**: en una sesión de Claude Code con `claude` `4.4.0` en caché, **todos** los comandos salen bloqueados.

**Causa**: los hooks de esa versión apuntan a `scripts/hooks/safety_check.py` y `scripts/hooks/worktree_guard.py`,
que ya no existen. Python sale con código `2` cuando no encuentra el script (`can't open file`), y Claude Code
lee un `2` de un hook `PreToolUse` como «bloquear». Por eso la sesión no puede ni reinstalar el plugin.

**Solución**: reinstalar desde una terminal **fuera** de Claude Code (PowerShell, `cmd` o Git Bash):

```powershell
claude plugin uninstall claude@aecb
python3 install.py aecb-cc
```

`claude plugin update` no basta: no refresca la caché de un plugin de marketplace local. Después, abre una sesión
nueva y ejecuta `/aecb-doctor`.

**Prevención**: `audit_plugin_parity.py` falla si un script referenciado en `aecb-cc/hooks/hooks.json` o en el
`hooks.json` raíz no existe, así que un renombrado no llega a `main` con los hooks rotos. Lo que no evita es que una
caché antigua siga apuntando a nombres viejos. Desde #156, `PreToolUse` pasa por un único despachador con nombre
estable (`hook_pretool.py`, P-03 del REQ de parcheo): los guardas que se renombren por dentro ya no rompen la caché.

---

## 8. Depuración aislada de configuración y plugins por `stdin` (`#261`)

Utilidades específicas de **Claude Code** (asimetría declarada en [`harnesses.json`](../../../harnesses.json) respecto a Antigravity):

### 8.1. Aislar conflictos con `CLAUDE_CONFIG_DIR` y `--setting-sources user`

Cuando un hook, permiso o MCP no responde como se espera, descarta primero interferencias de configuración en dos pasos:

1. Arranque rápido sin personalizaciones: `claude --safe-mode`.
2. Si el problema persiste o sospechas de tus propios archivos de ajustes, crea un directorio limpio y lanza Claude Code aislando tanto el perfil de usuario (`CLAUDE_CONFIG_DIR`) como los archivos del proyecto (`--setting-sources user`, que excluye `.claude/settings.json`, `CLAUDE.md` y `.mcp.json`):

```bash
# Bash / Zsh (Linux, macOS, WSL)
mkdir -p ~/claude-clean/config
CLAUDE_CONFIG_DIR=~/claude-clean/config claude --setting-sources user
# Al terminar, vuelve a la configuración normal (la variable no persiste si se antepone al comando)
```

```powershell
# PowerShell (Windows)
New-Item -ItemType Directory -Force "$HOME\claude-clean\config" | Out-Null
$env:CLAUDE_CONFIG_DIR = "$HOME\claude-clean\config"
claude --setting-sources user
# Restaura el entorno habitual al terminar la prueba:
Remove-Item Env:CLAUDE_CONFIG_DIR
```

- Si el fallo **desaparece**, copia `~/.claude.json` y los archivos de `~/.claude/` uno a uno dentro del directorio limpio para aislar el culpable; si ninguno lo reproduce, vuelve al directorio del proyecto y ejecuta sin `--setting-sources user`.
- Si el fallo **persiste**, revisa ajustes gestionados con `/status`, variables de entorno activas, `claude doctor` y `python3 scripts/py/aecb.py aecb-doctor --harness claude`.

### 8.2. Configurar plugins sin secretos en la línea de comandos (`--values-stdin`)

A partir de Claude Code `v2.1.285`, `claude plugin configure` acepta el nombre **cualificado** `<plugin>@<marketplace>` y lee un objeto JSON por `stdin` mediante `--values-stdin`. Evita pasar credenciales o tokens con `--config KEY=VALUE` en `claude plugin install`, ya que quedan expuestos en `argv` y en el historial del shell:

```bash
# Ejemplo: inyecta un objeto JSON generado por tu gestor de secretos o script Python (sin literales en el repo)
python3 -c 'import json, os; print(json.dumps({"apiKey": os.environ["MY_PLUGIN_API_KEY"]}))' \
  | claude plugin configure my-plugin@my-marketplace --values-stdin
```

- Nunca imprimas secretos ni los guardes en archivos versionados ni en la línea de comandos.
- Para validar plugins en CI, `scripts/py/ci_local.py plugin-validate` y `scripts/py/mods_check.py` sondean `claude plugin validate --help` y añaden `--strict` automáticamente si el binario lo soporta (con fallback sin `--strict` y `SKIP` limpio `exit 0` cuando `claude` falta o no soporta el subcomando).
- Para mantenimiento recurrente dentro de una sesión interactiva (`/loop`), consulta la plantilla [`aecb-cc/project-template/.claude/loop.md`](../../../aecb-cc/project-template/.claude/loop.md) (respaldo global en `~/.claude/loop.md`; `install.py` conserva las personalizaciones existentes).
