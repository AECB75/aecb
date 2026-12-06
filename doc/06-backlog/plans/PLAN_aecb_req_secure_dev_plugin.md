# Fase 2: Plan de acción, diseño y TDD — Renombrado Canónico `aecb-*`, Contrato Multi-Addon y Plugin `aecb-secdev`

> **ID de Tarea**: `docs/aecb/req-secure-dev-plugin`
> **Fecha**: `2026-12-06` | **Autor/Rol**: `Equipo AECB / Arquitecto de Seguridad`
> **Estado**: `COMPLETADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_aecb_req_secure_dev_plugin.md` (requisitos en `REQ_aecb_req_secure_dev_plugin.md`)

---

## 0. Estado actual

- **Piezas reutilizadas sin reimplementación (`search-first`)**:
  - Motor DevSecOps (`DOC-18`): `scripts/py/security_policy.py` ("solo endurecer"), `scripts/py/supply_chain_audit.py`, `scripts/py/sast_adapters.py`, `scripts/py/security_governance.py`, `scripts/py/security_events.py`, `scripts/py/security_audit.py` y guardas `hook_supply_guard.py`, `hook_manifest_guard.py`, `hook_safety.py`.
  - Gobernanza de calidad y paridad: `scripts/py/ci_local.py`, `scripts/py/sonar_audit.py`, `scripts/py/workspace_audit.py`, `scripts/py/consumer_refs.py`, `scripts/py/doc_templates.py`, `scripts/py/map_docs.py` y `scripts/ps1/lint-markdown.ps1`.
  - Patrón de migración reversible (`--restore`): `scripts/py/aecb_migrate.py` y `scripts/py/aecb_migrate_llm.py`.
- **Inventario exacto de archivos y módulos impactados en este único PR**:
  - **Configuración y puntos de entrada raíz**: `harnesses.json`, `install.ps1`, `install.sh`, `package.json`, `README.md`, `rules/AGENTS.md`, `.governance/docs-map.json`, `scripts/ps1/aecb-sync.ps1`, `scripts/sh/aecb-sync.sh`.
  - **Directorios de distribución a renombrar y empaquetar para distribución propia**: `antigravity/` → `aecb-agy/`, `claude/` → `aecb-cc/` (+ 7 packs `claude-*` → `aecb-<perfil>`), `llm/` → `aecb-llm/` (incluyendo servidor MCP `llm` → `aecb-llm` en `aecb_llm_mcp.py`, `.mcp.json` y registro en `mcp_config.json`), más el alta de `aecb-secdev/`.
  - **Scripts Python de paridad, migración, diagnóstico y seguridad**: `scripts/py/sync_harness.py`, `harness_registry.py`, `audit_plugin_parity.py`, `workflow_skeleton.py`, `workspace_audit.py`, `doctor_core.py`, `doctor_agy.py`, `aecb_doctor.py`, `install_manifest.py`, `aecb_migrate.py`, `aecb_migrate_llm.py`, `aecb_llm_locate.py`, `aecb_ui.py`, `skill_promotion.py`, `live_status.py`, `live_status_render.py`, `ci_local.py`, `security_policy.py`, `supply_chain_audit.py` (+ su contrapartida Claude espejo donde corresponda) y actualización de tests en `scripts/py/tests/`.
  - **Remediaciones de núcleo (`P-02`)**: `agents/security-reviewer.md`, `skills/production-audit/SKILL.md` y `doc/00-governance/templates/security/VERIFICATION_MATRIX.md`.
  - **Documentación**: actualización integral de referencias/rutas antiguas en `doc/` (`00-governance`, `01-architecture` y `dgrms/`, `02-adr`, `04-operations`, `06-backlog/IDEAS.md` cierre Idea 4, `STATUS.md`, `LOG.md`).

## 1. Contexto y objetivos

