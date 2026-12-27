# Fase 1: Toma de requisitos e impacto — Abstracción de tracker (`$0`), bucle Stitch y gobernanza `DESIGN.md`

> **ID de Tarea**: `feat/aecb/tracker-stitch-design-system`
> **Fecha**: `2026-12-27` | **Autor/Rol**: `Antigravity / Arquitecto de Harness`
> **Estado**: `APROBADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/REQ_aecb_tracker_stitch_design_system.md`

---

## 0. Estado actual

| Pieza | Dónde | Hoy | Problema |
| :--- | :--- | :--- | :--- |
| Configuración externa | `scripts/py/aecb_config.py` | `PROJECT_KEYS` y `ENV_KEYS` no incluyen `tracker` ni `design`; `ENV_ONLY_KEYS` no blinda endpoints ni permisos de subida. | Sin configuración tipada ni frontera Zero Trust para trackers alternativos o herramientas de diseño externas. |
| Backlog y PR | `scripts/py/backlog*.py`, `scripts/py/complete_task_pr.py` | Acoplados 100 % a GitHub (`issue=<N>`, `Closes #N`, `gh`). | No admiten referencia aditiva a issues de Linear (`ENG-12`) ni guardas del plan gratuito (`250` issues / `2` equipos). |
| Plantillas y mapa documental | `scripts/py/docs_map.py`, `scripts/py/doc_templates.py` | Sin clave `design_system` ni plantilla agnóstica `DESIGN.md.tmpl` ni validador de secciones/secretos. | Cada consumidor improvisa formato de diseño sin gate contra fugas de credenciales ni compatible con Stitch. |
| Skills de ciclo de vida | `skills/engineering-lifecycle/SKILL.md`, `skills/shared-backlog/SKILL.md` | No documentan el bucle diseño ↔ código ni el uso opt-in de `tracker.provider`. | Falta guía estándar de privacidad (`allow_upload: false`) y trato `untrusted` para salidas de diseño/loops externos. |

## 1. Contexto y objetivos

- **Problema**: Integrar Linear (`$0`), el flujo iterativo Stitch / Stitch Loop y la gobernanza de `DESIGN.md` sin acoplar el motor `aecb` a un SaaS concreto, sin romper el flujo GitHub existente y sin infringir `budget = 0` ni `consumer_refs.py`.
- **Objetivo**: Añadir un puerto agnóstico `tracker` (`github | linear | dual`) con guardas `$0`, documentar el bucle diseño ↔ código `untrusted` en el ciclo de 6 etapas y publicar una plantilla + validador agnóstico de `DESIGN.md`.
- **Alcance**: `aecb_config.py`, `bookmarks.py`, `tracker_adapter.py`, soporte aditivo `linear=` en `backlog*.py` y `complete_task_pr.py`, `docs_map.py`, `doc_templates.py`, `design/DESIGN.md.tmpl`, skills, `harnesses.json`, `ADR-0011`, espejo `aecb-cc/` y tests TDD.
- **Fuera de alcance**: Autenticación OAuth de Linear, instalación global de CLIs externos, llamadas de red obligatorias, auto-merge y referencias a repositorios consumidores.

## 2. Requisitos funcionales

- **RF-01 (Config `tracker` y `design`)**: Aceptar `tracker` y `design` en `PROJECT_KEYS` y `ENV_KEYS` de `aecb_config.py`; mover `tracker.linear.api_url`, `tracker.linear.token_env`, `design.stitch.allow_upload`, `design.stitch.api_url` y `design.stitch.token_env` a `ENV_ONLY_KEYS`; advertir en `doctor_findings` ante `tracker.provider` inválido o `cost == "paid"` con `budget <= 0`.
- **RF-02 (Adaptador `tracker_adapter.py` `$0`)**: Proveer configuración inmutable (`github` por defecto, `cost: free`, `linear_issue_cap: 250`, `linear_warn_at: 200`), validación estricta de IDs Linear (`^[A-Z][A-Z0-9]{1,9}-[1-9]\d*$`), evaluación de cuota (`ok | warn | blocked`), cursor incremental en `bookmarks.py` (`tracker_linear_sync`) y formateo de referencias de PR (`Closes #N` y/o `Linear: KEY-N`).
- **RF-03 (Soporte aditivo en backlog y PR)**: Parsear `linear=<KEY-N>` en comentarios `<!-- aecb-task: ... -->`, aceptar `--linear` en `backlog.py add` y `complete_task_pr.py`, leer `linear` de `.governance/active-issue.json` y añadir `- Linear: <ID>` de forma idempotente sin alterar el comportamiento actual de GitHub.
- **RF-04 (Plantilla y validador `DESIGN.md`)**: Añadir `design_system: "DESIGN.md"` en `docs_map.py` (v1/v2) y `design_template` en v2; crear `doc/00-governance/templates/design/DESIGN.md.tmpl` compatible con `design-md` de Stitch; añadir `check_design_md` y `check_design_system` en `doc_templates.py` validando secciones ES/EN no vacías y ausencia de secretos.
- **RF-05 (Gobernanza de Stitch y Linear en skills y registro)**: Documentar el bucle diseño ↔ código en `engineering-lifecycle`, el uso de `tracker.provider` en `shared-backlog`, y la asimetría de plugins externos en `harnesses.json`.

