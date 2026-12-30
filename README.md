# Anything Everything Can Believe (`aecb`)

> **Motor agnóstico multi-harness que gestiona 5 plugins autocontenidos (`aecb-agy`, `aecb-cc`, `aecb-llm`, `aecb-secdev`, `aecb-factory`) con paridad entre hermanos**  
> Repositorio Canónico: [`AECB75/aecb`](https://github.com/AECB75/aecb) | Versión: `6.0.0` | Licencia: [`MIT`](LICENSE)

---

## 1. Visión y Arquitectura

**Anything Everything Can Believe (`aecb`)** es un motor completamente agnóstico (`DOC-17`) de ingeniería de software, gobernanza autónoma y optimización de presupuesto de contexto. La **raíz** del repositorio es **genérica** (reglas, skills, agentes, motores Python `$0`, plantillas y documentación `/doc` v2) y **no se instala** por sí sola. Sobre ella se ensamblan **5 plugins autocontenidos listos para distribución propia** bajo la nomenclatura canónica `<aecb>-<plugin-name>` ([`ADR-0009`](doc/02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md), [`ADR-0012`](doc/02-adr/ADR_aecb_0012_aecb_factory_software_factory_addon.md), [`ADR-0013`](doc/02-adr/ADR_aecb_0013_factory_workflow_split_and_harness_refocus.md)):

| Plugin | Nombre canónico (`ADR-0009`) | Ruta en disco | Rol | Destino / Distribución |
| :--- | :--- | :--- | :--- | :--- |
| **Core Antigravity** | `aecb-agy` | [`aecb-agy/`](aecb-agy/) | Harness Google Antigravity & Gemini | `~/.gemini/config/plugins/aecb-agy` + distribución propia |
| **Core Claude Code** | `aecb-cc` (+ 7 packs `aecb-<perfil>`) | [`aecb-cc/`](aecb-cc/README.md) | Harness Claude Code CLI | Marketplace `aecb` (`aecb-cc` + packs `aecb-*`) |
| **Addon LLM** | `aecb-llm` (MCP `aecb-llm`) | [`aecb-llm/`](aecb-llm/) | Conector `/v1` + proxy MCP opcional | `~/.gemini/config/plugins/aecb-llm` + `aecb-llm@aecb-llm` |
| **Addon SecDev** | `aecb-secdev` | [`aecb-secdev/`](aecb-secdev/README.md) | Desarrollo seguro E2E, privacidad RGPD y QA | `~/.gemini/config/plugins/aecb-secdev` + autónomo sin core |
| **Addon Factory** | `aecb-factory` | [`aecb-factory/`](aecb-factory/README.md) | Software Factory `$0`: Woodpecker, FF, CalVer y gates | `~/.gemini/config/plugins/aecb-factory` + autónomo sin core |

Los harnesses y addons se declaran en [`harnesses.json`](harnesses.json) (carpeta, manifiestos duales, hooks y capacidades comunes). [`audit_plugin_parity.py`](scripts/py/audit_plugin_parity.py) exige paridad entre hermanos o declaración explícita de asimetrías. Diagrama estructural ampliado en [`DGRM_aecb_multi_plugin_architecture.mmd`](doc/01-architecture/dgrms/DGRM_aecb_multi_plugin_architecture.mmd).

```mermaid
flowchart TD
    subgraph Core["Motor agnóstico aecb (raíz genérica, no instalable)"]
        Root["rules/AGENTS.md, skills/, agents/, templates/"]
        Scripts["scripts/py/ (motores $0, sync_harness.py, DOC-18)"]
        Registry["harnesses.json (registro de harnesses y addons)"]
        Docs["doc/ v2 + .governance/"]
    end

    subgraph Impl["5 Plugins autocontenidos (nomenclatura aecb-*)"]
        Agy["aecb-agy/<br/>plugin.json ($schema) · hooks.json · optimización Antigravity"]
        Claude["aecb-cc/<br/>.claude-plugin · packs aecb-perfil · espejo"]
        Llm["aecb-llm/<br/>Addon conector /v1 + MCP aecb-llm (DOC-16)"]
        SecDev["aecb-secdev/<br/>6 skills · 3 agentes RO · 6 módulos $0 · DOC-20"]
        Factory["aecb-factory/<br/>Workflow + Software Factory (ADR-0013)<br/>17 skills · 14 cmds · 35 scripts $0 · rules · templates"]
    end

    subgraph Targets["Entornos de Despliegue"]
        AGY["Google Antigravity & Gemini<br/>(~/.gemini/config/plugins/aecb-*)"]
        CC["Anthropic Claude Code CLI<br/>(claude plugin validate limpio)"]
        Projects["Repos consumidores<br/>(.agents/ + Lifecycle 4 Fases)"]
    end

    Registry --> Impl
    Root --> Agy
    Root --> Claude
    Scripts --> Impl
    Agy --> AGY
    Llm --> AGY
    SecDev --> AGY
    Factory --> AGY
    Claude --> CC
    Llm --> CC
    SecDev --> CC
    Factory --> CC
    Docs --> Projects
```

---

## 2. Ciclo de ingeniería de todos los proyectos

Todos los repositorios consumidores siguen el mismo ciclo, definido en [`aecb-factory/rules/WORKFLOW_RULES.md`](aecb-factory/rules/WORKFLOW_RULES.md) y en la skill [`engineering-lifecycle`](aecb-factory/skills/engineering-lifecycle/SKILL.md). Las 4 fases documentales (requisitos, plan, documentación y PR) generan los artefactos de cada etapa.

```mermaid
flowchart LR
    Ideas["Ideas<br/>IDEAS.md"] --> Todo["To-Do<br/>issue + TODO.md<br/>REQ + PLAN"]
    Todo --> Testing["Testing<br/>contratos y TDD en rojo"]
    Testing --> Feature["Feature<br/>verde y refactor"]
    Feature --> Bugs["Bug Hunting<br/>funcional + visual/responsive"]
    Bugs -->|fallo| Testing
    Bugs --> Doc["Doc<br/>docs, notas de versión y PR"]
    Doc --> Deploy["Despliegue<br/>sandbox / live"]
    Deploy --> Gate{"¿Responden<br/>todas las cards?"}
    Gate -->|no: causa raíz del endpoint| Bugs
    Gate -->|sí| Done["Despliegue válido"]
```

| Etapa | Qué se hace | Artefacto o herramienta |
| :--- | :--- | :--- |
| **Ideas** | Propuesta sin compromiso | `IDEAS.md` (`new-lifecycle-task --phase IDEAS`, `sync-ideas-todo`) |
| **To-Do** | Issue priorizada, requisitos y plan | Issue + `TODO.md`, fases 1 y 2 (`REQ_`, `PLAN_`) |
| **Testing** | Contratos y tests primero, en rojo | TDD `RED` (`tdd-workflow`) |
| **Feature** | Implementar hasta verde y refactorizar | `GREEN` -> `REFACTOR` |
| **Bug Hunting** | Caza de errores funcional y visual/responsive | `verification-loop`, E2E |
| **Doc** | Documentación, notas de versión y PR | Fases 3 y 4 (`complete-task-pr`) |

- **Prioridad de issues**: `1. feat` -> `2. others` -> `3. security` -> `4. docs`.
- **Gate de despliegue**: tras cualquier despliegue en `sandbox` o `live`, todas las cards de la interfaz deben responder; una card que falla bloquea el despliegue hasta arreglar la causa raíz de su endpoint.

---

## 3. Raíz genérica y los 5 plugins

| Pieza | Qué contiene | Cómo llega al harness / distribución |
| :--- | :--- | :--- |
| **Raíz** | [`rules/AGENTS.md`](rules/AGENTS.md) (invariantes core, seguridad, `$0`, `DOC-17`, automejora), perfil `generic` (4 skills free + `stitch-loop-optimize` paid y 13 subagentes), catálogo Tier 2 y motores Python `$0` en `scripts/py/` (`DOC-18` incluido). | No se instala por sí sola; gobierna la construcción y auditoría. |
| **[`aecb-agy`](aecb-agy/)** | Adaptador de optimización de Antigravity: [`plugin.json`](aecb-agy/plugin.json) (`$schema`), [`hooks.json`](aecb-agy/hooks.json) y skills propias (`aecb-doctor`, `aecb-ui`). | `aecb-sync` compone adaptador + raíz en `~/.gemini/config/plugins/aecb-agy`. |
| **[`aecb-cc`](aecb-cc/README.md)** | Adaptador de optimización de Claude Code (`.claude-plugin/`, `hooks/`, `commands/`, [`project-template/`](aecb-cc/project-template/CLAUDE.md)) y espejo generado ([`sync_harness.py`](scripts/py/sync_harness.py)). | Marketplace `aecb`; packs de stack `aecb-<perfil>` (`ADR-0009`). |
| **[`aecb-llm`](aecb-llm/)** | Addon opcional de conector LLM y proxy MCP: servidor único [`aecb_llm_mcp.py`](aecb-llm/scripts/py/aecb_llm_mcp.py) (`aecb-llm`), conector HTTP remoto y telemetría. | Opcional (`python install.py aecb-llm`); los cores funcionan sin él. |
| **[`aecb-secdev`](aecb-secdev/)** *([manual](doc/04-operations/runbooks/MANUAL_aecb_secdev.md))* | Addon opcional de desarrollo seguro E2E (`6` skills, `3` subagentes de solo lectura, `3` comandos `/secdev-*`, `6` módulos stdlib `$0`, `5` plantillas). | Opcional y autónomo incluso sin core instalado; integra `DOC-18` cuando el núcleo está presente. |
| **[`aecb-factory`](aecb-factory/)** *([manual](doc/04-operations/runbooks/MANUAL_aecb_factory.md))* | Addon dual de workflow de implementación y Software Factory `$0` (`17` skills, `2` subagentes de solo lectura, `14` comandos, `rules/WORKFLOW_RULES.md`, `35` scripts stdlib `$0`, plantillas Woodpecker y `lifecycle/`). | Opcional y autónomo con `ADDON_MIRRORS` (`ADR-0013`). |

Descripciones de skills (`<= 140c`) y agentes (`<= 120c`) comprobadas en CI ([`MANUAL_scripts_and_token_optimization.md`](doc/04-operations/runbooks/MANUAL_scripts_and_token_optimization.md)).

---

## 4. Conector LLM Opcional (`aecb-llm`): Funcionamiento y Uso

`aecb-llm` ([`MANUAL_aecb_llm.md`](doc/04-operations/runbooks/MANUAL_aecb_llm.md), [`ADR-0008`](doc/02-adr/ADR_aecb_0008_aecb_llm_connector.md)) desacopla las tareas ligeras (`classify`, `summarize`, `extract`, `translate`, `complete`, `code_*`) hacia cualquier endpoint compatible con OpenAI (`/v1`: Ollama, llama.cpp, vLLM, LM Studio o gateway). Si no está instalado o el endpoint no responde, los harness operan normalmente sin él (`effective: "off"` en modo `auto`).

### Arquitectura y Flujo de Datos

```mermaid
flowchart TD
    subgraph Config["Configuración en 3 capas (sin secretos en ficheros)"]
        EnvVar["1. Variables AECB_LLM_*"]
        ProjCfg["2. .governance/aecb.json (solo modo, tareas, private_globs)"]
        EnvLayer["3. AECB_ENV_DIR/aecb/env.json (url, token_env, server, mcp_proxy)"]
    end

    subgraph Harness["Antigravity / Claude Code"]
        Agent["Agente principal"]
        Guard["PreToolUse: aecb_llm_private_guard.py"]
    end

    subgraph Plugin["Addon aecb-llm (servidor MCP único)"]
        MCP["aecb_llm_mcp.py (stdio local) / aecb_llm_server_http.py (HTTP remoto)"]
        Core["aecb_llm.py: llm_status + llm_run (budget + untrusted: true)"]
        Proxy["Proxy MCP opcional (apagado por defecto: BM25 + RBAC)"]
        Tel["aecb_llm_telemetry.py (redacción private_globs)"]
    end

    subgraph Targets["Destinos Externos"]
        V1["Endpoint /v1 (Ollama / Gateway)"]
        DownstreamMCP["MCPs externos (mcp-registry.json)"]
        Sessions[".git/aecb-llm/sessions/*.json + Sink HTTP fail-open"]
    end

    EnvVar --> Core
    ProjCfg --> Core
    EnvLayer --> Core
    Agent -->|"tools/call"| MCP
    Guard -->|"private_globs: ask / block"| Agent
    MCP --> Core
    MCP -->|"si hay registry"| Proxy
    Core -->|"GET /models, POST /chat/completions"| V1
    Proxy -->|"list_servers, search_tools, describe_tool, call_tool"| DownstreamMCP
    Core --> Tel
    Tel --> Sessions
```

### Secuencia de Uso en Sesión

```mermaid
sequenceDiagram
    participant Agente as "Agente (AGY / Claude)"
    participant Guard as "PreToolUse Guard"
    participant MCP as "aecb-llm (MCP)"
    participant V1 as "Endpoint /v1"

    Agente->>MCP: "llm_status(root)"
    MCP->>V1: "GET /models (timeout 0.8s)"
    alt "Endpoint responde y existe llm.tool"
        V1-->>MCP: "200 OK (lista de modelos)"
        MCP-->>Agente: "effective: tool, private_allowed: local|remote"
    else "Sin endpoint o mode=off"
        MCP-->>Agente: "effective: off (degradación limpia)"
    end

    Note over Agente,Guard: "Lectura de fichero sensible (private_globs)"
    Agente->>Guard: "read_file / Read(secrets/app.env)"
    Guard-->>Agente: "ask/block -> propone llm_run(paths=[...]) si private_allowed"

    Agente->>MCP: "llm_run(task='summarize', paths/text)"
    MCP->>V1: "POST /chat/completions (response_format, max_output_chars)"
    V1-->>MCP: "Respuesta + usage"
    MCP-->>Agente: "{result, untrusted: true, analytics}"
```

### Comandos Rápidos de `aecb-llm`

```bash
# Instalar addon y registrar MCP en Antigravity (+ Claude Code si está disponible)
python3 install.py aecb-llm

# Configurar endpoint /v1 y modelos de rol en <AECB_ENV_DIR>/aecb/env.json
python3 scripts/py/aecb.py llm setup --url http://127.0.0.1:11434/v1 --tool <modelo>

# Comprobar estado, diagnóstico DOC-16 y ejecutar una tarea o benchmark
python3 scripts/py/aecb.py llm status
python3 scripts/py/aecb.py llm doctor
python3 scripts/py/aecb.py llm run summarize --path README.md
python3 scripts/py/aecb.py llm bench
```

---

## 5. Addon de Desarrollo Seguro (`aecb-secdev`)

`aecb-secdev` ([`MANUAL_aecb_secdev.md`](doc/04-operations/runbooks/MANUAL_aecb_secdev.md), [`ADR-0009`](doc/02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md), [`REQ`](doc/06-backlog/plans/REQ_aecb_req_secure_dev_plugin.md)) encapsula el ciclo completo de desarrollo seguro de aplicaciones sin duplicar el núcleo `DOC-18` (`security_policy.py`, `supply_chain_audit.py`, `sast_adapters.py`, `security_governance.py`, `safety-guard`, `security_events.py`), con coste `0 $` y `0` tokens cuando no está instalado:

- **Frontera y autonomía**: con el núcleo instalado enlaza `VERIFICATION_MATRIX.md` (`VC-04`, `VC-05`), `EXCEPTIONS.md` y `release-gate`; en solitario opera al 100 % emitiendo un aviso no bloqueante ante la ausencia de `security_governance.py`.
- **Catálogo (`~264` tokens eager; `+0` bytes en `rules/AGENTS.md`)**: `6` skills lazy (`secdev-requirements-risk`, `secdev-appsec-controls`, `secdev-code-dast-triage`, `secdev-supply-chain-ops`, `secdev-privacy-logging`, `secdev-qa-release-gate`), `3` subagentes de solo lectura (`secdev-appsec-reviewer`, `secdev-privacy-architect`, `secdev-qa-evaluator`), `3` comandos `/secdev-*`, `5` plantillas y `6` módulos Python stdlib `$0` (`secdev_core_bridge.py`, `secdev_privacy_audit.py`, `secdev_log_schema_check.py`, `secdev_http_audit.py` 100 % pasivo, `secdev_supply_hygiene.py`, `secdev_report_scaffold.py`).
- **Diagramas de arquitectura y verificación**: [`DGRM_aecb_secdev_frontier_and_flow.mmd`](doc/01-architecture/dgrms/DGRM_aecb_secdev_frontier_and_flow.mmd) y [`DGRM_aecb_secdev_verification_gate_sequence.mmd`](doc/01-architecture/dgrms/DGRM_aecb_secdev_verification_gate_sequence.mmd).

```mermaid
flowchart LR
    Core["Núcleo DOC-18<br/>(supply_chain · sast · release-gate)"] -. "Integración opcional" .-> Bridge["secdev_core_bridge.py"]
    SecDev["aecb-secdev/<br/>6 skills · 3 agentes RO · 6 módulos $0"] --> Bridge
    Bridge -- "Con core" --> Gate["VERIFICATION_MATRIX + VC-04/VC-05"]
    Bridge -- "Sin core" --> Solo["100 % autónomo con aviso informativo"]
```

---

## 6. Instalación y Sincronización (`install.py` / `aecb_sync.py`)

El motor es **100 % Python 3.12+ stdlib pura** y funciona igual en Windows, Linux/WSL y macOS:

```bash
# 1. Instalar todo el ecosistema en una sola invocación (harnesses + addons) o varios targets a la vez
python3 install.py --all
python3 install.py aecb-agy aecb-llm aecb-secdev

# 2. Comprobar qué harnesses y addons están instalados sin modificar nada
python3 install.py --status

# 3. Instalar / actualizar el plugin global aecb-agy en Google Antigravity (Tier 1 recomendado o catálogo completo)
python3 install.py aecb-agy --profile minimal
python3 install.py aecb-agy --profile full

# 4. Sincronizar e instalar la distribución hermana aecb-cc como plugin de Claude Code
#    (--destination opcional: copia además la plantilla CLAUDE.md + .claude/ al proyecto)
python3 install.py aecb-cc --destination /ruta/a/mi-proyecto

# 5. Instalar en un repo consumidor los perfiles de stack que declara en .governance/aecb-profiles.json
#    (network-infra, java-spring, angular, go, python; ADR-0004)
python3 scripts/py/aecb_sync.py --repo /ruta/a/mi-repo
#    Sin declaración: --auto instala los perfiles que detecta por sus ficheros (stack_detect.py)
python3 scripts/py/aecb_sync.py --repo /ruta/a/mi-repo --auto
```

---

## 7. Estructura Consolidada de Scripts (`scripts/py/tests/`)

Toda la automatización del ecosistema reside en Python 3.12+ stdlib pura (`scripts/py/tests/`, `aecb-llm/scripts/py/tests/`, `aecb-secdev/scripts/py/tests/` y `skills/skill-comply/tests/`), vigilada por `scripts/py/language_purity.py`, y con **paridad manual 1-a-1** (cualquier flujo es ejecutable desde terminal sin depender del plugin):

- **[`scripts/py/`](scripts/py/)**: Motores Python 3 stdlib pura (`aecb.py`, `aecb_sync.py`, `stack_profiles.py`, `markdown_lint.py`, `install_git_hooks.py`, `language_purity.py`, `ci_local.py`, `docs_map.py`, `self_improve.py`, `instinct_manager.py`, `workspace_audit.py`, `security_audit.py`, `audit_plugin_parity.py`, `validate_branch.py`, `generate_postmortem.py`, `aecb_config.py`, `aecb_private.py`, `hook_manifest_guard.py`, `aecb_llm_locate.py`, `aecb_llm_private_guard.py`) y pruebas en `scripts/py/tests/`. Los addons opcionales viven en [`aecb-llm/`](aecb-llm/), [`aecb-secdev/`](aecb-secdev/) y [`aecb-factory/`](aecb-factory/) (con los `26` motores de workflow: `new_lifecycle_task.py`, `archive_todo.py`, `sync_ideas_todo.py`, `map_docs.py`, `sonar_audit.py`, `format_commit.py`, `git_flow_helper.py`, `pr_steward.py`, `tracker_adapter.py`, `task_graph.py`...).
  - **Madurez Harness Engineering (Bloques A–D, [`REQ_aecb_harness_engineering_maturity.md`](doc/06-backlog/plans/REQ_aecb_harness_engineering_maturity.md))**:
    - *Bloque A (Ciclo de sesión cerrado)*: [`feature_list.py`](scripts/py/feature_list.py), [`session_init.py`](scripts/py/session_init.py), [`session_gate.py`](scripts/py/session_gate.py) (`.agents/feature_list.json` + `.agents/progress.md` en `SessionStart`/`Stop`).
    - *Bloque B (Behaviour & Architecture Fitness)*: [`mutation_gate.py`](aecb-factory/scripts/py/mutation_gate.py), [`arch_fitness.py`](aecb-factory/scripts/py/arch_fitness.py), pasos `arch`/`e2e`/`mutation` en `ci_local.py` y guarda de *approved fixtures*.
    - *Bloque C (Guides, Runtime & GC)*: [`codemod_gate.py`](aecb-factory/scripts/py/codemod_gate.py), [`runtime_probe.py`](scripts/py/runtime_probe.py) (`ENV_ONLY_KEYS` `runtime.*`, redacción y tope `<= 4 KB`) y [`drift_gc.py`](scripts/py/drift_gc.py) (`.agents/gc-report.json` vía `execute_sweep.py --gc`).
    - *Bloque D (Loops autónomos y DAG)*: [`autonomous_loop.py`](scripts/py/autonomous_loop.py) (runner acotado con *circuit breaker*) y [`task_graph.py`](aecb-factory/scripts/py/task_graph.py) (DAG multi-agente con *fan-out* en worktrees y *fan-in* verificado).
- **Motor 100 % Python (Bloques 1–3, `#268`–`#270`)**: se retiraron `install.{ps1,sh}`, `scripts/{ps1,sh}/`, `package.json`, `aecb-cc/package.json`, los `4` scripts `.js` de `skills/` y `aecb-cc/packs/mods/` (`.ts`).

### Comandos Frecuentes de Verificación y Ciclo de Vida

```bash
# Ejecutar suite completa de tests (Python, addons aecb-llm/aecb-secdev y skill-comply)
python3 -m pytest scripts/py/tests aecb-llm/scripts/py/tests aecb-secdev/scripts/py/tests skills/skill-comply/tests -q

# Verificación local integral (lint, pytest, pureza, arquitectura, E2E, mutación, SonarQube A, paridad)
python3 scripts/py/ci_local.py run

# Auditoría integral de higiene, presupuesto de tokens, pureza Python, SonarQube Rating A y seguridad
python3 scripts/py/aecb.py workspace-audit --clean

# Auditoría de pureza 100 % Python
python3 scripts/py/language_purity.py

# Auditoría de paridad multi-harness (aecb-agy <-> aecb-cc + addons)
python3 scripts/py/aecb.py audit-plugin-parity

# Diagnóstico de la instalación (mismos checks DOC-01..22; --harness agy|claude|all; --fix con confirmación)
python3 scripts/py/aecb.py aecb-doctor --harness agy     # Antigravity / Gemini
python3 scripts/py/aecb.py aecb-doctor --harness claude  # Claude Code (o /aecb-doctor en la sesión)
python3 scripts/py/aecb.py aecb-doctor --harness all     # todos los harnesses

# Validación de enlaces relativos y contrato .governance/docs-map.json
python3 scripts/py/aecb.py map-docs

# Linter de Markdown nativo en Python stdlib
python3 scripts/py/markdown_lint.py --check --config .markdownlint.json --root .

# Motor unificado de autodescubrimiento, instintos a doble nivel y automejora con budget gate
python3 scripts/py/aecb.py self-improve --discover --scope all
```

---

## 8. Arquitectura Documental `/doc` v2 y Gobernanza

La documentación sigue el estándar **`/doc` v2** gobernado por [`.governance/docs-map.json`](.governance/docs-map.json) (con *fallback* retrocompatible automático para proyectos con la estructura clásica v1):

- 📑 **[`doc/INDEX.md`](doc/INDEX.md)**: Índice maestro navegable de toda la documentación.
- 🧭 **[`doc/CONTEXT.md`](doc/CONTEXT.md)**: Vocabulario canónico y fronteras del ecosistema `aecb`.
- 🚦 **[`doc/STATUS.md`](doc/STATUS.md)**: Estado operativo actual, métricas de presupuesto de tokens y SonarQube Quality Gate `A`.
- 📜 **[`doc/LOG.md`](doc/LOG.md)**: Registro histórico *append-only* de hitos y decisiones arquitectónicas.
- 📏 **[`doc/00-governance/DOC_STANDARDS.md`](doc/00-governance/DOC_STANDARDS.md)**: Norma `/doc` v2, convención `<folder>/dgrms/` (`.mmd`, `.puml`, `.bpmn`) y reglas `markdownlint`.
- 🦙 **[`doc/00-governance/LLM_GOVERNANCE.md`](doc/00-governance/LLM_GOVERNANCE.md)**: Gobernanza del conector LLM (endpoint compatible con OpenAI, addon opcional [`aecb-llm`](aecb-llm/), privacidad `private_globs`, sesiones `.json` y *session sink* HTTP fail-open).
- 🛠️ **[`doc/00-governance/MANUAL_WORKFLOW.md`](doc/00-governance/MANUAL_WORKFLOW.md)**: Guía de paridad manual 1-a-1 CLI $\leftrightarrow$ Plugin y puntos de entrada flexibles (`IDEAS` $\rightarrow$ `REQ` $\rightarrow$ `PLAN` $\rightarrow$ `TODO`).
- 🏗️ **[`doc/01-architecture/`](doc/01-architecture/GUIA_ARQUITECTURA_HARNESS_Y_ENTORNO_AGY.md)**: Arquitectura del harness Antigravity, manual de paridad [`MANUAL_aecb_claude_parity_and_migration.md`](doc/01-architecture/MANUAL_aecb_claude_parity_and_migration.md) y diagramas [`DGRM_aecb_multi_plugin_architecture.mmd`](doc/01-architecture/dgrms/DGRM_aecb_multi_plugin_architecture.mmd).
- 🏛️ **[`doc/02-adr/README.md`](doc/02-adr/README.md)**: Índice de Architecture Decision Records (`ADR-0001`..[`ADR-0013`](doc/02-adr/ADR_aecb_0013_factory_workflow_split_and_harness_refocus.md)).
- 🔄 **[`doc/03-domain-and-flows/`](doc/03-domain-and-flows/)**: Flujos de dominio y diagramas PlantUML / BPMN2.
- ⚙️ **[`doc/04-operations/`](doc/04-operations/runbooks/MANUAL_unified_self_improvement.md)**: Runbooks operativos (incluyendo [`MANUAL_aecb_llm.md`](doc/04-operations/runbooks/MANUAL_aecb_llm.md) y [`MANUAL_aecb_secdev.md`](doc/04-operations/runbooks/MANUAL_aecb_secdev.md)) y guías de configuración.
- 🩺 **[`doc/05-post-mortems/`](doc/05-post-mortems/PM_fix_aecb_sync_repo_default_install_20261203_215415.md)**: Autopsias SRE 5-Whys (*blameless*).
- 📋 **[`doc/06-backlog/TODO.md`](doc/06-backlog/TODO.md)**: Backlog activo, [`IDEAS.md`](doc/06-backlog/IDEAS.md), planes ([`PLAN_aecb_req_secure_dev_plugin.md`](doc/06-backlog/plans/PLAN_aecb_req_secure_dev_plugin.md)) y archivo histórico `doc/06-backlog/done/`.

---

## 9. Licencia y Autoría

Distribuido bajo licencia **[MIT](LICENSE)**:

- **Autoría principal del ecosistema evolucionado**: `Copyright (c) 2026 AECB (Anything Everything Can Believe) Contributors`.
- **Autoría compartida / atribución original**: `Portions derived from Everything Claude Code (ECC), Copyright (c) 2026 Affaan Mustafa`.
