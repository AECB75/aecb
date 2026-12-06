# DAFO de Propuesta y Plan de Acción: Distribución del Bundle de Desarrollo Seguro (`aecb-secdev`)

> **ID de Tarea**: `docs/aecb/req-secure-dev-plugin`
> **Fecha**: `2026-12-06` | **Autor/Rol**: `Equipo AECB / Arquitecto de Seguridad`
> **Estado**: `APROBADO`
> **Ubicación en el repo**: `doc/06-backlog/plans/DAFO_PLAN_aecb_req_secure_dev_plugin.md`

---

## 0. Estado actual

- **Base existente observada en `aecb`**:
  - Core multi-harness (`antigravity/` y `claude/`) con perfil `generic` (15 skills y 12 subagentes en paridad) más catálogo completo en raíz (`164` skills, `47` subagentes) y `rules/AGENTS.md` (`8.424` caracteres / `~2.217` tokens).
  - Presupuesto de contexto auditado por `scripts/py/workspace_audit.py`: el plugin global instalado (`antigravity`) consume `~645` tokens eager (`17` skills + `12` subagentes) y `~2.862` tokens totales incluyendo reglas, frente al techo `MAX_EAGER_CUSTOMIZATION_TOKENS = 3.000`. En cambio, la raíz completa consume `~6.382` tokens eager (`~8.599` totales).
  - Cobertura de seguridad ya implementada (`#139`, `DOC-18`): `security_policy.py` ("solo endurecer"), `supply_chain_audit.py`, `sast_adapters.py`, `security_governance.py`, `security_events.py`, `security_audit.py`, `hook_supply_guard.py`, `hook_manifest_guard.py`, skills `devsecops-verification`, `security-review`, `safety-guard`, `security-scan`, `agent-security-hardening`, `mcp-dependency-review` y plantillas bajo `doc/00-governance/templates/security/`.
  - **Restricción activa de Claude Code (`>= 2.1.332`)**: `claude plugin validate` rechaza con 8 errores cualquier manifiesto o pack con nombre reservado (`claude`, `claude-*`), bloqueando actualmente los 7 packs `claude-<perfil>` existentes ([IDEAS.md](../IDEAS.md) — Idea 4). En contraste, el patrón de addon opcional `llm/` pasa `claude plugin validate` sin errores (con 1 aviso `ICON_MISSING`).
  - **Restricción del entorno Antigravity** (skill `plugin`): un plugin se diseña bajo el principio *"One coherent purpose per plugin"*, se autodescubre por carpeta en `~/.gemini/config/plugins/<nombre>/` y colisiona silenciosamente si dos plugins comparten el mismo `name` en `plugin.json`.
- **Decisión táctica evaluada**: cómo empaquetar y distribuir los nuevos conocimientos, checklists, subagentes, plantillas y comprobaciones deterministas `$0` de desarrollo seguro (requisitos verificables, riesgos, OWASP Top 10:2025, API Top 10:2023, OAuth2/JWT, privacidad RGPD/LOPDGDD, ciclo de claves/rotación, auditoría de logs/alertas en apps consumidoras, taint/DAST pasivo y custodia de evidencias) **sin duplicar** los motores existentes en `aecb` ni inflar el presupuesto de tokens de sesiones cotidianas.

## 1. Contexto y objetivos

- **Problema**: Las capacidades faltantes abarcan cinco bloques densos de ingeniería de seguridad de aplicaciones (diseño/riesgos/Zero Trust, vulnerabilidades profundas/memoria/APIs, revisión taint/Hotspots/VEX/DAST pasivo, privacidad RGPD/criptografía/logging-alertado y QA/custodia/rollback seguro). Añadir todo ese volumen al perfil `generic` dispara el coste eager de arranque; distribuirlo fuera de `aecb` rompe la integración con los motores DevSecOps ya existentes (`DOC-18`) y duplica infraestructura CI/paridad.
- **Objetivo**: Elegir la arquitectura de distribución con menor deuda técnica, `0 $` de coste operativo, cero impacto en sesiones que no necesiten el módulo, paridad nativa `antigravity <-> claude` (aprobando `claude plugin validate`) y rollback en `< 2` minutos.
- **Alcance**: Comparación estructurada de cuatro alternativas arquitectónicas: **Propuesta A** (Addon opcional multi-harness dentro de `aecb`, patrón `llm/`), **Propuesta B** (Perfil/pack instalable en `aecb` vía `repo_profiles.py` + `claude/packs/*`), **Propuesta C** (Plugin independiente fuera de `aecb` en `~/.gemini/config/plugins/<nombre>`) y **Estado actual** (ampliar `skills/security-review` en núcleo sin modularizar).
- **Fuera de alcance**: Implementación del código/skills, refactorización de packs históricos de la Idea 4 (`claude-*`) o cambios en repositorios consumidores.