- **Problema**: Resolver en una única entrega coherente tres necesidades dependientes descritas en el [REQ aprobado](REQ_aecb_req_secure_dev_plugin.md) y el [ADR-0009](../../02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md): (1) eliminar el bloqueo de `claude plugin validate` sobre `claude`/`claude-*` adoptando la nomenclatura única `aecb-*` en los 4 plugins preparados para distribución propia; (2) generalizar el contrato de addons en `aecb` y corregir las brechas detectadas en el núcleo (`P-02`); y (3) añadir el addon autónomo y multi-harness `aecb-secdev/` con coste `$0` y `0` impacto eager cuando no está instalado.
- **Objetivo**: Ejecutar el plan en **1 único PR** estructurado en **4 etapas internas ordenadas (TDD)**, logrando `0` errores y `0` avisos en `claude plugin validate --profile directory` para los 4 plugins y 7 packs, paridad `aecb-agy ↔ aecb-cc` en verde y migración reversible (`--restore`) de instalaciones previas.
- **Alcance**: Renombrado global `aecb-*`, migración de *old paths*, generalización multi-addon con `DOC-20`, arreglos de núcleo (`P-02`), implementación completa de `aecb-secdev/` (`6` skills, `3` subagentes de solo lectura, `3` comandos slash, `5` scripts stdlib `$0`, `5` plantillas) y actualización documental.
- **Fuera de alcance**: Cambios no relacionados en repositorios consumidores, introducción de dependencias de pago (`AECB_BUDGET = 0`) o duplicación de los motores de `supply_chain_audit.py` / `sast_adapters.py` / `security_governance.py`.

## 2. Diseño

Diagrama completo en [DGRM_aecb_multi_plugin_architecture.mmd](../../01-architecture/dgrms/DGRM_aecb_multi_plugin_architecture.mmd):

```mermaid
flowchart LR
    Engine["Motor agnóstico aecb<br/>harnesses.json · sync · migrate · ci_local"] --> P1["aecb-agy/<br/>Core Antigravity"]
    Engine --> P2["aecb-cc/<br/>Core Claude Code + 7 packs aecb-*"]
    Engine --> P3["aecb-llm/<br/>Addon + MCP aecb-llm (DOC-16)"]
    Engine --> P4["aecb-secdev/<br/>Addon SecDev (DOC-20)"]
    P4 -. "Si core presente" .-> Gate["DOC-18 release-gate"]
    P4 -. "Si core ausente" .-> Solo["100% autónomo con aviso"]
```

- **Estructura común de distribución propia para los 4 plugins** (`aecb-agy/`, `aecb-cc/`, `aecb-llm/`, `aecb-secdev/`):
  - `plugin.json` (Antigravity) + `.claude-plugin/plugin.json` + `.claude-plugin/marketplace.json`
  - `.claude-plugin/icon.png` (PNG cuadrado `512x512`, `< 2 MB`, compartido/referenciado por ambos manifiestos para eliminar `ICON_MISSING`)
  - `README.md` (`>= 40` palabras con línea `/plugin install <id> --marketplace <owner>/<repo>`), `license: "MIT"` y `AUTHOR` en manifiesto.
- **Árbol del nuevo plugin `aecb-secdev/`**:
  - `skills/` (`6` skills lazy con `references/` y secciones `OWN_WORKFLOWS` exactas):
    - `secdev-requirements-risk/` (incluye `references/stride-trust-boundaries.md` etiquetado como estándar complementario)
    - `secdev-appsec-controls/` (`references/` OWASP Top 10:2025, API Top 10:2023, OAuth2/OIDC/JWT, KDF/sesión, parsers/TOCTOU y memoria `C/C++/FFI`)
    - `secdev-code-dast-triage/` (`references/` flujo taint, Semgrep YAML local, Hotspots, VEX/upgrade 7 fases, `dast-zap-passive.md`)
    - `secdev-supply-chain-ops/` (`references/` vetting/confusion, SBOM/Cosign/SLSA, runners CI, fuga de secretos en 8 pasos y rotación `A+B`)
    - `secdev-privacy-logging/` (`references/` RGPD/LOPDGDD, NIST SP 800-57, `audit-event.schema.json` y catálogo de alertas)
    - `secdev-qa-release-gate/` (`references/` Scope Sheet, RACI, ASVS/SSDF, pruebas canary/purga/restore, alertas E2E 4 etapas, custodia SHA-256 y rollback con contención)
  - `agents/` (`3` subagentes de solo lectura): `secdev-appsec-reviewer.md` (`inherit`), `secdev-privacy-architect.md` (`inherit`), `secdev-qa-evaluator.md` (`flash`).
  - `commands/` (`3` comandos slash): `secdev-check.md`, `secdev-triage.md`, `secdev-gate.md`.
  - `templates/` (`5` plantillas Markdown): `TEMPLATE_SECURITY_REQUIREMENT_AND_SCOPE.md`, `TEMPLATE_RISK_AND_PRIVACY_INVENTORY.md`, `TEMPLATE_FIX_RECORD_AND_ROLLBACK.md`, `TEMPLATE_VERIFICATION_REPORT_AND_ACTA.md`, `TEMPLATE_EVIDENCE_CUSTODY_MANIFEST.md`.
  - `scripts/py/` (`5` scripts stdlib `$0` + suite `tests/`): `secdev_privacy_audit.py`, `secdev_log_schema_check.py`, `secdev_http_audit.py` (100 % pasivo, fail-closed fuera de loopback/staging autorizado), `secdev_supply_hygiene.py`, `secdev_report_scaffold.py` y un módulo ligero de detección del core (`secdev_core_bridge.py`) para emitir aviso no bloqueante cuando `DOC-18` no esté instalado.
