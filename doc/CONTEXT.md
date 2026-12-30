# Contexto de Dominio y Fronteras del Sistema (`doc/CONTEXT.md`)

> **Rol Documental**: Vocabulario estable, arquitectura Two-Tier y límites del ecosistema `aecb` / `claude`.  
> **Mapa Maestro**: Ver [doc/INDEX.md](INDEX.md) y [`.governance/docs-map.json`](../.governance/docs-map.json).

---

## 1. Glosario Canónico del Ecosistema

- **Anything Everything Can Believe (`aecb`)**: Motor agnóstico multi-harness (100 % Python `3.12+` stdlib) que optimiza Google Antigravity (`aecb-agy`) y Claude Code (`aecb-cc`), con los addons opcionales `aecb-llm`, `aecb-secdev` y `aecb-factory` (workflow de implementación y Software Factory `$0`, `ADR-0013`).
- **Claude Code Subplugin (`aecb-cc`)**: Distribución coordinada en `aecb-cc/` para Claude Code CLI con paridad funcional validada por [scripts/py/audit_plugin_parity.py](../scripts/py/audit_plugin_parity.py).
- **Arquitectura Two-Tier (ADR-0001)**:
  - **Tier 1 (Global Plugin)**: Reglas mínimas (`rules/`) y skills transversales instaladas globalmente mediante `python3 install.py` respetando el presupuesto estricto de contexto.
  - **Tier 2 (Lazy / Por Proyecto)**: Skills especializadas, manuales y plantillas cargadas bajo demanda desde el repositorio.
- **Resolución Parametrizada (`.governance/docs-map.json`)**: Contrato en dos esquemas mantenido por [scripts/py/docs_map.py](../scripts/py/docs_map.py):
  - **Esquema v2**: Estructura numerada bajo `doc/` (`doc/00-governance/` hasta `doc/06-backlog/`).
  - **Fallback Clásico v1**: Rutas heredadas para mantener retrocompatibilidad total con repositorios consumidores existentes.

---

## 2. Fronteras de Responsabilidad

| Superficie | Propietario / Responsable | Prohibición / Límite |
| :--- | :--- | :--- |
| **Gobernanza y Estándares** | [doc/00-governance/DOC_STANDARDS.md](00-governance/DOC_STANDARDS.md) | Sin reglas duplicadas en raíz |
| **Paridad Manual CLI** | [doc/00-governance/MANUAL_WORKFLOW.md](00-governance/MANUAL_WORKFLOW.md) | Todo comando de plugin tiene CLI equivalente |
| **Backlog y Ejecución** | [doc/06-backlog/TODO.md](06-backlog/TODO.md) | Sin tareas completadas `[x]` activas |
| **Estado y Métricas** | [doc/STATUS.md](STATUS.md) | Sin historial narrativo extenso |
| **Gobernanza LLM Local** | [doc/00-governance/LLM_GOVERNANCE.md](00-governance/LLM_GOVERNANCE.md) | Plugin agnóstico (`consumer_refs` = 0) y cero secretos |
| **Registro Histórico** | [doc/LOG.md](LOG.md) | Solo hitos e incidentes materiales (append-only) |