## 2. Propuestas evaluadas

| Opción | Resumen técnico | Coste estimado | Reversibilidad |
| :--- | :--- | :--- | :--- |
| **Propuesta A (Recomendada): Addon opcional multi-harness en `aecb` (`aecb-secdev/`)** | Carpeta autocontenida `aecb-secdev/` declarada en `harnesses.json` (`addons.aecb-secdev`), bajo nomenclatura canónica `aecb-*` (`aecb-agy`, `aecb-cc`, `aecb-llm`, `aecb-secdev` y packs `aecb-<perfil>`), con manifiestos duales, `README.md`, `license` e `icon.png` listos para distribución propia, skills lazy (`references/`), subagentes de solo lectura, comandos slash y scripts stdlib `$0`, integrados con `security_policy.py` / `security_governance.py` bajo coste `0` tokens en `generic` y modo autónomo degradado sin core. | Media en Fase 2 (renombrado global `aecb-*`, migración de rutas previas, contrato multi-addon con `DOC-20`, arreglos de núcleo y catálogo `aecb-secdev/` en 1 PR). | **Alta** (`< 2` min: desinstalar `aecb-secdev` o revertir con `--restore`). |
| **Propuesta B: Perfil/Pack instalable por repo (`repo_profiles.py` + `claude/packs/*`)** | Nuevas skills/agentes en raíz `skills/` + `agents/` mapeados como perfil en `repo_profiles.py` (instala en `<repo>/.agents/`) y pack paralelo en `claude/packs/`. | Media-Alta (requiere resolver antes la Idea 4 de nombres reservados `claude-*` y ampliar `repo_profiles.py` para scripts/plantillas/comandos). | **Media** (requiere limpiar `.agents/` en cada repo consumidor sincronizado). |
| **Propuesta C: Plugin independiente externo (`~/.gemini/config/plugins/<nombre>`)** | Repositorio e instalador propios fuera de `aecb`, con skills, agentes, manifiestos duales y copias locales de utilidades de seguridad/auditoría. | Alta (duplicar o mantener puente externo para `ci_local.py`, `workspace_audit.py`, `sonar_audit.py`, `DOC-18` y paridad). | **Alta** a nivel local, **Baja** en mantenimiento cruzado. |
| **Estado actual (Descartada): Ampliar `skills/security-review` en núcleo** | Inyectar guías, subagentes y checklists en las skills genéricas ya existentes del núcleo `aecb`. | Baja inicial, muy alta en deuda cognitiva y tokens. | **Baja** (acoplado al núcleo `generic` y a migraciones futuras). |

## 3. Matriz DAFO comparativa por propuesta

