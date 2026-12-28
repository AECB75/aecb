# Fase 1: Toma de requisitos e impacto — Addon opcional `aecb-factory`

> **ID de Tarea**: `feat/aecb/addon-aecb-factory`
> **Fecha**: `2026-12-27` | **Autor/Rol**: `Antigravity / Arquitecto de Harness`
> **Estado**: `APROBADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/REQ_aecb_factory_addon.md`

---

## 0. Estado actual

| Pieza | Dónde | Hoy | Problema |
| :--- | :--- | :--- | :--- |
| Contrato multi-addon | `harnesses.json`, `install.py`, `doctor_checks.py` | 4 plugins (`aecb-agy`, `aecb-cc`, `aecb-llm`, `aecb-secdev`); `--clean` solo limpia `aecb-agy` | Falta un addon opcional de Software Factory y limpieza gestionada `--clean` en addons |
| Cadena CI/CD agnóstica | `.woodpecker/pr.yaml`, `scripts/py/ci_status.py` | Solo hay verificación PR puntual sin plantillas reutilizables ni gates de promoción/CalVer/cards | Cada repo consumidor reinventa promoción fast-forward, CalVer y auditoría LLM |
| Orquestación E2E | `tracker_adapter.py`, `stitch-loop`, `ci_local.py`, `pr_steward.py` | Motores existentes en el núcleo pero sin addon unificador de entrega | Falta flujo guiado que componga núcleo + gates de fábrica sin duplicar código |

## 1. Contexto y objetivos

- **Problema**: Convertir un repositorio consumidor en una Software Factory `$0` (CI de PR en Woodpecker, promoción *fast-forward*, releases CalVer *forward-only*, verificación post-despliegue de tarjetas UI/endpoints y auditoría determinista de borradores LLM) requiere repetir guiones y plantillas en cada proyecto.
- **Objetivo**: Crear el 5º plugin autocontenido del ecosistema `aecb` (`aecb-factory`) siguiendo `ADR-0009`: composición pura sobre el núcleo existente (sin duplicar motores), autonomía degradada cuando falta el núcleo y presupuesto estricto `$0` en Python `3.12+` stdlib.
- **Alcance**: `aecb-factory/` (manifiestos duales, icono `512x512`, `README.md`, 6 scripts stdlib + tests TDD, 4 plantillas, 4 skills lazy, 2 subagentes de solo lectura, 3 comandos `/factory-*`), registro en `harnesses.json`, limpieza `--clean` en `install.py` para addons, `ADR-0012`, manual operativo y pruebas de integración.
- **Fuera de alcance**: Secretos reales, infraestructura de despliegue concreta, referencias a repositorios consumidores (`DOC-17`), dependencias de pago o GitHub Actions activas.

## 2. Requisitos funcionales

- **RF-01 (Estructura dual `ADR-0009`)**: `aecb-factory/` publica `plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.claude-plugin/icon.png` (`512x512`) y `README.md` (`>= 40` palabras e instrucción `/plugin install`).
- **RF-02 (Puente autónomo `factory_core_bridge.py`)**: Detecta módulos núcleo (`ci_local.py`, `ci_status.py`, `tracker_adapter.py`, `pr_steward.py`, `doc_templates.py`, `backlog.py`), redacta secretos/PII, sanitiza texto y valida rutas (`safe_path`). Opera en modo autónomo degradado sin bloquear cuando falta el núcleo.
- **RF-03 (Promoción *fast-forward* `factory_promote.py`)**: Promueve el commit exacto probado entre ramas (`source` -> `target`) exigiendo ancestro directo (`git merge-base --is-ancestor`), prohibiendo `--force`/divergencia, omitiendo cambios solo de documentación con `--skip-docs-only` y usando `git update-ref` atómico en `--apply`.
- **RF-04 (CalVer *forward-only* `factory_calver.py`)**: Valida y calcula tags monotónicos `vYYYY.MM.DD.N` con fechas reales, rechazando duplicados o retrocesos respecto al último tag CalVer existente.
- **RF-05 (Deploy Card Gate `factory_deploy_gate.py`)**: Evalúa un manifiesto JSON de tarjetas/endpoints (`http`/`https`, sin credenciales embebidas, timeout acotado `1..10s`) sin promedios: cualquier tarjeta obligatoria fallida devuelve `FAIL` (`exit 1`). Soporta transporte inyectable y `--dry-run`.
- **RF-06 (Auditoría LLM local `factory_llm_audit.py`)**: Trata borradores LLM de pipeline como `untrusted`; detecta fugas de secretos/PII, marcadores de autopublicación, referencias a ficheros inexistentes (`--repo`) y afirmaciones de versión/puerto sin cita comprobable (`--require-citations`).
- **RF-07 (Plantillas Woodpecker y orquestación E2E `factory_pipeline_scaffold.py`)**: Instala plantillas preservando archivos existentes salvo `--force`, valida `.woodpecker/*.yaml|*.yml` (solo `from_secret:`, sin push forzado en ramas protegidas, sin `docker.sock` ni claves de despliegue en PR) y ofrece 4 skills + 2 subagentes RO + 3 comandos que orquestan el núcleo existente sin duplicarlo.

