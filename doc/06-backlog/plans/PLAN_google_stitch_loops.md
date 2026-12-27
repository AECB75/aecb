# Fase 2: Plan de acción, diseño y TDD — Google Stitch Loops

> **ID de Tarea**: `feat/aecb/google-stitch-loops` (#332)
> **Fecha**: `2026-12-27` | **Autor/Rol**: `Claude / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_google_stitch_loops.md`

---

## 0. Estado actual

Se reutilizan `aecb_config.paid_allowed()` y `paid_skills()`, que ya filtraban el perfil `all`, y el escáner MCP de `security_audit.py`.

## 1. Contexto y objetivos

- **Problema**: ver `REQ_google_stitch_loops.md`.
- **Objetivo**: una sola función decide qué skills de pago se ocultan.
- **Alcance**: los ficheros de la sección 3.
- **Fuera de alcance**: cambios en el proxy MCP de `aecb-llm`.

## 2. Diseño

```mermaid
flowchart LR
    Cost["SKILL.md: cost"] --> Blocked["stack_profiles.blocked_paid_skills()"]
    Budget["AECB_BUDGET"] --> Blocked
    Blocked --> Sync["aecb_sync (agy)"]
    Blocked --> Catalog["expected_catalog (doctores)"]
    Budget --> Router["skill_router (clave de caché)"]
    Cost --> Router
    Cost --> Packs["sync_harness.plan_packs: extras"]
```

## 3. Pasos (TDD)

- [x] **RED**: `scripts/py/tests/test_google_stitch_loops.py`.
- [x] **GREEN**: `stack_profiles.py`, `aecb_sync.py`, `skill_router.py`, `sync_harness.py`, `security_audit.py`, `audit_plugin_parity.py`, `workflow_skeleton.py` y las 4 skills.
- [x] **REFACTOR**: `aecb_sync.py` usa la misma función en el perfil `all` y en los demás.
- [x] **VERIFY**: gates de `ci_local.py`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Un solo punto decide el filtro de pago. | `F-01` |
| **Debilidades** | Dos skills más en el perfil `generic`. | `D-01` |
| **Oportunidades** | Prototipos con el sistema de diseño del repo a coste cero. | `O-01` |
| **Amenazas** | Google puede cambiar el MCP, el precio o el acceso. | `A-01` |

- **Veredicto**: `GO`.

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Skill de pago en `extras` de `aecb-cc` | Espejo distinto según el presupuesto | Instalar `extras` a mano | Ninguno: el espejo versionado no cambia por máquina |
| Skills propias en español | Instalar las de Google con `npx` | Mantenerlas | Pueden quedarse atrás respecto al original |
| Tratar *Stitch Loop* como `paid` | `free` durante la lista de espera | No se sugiere con 0 $ | Revisar cuando haya precio |

## 6. Riesgos y rollback

- **Riesgo**: falsos positivos en cabeceras. **Mitigación**: solo nombres sensibles, esquemas `Bearer`/`Basic` o prefijos de token conocidos.
- **Rollback**: `git revert <sha-del-squash>` y `python scripts/py/sync_harness.py`.

## 7. Criterios de aceptación

- [x] **CA-01**: Todos los CA de `REQ_google_stitch_loops.md` están cubiertos por tests en verde.

## 8. Paridad antigravity ↔ claude

Ver la sección 6 de `REQ_google_stitch_loops.md`.

## 9. Preguntas abiertas

- **P-01**: Ninguna que bloquee.

## 10. Referencias

- `doc/06-backlog/plans/REQ_google_stitch_loops.md`
- `doc/05-changelog/DOCS_google_stitch_loops.md`