| Opción | Fortalezas | Debilidades | Oportunidades | Amenazas |
| :--- | :--- | :--- | :--- | :--- |
| **Propuesta A: Addon opcional `aecb-secdev/` en `aecb`** | Cero impacto de tokens en `generic` cuando está desactivado (`0` tokens extra) y huella mínima activado (`~303` tokens eager para 6 skills + 3 agentes); nombre propio `aecb-secdev` (junto a `aecb-agy`, `aecb-cc`, `aecb-llm` y packs `aecb-*`) válido en `claude plugin validate --profile directory`; listo para distribución propia; reutiliza directamente `ci_local.py`, `sonar_audit.py`, `consumer_refs.py`, `security_policy.py` y `security_governance.py` sin duplicación (`search-first`). | Requiere ejecutar el renombrado global `aecb-*` (con migración reversible de rutas antiguas y docs) y extender el contrato multi-addon en `workflow_skeleton.py`, `audit_plugin_parity.py`, `install.{ps1,sh}` y `doctor_core.py` (`DOC-20`). | Establece el patrón genérico multi-addon de `aecb` y prepara los 4 plugins (`aecb-agy`, `aecb-cc`, `aecb-llm`, `aecb-secdev`) para su distribución independiente sin superar `3.000` tokens eager. | Complejidad extra si `aecb-secdev` reimplementara scripts de `supply_chain_audit.py`/`sast_adapters.py` (mitigado fijando frontera estricta y modo autónomo degradado sin core); riesgo de deriva mitigado con `DOC-20` y `audit_plugin_parity.py`. |
| **Propuesta B: Perfil/Pack en `aecb`** | Reutiliza el mecanismo de perfiles (`aecb-sync -Auto`) para inyectar skills por proyecto en `<repo>/.agents/`. | `repo_profiles.py` solo sincroniza `skills/` y `agents/` (sin scripts Python, plantillas ni comandos); aumenta el catálogo raíz (`> 164` skills, incrementando riesgo de saturación de catálogo); los nombres `claude-*` están **rotos** en `claude plugin validate` (`2.1.332`). | Útil únicamente para entregar 1–2 skills complementarias ligeras por stack concreto (`java-spring`, `python`). | Bloqueo operativo inmediato en Claude Code por nombres reservados `claude-*` (Idea 4); dispersión de copias desactualizadas de `.agents/` en múltiples repos consumidores y riesgo de *shadowing* con skills globales (`DOC-13`). |
| **Propuesta C: Plugin independiente externo** | Aislamiento total de ciclo de vida, versionado, permisos y publicación respecto al calendario de `aecb`; cumple *"One coherent purpose"* de forma nativa. | Pierde integración nativa con `security_policy.py` ("solo endurecer"), `supply_chain_audit.py`, `sast_adapters.py`, `security_governance.py` (`release-gate`) y la suite de calidad de `aecb` (`ci_local.py`, `workspace_audit.py`, `sonar_audit.py`, `consumer_refs.py`). | Publicación autónoma en marketplaces externos para usuarios sin `aecb`. | Violación de `search-first`: duplicación de reglas OWASP/SAST/evidencias entre plugin externo y `aecb`, generando contradicciones entre reportes (`production-audit` vs `release-gate`) y doble mantenimiento de paridad `antigravity <-> claude`. |
| **Estado actual (Núcleo sin modularizar)** | Ningún componente nuevo que instalar. | `skills/security-review` mezcla Next.js/TS/AWS y deja fuera 8 bloques críticos (privacidad RGPD, logging/alertas de app, DAST pasivo, memoria C/C++, OAuth2/JWT profundo, API Top 10, QA/rollback). | Ninguna apreciable sin refactorización previa. | Sobrecarga de contexto en el plugin núcleo y convivencia indefinida de documentación obsoleta (p. ej., `agents/security-reviewer.md` aún referencia OWASP Top 10:2017). |

## 4. Impacto sobre el DAFO general del proyecto

