---
name: devsecops-verification
description: "Run supply-chain, delegated SAST and release-gate checks under the repo security policy before a release."
metadata:
  origin: AECB
---

# DevSecOps Verification

## Cuándo usarla

- Antes de cerrar una release o un PR que toca dependencias, workflows, contenedores o configuración MCP.
- Cuando `ci_local.py` marca `supply_chain` o `sast` en `FAIL` o `DEGRADED`.

## Uso

Se carga sola cuando la tarea encaja con su `description`, o al pedirla por su nombre: `devsecops-verification`.

## Qué hacer

1. Política efectiva: `python <PLUGIN>/scripts/py/security_policy.py show`. Revisa `mode`, `fail_closed_on_missing` y `required_tools`.
2. Cadena de suministro: `python <PLUGIN>/scripts/py/supply_chain_audit.py [--sca]`. Lockfiles, registros, Actions por SHA, imágenes, MCP y SCA (`pip-audit`, `npm audit`, `govulncheck`, `trivy`).
3. SAST delegado: `python <PLUGIN>/scripts/py/sast_adapters.py`. Ejecuta `semgrep`, `bandit`, `gosec`, `gitleaks` y `trivy config` si están instalados y clasifica por `owasp_2025`, `cwe` y `kind` (`vulnerability` bloquea en `enforce`; `hotspot` pide revisión manual).
4. Excepciones: si un hallazgo se acepta, añade una fila a `EXCEPTIONS.md` con caducidad, control compensatorio y un `approver` distinto del `owner`. `python <PLUGIN>/scripts/py/security_governance.py check` (o `DOC-18`) lo valida.
5. Puerta de salida: rellena `VERIFICATION_MATRIX.md` con el triplete (`git_commit` = `HEAD`, `artifact`, `policy_sha256`) y el estado de cada control con prueba positiva y negativa. `python <PLUGIN>/scripts/py/security_governance.py release-gate` decide `APROBAR`, `APROBAR CON CONDICIONES` o `BLOQUEAR`.

### Cómo leer los resultados

- `FAIL`: bloquea. Corrige o documenta una excepción válida.
- `DEGRADED` (salida 75): sin red o timeout. No es un `PASS`: repite con red antes de aprobar.
- `WAIVED`: cubierto por una excepción vigente.
- Plantillas: `<PLUGIN>/doc/00-governance/templates/security/` (en claude, `templates/lifecycle/security/`).

## Reglas

- Si algo de aquí choca con `rules/AGENTS.md`, manda `rules/AGENTS.md`.
- No escribas datos de proyectos consumidores, credenciales ni PII en evidencias o informes.
- No reimplementes análisis OWASP con regex: usa las herramientas que el gate delega.
- La política del repo (`.governance/aecb-security.json`) solo endurece. No propongas relajarla en el repo; un rollback de emergencia va en `env.json` (`security.mode`) o `AECB_SECURITY_MODE`, en la máquina.

## Paridad

Misma skill en `aecb` y `claude` (perfil `generic`); los scripts son los mismos espejados por `sync_harness.py`.
