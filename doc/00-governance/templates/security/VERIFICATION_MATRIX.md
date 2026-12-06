# Matriz de verificación (`release-gate`)

Decide si un candidato sale o no. `python security_governance.py release-gate` la evalúa y sale con `1` si la decisión es `BLOQUEAR`.

## Candidato

Las evidencias valen solo para este triplete. Si `git_commit` no es el `HEAD` actual o `policy_sha256` no es el SHA-256 de `.governance/aecb-security.json` (`none` si el repo no tiene política), todos los controles pasan a `Pendiente`.

| git_commit | artifact | policy_sha256 |
| :--- | :--- | :--- |
| 0000000 | nombre-del-artefacto | none |

## Controles

Estados: `Cumple`, `Incumple`, `Pendiente`, `No aplicable` (este último con justificación). Un control obligatorio en `Cumple` necesita prueba positiva y negativa.

| id | control | obligatorio | estado | prueba_positiva | prueba_negativa | justificacion |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| VC-01 | Gate de cadena de suministro (`supply_chain_audit.py`) sin bloqueos | sí | Pendiente | | | |
| VC-02 | SAST delegado (`sast_adapters.py`) sin vulnerabilidades bloqueantes | sí | Pendiente | | | |
| VC-03 | Excepciones vigentes y aprobadas por otra persona | sí | Pendiente | | | |
| VC-04 | Restauración de copias y destinos secundarios verificada (p. ej. ciclo purga/restore de `secdev-qa-release-gate`) | no | Pendiente | | | |
| VC-05 | Registro y alertado de eventos de seguridad de extremo a extremo (`secdev-privacy-logging` / `secdev_log_schema_check.py`) | no | Pendiente | | | |

## Decisión de salida

- Un control obligatorio en `Incumple` o `Pendiente`: **BLOQUEAR** (sin promedios).
- Solo controles opcionales abiertos: **APROBAR CON CONDICIONES** (con fecha y responsable).
- Todo lo obligatorio en `Cumple` o `No aplicable` justificado: **APROBAR**.

## Rollback seguro

Si el candidato corrige una vulnerabilidad y hay que revertirlo, no se vuelve a la versión vulnerable sin una contención previa (desactivar el flujo afectado o un control compensatorio). La nueva evidencia se registra aquí con un candidato nuevo.
