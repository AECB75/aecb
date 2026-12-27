# ADR-0012: Addon opcional `aecb-factory` de Software Factory agnóstica (`$0`)

> **ID de Tarea**: `feat/aecb/addon-aecb-factory`
> **Fecha**: `2026-12-27` | **Autor/Rol**: `Antigravity / Arquitecto de Harness`
> **Estado**: `Aceptado`
> **Ubicación en el repo**: `doc/02-adr/ADR_aecb_0012_aecb_factory_software_factory_addon.md`

---

## 0. Estado actual

El ecosistema `aecb` agrupa 4 plugins autocontenidos (`aecb-agy`, `aecb-cc`, `aecb-llm`, `aecb-secdev`) regidos por `ADR-0009` y un instalador dinámico dirigido por `harnesses.json`. Las piezas de Software Factory (verificación PR en Woodpecker, promoción *fast-forward*, versionado CalVer *forward-only*, gate de tarjetas post-despliegue y auditoría de borradores LLM) estaban dispersas o ausentes como flujo reutilizable y agnóstico.

## 1. Contexto y objetivos

- **Problema**: Un equipo que adopta `aecb` necesita un addon opcional que estandarice la cadena de entrega CI/CD con presupuesto `0 $` y orqueste las capacidades ya existentes (`tracker_adapter.py`, `stitch-loop`/`DESIGN.md`, `ci_local.py`, `ci_status.py`, `pr_steward.py`) sin hinchar el perfil `generic` ni duplicar motores.
- **Objetivo**: Definir `aecb-factory` como 5º plugin autocontenido bajo el contrato multi-addon de `ADR-0009`, añadir soporte `--clean` seguro en `_install_addon` de `install.py` y garantizar funcionamiento autónomo degradado cuando falta el núcleo.

## 2. Opciones consideradas

| Opción | A favor | En contra | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- | :--- |
| **A. Embeber en `generic`** | Cero plugins nuevos | Incrementa tokens eager en sesiones sin CI/CD | Bajo | Violación del presupuesto de contexto |
| **B. Mover motores del core al addon** | Núcleo más ligero | Rompe compatibilidad con consumidores existentes | Alto | Duplicación o migraciones forzadas |
| **C. Addon opcional por composición (`aecb-factory`)** | Cero ruptura, `0` tokens si no se instala, reutiliza core y opera autónomo | Mantener un manifiesto dual más | Medio | Ninguno relevante (`harnesses.json` ya es dinámico) |

## 3. Decisión

Adoptar la **Opción C**:

1. Crear `aecb-factory/` con manifiestos duales (`plugin.json`, `.claude-plugin/{plugin.json,marketplace.json}`), icono `512x512` propio, `README.md`, `6` scripts Python `3.12+` stdlib (`factory_core_bridge.py`, `factory_promote.py`, `factory_calver.py`, `factory_deploy_gate.py`, `factory_llm_audit.py`, `factory_pipeline_scaffold.py`) y sus pruebas TDD offline.
2. Publicar `4` plantillas (`woodpecker-pr`, `woodpecker-promote`, `deploy-cards`, `TEMPLATE_FACTORY_LLM_AUDIT`), `4` skills lazy (`<= 140c`), `2` subagentes de solo lectura (`<= 120c`, `model: flash`) y `3` comandos slash (`/factory-check`, `/factory-promote`, `/factory-gate`).
3. No duplicar motores del núcleo (`ci_local.py`, `ci_status.py`, `tracker_adapter.py`, `pr_steward.py`, `doc_templates.py`, `backlog.py`): `factory_core_bridge.py` los descubre dinámicamente y emite aviso no bloqueante si faltan.
4. Generalizar `--clean` en `_install_addon` de `install.py` para limpiar exclusivamente los subdirectorios gestionados (`skills`, `agents`, `commands`, `scripts`, `templates`, `hooks`, `.claude-plugin`) preservando `.data/` del usuario.

## 4. Consecuencias

- **Positivas**: Reutilizable en cualquier repositorio consumidor (`DOC-17`), `$0` estricto, sin secretos en plantillas ni autopublicación LLM, y compatible 1:1 con Antigravity y Claude Code.
- **Negativas**: Un addon adicional que registrar en `harnesses.json`, `workflow_skeleton.py`, `doctor_checks.py`, `ci_local.py` y `security-surface.json`.
- **Seguridad**: Todos los borradores LLM se marcan `untrusted`; las plantillas PR prohíben `docker.sock` y claves de despliegue; los gates no promedian fallos obligatorios.

## 5. Criterios de aceptación

- [x] **CA-01**: `harness_registry.check` y `audit_plugin_parity.py` aprueban `aecb-factory` con `0` discrepancias.
- [x] **CA-02**: `ci_local.py run --fast`, `consumer_refs.py` y pruebas unitarias TDD salen con `0`.
- [x] **CA-03**: `DOC-20` en `aecb_doctor.py` detecta y valida `aecb-factory`, `aecb-llm` y `aecb-secdev`.

## 6. Paridad antigravity ↔ claude

Skills, subagentes, plantillas y scripts Python son comunes a ambos harnesses; los 3 comandos `/factory-*` son exclusivos de Claude Code y declaran su equivalente en Antigravity.

## 7. Preguntas abiertas

- **P-01**: ¿Soportar otros proveedores CI además de Woodpecker? Por defecto: no hasta que lo solicite un consumidor concreto.

## 8. Referencias

- `doc/06-backlog/plans/REQ_aecb_factory_addon.md`
- `doc/06-backlog/plans/PLAN_aecb_factory_addon.md`
- `doc/02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md`
