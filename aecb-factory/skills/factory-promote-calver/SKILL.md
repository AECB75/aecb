---
name: factory-promote-calver
description: "Promoción fast-forward atómica del commit probado y cálculo/validación de tags CalVer forward-only (vYYYY.MM.DD.N)."
---

# Promoción Fast-Forward y Releases CalVer (`factory-promote-calver`)

## Cuándo usarla

Al promover un commit verificado de `main` a `sandbox` (o entre ramas declaradas) y al calcular o validar un tag de release CalVer *forward-only* (`vYYYY.MM.DD.N`).

## Uso

- `python "<FACTORY_ROOT>/scripts/py/factory_promote.py" check --repo . --source main --target sandbox --skip-docs-only`
- `python "<FACTORY_ROOT>/scripts/py/factory_promote.py" promote --repo . --source main --target sandbox --commit <sha> --skip-docs-only --apply`
- `python "<FACTORY_ROOT>/scripts/py/factory_calver.py" next --repo . --json`
- `python "<FACTORY_ROOT>/scripts/py/factory_calver.py" validate --repo . --tag vYYYY.MM.DD.N`

## Qué hacer

1. Verificar con `factory_promote.py check` que el commit exacto pertenece a la rama fuente y es descendiente directo del destino.
2. Si el cambio es solo documentación y `--skip-docs-only` está activo, omitir el redespliegue y registrar el estado `SKIP_DOCS_ONLY`.
3. Ejecutar `factory_promote.py promote --apply` únicamente sobre el commit probado en verde (`git update-ref` atómico).
4. Calcular el siguiente tag con `factory_calver.py next` y validarlo con `validate` antes de etiquetar.

## Reglas

- Prohibido forzar el avance de ramas divergidas (`DIVERGED` bloquea con `exit 1`).
- Los tags CalVer son estrictamente *forward-only*: no se reutilizan ni retroceden fechas.

## Paridad

Claude Code: skill homónima `factory-promote-calver` en `aecb-factory` y comando `/factory-promote`.

## Gotchas

- `factory_promote.py` actualiza la referencia local; el envío remoto (`git push`) sigue sujeto a las guardas `pre-push` y credenciales acotadas del pipeline.
- Los tags no CalVer existentes en el repositorio se ignoran al calcular la secuencia diaria.
