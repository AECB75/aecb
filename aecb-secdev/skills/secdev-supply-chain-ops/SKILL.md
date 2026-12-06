---
name: secdev-supply-chain-ops
description: "Seguridad de cadena de suministro: dependency confusion, SBOM/Cosign/SLSA, runners CI y respuesta en 8 pasos a fugas."
---

# Cadena de Suministro Segura y Respuesta Operativa (`secdev-supply-chain-ops`)

## Cuándo usarla

Al configurar registros `.npmrc`/`pip`, pipelines CI, firma de artefactos (`SBOM`/`Cosign`/`SLSA`), custodia de evidencias SHA-256 o responder ante exposición accidental de credenciales.

## Uso

- Guías en `references/`:
  - [references/dependency-confusion-runners.md](references/dependency-confusion-runners.md)
  - [references/sbom-cosign-slsa.md](references/sbom-cosign-slsa.md)
  - [references/secret-leak-8steps-rotation.md](references/secret-leak-8steps-rotation.md)
- Escáner complementario y custodia SHA-256 `$0`:
  `python "<SECDEV_ROOT>/scripts/py/secdev_supply_hygiene.py" scan --root .`

## Qué hacer

1. Comprobar que `.npmrc` declare `@scope:registry` + `ignore-scripts=true` y que no haya `--extra-index-url` sin ámbito privado controlado.
2. Auditar workflows CI evitando runners `self-hosted` persistentes no aislados, flags `--privileged` o `pull_request_target` sin guardrails.
3. Ante fuga de secretos, seguir el protocolo en 8 pasos con rotación doble `A+B` y emitir/verificar manifiesto de custodia SHA-256 de evidencias.

## Reglas

- No duplicar lockfiles ni SHA-40 de Actions: delegar esa base a `supply_chain_audit.py` (`DOC-18`) cuando esté presente.
- Jamás copiar credenciales reales en tickets, actas o logs de incidente.

## Paridad

Claude Code: skill homónima `secdev-supply-chain-ops` en `aecb-secdev` y comando `/secdev-check`.