- **Patrones, tipado e inmutabilidad**: solo Python `>= 3.10` stdlib; configuraciones y resultados con `@dataclass(frozen=True)`; `Tuple[...]` en lugar de listas mutables globales; validación estricta de rutas (`resolve()` dentro de raíz) y neutralización CR/LF/NUL/ANSI previa a cualquier salida o fichero.

## 3. Pasos (TDD)

Se ejecutará en **1 único PR** dividido en cuatro etapas incrementales verificadas en verde antes de pasar a la siguiente:

### Etapa 1: Renombrado global `aecb-*`, packs `aecb-<perfil>`, MCP `aecb-llm` y migración reversible

- [ ] **RED**: Añadir/actualizar tests que validen la nueva topología en `harnesses.json` (`aecb-agy`, `aecb-cc`, `pack_prefix: "aecb-"`, `addons.aecb-llm`, `addons.aecb-secdev`), detección de rutas heredadas (`antigravity`, `claude`, `claude-*`, `llm`, servidor MCP `llm`) en `aecb_migrate.py`/`aecb_migrate_llm.py`/`DOC-19`, y presencia de `README.md` + `license` + `.claude-plugin/icon.png` en los 4 plugins; verificar fallo inicial esperado.
- [ ] **GREEN**:
  - Renombrar directorios (`git mv`): `antigravity/` → `aecb-agy/`, `claude/` → `aecb-cc/`, `llm/` → `aecb-llm/`, y packs `aecb-cc/packs/claude-*` → `aecb-cc/packs/aecb-*`.
  - Actualizar `harnesses.json`, `package.json`, `install.ps1`, `install.sh` (aceptando aliases temporales con aviso hacia `agy`/`cc`/`llm`/`secdev`), `scripts/ps1/aecb-sync.ps1`, `scripts/sh/aecb-sync.sh`, `scripts/py/{sync_harness,harness_registry,audit_plugin_parity,install_manifest,aecb_llm_locate,aecb_ui,skill_promotion,live_status,live_status_render}.py` y servidor MCP en `aecb-llm/scripts/py/aecb_llm_mcp.py` (`SERVER_NAME = "aecb-llm"`, `.mcp.json`, registro `mcp_config.json`).
  - Ampliar `aecb_migrate.py`, `aecb_migrate_llm.py` (`--restore`) y `doctor_core.py` (`DOC-19`) para detectar y migrar con confirmación previa cualquier ruta o plugin antiguo.
  - Generar/colocar los 4 pares completos de distribución propia (`plugin.json`, `.claude-plugin/{plugin,marketplace}.json`, `.claude-plugin/icon.png` `512x512`, `README.md`, `license`).
- [ ] **REFACTOR**: Eliminar duplicados de constantes de ruta/nombre centralizándolas en `harness_registry.py`; mantener complejidad ciclomática `<= 15`.
- [ ] **VERIFY**: `sync_harness.py --check`, `claude plugin validate --profile directory` en `aecb-cc/`, `aecb-agy/`, `aecb-llm/` y los 7 packs `aecb-*` (`rc=0`, `0` avisos de nombre/icono), y tests unitarios de migración `--restore` en verde.

### Etapa 2: Remediaciones de núcleo (`P-02`) y contrato multi-addon (`P-03`, `DOC-20`)

