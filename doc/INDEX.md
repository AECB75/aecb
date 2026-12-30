# Índice Maestro de Documentación y Gobernanza (`/doc` v2)

> **Espina Dorsal Documental**: Repositorio [AECB75/aecb](https://github.com/AECB75/aecb)  
> **Versión del Esquema**: `2.0.0` | **Última Actualización**: 2026-12-06

---

## 1. Raíz Operativa y Contrato Documental (`doc/`)

- 📑 **[`doc/INDEX.md`](INDEX.md)**: Este índice maestro de navegación (sustituye al antiguo README duplicado en `doc/`).
- 🧭 **[`doc/CONTEXT.md`](CONTEXT.md)**: Vocabulario estable de dominio, arquitectura Two-Tier y límites de módulos.
- 🚦 **[`doc/STATUS.md`](STATUS.md)**: Métricas de calidad, SonarQube Rating A, cobertura `pytest` y presupuesto de tokens.
- 📜 **[`doc/LOG.md`](LOG.md)**: Registro histórico append-only de hitos arquitectónicos e incidentes materiales.
- ⚙️ **[`.governance/docs-map.json`](../.governance/docs-map.json)**: Contrato v2 de rutas resuelto por [`scripts/py/docs_map.py`](../scripts/py/docs_map.py) (con fallback retrocompatible para `app`).

---

## 2. Gobernanza, Estándares y Guías Manuales (`doc/00-governance/`)

- 📏 **[`doc/00-governance/DOC_STANDARDS.md`](00-governance/DOC_STANDARDS.md)**: Especificación canónica de `/doc` v2, `<folder>/dgrms/` (`.puml`, `.bpmn`, `.mmd`) y compuertas de validación.
- 🦙 **[`doc/00-governance/LLM_GOVERNANCE.md`](00-governance/LLM_GOVERNANCE.md)**: Gobernanza normativa de modelos locales, privacidad (`private_globs`), telemetría `.json` y *session sink* agnóstico.
- 🛠️ **[`doc/00-governance/MANUAL_WORKFLOW.md`](00-governance/MANUAL_WORKFLOW.md)**: Guía de paridad 1-a-1 Manual CLI $\leftrightarrow$ Plugin y puntos de entrada flexibles (`IDEAS` $\rightarrow$ `REQ` $\rightarrow$ `PLAN` $\rightarrow$ `TODO`).
- 🛡️ **[`doc/00-governance/references/the-security-guide.md`](00-governance/references/the-security-guide.md)**: Guía de bastionado de seguridad, secretos y límites en entornos asistidos por agentes.
- 🏛️ **[`doc/00-governance/references/google-modern-stack.md`](00-governance/references/google-modern-stack.md)**: Alineación con los 5 Pilares de Ingeniería de Google.
- 📊 **[`doc/00-governance/DAFO.md`](00-governance/DAFO.md)**: Matriz DAFO general del proyecto, mapa visual y plan estratégico CAME.
- 📋 **[`doc/00-governance/templates/README.md`](00-governance/templates/README.md)**: Índice del ciclo de vida de 4 fases, [`TEMPLATE_ADR.md`](00-governance/templates/TEMPLATE_ADR.md), [`TEMPLATE_POSTMORTEM.md`](00-governance/templates/TEMPLATE_POSTMORTEM.md), [`TEMPLATE_DAFO_PROYECTO.md`](00-governance/templates/TEMPLATE_DAFO_PROYECTO.md) y [`TEMPLATE_DAFO_PLAN.md`](00-governance/templates/TEMPLATE_DAFO_PLAN.md).

---

## 3. Arquitectura y Diagramas Estructurales (`doc/01-architecture/`)

- 📘 **[`GUIA_ARQUITECTURA_HARNESS_Y_ENTORNO_AGY.md`](01-architecture/GUIA_ARQUITECTURA_HARNESS_Y_ENTORNO_AGY.md)**: Manual maestro sobre los arneses de IA, runtime Google Antigravity y familia Gemini vigente.
- 🤝 **[`MANUAL_aecb_claude_parity_and_migration.md`](01-architecture/MANUAL_aecb_claude_parity_and_migration.md)**: Arquitectura y paridad multi-harness entre `aecb-agy` y `aecb-cc`.
- 🔌 **[`doc/01-architecture/api-contracts/README.md`](01-architecture/api-contracts/README.md)**: Contratos JSON y salidas estandarizadas `--json`.
- 📐 **Diagramas de Arquitectura (`doc/01-architecture/dgrms/`)**:
  - **[`DGRM_aecb_doc_v2_structure.mmd`](01-architecture/dgrms/DGRM_aecb_doc_v2_structure.mmd)**: Resolución de `/doc` v2 vs fallback clásico en `docs_map.py`.
  - **[`DGRM_aecb_harness_anatomy_and_lifecycle.mmd`](01-architecture/dgrms/DGRM_aecb_harness_anatomy_and_lifecycle.mmd)**: Anatomía del arnés y ciclo de razonamiento/ejecución.
  - **[`DGRM_aecb_agy_environment_architecture.mmd`](01-architecture/dgrms/DGRM_aecb_agy_environment_architecture.mmd)**: Capas de descubrimiento, disclosure progresivo y wakeup reactivo.
  - **[`DGRM_aecb_harness_dual_claude_vs_agy.mmd`](01-architecture/dgrms/DGRM_aecb_harness_dual_claude_vs_agy.mmd)**: Comparativa Claude Code CLI vs Google Antigravity.
  - **[`DGRM_aecb_actors.mmd`](01-architecture/dgrms/DGRM_aecb_actors.mmd)**: Mapa de actores y límites del ecosistema.
  - **[`DGRM_aecb_local_llm_telemetry_flow.mmd`](01-architecture/dgrms/DGRM_aecb_local_llm_telemetry_flow.mmd)**: Flujo de configuración, guarda `private_globs`, MCP `aecb-llm`, sesiones `.json` y *session sink* HTTP.
  - **[`DGRM_aecb_llm_connector_dependencies.mmd`](01-architecture/dgrms/DGRM_aecb_llm_connector_dependencies.mmd)**: Dependencias del addon `aecb-llm`: plugins de harness sin dependencia, módulos, endpoint `/v1`, proxy opcional y estado.
  - **[`DGRM_aecb_llm_connector_llm_run_sequence.mmd`](01-architecture/dgrms/DGRM_aecb_llm_connector_llm_run_sequence.mmd)**: Secuencia de una llamada `llm_run` de extremo a extremo.
  - **[`DGRM_aecb_llm_connector_modes.mmd`](01-architecture/dgrms/DGRM_aecb_llm_connector_modes.mmd)**: Modos `auto`, `off`, `tool` y `only`, y el modo efectivo.
  - **[`DGRM_aecb_llm_connector_config_layers.mmd`](01-architecture/dgrms/DGRM_aecb_llm_connector_config_layers.mmd)**: Resolución de la configuración del conector en tres capas.
  - **[`DGRM_aecb_llm_connector_target_c.mmd`](01-architecture/dgrms/DGRM_aecb_llm_connector_target_c.mmd)**: Arquitectura objetivo `llm` (opción C): plugin aislado, conector local y remoto, proxy MCP opcional.
  - **[`DGRM_aecb_llm_connector_target_b.mmd`](01-architecture/dgrms/DGRM_aecb_llm_connector_target_b.mmd)**: Arquitectura objetivo `llm` (estrategia B): plugin fino con API OpenAI y gateway fuera del plugin.
  - **[`DGRM_aecb_llm_connector_scaling_path.mmd`](01-architecture/dgrms/DGRM_aecb_llm_connector_scaling_path.mmd)**: Camino de escalado del conector, de una máquina a empresa.
  - **[`DGRM_aecb_llm_connector_lazy_proxy_signals.mmd`](01-architecture/dgrms/DGRM_aecb_llm_connector_lazy_proxy_signals.mmd)**: Cuándo activar el módulo proxy MCP de `llm` y cuándo pasar a búsqueda híbrida.
  - **[`DGRM_aecb_multi_plugin_architecture.mmd`](01-architecture/dgrms/DGRM_aecb_multi_plugin_architecture.mmd)**: Motor agnóstico `aecb` gestionando los 5 plugins autocontenidos `aecb-agy`, `aecb-cc` (+ 7 packs `aecb-*`), `aecb-llm`, `aecb-secdev` y `aecb-factory`.
  - **[`DGRM_aecb_secdev_frontier_and_flow.mmd`](01-architecture/dgrms/DGRM_aecb_secdev_frontier_and_flow.mmd)**: Frontera `search-first` de `aecb-secdev` frente a `DOC-18` y modo autónomo degradado sin core.
  - **[`DGRM_aecb_secdev_verification_gate_sequence.mmd`](01-architecture/dgrms/DGRM_aecb_secdev_verification_gate_sequence.mmd)**: Secuencia E2E de verificación, privacidad, logging, custodia SHA-256, `Acta` y rollback seguro.

---

## 4. Decisiones de Arquitectura (`doc/02-adr/`)

- 📑 **[`doc/02-adr/README.md`](02-adr/README.md)**: Índice consolidado de ADRs:
  - **[`ADR-0001`](02-adr/ADR_aecb_0001_two_tier_global_plugin_and_project_scaffolding.md)**: Arquitectura Two-Tier (Plugin Global + Scaffolding por Proyecto).
  - **[`ADR-0002`](02-adr/ADR_aecb_0002_multi_harness_architecture_and_agent_runtime_design.md)**: Arquitectura Multi-Harness (`aecb-agy` vs `aecb-cc`).
  - **[`ADR-0003`](02-adr/ADR_aecb_0003_doc_structure_v2_and_manual_parity.md)**: Arquitectura documental `/doc` v2, `.governance/docs-map.json` parametrizado y paridad CLI manual.
  - **[`ADR-0004`](02-adr/ADR_aecb_0004_stack_profiles_declared_by_consumer_repo.md)**: Perfiles de stack declarados por el repositorio consumidor (plugin desacoplado).
  - **[`ADR-0005`](02-adr/ADR_aecb_0005_shared_backlog_multi_harness.md)**: Backlog compartido entre Claude Code y Antigravity (`backlog.py`, relevos y épicas).
  - **[`ADR-0006`](02-adr/ADR_aecb_0006_agent_worktrees.md)**: Un worktree fijo por agente y reciclado tras el merge.
  - **[`ADR-0007`](02-adr/ADR_aecb_0007_rename_and_harness_registry.md)**: Rename a `aecb` y registro de harnesses (`harnesses.json`).
  - **[`ADR-0008`](02-adr/ADR_aecb_0008_aecb_llm_connector.md)**: Conector LLM genérico como addon opcional `aecb-llm` (opción C).
  - **[`ADR-0009`](02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md)**: Nomenclatura canónica `aecb-*` para los 5 plugins actuales (4 iniciales en `ADR-0009`), distribución propia y contrato multi-addon (`accepted`).
  - **[`ADR-0010`](02-adr/ADR_aecb_0010_branching_strategy_archetypes.md)**: Arquetipos de estrategia de ramas Git (`tbd-tags` / `tbd-env-ff`) y promoción fast-forward (`accepted`).
  - **[`ADR-0011`](02-adr/ADR_aecb_0011_tracker_abstraction_stitch_loop_and_design_md.md)**: Abstracción opcional de tracker (`$0`), bucle Stitch `untrusted` y gobernanza `DESIGN.md` (`accepted`).
  - **[`ADR-0012`](02-adr/ADR_aecb_0012_aecb_factory_software_factory_addon.md)**: Addon opcional `aecb-factory` de Software Factory agnóstica (`$0`, `accepted`).
  - **[`ADR-0013`](02-adr/ADR_aecb_0013_factory_workflow_split_and_harness_refocus.md)**: Split del workflow de implementación hacia `aecb-factory` y refocus de `aecb-agy`/`aecb-cc` (`proposed`).

---

## 5. Dominio, Procesos de Negocio y Secuencias (`doc/03-domain-and-flows/`)

- 🔄 **[`doc/03-domain-and-flows/business-processes/`](03-domain-and-flows/business-processes/README.md)**: Procesos de negocio y ciclo de entrega ([`BP_aecb_task_delivery.bpmn`](03-domain-and-flows/dgrms/BP_aecb_task_delivery.bpmn), [`UC_aecb_lifecycle_parity.puml`](03-domain-and-flows/dgrms/UC_aecb_lifecycle_parity.puml)).
- 🧩 **[`doc/03-domain-and-flows/domain-models/`](03-domain-and-flows/domain-models/README.md)**: Modelos de calidad, presupuesto de tokens y 7 fases ([`doc/03-domain-and-flows/dgrms/`](03-domain-and-flows/dgrms/DGRM_aecb_business_flow.mmd)).
- 🔁 **[`doc/03-domain-and-flows/sequences/`](03-domain-and-flows/sequences/README.md)**: Recuperación autónoma de bucles, smoke-test al sintetizar, formato de commits y sync-clean-align.

---

## 6. Operaciones SRE y Guías de Entorno (`doc/04-operations/`)

### Runbooks Operativos (`doc/04-operations/runbooks/`)

- 🚢 **[`MANUAL_multitier_deployment.md`](04-operations/runbooks/MANUAL_multitier_deployment.md)**: Despliegue automatizado multi-tier por etiquetas en equipo local y servidor Live.
- 🧠 **[`MANUAL_gemini_deep_ops_multimodal.md`](04-operations/runbooks/MANUAL_gemini_deep_ops_multimodal.md)**: Diagnósticos de logs con `gemini-deep-ops` y `aecb-llm` (`gemini-mcp` retirado en `#343`).
- 📊 **[`MANUAL_session_token_telemetry.md`](04-operations/runbooks/MANUAL_session_token_telemetry.md)**: Telemetría de tokens en sesión y política de auto-compactación.
- 🧹 **[`MANUAL_scripts_and_token_optimization.md`](04-operations/runbooks/MANUAL_scripts_and_token_optimization.md)**: Arquitectura multi-runtime en `scripts/` y poda agresiva de reglas.
- 🩺 **[`MANUAL_aecb_doctor.md`](04-operations/runbooks/MANUAL_aecb_doctor.md)**: Doctor único `/aecb-doctor` (`--harness agy|claude|all`) con catálogo común `DOC-01..22`, manifiesto `.aecb-install.json` y `--fix` con confirmación.
- 🌳 **[`MANUAL_agent_worktrees.md`](04-operations/runbooks/MANUAL_agent_worktrees.md)**: Un worktree fijo por agente (`agent_worktree.py`), reciclado tras el merge y aislamiento entre Claude Code y Antigravity.
- 🛡️ **[`MANUAL_aecb_secdev.md`](04-operations/runbooks/MANUAL_aecb_secdev.md)**: Addon opcional de desarrollo seguro `aecb-secdev` (frontera `search-first`, catálogo, scripts stdlib `$0`, modo autónomo y rollback seguro).
- 🏭 **[`MANUAL_aecb_factory.md`](04-operations/runbooks/MANUAL_aecb_factory.md)**: Addon opcional de Software Factory `aecb-factory` (Woodpecker `$0`, promoción *fast-forward*, CalVer *forward-only*, deploy card gate y auditoría LLM `untrusted`).
- 🧬 **[`MANUAL_unified_self_improvement.md`](04-operations/runbooks/MANUAL_unified_self_improvement.md)**: Motor unificado de autodescubrimiento, hook `Stop` pasivo, instintos a doble nivel y promoción con *budget gate*.

### Guías de Configuración (`doc/04-operations/setup-guides/`)

- ⚡ **[`MANUAL_gemini_prompt_caching.md`](04-operations/setup-guides/MANUAL_gemini_prompt_caching.md)**: Estructuración de prefijos invariantes para KV-cache prompt caching en la familia Gemini vigente.
- 🎣 **[`MANUAL_git_hooks.md`](04-operations/setup-guides/MANUAL_git_hooks.md)**: Instalación y uso de hooks Git locales (`pre-commit` y `commit-msg`).
- 🚀 **[`MANUAL_skill_promotion.md`](04-operations/setup-guides/MANUAL_skill_promotion.md)**: Promoción on-demand de skills Tier-2 a Tier-1.

---

## 7. Post-Mortems SRE 5W (`doc/05-post-mortems/`)

- 🩺 **[`PM_fix_aecb_sync_repo_default_install_20261203_215415.md`](05-post-mortems/PM_fix_aecb_sync_repo_default_install_20261203_215415.md)**: Instalación por defecto en `aecb-sync --repo` (y otros post-mortems activos en `doc/05-post-mortems/`).
- 🗄️ **[`doc/05-post-mortems/archive/`](05-post-mortems/archive/README.md)**: post-mortems generados que quedaron como plantilla sin rellenar (4).
- 📄 **Plantilla Canónica**: [`doc/00-governance/templates/TEMPLATE_POSTMORTEM.md`](00-governance/templates/TEMPLATE_POSTMORTEM.md).

---

## 8. Backlog y Demanda Activa (`doc/06-backlog/`)

- 💡 **[`doc/06-backlog/IDEAS.md`](06-backlog/IDEAS.md)**: Registro estructurado de ideas candidatas (`Draft` / `Approved`).
- 📋 **[`doc/06-backlog/TODO.md`](06-backlog/TODO.md)**: Backlog activo y asignación de modelos/compactación.
- 🗂️ **[`doc/06-backlog/plans/`](06-backlog/plans/README.md)**: Requisitos y planes de las épicas abiertas; se borran al cerrarlas.
- ⚡ **[`doc/06-backlog/quick/README.md`](06-backlog/quick/README.md)**: Notas ligeras para entradas directas vía `--phase TODO` y notas de relevo `HANDOFF_<id>.md`.
- 🤝 **[`MANUAL_shared_backlog.md`](04-operations/runbooks/MANUAL_shared_backlog.md)**: Backlog compartido entre Claude Code y Antigravity (`backlog.py`).
- 🏷️ **[`MANUAL_github_labels.md`](04-operations/runbooks/MANUAL_github_labels.md)**: Labels estándar de GitHub en los tres repos y ciclo de comunicación por issues (`sync_labels.py`).
- 🛡️ **[`MANUAL_security_md.md`](04-operations/runbooks/MANUAL_security_md.md)**: `SECURITY.md` generado desde `.governance/security-surface.json` en cada repo (`security_md.py`, `DOC-21`).
- 🦙 **[`MANUAL_aecb_llm.md`](04-operations/runbooks/MANUAL_aecb_llm.md)**: Conector LLM `aecb-llm` (endpoint `/v1`, contrato del gateway, modo remoto, proxy MCP, modo `only`, modelo compartido y autocompletado).
- 💶 **[`MANUAL_ci_local.md`](04-operations/runbooks/MANUAL_ci_local.md)**: CI local en `pre-push`, Actions opcionales apagadas y presupuesto 0 $ (`ci_local.py`).
- 🧰 **[`MANUAL_local_maintenance.md`](04-operations/runbooks/MANUAL_local_maintenance.md)**: Checklist de la máquina de desarrollo fuera de los PR (podar los worktrees temporales de Claude Code, instalar git hooks, `aecb_llm.py bench`).
- 🖥️ **[`MANUAL_ui.md`](04-operations/runbooks/MANUAL_ui.md)**: UI de Claude Code y Antigravity (status line, avisos de escritorio, `ccusage` opcional y extensiones de VS Code).
- 🗄️ **[`doc/06-backlog/done/`](06-backlog/done/TODO_Ejecutar_optimizacion_maxima_de_tokens_purgar_archivos_no_us_20261120_215458.md)**: Histórico inmutable de tareas completadas y archivadas.