## 3. Requisitos no funcionales

- **Rendimiento**: Python `3.12+` stdlib pura; complejidad cognitiva `<= 15`, `<= 7` parámetros, cero literales duplicados `>= 3x`, ficheros `<= 400` líneas (objetivo).
- **Seguridad**: Cero tokens ni URLs en `.governance/aecb.json`; `design.stitch.allow_upload` protegido en `ENV_ONLY_KEYS`; salidas de Stitch Loop tratadas como datos `untrusted` que solo alimentan propuestas en `IDEAS.md` o `To-Do`; escaneo de secretos en `DESIGN.md`.
- **Coste**: `0 $` por defecto (`cost: free`). Sin dependencias nuevas ni GitHub Actions.

## 4. Impacto y retrocompatibilidad

- **Contratos afectados**: Claves opcionales nuevas en `.governance/aecb.json`, `.governance/docs-map.json`, comentarios `aecb-task` y flags CLI `--linear`.
- **¿Rompe algo?**: `NO`. 100 % aditivo; repos sin configuración `tracker` o `DESIGN.md` mantienen comportamiento idéntico.
- **Rollback**: `git revert <sha-del-squash>` y `python scripts/py/sync_harness.py`.

## 5. Criterios de aceptación

- [ ] **CA-01**: Dado un repo sin `tracker`, cuando se ejecutan `backlog.py`, `tracker_adapter.py status` y `complete_task_pr.py`, entonces usan `github` y preservan `Closes #N`.
- [ ] **CA-02**: Dado `active_issues=199|200|250`, cuando se evalúa la cuota Linear, entonces devuelve `ok` (`exit 0`), `warn` (`exit 0`) y `blocked` (`exit 1`) respectivamente.
- [ ] **CA-03**: Dado `DESIGN.md` válido (ES/EN), incompleto o con secretos, cuando se ejecuta `doc_templates.py check`, entonces aprueba el válido y rechaza los inválidos.
- [ ] **CA-04**: Dado el repo `aecb` tras los cambios, cuando se ejecutan `ci_local.py run`, `sync_harness.py --check` y `consumer_refs.py`, entonces todos devuelven `exit 0`.

## 6. Paridad antigravity ↔ claude

Los módulos Python stdlib (`tracker_adapter.py`, `aecb_config.py`, `doc_templates.py`, `docs_map.py`, `backlog*.py`, `complete_task_pr.py`), las skills y `design/DESIGN.md.tmpl` se espejan en `aecb-cc/` mediante `sync_harness.py`. La asimetría de los plugins externos de Antigravity (Linear y Stitch) se declara explícitamente en `harnesses.json`.

## 7. Preguntas abiertas

- **P-01**: ¿Cuándo activar `tracker.provider: "linear"` o `"dual"`? Por defecto: mantener `"github"` hasta completar OAuth manual del plugin y confirmar `<= 2` equipos / `<= 250` issues activas.

## 8. Referencias

- `doc/06-backlog/plans/PLAN_aecb_tracker_stitch_design_system.md`
- `doc/06-backlog/plans/DAFO_PLAN_aecb_tracker_stitch_design_system.md`
- `doc/02-adr/ADR_aecb_0011_tracker_abstraction_stitch_loop_and_design_md.md`
