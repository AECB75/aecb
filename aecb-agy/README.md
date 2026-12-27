# `aecb-agy` — Anything Everything Can Believe for Google Antigravity

> Parte del ecosistema agnóstico [`aecb`](../README.md) (`ADR-0009`).

`aecb-agy` es el plugin base para **Google Antigravity & Gemini CLI**, construido a partir del núcleo genérico de `aecb` con activación progresiva de skills, reglas Tier 1 optimizadas para presupuesto de contexto, hooks de seguridad `PreToolUse`/`PostToolUse`/`Stop`, línea base SRE y paridad completa con `aecb-cc`.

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
