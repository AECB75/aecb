# Manual Operativo: Addon Opcional `aecb-factory`

> **ADR**: [`ADR-0012`](../../02-adr/ADR_aecb_0012_aecb_factory_software_factory_addon.md) | **Presupuesto**: `0 $` (`Python 3.12+` stdlib pura)
> **Agnosticismo**: `DOC-17` (cero referencias a proyectos consumidores ni secretos reales)

## 1. Propósito y Arquitectura

`aecb-factory` convierte cualquier repositorio consumidor en una **Software Factory `$0`** reutilizable en Antigravity y Claude Code, componiendo los motores del núcleo (`tracker_adapter.py`, `backlog.py`, `stitch-loop`/`DESIGN.md`, `ci_local.py`, `ci_status.py`, `pr_steward.py`) sin duplicarlos.

- **Con núcleo instalado**: `factory_core_bridge.py` detecta los 6 módulos núcleo y `factory-e2e-orchestrator` encadena todo el flujo de entrega.
- **Sin núcleo instalado**: opera al 100 % en modo autónomo degradado emitiendo un aviso no bloqueante por `stderr`.

## 2. Instalación y Limpieza

```bash
# Antigravity (limpia subdirectorios gestionados preservando .data/)
python install.py aecb-factory --clean --no-plugin

# Instalación completa minimal + addons
python install.py aecb-agy aecb-llm aecb-secdev aecb-factory --clean --profile minimal --no-plugin
```

```text
/plugin install aecb-factory@aecb-factory
```

## 3. Flujo de Comandos (`$0`)

| Tarea | Comando |
| :--- | :--- |
| Detectar núcleo | `python aecb-factory/scripts/py/factory_core_bridge.py --root . --json` |
| Copiar plantillas CI/CD | `python aecb-factory/scripts/py/factory_pipeline_scaffold.py init --dest . --template all` |
| Validar `.woodpecker/` | `python aecb-factory/scripts/py/factory_pipeline_scaffold.py validate --repo . --json` |
| Comprobar / promover FF | `python aecb-factory/scripts/py/factory_promote.py promote --repo . --source main --target sandbox --commit <sha> --skip-docs-only --apply` |
| Calcular / validar CalVer | `python aecb-factory/scripts/py/factory_calver.py next --repo . --json` |
| Deploy Card Gate | `python aecb-factory/scripts/py/factory_deploy_gate.py --manifest deploy-cards.json [--dry-run] --json` |
| Auditar borrador LLM | `python aecb-factory/scripts/py/factory_llm_audit.py --input draft.md --repo . --require-citations --json` |

## 4. Guardas de Seguridad

- Pipelines PR de solo lectura: sin `/var/run/docker.sock`, sin claves de despliegue y sin `git push --force`.
- Secretos únicamente con `from_secret:`.
- Deploy Card Gate sin promedios: cualquier tarjeta obligatoria fallida devuelve `exit 1`.
- Borradores LLM siempre `untrusted`: prohibida la autopublicación sin revisión humana y citas comprobables.

## 5. Rollback (`< 2 min`)

```bash
git revert <sha-del-squash>
python scripts/py/sync_harness.py
python install.py aecb-agy --clean --profile minimal --no-plugin
```