- [ ] **RED**: Escribir tests que fallen comprobando: (a) soporte en `harness_registry.py`, `workflow_skeleton.py`, `audit_plugin_parity.py` y `workspace_audit.py` para addons con `mcp_server == ""` y con `agents/*.md` nativos; (b) existencia y ejecución de `DOC-20` en `doctor_core.py`, `doctor_agy.py` y doctor de `aecb-cc` sin romper `DOC-16`; (c) validación `require_vex_or_reachability_for_waiver` en `security_policy.py`/`supply_chain_audit.py` y ejecución condicionada de `security_governance.py` en `ci_local.py`.
- [ ] **GREEN**:
  - Actualizar `agents/security-reviewer.md` de OWASP Top 10:2017 a 2025.
  - Armonizar `skills/production-audit/SKILL.md` integrando referencia normativa no promediada hacia `security_governance.py release-gate` para controles bloqueantes de seguridad.
  - Conectar `security_governance.py check` / `release-gate` en `ci_local.py` (cuando exista `VERIFICATION_MATRIX.md` / `EXCEPTIONS.md` en el repo) y activar `require_vex_or_reachability_for_waiver` en `security_policy.py` + `supply_chain_audit.py`.
  - Sincronizar `doc/00-governance/templates/security/` en instalaciones `aecb-agy` y `VERIFICATION_MATRIX.md` (`VC-04` / `VC-05`).
  - Generalizar `workflow_skeleton.py`, `audit_plugin_parity.py` y `workspace_audit.py` sobre todos los `addons` de `harnesses.json` (incluyendo `agents/`), e implementar `DOC-20`.
- [ ] **REFACTOR**: Verificar complejidad `<= 15`, `0` literales triplicados y cero aumento de tokens en perfil `generic`.
- [ ] **VERIFY**: Suite de tests de `doctor_core`, `security_governance`, `supply_chain_audit`, `workflow_skeleton` y `audit_plugin_parity` en verde.

### Etapa 3: Implementación autocontenida del plugin `aecb-secdev/`

- [ ] **RED**: Crear tests unitarios en `aecb-secdev/scripts/py/tests/` que fallen inicialmente cubriendo: casos positivos/negativos/vacíos/malformados de los 5 scripts (`secdev_privacy_audit.py`, `secdev_log_schema_check.py`, `secdev_http_audit.py` 100 % pasivo + rechazo fail-closed externo, `secdev_supply_hygiene.py`, `secdev_report_scaffold.py`), degradación autónoma cuando falta `DOC-18` (`secdev_core_bridge.py`), longitudes `<= 140c` / `<= 120c`, `READ_ONLY_AGENT_REGEX` y `OWN_WORKFLOWS`.
- [ ] **GREEN**:
  - Crear manifiestos duales, `README.md`, `license` y `.claude-plugin/icon.png` para `aecb-secdev/`.
  - Redactar las `6` skills (`secdev-requirements-risk` incluyendo referencia breve STRIDE + Trust Boundaries etiquetada, `secdev-appsec-controls`, `secdev-code-dast-triage`, `secdev-supply-chain-ops`, `secdev-privacy-logging`, `secdev-qa-release-gate`) + `references/`, `3` subagentes de solo lectura, `3` comandos (`/secdev-check`, `/secdev-triage`, `/secdev-gate`) y `5` plantillas.
  - Implementar los `5` scripts Python stdlib `$0` + `secdev_core_bridge.py` respetando `<= 400` líneas por módulo y `0` duplicación de `supply_chain_audit.py` / `sast_adapters.py`.
- [ ] **REFACTOR**: Extraer utilidades comunes de sanitización/ruta segura dentro de `aecb-secdev/scripts/py/` evitando duplicar código; verificar cobertura `>= 80 %` y `sonar_audit.py` Rating A.
- [ ] **VERIFY**: Todos los tests de `aecb-secdev/` en verde, prueba de ejecución aislada sin `aecb-agy`/`aecb-cc` en verde, y `claude plugin validate --profile directory aecb-secdev` (`rc=0`, `0` errores, `0` avisos).

### Etapa 4: Documentación completa, auditoría integral y cierre del ciclo en Fase 3

