# ADR-0009: Nomenclatura canónica `aecb-*` para los 4 plugins, distribución propia y contrato multi-addon

**Date**: 2026-12-06
**Status**: accepted
**Deciders**: mantenedor
**REQ / PLAN**: [`REQ_aecb_req_secure_dev_plugin.md`](../06-backlog/plans/REQ_aecb_req_secure_dev_plugin.md) · [`DAFO_PLAN_aecb_req_secure_dev_plugin.md`](../06-backlog/plans/DAFO_PLAN_aecb_req_secure_dev_plugin.md) · [`PLAN_aecb_req_secure_dev_plugin.md`](../06-backlog/plans/PLAN_aecb_req_secure_dev_plugin.md)

## Context

1. `aecb` es un motor de gobernanza y paridad multi-harness completamente agnóstico (`DOC-17`): la raíz del repositorio gestiona reglas, plantillas, calidad y scripts `$0`, mientras cada distribución vive autocontenida y lista para ser instalada bajo su harness correspondiente.
2. Desde Claude Code `2.1.332`, `claude plugin validate` rechaza con 8 errores cualquier manifiesto o pack con nombre reservado (`claude`, `claude-*`), bloqueando la distribución actual `claude/` y los 7 packs `claude-<perfil>` ([IDEAS.md](../06-backlog/IDEAS.md), Idea 4). Adicionalmente, el nombre `aecb-claude` supera la validación pero emite una advertencia de suplantación (*reads as one of Anthropic's own*), mientras que los prefijos neutros `aecb-cc`, `aecb-agy`, `aecb-llm`, `aecb-secdev` y `aecb-<perfil>` pasan `claude plugin validate --profile directory` sin errores ni avisos de nombre.
3. El ecosistema crece de 3 distribuciones a **4 plugins con capacidad de distribución propia**: dos distribuciones base por harness (`aecb-agy`, `aecb-cc`) y dos addons opcionales transversales (`aecb-llm`, `aecb-secdev`).
4. El contrato actual de `addons` en `harnesses.json`, `workflow_skeleton.py`, `audit_plugin_parity.py`, `install.{ps1,sh}` y `doctor_core.py` (`DOC-16`) nació acoplado al único addon `llm/`, asumiendo presencia habitual de servidor MCP y sin recorrido nativo de `agents/` dentro de una carpeta addon.

## Decision

Se adoptan cinco pilares arquitectónicos ejecutados en **1 único PR** estructurado en etapas internas reversibles:

1. **Nomenclatura canónica única `<aecb>-<plugin-name>` en todo el ecosistema**:
   - `antigravity/` → **`aecb-agy/`** (`plugin_id: "aecb-agy"`, destino `~/.gemini/config/plugins/aecb-agy`).
   - `claude/` → **`aecb-cc/`** (`plugin_id: "aecb-cc"`, marketplace `aecb`, `pack_prefix: "aecb-"` con los 7 packs `aecb-go`, `aecb-python`, `aecb-java-spring`, `aecb-angular`, `aecb-network-infra`, `aecb-shared`, `aecb-extras`).
   - `llm/` → **`aecb-llm/`** (`plugin_id: "aecb-llm"`, destino `~/.gemini/config/plugins/aecb-llm`, servidor MCP **`aecb-llm`** en `aecb_llm_mcp.py`, `.mcp.json` y registro en `mcp_config.json`).
   - Nuevo addon opcional de desarrollo seguro → **`aecb-secdev/`** (`plugin_id: "aecb-secdev"`, destino `~/.gemini/config/plugins/aecb-secdev` y `aecb-secdev@aecb-secdev`).
2. **Estructura autocontenida para distribución propia de los 4 plugins**:
   - Cada uno de `aecb-agy/`, `aecb-cc/`, `aecb-llm/` y `aecb-secdev/` incorpora manifiestos duales (`plugin.json`, `.claude-plugin/plugin.json` y `.claude-plugin/marketplace.json`), `README.md` (`>= 40` palabras e instrucción de instalación `/plugin install`), `license: "MIT"` e icono PNG cuadrado `512x512` (`.claude-plugin/icon.png` + recurso Antigravity), validando con `claude plugin validate --profile directory` a `0` errores y `0` avisos.
3. **Contrato multi-addon generalizado (`harnesses.json` + `DOC-20`)**:
   - `harnesses.json` declara los addons bajo `addons` con `mcp_server` opcional (`""` en `aecb-secdev`).
   - `workflow_skeleton.py`, `audit_plugin_parity.py`, `workspace_audit.py` y `sonar_audit.py` descubren todos los addons declarados iterando `skills/`, `agents/`, `commands/` y `scripts/py/`.
   - Se introduce **`DOC-20`** en `doctor_core.py` (`doctor_agy.py` y doctor de `aecb-cc`) para auditar addons genéricos activos sin romper ni alterar el check dedicado **`DOC-16`** de `aecb-llm`.
4. **Autonomía completa de `aecb-secdev` con integración opcional a `DOC-18`**:
   - `aecb-secdev` no duplica motores existentes (`supply_chain_audit.py`, `sast_adapters.py`, `security_governance.py`, `security_events.py`, `hook_safety.py`).
   - Instalado junto a `aecb-agy` / `aecb-cc`, integra evidencias, `VERIFICATION_MATRIX.md` (`VC-04`, `VC-05`) y `DOC-18`; instalado en solitario, sus `6` skills lazy (`<= 140c`), `3` subagentes de solo lectura (`<= 120c`), `3` comandos slash, `5` plantillas y `6` scripts stdlib `$0` funcionan al 100 % emitiendo un aviso no bloqueante ante la ausencia de `security_governance.py`.
5. **Migración guiada y reversible de rutas e identificadores anteriores (*old paths*)**:
   - `aecb_migrate.py`, `aecb_migrate_llm.py`, `install.{ps1,sh}` y `DOC-19` detectan instalaciones y referencias antiguas (`antigravity`, `claude`, `claude-*`, `llm`, servidor MCP `llm`), muestran el plan, solicitan confirmación antes de modificar máquina/proyecto y permiten revertir la migración con `--restore`.

## Consequences

### Positive

- Cierre definitivo de la Idea 4 con `claude plugin validate --profile directory` en verde (`0` errores, `0` avisos de nombre o icono) en los 4 plugins y 7 packs.
- Independencia de distribución real para los 4 plugins bajo una nomenclatura uniforme, predecible y libre de conflictos.
- Cero impacto de tokens en sesiones sin `aecb-secdev` (`0` bytes en `rules/AGENTS.md` global) y huella controlada cuando se activa (`1.152c` / `~303,2` tokens eager).
- Resiliencia de `aecb-secdev` tanto dentro del ecosistema completo como instalado en solitario.

### Negative

- Un único PR amplio que renombra carpetas raíz y referencias documentales/código en todo el repositorio (mitigado secuenciando 4 etapas internas TDD con validación continua y soporte `--restore`).
- Las máquinas existentes con plugins previos requerirán aceptar el paso de migración asistida en el primer arranque o reinstalación (`DOC-19` avisa si quedan restos).

### Alternatives Considered

- **Mantener `claude` / `aecb-claude` y packs `claude-*`**: descartado; `claude`/`claude-*` fallan con 8 errores en Claude Code `>= 2.1.332` y `aecb-claude` sigue generando advertencia de nombre reservado.
- **Embeber `aecb-secdev` dentro de `generic` o como perfil `repo_profiles.py`**: descartado por saturar el presupuesto de contexto (`A-01`), carecer de soporte para scripts/plantillas/comandos y depender de packs rotos (evaluado en [DAFO_PLAN](../06-backlog/plans/DAFO_PLAN_aecb_req_secure_dev_plugin.md)).
- **Plugin `secdev` en repositorio externo fuera de `aecb`**: descartado; rompe la relación con `DOC-18` y obliga a duplicar herramientas CI, paridad y validación `DOC-17`.
