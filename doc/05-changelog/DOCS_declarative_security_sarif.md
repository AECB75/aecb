# Fase 3: Documentación y notas de versión

> **ID de Tarea**: `declarative_security_sarif`
> **Fecha**: `2026-12-20` | **Autor/Rol**: `Antigravity / implementador`
> **Estado**: `COMPLETO`
> **Ubicación en el repo**: `doc/05-changelog/DOCS_declarative_security_sarif.md` (Issue `#255`)

---

## 0. Estado actual

Esta entrega implementa la seguridad declarativa opt-in y el triaje SARIF 2.1.0 (**100 % Python 3.12+ stdlib**) conforme a la Issue `#255`, preservando las 6 claves de `ADMIN_POLICY_KEYS`, el límite `S104 <= 800` en `doctor_claude.py` y el comportamiento no destructivo de `install.py`.

## 1. Contexto y objetivos

- **Problema**: `aecb-cc/project-template/.claude/` carecía de plantillas declarativas (`security-patterns.yaml`, `claude-security-guidance.md`, `managed-mcp.example.json`) y controles `blockReadsOutsideWorkingDirectories` / `blockWritesOutsideWorkingDirectories`; `aecb-secdev` no incluía lector/triaje SARIF y `DOC-18` no validaba `allowManagedPermissionRulesOnly` ni `managedMcpServers`.
- **Objetivo**: Documentar las nuevas plantillas, el módulo `sarif_triage.py`, la validación `DOC-18` y la asimetría declarada en `harnesses.json`.
- **Alcance**: Plan [`PLAN_declarative_security_sarif.md`](../06-backlog/plans/PLAN_declarative_security_sarif.md) y estas notas de versión.
- **Fuera de alcance**: Dependencias YAML externas o escáneres SAST remotos de pago.

## 2. Notas de versión (`#255`)

- **feat**:
  - `aecb-secdev/templates/security-patterns.yaml` y `aecb-cc/project-template/.claude/security-patterns.yaml`: catálogo regex opt-in (secretos, aislamiento multi-tenant y valores inseguros por defecto; cero credenciales reales).
  - `aecb-secdev/templates/claude-security-guidance.md` y `aecb-cc/project-template/.claude/claude-security-guidance.md`: guía opt-in con ejemplos de `autoMode` (`environment`, `hard_deny`, `soft_deny`, `classifyAllShell`), aislamiento de directorios, política gestionada y triaje SARIF.
  - `aecb-cc/project-template/.claude/managed-mcp.example.json`: ejemplo JSON válido sin secretos de `allowManagedPermissionRulesOnly` y `managedMcpServers`.
  - `aecb-cc/project-template/.claude/settings.json`: añade `permissions.blockReadsOutsideWorkingDirectories: true` y `permissions.blockWritesOutsideWorkingDirectories: true` conservando `"$defaults"` y listas `allow`/`ask`/`deny`.
  - `install.py`: preserva `settings.json`, `security-patterns.yaml`, `claude-security-guidance.md` y `managed-mcp.example.json` si ya existen en el proyecto destino.
  - `aecb-secdev/scripts/py/sarif_triage.py`: CLI y librería stdlib para lectura/triaje de `results.sarif` (SARIF 2.1.0), mapeo CWE/OWASP 2025, severidad CVSS/`level`, redacción de secretos/PII con `secdev_core_bridge.redact_sensitive`, exclusión de `suppressions` aceptadas, `--fail-on`, `--min-severity` y `--json`.
  - `scripts/py/mods_check.py` (espejado en `aecb-cc/scripts/py/`): añade `validate_declarative_security_settings` para `allowManagedPermissionRulesOnly` y `managedMcpServers` sin alterar `ADMIN_POLICY_KEYS` ni `missing_keys`.
  - `aecb-cc/scripts/py/doctor_claude.py`: pasa `project_settings` a `mods_check.doctor_mods_notes` dentro de `DOC-18` (`<= 800` líneas).
  - `harnesses.json`: declara `asymmetries.agy.declarative_security_settings`.
- **Retrocompatibilidad**: `100 % retrocompatible`. Las plantillas son opt-in, `install.py` no sobrescribe personalizaciones existentes y los avisos de claves declarativas ausentes en `DOC-18` son informativos (no bloqueantes).

## 3. Espina documental

- [x] Sin ADR nuevo: extensión incremental sobre el Bloque A (`#235`) y `aecb-secdev` (`ADR-0009`).
- [x] Docstrings de `sarif_triage.py` y `mods_check.py` actualizados.
- [x] Diagrama Mermaid incluido en `PLAN_declarative_security_sarif.md`.
- [x] `TODO.md` y archivo en `doc/06-backlog/done/` actualizados con `archive_todo.py`.
- [x] Postmortem no requerido (rama `feat/*`).

<!-- aecb-extensions -->

## 4. Criterios de aceptación

- [x] **CA-01**: ningún documento cita scripts, rutas o flujos inexistentes (validado con `map_docs.py` y `consumer_refs.py`).

## 5. Paridad aecb-agy ↔ aecb-cc

Las plantillas opt-in en `aecb-secdev/templates/` y `aecb-secdev/scripts/py/sarif_triage.py` son agnósticos y sirven a ambos harnesses. Las claves específicas de `.claude/settings.json` quedan declaradas en `harnesses.json` bajo `asymmetries.agy.declarative_security_settings`.

## 6. Preguntas abiertas

- **P-01**: Sin preguntas abiertas para `#255`.

## 7. Referencias

- [`PLAN_declarative_security_sarif.md`](../06-backlog/plans/PLAN_declarative_security_sarif.md)
- [`aecb-secdev/templates/claude-security-guidance.md`](../../aecb-secdev/templates/claude-security-guidance.md)
- Issue `#255`
