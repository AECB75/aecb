# `aecb-agy` — Anything Everything Can Believe for Google Antigravity

> Parte del ecosistema agnóstico [`aecb`](../README.md) (`ADR-0009`).

`aecb-agy` es el plugin de optimización para **Google Antigravity & Gemini CLI**, centrado en hooks (`SessionStart`, `UserPromptSubmit`, `PreToolUse`, `PostToolUse`, `Stop`), `aecb-doctor` (`DOC-01..22`), `aecb-ui`, `agent-self-evaluation`, `self_improve*.py`, instintos, `harness_audit.py`, `prompt_audit.py` y kernel mínimo compartido. El workflow de implementación (`lifecycle`, `backlog`, `PR`, `docs-governance`, `stitch-loop`) vive en el addon dual [`aecb-factory`](../aecb-factory/README.md) (`ADR-0013`).

## Instalación

```bash
# Multiplataforma (Windows, Linux/WSL, macOS): perfil Tier 1 recomendado (~/.gemini/config/plugins/aecb-agy)
python3 ../install.py aecb-agy --profile minimal

# Catálogo completo
python3 ../install.py aecb-agy --profile full
```

```text
/plugin install aecb-agy --marketplace AECB75/aecb
```

## Licencia

Distribuido bajo licencia [`MIT`](../LICENSE).
