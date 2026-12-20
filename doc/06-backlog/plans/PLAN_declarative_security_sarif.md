# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `declarative_security_sarif`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `LISTO PARA EJECUCIÓN`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_declarative_security_sarif.md` (Issue `#255`)

---

## 0. Estado actual

Se parte de un repositorio **100 % Python 3.12+ stdlib** (`0` dependencias externas, `0` archivos `.ps1`/`.sh`/`.js`/`.ts` nuevos) con `aecb-cc/scripts/py/doctor_claude.py` en `791` líneas (techo Sonar `S104 <= 800`) y `scripts/py/mods_check.py` en `403` líneas:

- [`aecb-cc/project-template/.claude/settings.json`](../../../aecb-cc/project-template/.claude/settings.json): incluye `permissions.allow/ask/deny` y `autoMode.allow: ["$defaults"]`, pero no activa `blockReadsOutsideWorkingDirectories` / `blockWritesOutsideWorkingDirectories` ni incluye plantillas opt-in de patrones o `managed-mcp.example.json`.
- [`aecb-secdev/templates/`](../../../aecb-secdev/templates/): contiene plantillas Markdown de ciclo SDLC, sin `security-patterns.yaml` ni `claude-security-guidance.md`.
- [`aecb-secdev/scripts/py/`](../../../aecb-secdev/scripts/py/): dispone de `secdev_core_bridge.py`, `secdev_http_audit.py`, `secdev_log_schema_check.py`, `secdev_privacy_audit.py`, `secdev_report_scaffold.py` y `secdev_supply_hygiene.py`, pero carece de lectura/triaje de `results.sarif`.
- [`scripts/py/mods_check.py`](../../../scripts/py/mods_check.py): valida las 6 claves admin en `ADMIN_POLICY_KEYS`, pero `DOC-18` no inspecciona `allowManagedPermissionRulesOnly` ni `managedMcpServers` ni pasaba `project_settings` a `doctor_mods_notes`.
- [`install.py`](../../../install.py): preserva únicamente `.claude/settings.json` al copiar la plantilla de proyecto.

## 1. Contexto y objetivos

- **Problema**: Issue `#255` solicita incorporar seguridad declarativa opt-in (`.claude/security-patterns.yaml`, `claude-security-guidance.md`, `blockReadsOutsideWorkingDirectories` / `blockWritesOutsideWorkingDirectories`, ejemplo documentado de `autoMode` y `managed-mcp.example.json`), triaje local SARIF 2.1.0 (`results.sarif`) en `aecb-secdev` y validación `DOC-18` de `allowManagedPermissionRulesOnly` / `managedMcpServers`.
- **Objetivo**: Entregar CA-01..CA-04 en Python 3.12+ stdlib puro, manteniendo `ADMIN_POLICY_KEYS` en exactamente 6 claves, `doctor_claude.py <= 800` líneas, `install.py` no destructivo y todos los gates de calidad en verde.
- **Alcance**: `aecb-secdev/templates/`, `aecb-secdev/scripts/py/sarif_triage.py`, `aecb-cc/project-template/.claude/`, `install.py`, `scripts/py/mods_check.py`, `aecb-cc/scripts/py/doctor_claude.py` (1 línea lógica), `harnesses.json` y tests asociados.
- **Fuera de alcance**: Modificar `scripts/py/workspace_audit.py`; alterar las 6 claves de `ADMIN_POLICY_KEYS`; ejecutar escáneres SAST externos o añadir dependencias YAML de terceros.

## 2. Diseño

```mermaid
flowchart LR
    TPL["aecb-secdev/templates/ + project-template/.claude/"] -->|"install.py (no destructivo)"| PROJ["Proyecto consumidor (.claude/)"]
    SARIF["results.sarif (SARIF 2.1.0)"] --> TRIAGE["aecb-secdev/scripts/py/sarif_triage.py"]
    TRIAGE -->|"redact_sensitive + sanitize_text"| OUT["Resumen JSON / texto + exit 0/1/2"]
    SET["settings.json (usuario / proyecto)"] --> DOC18["doctor_claude.py (DOC-18)"]
    DOC18 --> MODS["scripts/py/mods_check.py"]
    MODS -->|"6 claves admin + allowManagedPermissionRulesOnly + managedMcpServers"| REP["PASS / WARN + infos"]
```

