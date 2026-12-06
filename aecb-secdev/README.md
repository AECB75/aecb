# `aecb-secdev` — Addon de Desarrollo Seguro SDLC (`aecb`)

> Plugin opcional multi-harness y autocontenido del ecosistema [`aecb`](../README.md) (`ADR-0009`).

`aecb-secdev` reúne flujos agnósticos de ingeniería de desarrollo seguro de extremo a extremo con presupuesto estricto **`0 $`** (solo Python `>= 3.10` stdlib): modelado de riesgos (`3x3` y límites Zero Trust), controles AppSec (OWASP Top 10:2025, API Security:2023, OAuth2/JWT, parsers y memoria), triaje SAST/SCA/VEX, higiene de cadena de suministro, auditoría pasiva HTTP de cabeceras y cookies en entorno local, privacidad y esquema de logs de auditoría, más plantillas de acta y rollback seguro con contención.

Funciona de forma **autónoma** sin requerir `aecb-agy` ni `aecb-cc` instalados y se integra con `DOC-18` (`security_governance.py`) cuando el núcleo está presente.

## Instalación

```powershell
pwsh -NoProfile -File ../install.ps1 -Target aecb-secdev
```

```bash
../install.sh aecb-secdev
```

```text
/plugin install aecb-secdev --marketplace ACB75/aecb
```

## Licencia

Distribuido bajo licencia [`MIT`](../LICENSE).
