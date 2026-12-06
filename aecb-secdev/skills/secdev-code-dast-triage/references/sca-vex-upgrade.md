# Triaje SCA en 7 Fases, VEX y Alcanzabilidad

## 1. Flujo SCA / Upgrade en 7 fases

1. Identificar paquete afectado, versión instalada y árbol directo vs transitivo desde el lockfile.
2. Confirmar si el paquete vulnerable está en alcance de **producción/runtime** o solo en desarrollo/test.
3. Evaluar **alcanzabilidad**: ¿invoca la aplicación la función o ruta vulnerable declarada en el advisory?
4. Comprobar si existe versión parcheada compatible sin ruptura (priorizar *minor/patch upgrade*).
5. Si no es actualizable de inmediato, aplicar mitigación o control compensatorio verificable en código o perímetro.
6. Documentar la exención temporal con evidencia **VEX** (`not_affected` / `under_investigation`) o análisis de alcanzabilidad en `EXCEPTIONS.md`, respetando fecha límite y separación `owner != approver` (`require_vex_or_reachability_for_waiver`).
7. Verificar en el siguiente ciclo de `supply_chain_audit.py` que la exención no haya caducado.

## 2. Advertencia de seguridad sobre `pip-audit -r` (`RNF-03`)

- Ejecutar `pip-audit -r requirements.txt` sobre dependencias no confiables puede disparar resolución y construcción de artefactos (`setup.py` / backends PEP 517), ejecutando código arbitrario del paquete.
- **Regla operativa**: auditar `requirements.txt` de orígenes no verificados únicamente dentro de un entorno efímero/sandbox aislado sin acceso a red interna ni credenciales, o usar escaneo estático sobre lockfiles ya resueltos (`--no-deps` / SBOM).
