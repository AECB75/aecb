# `aecb-mods` (paquete opt-in)

Paquete opcional de **mods TypeScript** para Claude Code (`v2.1.287+`) dentro del ecosistema **Anything Everything Can Believe (`aecb`)**.

```text
/plugin install aecb-mods --marketplace aecb
```

## Mods incluidos

1. **`token-weather`** (`session.start`, `turn.complete`, `ui.render` `AbovePrompt`):
   muestra una línea compacta de consumo y delta de contexto en los últimos `12` turnos.
2. **`blast-radius`** (`tool.call` `Bash`, `ui.render` `Pane`):
   intercepta comandos de alto impacto (`rm -rf`, `git reset --hard`, `git push --force`, `git clean -fd`, `DROP TABLE/DATABASE`),
   ejecuta inspección *read-only* acotada (`<= 2 s`, `<= 50` entradas) y falla en modo **fail-closed** (`{ deny }`) ante excepción o timeout.
3. **`replay-theater`** (`turn.start`, `tool.call` `Edit|Write`, `command.run` `replay`, `ui.render` `Pane`):
   captura hasta `25` ediciones del último turno y abre un panel navegable (`Prev`, `Next`, `Close`) al invocar `/replay`.

## Compatibilidad y seguridad

- Requiere **Claude Code `>= v2.1.287`** para cargar `"modules": ["./hooks/register.ts"]`.
- En modo *headless* (`claude -p`) o sin superficie gráfica no dibuja UI y degrada sin error.
- En Antigravity (`aecb-agy`) se declara asimetría: usar `aecb_statusline.py --plain --agent agy`, `hook_mode_guard.py` (`force_ask`) y `git diff`.
- Recomendación de gobernanza: activar `cc-plugin-sec-default` y `allowManagedModsOnly` en entornos gestionados.
- Desactivación inmediata ante incidencias: `--safe-mode`, `/plugin disable aecb-mods` o `"disableAllHooks": true`.
