# `aecb-agy` — Anything Everything Can Believe for Google Antigravity

> Parte del ecosistema agnóstico [`aecb`](../README.md) (`ADR-0009`).

`aecb-agy` es el plugin base para **Google Antigravity & Gemini CLI**, construido a partir del núcleo genérico de `aecb` con activación progresiva de skills, reglas Tier 1 optimizadas para presupuesto de contexto, hooks de seguridad `PreToolUse`/`PostToolUse`/`Stop`, línea base SRE y paridad completa con `aecb-cc`.

## Instalación

```powershell
# Windows (PowerShell 7+): perfil Tier 1 recomendado (~/.gemini/config/plugins/aecb-agy)
pwsh -NoProfile -File ../install.ps1 -Target aecb-agy -Profile minimal

# Catálogo completo
pwsh -NoProfile -File ../install.ps1 -Target aecb-agy -Profile full
```

```bash
# Linux / WSL / macOS
../install.sh aecb-agy
```

```text
/plugin install aecb-agy --marketplace ACB75/aecb
```

## Licencia

Distribuido bajo licencia [`MIT`](../LICENSE).
