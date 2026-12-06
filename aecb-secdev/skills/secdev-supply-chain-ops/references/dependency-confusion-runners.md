# Dependency Confusion, Higiene de Registros y Runners CI

## 1. Prevención de Dependency Confusion

- **npm / pnpm / yarn (`.npmrc`)**: asociar explícitamente todo paquete interno a su ámbito (`@org:registry=https://...`) y fijar `ignore-scripts=true` salvo lista blanca justificada.
- **Python (`pip.conf` / `requirements*.txt`)**: evitar `--extra-index-url` sin alcance aislado; preferir un único proxy/registro privado que consolide internos y públicos, o `--index-url` dedicado por entorno controlado.
- **Integridad adicional**: delegar lockfiles y Actions SHA-40 en `scripts/py/supply_chain_audit.py` y ejecutar `secdev_supply_hygiene.py scan` para `.npmrc`, `extra-index-url` y runners CI.

## 2. Higiene de Runners y Triggers CI

- **Runners `self-hosted`**: usar instancias efímeras por job (destruidas al finalizar), sin caché ni credenciales persistentes compartidas entre ramas públicas y privadas.
- **Contenedores**: prohibir `--privileged`, montaje del socket Docker en builds no confiables o elevación de capacidades Linux.
- **`pull_request_target`**: evitar ejecutar código del fork bajo contexto privilegiado; exigir `environment` con aprobación humana y `permissions` mínimas si se usa para etiquetas o comentarios.
