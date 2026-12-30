# Architecture Decision Records — AECB / Anything Everything Can Believe (`doc/02-adr/README.md`)

> **Registro Canónico de Decisiones de Arquitectura**  
> Mapa Documental: [`doc/INDEX.md`](../INDEX.md) | Contrato: [`.governance/docs-map.json`](../../.governance/docs-map.json)

---

## 1. Decisiones de Arquitectura Formales (ADR)

| ADR | Título | Estado | Fecha |
| :--- | :--- | :---: | :---: |
| [**0001**](ADR_aecb_0001_two_tier_global_plugin_and_project_scaffolding.md) | Arquitectura en dos niveles: Plugin Global (`aecb`) y Scaffolding por Proyecto (`.agents/`) | `superseded` (Nivel 2 → 0004) | 2026-10-24 |
| [**0002**](ADR_aecb_0002_multi_harness_architecture_and_agent_runtime_design.md) | Arquitectura Multi-Harness y Diseño de Runtimes de Agentes Autónomos (`claude` vs `aecb`) | `accepted` | 2026-11-01 |
| [**0003**](ADR_aecb_0003_doc_structure_v2_and_manual_parity.md) | Arquitectura Documental `/doc` v2, `.governance/docs-map.json` Parametrizado y Paridad Manual | `accepted` | 2026-11-20 |
| [**0004**](ADR_aecb_0004_stack_profiles_declared_by_consumer_repo.md) | Perfiles de Stack Declarados por el Repositorio Consumidor (Plugin Desacoplado) | `accepted` | 2026-11-21 |
| [**0005**](ADR_aecb_0005_shared_backlog_multi_harness.md) | Backlog Compartido entre Claude Code y Antigravity | `accepted` | 2026-11-21 |
| [**0006**](ADR_aecb_0006_agent_worktrees.md) | Un Worktree Fijo por Agente y Reciclado tras el Merge | `accepted` | 2026-11-22 |
| [**0007**](ADR_aecb_0007_rename_and_harness_registry.md) | Rename a `aecb` y Registro de Harnesses | `accepted` | 2026-12-03 |
| [**0008**](ADR_aecb_0008_aecb_llm_connector.md) | Conector LLM Genérico como Addon Opcional `llm` | `accepted` | 2026-12-04 |
| [**0009**](ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md) | Nomenclatura canónica `aecb-*` para los 4 plugins, distribución propia y contrato multi-addon | `accepted` | 2026-12-06 |
| [**0010**](ADR_aecb_0010_branching_strategy_archetypes.md) | Arquetipos de Estrategia de Ramas Git (`tbd-tags` / `tbd-env-ff`) y Promoción Fast-Forward | `accepted` | 2026-12-25 |
| [**0011**](ADR_aecb_0011_tracker_abstraction_stitch_loop_and_design_md.md) | Abstracción opcional de tracker (`$0`), bucle Stitch `untrusted` y gobernanza `DESIGN.md` | `accepted` | 2026-12-27 |
| [**0012**](ADR_aecb_0012_aecb_factory_software_factory_addon.md) | Addon opcional `aecb-factory` de Software Factory agnóstica (`$0`) | `accepted` | 2026-12-27 |
| [**0013**](ADR_aecb_0013_factory_workflow_split_and_harness_refocus.md) | Split del workflow de implementación hacia `aecb-factory` y refocus de `aecb-agy`/`aecb-cc` | `proposed` | 2026-12-30 |

---

## 2. Informes y Planes Arquitectónicos Complementarios

| Documento | Descripción / Alcance | Estado |
| :--- | :--- | :---: |
| [**Plan de Documentación**](ADR_aecb_plan_documentacion_arquitectura_harness.md) | Plan de requisitos y diseño arquitectónico para la documentación integral del arnés | `accepted` |
| [**Informe de Abstracción Multi-Proyecto**](ADR_aecb_informe_abstraccion_reutilizable_n_proyectos.md) | Análisis de desacoplamiento para reutilización en $N$ proyectos o clientes externos | `accepted` |