## 3. Requisitos no funcionales

- **Pureza y coste**: 100 % Python `3.12+` stdlib, `cost: free`, `$0` por defecto (`language_purity.py` exit `0`).
- **Calidad SonarQube Rating A**: Complejidad cognitiva `<= 15` (`S3776`), parámetros `<= 7` (`S107`), cero literales duplicados `>= 3x` (`S1192`), cero `except` vacíos (`S108`), ficheros `<= 400` líneas (objetivo).
- **Agnosticismo y seguridad**: Cero referencias a consumidores (`consumer_refs.py` exit `0`), cero `shell=True`, redacción de secretos y organización canónica `AECB75`.
- **Presupuesto de tokens**: Skills `<= 140c`, agentes `<= 120c`, `model: flash` y solo herramientas de lectura en agentes `reviewer`/`evaluator`.

## 4. Impacto y retrocompatibilidad

- **Contratos afectados**: Registro de `aecb-factory` en `harnesses.json`, `_DEFAULT_ADDONS`, `workflow_skeleton.py`, `ci_local.py`, `aecb_registry.py`, `security-surface.json` y soporte `--clean` en `_install_addon` de `install.py` (preservando `.data/`).
- **¿Rompe algo?**: `NO`. Addon 100 % opcional; los plugins `aecb-agy`, `aecb-cc`, `aecb-llm` y `aecb-secdev` siguen operando sin él.
- **Rollback**: `git revert <sha-del-squash>`, `python scripts/py/sync_harness.py` y `python install.py aecb-agy --clean`.

## 5. Criterios de aceptación

- [x] **CA-01**: `aecb-factory` cumple `ADR-0009` (`harness_registry.check` y `audit_plugin_parity.py` en `PASS`).
- [x] **CA-02**: Los 6 scripts pasan sus pruebas TDD unitarias (`uv run --offline --no-project --with pytest`) al 100 % offline.
- [x] **CA-03**: `workflow_skeleton.py`, `workspace_audit.py`, `sonar_audit.py`, `language_purity.py` y `consumer_refs.py` salen con `0`.
- [x] **CA-04**: `install.py --clean` limpia subdirectorios gestionados de addons preservando `.data/`.
- [x] **CA-05**: `ci_local.py run --fast` imprime `Todo en verde.` (`exit 0`).
- [x] **CA-06**: Reinstalación limpia `aecb-agy` (`minimal`) + `aecb-llm` + `aecb-secdev` + `aecb-factory` preserva `mcp_config.json` y `AECB_ENV_DIR`.
- [x] **CA-07**: `aecb_doctor.py` (`DOC-01..DOC-22`) valida los 3 addons instalados (`DOC-20`) y `factory_core_bridge.py` detecta el núcleo.

## 6. Paridad antigravity ↔ claude

Las `4` skills, `2` subagentes de solo lectura, `4` plantillas y `6` scripts stdlib funcionan idénticamente en ambos harnesses; los `3` comandos slash (`/factory-check`, `/factory-promote`, `/factory-gate`) son propios de Claude Code y declaran explícitamente su equivalente en Antigravity (`skills/` y `scripts/py/`).

## 7. Preguntas abiertas

- **P-01**: ¿Añadir adaptador para otros motores CI (p. ej. Forgejo/GitLab) en el futuro? Por defecto: mantener Woodpecker (`$0` self-hosted) como plantilla de referencia hasta que haya un consumidor real que lo pida.

## 8. Referencias

- `doc/06-backlog/plans/PLAN_aecb_factory_addon.md`
- `doc/02-adr/ADR_aecb_0012_aecb_factory_software_factory_addon.md`
- `doc/02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md`
