---
name: aecb-ui
description: "UI status in one line (branch, local mode, task), desktop notifications, VS Code extension recommendations."
metadata:
  origin: AECB
  cost: free
---

# aecb-ui

UI de Antigravity. Es el equivalente del comando `/aecb-ui` de Claude Code: los dos
usan `<PLUGIN>/scripts/py/aecb_ui.py`, `aecb_statusline.py` y `aecb_notify.py`.

## Cuándo usarla

- El usuario pide "estado", "status line", `/aecb-ui`, avisos de escritorio o extensiones recomendadas.

## Uso

Mismos subcomandos que `/aecb-ui` de Claude Code; los que Antigravity no puede tener lo dicen.

```text
/aecb-ui                       # estado en una línea: rama | contexto | modo local | épica y tarea
/aecb-ui config                # configuración ui.* y si los avisos están activos aquí
/aecb-ui notify auto|on|off    # avisos de escritorio al terminar (hook Stop)
/aecb-ui vscode [--apply]      # extensiones recomendadas (TODO, Git) en .vscode/extensions.json
/aecb-ui usage [daily|monthly|session]  # tokens estimados por día, mes o sesión (sin coste en $)
/aecb-ui statusline on|off     # status line del CLI de Antigravity (no del editor)
/aecb-ui ccusage               # no aplica en Antigravity (ver Paridad)
```

## Qué hacer

Scripts en `<source_repo>/scripts/py/`, con `source_repo` de
`~/.gemini/config/plugins/antigravity/.aecb-install.json` (en el repo aecb, `scripts/py/`).
Ejecuta desde la carpeta del repo en el que trabajas.

1. Sin argumentos: `aecb_statusline.py --plain --agent agy` y muestra la línea tal cual. El contexto es la
   estimación de `session_token_monitor.py` frente a su umbral de `/compact`, con los mismos colores y umbrales
   (`ui.context_warn_pct`, `ui.context_crit_pct`).
2. `config`: `aecb_ui.py status --harness agy`.
3. `notify`, `vscode`: `aecb_ui.py <argumentos>`.
4. `usage [daily|monthly|session]`: `aecb_ui.py usage <informe> --harness agy` y muestra la tabla tal cual.
   Lee los transcripts de `~/.gemini/antigravity/brain/` con `session_token_monitor.py`; no llama a ninguna API.
5. `statusline on|off`: `aecb_ui.py statusline <on|off> --harness agy`. Escribe en
   `~/.gemini/antigravity-cli/settings.json`; con ella llegan el aviso de confirmación y la duración del turno.
6. `ccusage`: di en una línea por qué no aplica (Paridad).

## Reglas

1. La configuración es `ui.*` de `aecb_config`; el plugin no guarda datos de nadie.
2. Las extensiones son opcionales y gratuitas (Open VSX); no las instales sin que el usuario lo pida.
3. Guía completa: `doc/04-operations/runbooks/MANUAL_ui.md`.

## Paridad

Claude Code: comando `/aecb-ui` de `claude`. Mismos scripts, claves `ui.*` y variables `AECB_UI_*`.
Asimetrías: el editor de Antigravity no tiene status line (el CLI sí). Sin la del CLI no hay aviso de permiso y
`Stop` avisa sin medir el turno. `ccusage` solo lee transcripts de Claude Code: `usage` da tokens estimados, sin coste en $.