| Factor del `DAFO.md` general | Efecto de la opción elegida (`Propuesta A`) | Evidencia esperada |
| :--- | :--- | :--- |
| `F-01` *(Paridad automatizada y fuente única Python en `sync_harness.py`)* | **Refuerza**: mantiene una única fuente en `aecb-secdev/` con paridad 1:1 para `aecb-agy` y `aecb-cc`, y scripts stdlib integrados en el esquema de verificación único. | `audit_plugin_parity.py` y `claude plugin validate --profile directory` con salida `0` y sin avisos de nombre/icono en los 4 plugins y 7 packs `aecb-*`. |
| `F-02` *(Separación en 3 capas sin secretos ni costes `$0`)* | **Refuerza**: todo el análisis determinista del addon (`secdev_*.py`) opera a coste `$0` sin credenciales embebidas y reutilizando políticas en 3 capas de `security_policy.py` / `aecb_config.py`. | `secdev_*.py` solo stdlib con cobertura `>= 80 %`, complejidad `<= 15` (`sonar_audit.py` Rating A) y `ci_local.py` en verde. |
| `D-01` *(Escapes en guardrails de hooks y confinamiento MCP)* | **Mitiga indirectamente / No agrava**: el inspector `secdev_http_audit.py` nace acotado por defecto a loopback/staging autorizado (*fail-closed*) y no añade servidores MCP nuevos ni debilita los hooks `PreToolUse` actuales; el servidor MCP `aecb-llm` mantiene la misma barrera. | Tests unitarios negativos rechazando esquemas no HTTP y objetivos externos no autorizados; cero relajación en `hook_*`. |
| `D-02` *(Fugas residuales `DOC-17` y telemetría sin lock)* | **Mitiga**: añade `secdev_privacy_audit.py` y `secdev_log_schema_check.py` orientados a apps consumidoras manteniendo `0` referencias locales (`consumer_refs.py`) en todo el catálogo `aecb-*`. | `consumer_refs.py` en verde sobre `aecb-secdev/` y planes; esquema de audit logs validado en pruebas E2E. |
| `O-02` *(Plantillas DAFO y perfiles `stack` bajo demanda)* | **Captura**: amplía el catálogo bajo demanda al modelo de addons opcionales (`aecb-secdev/templates/`) y desbloquea los packs `aecb-<perfil>` sin recargar la base `generic`. | `doc_templates.py check` y plantilla de alcance/evidencias/rollback integradas con `VERIFICATION_MATRIX.md`. |
| `A-01` *(Saturación de ventana de contexto y consumo de tokens)* | **Reduce exposición**: mantiene `0` tokens eager en instalaciones base (`minimal`/`generic`) y limita el addon completo a `~303` tokens eager (`<= 140c` skills, `<= 120c` agentes, guías extensas en `references/`). | Medición automatizada de `workspace_audit.py` (`rules` intactas, skills `<= 140c`, agentes `<= 120c`, total plugin global `< 1.000` tokens eager). |
| `A-02` *(Deriva silenciosa entre harnesses)* | **Reduce exposición**: elimina bloqueos `claude` / `claude-*` (`claude plugin validate 2.1.332` / Idea 4) usando `aecb-cc` / `aecb-<perfil>`, fija frontera contractual sin duplicar SAST/SCA/`release-gate` y mantiene un solo punto de verdad en el monorepo. | Ausencia de lógica duplicada de `supply_chain_audit.py`/`sast_adapters.py` en `aecb-secdev/` y paridad comprobada en un único PR. |

## 5. Veredicto y condiciones de paso

- **Decisión**: **`GO` (Propuesta A — Addon opcional multi-harness `aecb-secdev/` dentro de `aecb`, integrado con nomenclatura unificada `aecb-*` en 1 único PR)** — Fase 1 aprobada con preguntas cerradas; listo para revisión del [PLAN_aecb_req_secure_dev_plugin.md](PLAN_aecb_req_secure_dev_plugin.md) y [ADR-0009](../../02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md).
- **Justificación**:
  1. **Única opción sin bloqueo ni duplicación**: renombra `antigravity` → `aecb-agy`, `claude` → `aecb-cc`, `claude-*` → `aecb-*` y `llm` → `aecb-llm` (verificado con `claude plugin validate --profile directory` a `0` errores y `0` avisos de nombre), preparando los 4 plugins (`aecb-agy`, `aecb-cc`, `aecb-llm`, `aecb-secdev`) con `README.md`, `license` e `icon.png` para distribución propia sin desligar ni duplicar `DOC-18`.
  2. **Presupuesto de contexto protegido (`A-01`)**: añade `0` bytes a `rules/AGENTS.md` y `0` tokens a usuarios sin el addon; activado, suma únicamente `~303` tokens eager (`6` skills + `3` agentes), manteniendo el plugin global en `~948` tokens eager sobre un techo de `3.000`.
  3. **Autonomía, cohesión y rollback `< 2` min**: `aecb-secdev` funciona al 100 % en solitario (degradando con aviso si falta `DOC-18`) y la estrategia en **1 PR** por etapas internas conserva reversibilidad mediante `git revert` más `aecb_migrate.py --restore` / `aecb_migrate_llm.py --restore`.
  4. **Higiene coordinada del núcleo incluida (`P-02`)**: actualiza en el mismo PR `agents/security-reviewer.md` (OWASP `2017` → `2025`), armoniza `production-audit` frente a `release-gate` no promediado, conecta `security_governance.py` en `ci_local.py`, activa `require_vex_or_reachability_for_waiver` y sincroniza `doc/00-governance/templates/security/`.
