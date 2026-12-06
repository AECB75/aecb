# SBOM, Firma Cosign y Niveles SLSA (`$0`)

## 1. Software Bill of Materials (SBOM)

- Generar en build reproducible formato **CycloneDX** o **SPDX** (por ejemplo con herramientas locales libres como `syft` o plugins de lenguaje) incluyendo componentes directos, transitivos, licencias y hashes SHA-256.
- Archivar el SBOM junto al artefacto de release bajo custodia SHA-256 (`secdev_supply_hygiene.py generate-manifest`).

## 2. Firma y verificación de artefactos (`Cosign`)

- Firmar imágenes/artefactos tras pasar calidad y seguridad, verificando en despliegue firma + digest inmutable `@sha256:...` (nunca `:latest`).
- En ausencia de KMS de pago, usar firma con clave controlada offline o verificación local de manifiestos SHA-256 sin romper presupuesto `$0`.

## 3. Procedencia y SLSA

- Objetivo recomendado: build automatizado, aislado, sin modificación manual del artefacto tras compilar (*Build L1/L2*), y trazabilidad del `git_commit` al paquete publicado.
