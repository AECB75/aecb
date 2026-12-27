# Fase 2: Plan de acción, diseño y TDD — Abstracción de tracker (`$0`), bucle Stitch y gobernanza `DESIGN.md`

> **ID de Tarea**: `feat/aecb/tracker-stitch-design-system`
> **Fecha**: `2026-12-27` | **Autor/Rol**: `Antigravity / Arquitecto de Harness`
> **Estado**: `LISTO PARA EJECUCIÓN`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_aecb_tracker_stitch_design_system.md` (requisitos en `REQ_aecb_tracker_stitch_design_system.md`)

---

## 0. Estado actual

Se reutilizan `aecb_config.py` (3 capas y `ENV_ONLY_KEYS`), `bookmarks.py` (cursores atómicos e idempotentes), `backlog_store.py`/`backlog_gh.py`/`backlog.py` (parser de `TODO.md` y CLI), `complete_task_pr.py` (plan de PR), `docs_map.py` (rutas parametrizadas), `doc_templates.py` (auditoría de plantillas) y `sync_harness.py` (espejo `aecb-cc/` y addons). Solo se añade un módulo compacto `tracker_adapter.py` y la plantilla `doc/00-governance/templates/design/DESIGN.md.tmpl`.

## 1. Contexto y objetivos

- **Problema**: Soportar Linear (`$0`), el bucle Stitch y `DESIGN.md` de forma agnóstica, segura y retrocompatible.
- **Objetivo**: Implementar la Opción C (`tracker.provider: github | linear | dual`), blindar claves sensibles en `ENV_ONLY_KEYS`, validar `DESIGN.md` en `doc_templates.py` y reflejar las guías en skills y ADR-0011.
- **Alcance**: Módulos Python stdlib, tests TDD, plantilla `DESIGN.md.tmpl`, skills, `harnesses.json`, `sync_harness.py`, `ADR-0011`, `STATUS.md` y `LOG.md`.
- **Fuera de alcance**: Llamadas de red en tests, credenciales reales, instalación de CLIs externos y auto-merge.

## 2. Diseño

```mermaid
flowchart LR
    Config[".governance/aecb.json + env.json"] --> Adapter["tracker_adapter.py ($0 guards)"]
    Adapter --> Bookmarks[".agents/bookmarks.json"]
    Adapter --> Backlog["backlog*.py (issue= / linear=)"]
    Adapter --> PR["complete_task_pr.py"]
    DesignTmpl["design/DESIGN.md.tmpl"] --> Validator["doc_templates.py check"]
    DocsMap["docs_map.py (design_system)"] --> Validator
    Stitch["Stitch / Loop (untrusted)"] -.->|"solo IDEAS / To-Do"| Backlog
```

- **Patrones**: Puerto/Adaptador ligero sin dependencias externas; *fail-open* controlado en detección de metadatos y *fail-closed* en cuota dura (`>= 250`) y fugas de secretos.
- **Tipado e inmutabilidad**: Dataclasses `frozen=True` (`TrackerConfig`, `QuotaStatus`), sin `Any` innecesario ni efectos colaterales al importar.

## 3. Pasos (TDD)

- [ ] **RED**: Crear `scripts/py/tests/test_tracker_adapter.py` y ampliar `test_aecb_config.py`, `test_doc_templates.py` y `test_docs_map.py`; ejecutar `pytest` y confirmar fallos esperados.
- [ ] **GREEN**: Implementar cambios en `aecb_config.py`, `bookmarks.py`, `tracker_adapter.py`, `backlog_store.py`, `backlog_gh.py`, `backlog.py`, `complete_task_pr.py`, `docs_map.py`, `doc_templates.py`, `doc/00-governance/templates/design/DESIGN.md.tmpl`, skills, `harnesses.json`, `sync_harness.py` y docs (`ADR-0011`, `STATUS.md`, `LOG.md`).
- [ ] **REFACTOR**: Revisar complejidad cognitiva (`<= 15`), literales compartidos (`S1192`), longitud de ficheros (`<= 400` líneas) y ejecutar `sync_harness.py`.
- [ ] **VERIFY**: Ejecutar `sync_harness.py --check`, `markdown_lint.py --check`, `consumer_refs.py`, `ci_local.py run` y `complete_task_pr.py --review-only` con `exit 0`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Reutiliza `aecb_config`, `bookmarks` y `doc_templates`; retrocompatibilidad 100 % con GitHub; `$0` estricto. | `F-01` |
| **Debilidades** | Los plugins externos de Linear/Stitch solo residen en Antigravity (asimetría documentada frente a Claude Code). | `D-01` |
| **Oportunidades** | Permite adoptar Linear para triage ejecutivo y Stitch para exploración UI con el mismo contrato `DESIGN.md`. | `O-01` |
| **Amenazas** | Tope de 250 issues activas de Linear o filtración accidental de secretos en `DESIGN.md` (mitigado por guardas automáticas). | `A-01` |

- **Veredicto**: `GO` (ver detalle en `DAFO_PLAN_aecb_tracker_stitch_design_system.md`).

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| `tracker.provider` opcional (`github` default) | Sustituir GitHub por Linear | ~220 líneas Python stdlib | Mantener dos campos opcionales (`issue`, `linear`) |
| `design/DESIGN.md.tmpl` en subcarpeta | Poner en raíz de `templates/` | 1 plantilla + espejo | Ninguno (`check_dir` solo escanea raíz) |
| Salidas Stitch Loop como `untrusted` | Permitir PR/merge autónomo | Revisión humana previa | Evita deriva y bypass de gates locales |

## 6. Riesgos y rollback

- **Riesgo**: Desincronización del espejo `aecb-cc/` o `aecb-llm/`. **Mitigación**: Ejecutar `sync_harness.py` y validar con `--check`.
- **Riesgo**: Referencias a consumidores en plantillas o docs. **Mitigación**: Validar con `consumer_refs.py` (`exit 0`).
- **Rollback**: `git revert <sha-del-squash>` y `python scripts/py/sync_harness.py`.

## 7. Criterios de aceptación

- [ ] **CA-01**: Todos los CA de `REQ_aecb_tracker_stitch_design_system.md` están cubiertos por tests en verde.

## 8. Paridad antigravity ↔ claude

`sync_harness.py` espeja `tracker_adapter.py`, `design/DESIGN.md.tmpl`, módulos editados y skills hacia `aecb-cc/`, y `aecb_config.py` hacia `aecb-llm/`. La asimetría de plugins externos se documenta en `harnesses.json`.

## 9. Preguntas abiertas

- **P-01**: ¿Añadir sincronizador GraphQL opcional en stdlib cuando se autentique Linear? Por defecto: no hasta que se requiera fuera de Antigravity MCP.

## 10. Referencias

- `doc/06-backlog/plans/REQ_aecb_tracker_stitch_design_system.md`
- `doc/06-backlog/plans/DAFO_PLAN_aecb_tracker_stitch_design_system.md`
- `doc/02-adr/ADR_aecb_0011_tracker_abstraction_stitch_loop_and_design_md.md`
