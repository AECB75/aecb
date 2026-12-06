---
description: UI - status line (model, branch, context, cost, local mode, task), desktop notifications, ccusage, VS Code extensions.
---

# aecb-ui

UI de Claude Code. Es el equivalente de la skill `aecb-ui` de `aecb`: los dos usan
`scripts/py/aecb_ui.py`, `aecb_statusline.py` y `aecb_notify.py`.

## Cuándo usarlo

- El usuario pide la status line, avisos de escritorio, `ccusage`, `/aecb-ui` o extensiones recomendadas.

## Uso

```text
/aecb-ui                       # estado: status line, avisos y ccusage
/aecb-ui config                # igual que sin argumentos (mismo subcomando que en Antigravity)
/aecb-ui statusline on|off     # --scope user (defecto) | project | local
/aecb-ui notify auto|on|off    # avisos de escritorio (Stop largo y Notification)
/aecb-ui ccusage on|off        # segmento "hoy $X" (solo si ccusage está en el PATH)
/aecb-ui usage [daily|monthly|session|blocks]
/aecb-ui vscode [--apply]      # extensiones recomendadas en .vscode/extensions.json
```

## Qué hacer

Script: `"${CLAUDE_PLUGIN_ROOT}/scripts/py/aecb_ui.py"` (en el repo aecb también vale
`scripts/py/aecb_ui.py`). Usa `python`, o `python3` si no existe. Ejecuta desde la
carpeta del repo en el que trabajas.

1. Sin argumentos o `config`: `aecb_ui.py status` y resume en una línea.
2. Con argumentos: `aecb_ui.py <argumentos>` tal cual. Si `statusline on` dice que ya hay otra
   status line, pregunta antes de repetir con `--force`.
3. `usage`: muestra la salida de `ccusage`. Si no está instalado, da la pista de instalación; no lo instales tú.

## Reglas

1. La configuración es `ui.*` de `aecb_config` (`AECB_UI_*` la sobrescribe); el plugin no guarda datos de nadie.
2. `ccusage` y las extensiones son opcionales y gratuitas; nunca se instalan solas.
3. Guía completa: `doc/04-operations/runbooks/MANUAL_ui.md`.

## Paridad

Antigravity: skill `aecb-ui` de `aecb`, con los mismos subcomandos, claves `ui.*` y variables `AECB_UI_*`.
Asimetrías: el editor de Antigravity no tiene status line (su CLI sí, con `statusline on --harness agy`), no hay
evento `Notification` (la status line del CLI lo suple) y `ccusage` no lee sus transcripts (`usage --harness agy`
da tokens estimados).