- **Condiciones de paso a ejecución de Fase 3/código**:
  - Validación por el usuario de [PLAN_aecb_req_secure_dev_plugin.md](PLAN_aecb_req_secure_dev_plugin.md) y [ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md](../../02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md).
- **Condición de reversión (cuándo reabrir este análisis)**:
  - Si durante la implementación se detecta que Antigravity o Claude Code no cargan correctamente `agents/` declarados dentro de una carpeta addon (`aecb-secdev/agents/`), o si la migración automática de rutas previas compromete instalaciones activas, se activará el fallback de sincronización `aecb-sync` o se separará el PR de implementación siguiendo el plan de rollback.

## 6. Criterios de aceptación

- [x] **CA-01**: Se han evaluado cuatro alternativas (`Propuesta A`, `Propuesta B`, `Propuesta C` y `Estado actual`) con sus cuatro cuadrantes DAFO, costes reales y reversibilidad `< 2` min.
- [x] **CA-02**: El veredicto enlaza explícitamente con los factores `F-01`, `F-02`, `D-01`, `D-02`, `O-02`, `A-01` y `A-02` de [DAFO.md](../../00-governance/DAFO.md) y enlaza con [PLAN_aecb_req_secure_dev_plugin.md](PLAN_aecb_req_secure_dev_plugin.md) y [ADR-0009](../../02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md).

## 7. Paridad antigravity ↔ claude

- Plantilla agnóstica instanciada con `new_lifecycle_task.py --phase DAFO_PLAN` en el worktree `aecb-antigravity`.
- La arquitectura seleccionada (`Propuesta A`) garantiza paridad 1:1 en fuente única bajo `aecb-secdev/` y nomenclatura canónica `aecb-*` (`aecb-agy`, `aecb-cc`, `aecb-llm`, `aecb-secdev` y packs `aecb-<perfil>`), lista para validación en ambos harnesses sin nombres reservados.

## 8. Preguntas abiertas

- **P-01 (RESUELTA)**: ¿Requiere ADR propio tras el `GO` al aprobar la Fase 1 y antes de implementar? **Decisión**: **Sí**, redactado como [ADR-0009](../../02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md) cubriendo la nomenclatura `aecb-*`, la distribución propia de los 4 plugins y el contrato multi-addon con `agents/` y `DOC-20`.
- **P-02 (RESUELTA)**: ¿Debe el addon `aecb-secdev/` quedar preparado para su propia distribución independiente? **Decisión**: **Sí**, los 4 plugins (`aecb-agy`, `aecb-cc`, `aecb-llm`, `aecb-secdev`) comparten la misma estructura autocontenida lista para distribución propia y `aecb-secdev` opera de forma autónoma sin exigir instalación previa del núcleo.

## 9. Referencias

- [DAFO.md](../../00-governance/DAFO.md)
- [REQ_aecb_req_secure_dev_plugin.md](REQ_aecb_req_secure_dev_plugin.md)
- [PLAN_aecb_req_secure_dev_plugin.md](PLAN_aecb_req_secure_dev_plugin.md)
- [ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md](../../02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md)
- [IDEAS.md](../IDEAS.md)
- [REQ_aecb_devsecops_supply_chain_guardrails.md](REQ_aecb_devsecops_supply_chain_guardrails.md)
- [ADR_aecb_0008_aecb_llm_connector.md](../../02-adr/ADR_aecb_0008_aecb_llm_connector.md)