- **Plantillas opt-in (`CA-01`, `CA-02`)**:
  - `security-patterns.yaml` (en `aecb-secdev/templates/` y `aecb-cc/project-template/.claude/`): catálogo regex puro (sin secretos reales) para secretos, aislamiento multi-tenant y valores inseguros por defecto.
  - `claude-security-guidance.md` (en ambas ubicaciones): guía operativa con ejemplos documentados de `autoMode.environment`, `hard_deny`, `soft_deny` y `classifyAllShell`, manteniendo intacto `"$defaults"`.
  - `aecb-cc/project-template/.claude/managed-mcp.example.json`: ejemplo JSON válido sin secretos de `allowManagedPermissionRulesOnly` y `managedMcpServers`.
  - `aecb-cc/project-template/.claude/settings.json`: añade `permissions.blockReadsOutsideWorkingDirectories: true` y `permissions.blockWritesOutsideWorkingDirectories: true`.
  - `install.py`: amplía la preservación no destructiva con `PRESERVED_TEMPLATE_FILES`.
- **Triaje SARIF (`CA-03`)**:
  - `aecb-secdev/scripts/py/sarif_triage.py` (`<= 250` L): reutiliza `secdev_core_bridge.py`, mapea severidad por `security-severity` CVSS o `level`, normaliza CWE y OWASP 2025, redacta secretos/PII en mensajes, excluye `suppressions` aceptadas del bloqueo y soporta `--fail-on`, `--min-severity` y `--json`.
- **Validación `DOC-18` (`CA-03`)**:
  - `scripts/py/mods_check.py`: mantiene `ADMIN_POLICY_KEYS` en exactamente 6 claves y añade `validate_declarative_security_settings` para `allowManagedPermissionRulesOnly` (`bool`) y `managedMcpServers` (`dict` nombre no vacío -> `dict`, o `list` de nombres no vacíos / `dict`). `run_admin_policy_check` conserva `missing_keys` alineado a las 6 claves admin e informa claves declarativas faltantes en `infos`.
  - `aecb-cc/scripts/py/doctor_claude.py`: pasa `project_settings=ctx.project_dir / _DIR_DOT_CLAUDE / FILE_SETTINGS` a `doctor_mods_notes` (`792` líneas, `<= 800`).

## 3. Pasos (TDD)

- [x] **RED**: Revisar `test_doctor_claude.py`, `test_mods_governance.py`, `test_best_practices_a.py`, `test_install_py.py` y `test_secdev_core_bridge.py`.
- [x] **GREEN**: Implementar plantillas, `sarif_triage.py`, validación declarativa en `mods_check.py`, `project_settings` en `DOC-18`, preservación en `install.py`, asimetría en `harnesses.json` y tests unitarios.
- [x] **REFACTOR**: Ejecutar `sync_harness.py --repo-root .` y comprobar SonarQube Rating A (`S104 <= 800`, `sarif_triage.py <= 250` L, `S3776 <= 15`, `S107 <= 7`, `S1192 = 0`, `S108 = 0`).
- [x] **VERIFY**: Ejecutar `pytest`, `language_purity.py`, `markdown_lint.py`, `sonar_audit.py`, `prompt_audit.py --check`, `harness_audit.py --check`, `map_docs.py`, `consumer_refs.py`, `doc_templates.py check`, `sync_harness.py --check`, `audit_plugin_parity.py` y `ci_local.py run --fast`.

## 4. Análisis DAFO de la propuesta

| Dimensión | Evaluación de la propuesta | Vínculo con `DAFO.md` general |
| :--- | :--- | :--- |
| **Fortalezas** | Reutiliza `secdev_core_bridge.py` y `mods_check.py` sin añadir dependencias ni rebasar el límite de 800 líneas en `doctor_claude.py` | `F-01` |
| **Debilidades** | Las claves de `.claude/settings.json` son específicas de Claude Code y requieren asimetría declarada respecto a Antigravity | `D-01` |
| **Oportunidades** | El triaje SARIF 2.1.0 agnóstico con redacción automática sirve tanto a `aecb-agy` como a `aecb-cc` con coste `$0` | `O-01` |
| **Amenazas** | Falsas fugas de secretos dentro de mensajes SARIF o sobrescritura de reglas personalizadas; mitigado con `redact_sensitive` y `PRESERVED_TEMPLATE_FILES` | `A-01` |