- [ ] **RED**: Ejecutar `map_docs.py`, `consumer_refs.py`, `workspace_audit.py`, `doc_templates.py check` y `lint-markdown.ps1` para listar referencias antiguas de `antigravity/` / `claude/` / `llm/` pendientes en `doc/`.
- [ ] **GREEN**: Actualizar `README.md`, `rules/AGENTS.md`, manuales de `doc/04-operations/runbooks/`, diagramas `doc/01-architecture/dgrms/`, `.governance/docs-map.json`, `doc/06-backlog/IDEAS.md` (cierre de Idea 4), `doc/STATUS.md`, `doc/LOG.md` y pasar `ADR-0009` a `accepted`.
- [ ] **REFACTOR**: Ejecutar `workspace_audit.py --clean` y revisar que los 4 plugins mantengan `0` fugas `DOC-17`.
- [ ] **VERIFY**: `python scripts/py/ci_local.py` en verde completo (exit `0`), `claude plugin validate --profile directory` sobre `aecb-agy/`, `aecb-cc/`, `aecb-llm/`, `aecb-secdev/` y packs `aecb-*`, y verificación `install.ps1` + `/aecb-doctor` (`DOC-01`..`DOC-20`).

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta (`1 PR` por etapas + `aecb-*` + `aecb-secdev`) | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Reutiliza `DOC-18`, `ci_local.py`, `sync_harness.py` y `aecb_migrate*.py`; unifica nombres validados en CLI y deja los 4 plugins listos para distribución propia. | `F-01`, `F-02`, `F-03` |
| **Debilidades** | El PR toca muchos ficheros entre carpetas renombradas, docs y alta de `aecb-secdev`, exigiendo disciplina estricta entre sus 4 etapas internas. | `D-02` *(exige cuidado DOC-17)* |
| **Oportunidades** | Desbloquea los 7 packs `aecb-<perfil>` (Idea 4) y consolida la plantilla multi-addon reutilizable con `DOC-20`. | `O-02` |
| **Amenazas** | Posible ruptura temporal en clientes con rutas antiguas (`antigravity`, `claude`, `llm` MCP) o fallo de carga de `agents/` dentro de addons; mitigado con migración `--restore`, `DOC-19` y smoke test temprano en Etapa 2. | `A-01`, `A-02` |

- **Veredicto**: **`GO (Propuesta A)`** fundamentado y aprobado en [DAFO_PLAN_aecb_req_secure_dev_plugin.md](DAFO_PLAN_aecb_req_secure_dev_plugin.md).

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Nomenclatura `aecb-agy`, `aecb-cc`, `aecb-llm`, `aecb-secdev` y packs `aecb-<perfil>` | Mantener `claude-*` o `aecb-claude` (error o aviso en validador) | Renombrar carpetas, manifiestos, scripts, tests y docs | Migración única por máquina existente (`DOC-19` + `--restore`) |
| Renombrar servidor MCP `llm` → `aecb-llm` | Mantener identificador interno `llm` | Ajustar `.mcp.json`, `mcp_config.json`, `aecb_llm_mcp.py` y `aecb_migrate_llm.py` | Re-registrar MCP en entornos locales tras migrar |
| Preparar los 4 plugins para distribución propia (`icon.png`, `README.md`, `license`) + autonomía de `aecb-secdev` | Depender siempre del núcleo instalado o duplicar motores `DOC-18` | 4 iconos `512x512`, 4 READMEs y `secdev_core_bridge.py` ligero | Mantener sincronizada la documentación de instalación por plugin |
| Entregar en **1 único PR** con 4 etapas internas TDD | 2 PRs secuenciales (Rename/Base + `aecb-secdev`) | Diff más amplio en revisión final | Mayor superficie a revertir si hiciera falta rollback global |

## 6. Riesgos y rollback