- **Veredicto**: `GO`

## 5. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Validar `allowManagedPermissionRulesOnly` / `managedMcpServers` en `mods_check.py` sin tocar `ADMIN_POLICY_KEYS` | Añadirlas a `ADMIN_RECOMMENDED_KEYS` | Función helper dedicada (`validate_declarative_security_settings`) | Ninguno |
| Documentar `autoMode` avanzado en `claude-security-guidance.md` y mantener `settings.json` mínimo válido | Meter reglas de ejemplo activas o comentarios no JSON en `settings.json` | Un fichero guía separado | Ninguno |
| Módulo `sarif_triage.py` autónomo en `aecb-secdev/scripts/py/` | Importar `scripts/py/sast_adapters.py` desde el addon | Reutilización ligera de mapeo OWASP | Ninguno |

## 6. Riesgos y rollback

- **Riesgo**: Romper contratos de tests existentes (`ADMIN_POLICY_KEYS`, `missing_keys`, `install.py` o `doctor_claude.py <= 800`). **Mitigación**: preservar exactamente las 6 claves admin en `ADMIN_POLICY_KEYS` y `missing_keys`, y añadir tests explícitos.
- **Riesgo**: Falso positivo de escáner de secretos en `security-patterns.yaml`. **Mitigación**: solo expresiones regulares genéricas sin tokens literales.
- **Rollback**: `git revert <sha-del-squash>` seguido de `python3 scripts/py/sync_harness.py --repo-root .`.

<!-- aecb-extensions -->

## 7. Criterios de aceptación

- [x] **CA-01**: Plantillas opt-in `security-patterns.yaml` y `claude-security-guidance.md` añadidas en `aecb-secdev/templates/` y `aecb-cc/project-template/.claude/` con preservación no destructiva en `install.py`.
- [x] **CA-02**: `aecb-cc/project-template/.claude/settings.json` incluye `permissions.blockReadsOutsideWorkingDirectories` y `permissions.blockWritesOutsideWorkingDirectories`; `claude-security-guidance.md` documenta `autoMode` (`environment`, `hard_deny`, `soft_deny`, `classifyAllShell`) y `managed-mcp.example.json` ejemplifica configuración gestionada válida.
- [x] **CA-03**: `aecb-secdev/scripts/py/sarif_triage.py` parsea y triaja `results.sarif` con redacción de secretos/PII, y `DOC-18` (`doctor_claude.py` delegando en `mods_check.py`) valida `allowManagedPermissionRulesOnly` y `managedMcpServers` manteniendo `doctor_claude.py <= 800` L.
- [x] **CA-04**: Tests unitarios en `aecb-secdev/scripts/py/tests/`, `test_doctor_claude.py`, `test_mods_governance.py`, `test_best_practices_a.py` y `test_install_py.py` en verde, más asimetría declarada en `harnesses.json`.

## 8. Paridad aecb-agy ↔ aecb-cc

Las plantillas opt-in (`aecb-secdev/templates/`) y el triaje SARIF 2.1.0 (`aecb-secdev/scripts/py/sarif_triage.py`) aplican por igual a `aecb-agy` y `aecb-cc`. Las claves propias de `.claude/settings.json` (`blockReadsOutsideWorkingDirectories`, `blockWritesOutsideWorkingDirectories`, `autoMode`, `allowManagedPermissionRulesOnly`, `managedMcpServers`) quedan declaradas en `harnesses.json` bajo `asymmetries.agy.declarative_security_settings`.

## 9. Preguntas abiertas

- **P-01**: Sin preguntas abiertas bloqueantes para `#255`.

## 10. Referencias

- [`DOCS_declarative_security_sarif.md`](../../05-changelog/DOCS_declarative_security_sarif.md)
- [`aecb-secdev/templates/claude-security-guidance.md`](../../../aecb-secdev/templates/claude-security-guidance.md)
- Issue `#255`