- **Riesgo 1 — Rutas locales antiguas en usuarios existentes**: `antigravity`, `claude` o MCP `llm` quedan huérfanos o en conflicto. **Mitigación**: pre-vuelo obligatorio de `aecb_migrate.py` + `aecb_migrate_llm.py` en `install.{ps1,sh}`, aliases temporales con aviso y `DOC-19` activo.
- **Riesgo 2 — Descubrimiento de `agents/` en addons**: si alguno de los dos harnesses no autocargara `aecb-secdev/agents/*.md` desde carpeta addon. **Mitigación**: smoke test explícito en Etapa 2/3 y copia condicional declarada en `aecb-sync` / instalador si hiciera falta.
- **Riesgo 3 — Fugas `DOC-17` o enlaces rotos tras renombrar docs**: **Mitigación**: ejecución obligatoria de `consumer_refs.py`, `map_docs.py` y `lint-markdown.ps1` antes de dar la Etapa 4 por terminada.
- **Rollback (`< 2` minutos)**:
  - **Local**: `aecb_migrate.py --restore` y `aecb_migrate_llm.py --restore`; y para `aecb-secdev`, retirar `~/.gemini/config/plugins/aecb-secdev` y desinstalar `aecb-secdev` en Claude Code.
  - **Repositorio**: `git revert <sha-del-squash>` sobre el commit del PR único y verificación con `python scripts/py/ci_local.py`.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [x] **CA-01..CA-05 (`Frontera, Tokens, Paridad, Addon opcional, DOC-17`)**: Cubiertos en Etapas 2, 3 y 4 con `workspace_audit.py`, `audit_plugin_parity.py`, `workflow_skeleton.py`, `consumer_refs.py` y `map_docs.py`.
- [x] **CA-06..CA-09 (`Scripts deterministas $0`)**: Cubiertos con tests unitarios y casos positivos/negativos/límite en Etapa 3 (`secdev_privacy_audit.py`, `secdev_log_schema_check.py`, `secdev_http_audit.py`, `secdev_supply_hygiene.py`).
- [x] **CA-10..CA-11 (`SonarQube A >= 80 % cobertura y Rollback seguro`)**: Cubiertos en Etapas 3 y 4 con `sonar_audit.py` y tests de `secdev_report_scaffold.py` / `TEMPLATE_FIX_RECORD_AND_ROLLBACK.md`.
- [x] **CA-12..CA-14 (`Distribución propia, Migración DOC-19/DOC-20, Autonomía sin core`)**: Cubiertos en Etapas 1, 2 y 3 con `claude plugin validate --profile directory` (`rc=0`, `0` avisos), `aecb_migrate*.py --restore`, `DOC-19`/`DOC-20` y prueba aislada de `aecb-secdev`.

## 8. Paridad aecb-agy ↔ aecb-cc

| Superficie | `aecb-agy` | `aecb-cc` | Mecanismo de paridad |
| :--- | :--- | :--- | :--- |
| **Core y perfiles** | `aecb-agy/` (`minimal` / `full`) | `aecb-cc/` + `packs/aecb-<perfil>/` | `sync_harness.py` + `audit_plugin_parity.py` sobre raíz única (`skills/`, `agents/`, `scripts/py/`). |
| **Addon `aecb-llm`** | `aecb-llm/` + `plugin.json` + MCP `aecb-llm` | `aecb-llm/` + `.claude-plugin/` + `.mcp.json` | Fuente única; `commands/aecb-llm.md` ↔ `skills/aecb-llm/SKILL.md`; `DOC-16`. |
| **Addon `aecb-secdev`** | `aecb-secdev/` (`6` skills, `3` agentes, `5` scripts, `5` plantillas) | `aecb-secdev/` + `commands/secdev-*.md` | Fuente única; `commands/secdev-*.md` ↔ triggers de skills; `DOC-20`; `0` servidores MCP nuevos. |

## 9. Preguntas abiertas

- Sin preguntas abiertas pendientes (`P-01`..`P-07` del REQ y `P-01`..`P-02` del `DAFO_PLAN` cerradas y reflejadas en [ADR-0009](../../02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md)). Plan listo para revisión y visto bueno del usuario antes de iniciar la Etapa 1 de implementación.

## 10. Referencias

- [REQ_aecb_req_secure_dev_plugin.md](REQ_aecb_req_secure_dev_plugin.md)
- [DAFO_PLAN_aecb_req_secure_dev_plugin.md](DAFO_PLAN_aecb_req_secure_dev_plugin.md)
- [ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md](../../02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md)
- [DGRM_aecb_multi_plugin_architecture.mmd](../../01-architecture/dgrms/DGRM_aecb_multi_plugin_architecture.mmd)
- [DAFO.md](../../00-governance/DAFO.md)
- [IDEAS.md](../IDEAS.md)
- [ADR_aecb_0007_rename_and_harness_registry.md](../../02-adr/ADR_aecb_0007_rename_and_harness_registry.md)
- [ADR_aecb_0008_aecb_llm_connector.md](../../02-adr/ADR_aecb_0008_aecb_llm_connector.md)
- [harnesses.json](../../../harnesses.json)
