# Manual de Operaciones: análisis de logs con `gemini-deep-ops`

> **Estado**: `gemini-mcp` **retirado** (`#343`, 2026-12-27, presupuesto `$0`). Usa `aecb-llm` para resúmenes locales.
> **Referencia Operacional**: skill `gemini-deep-ops`
> **Fecha**: `2026-11-20`, revisado el `2026-12-30`

---

## 1. Qué usa y cuánto cuesta

El script analiza el log con una heurística y, si el addon `aecb-llm` está instalado, añade el resumen del modelo local. No llama a ninguna API de pago ni gasta tokens en reposo. El servidor `gemini-mcp` y su utilidad de alternancia se retiraron el 27-12-2026 (presupuesto 0 $).

---

## 2. Diagnóstico Multimodal en Incidentes SRE y Post-Mortems 5W

Cuando un servicio del clúster experimenta una degradación crítica (ej. `OOMKilled` código 137, bloqueos DDL en PostgreSQL LTS o timeouts en Traefik), el flujo operativo en la rama `fix/*` es:

```mermaid
flowchart LR
    Outage["Caída de Servicio (OOM / Timeout)"] --> DumpLog["Captura de Log / Crash Dump"]
    DumpLog --> DeepOps["aecb gemini-deep-ops analyze-log"]
    DeepOps --> Diagnosis["Diagnóstico Causal y Heurísticas SRE"]
    Diagnosis --> PostMortem["aecb generate-postmortem (PM_5W.md)"]
    PostMortem --> PR["aecb complete-task-pr"]
```

### Ejemplo de Diagnóstico de Crash Dump

```powershell
python3 scripts/py/aecb.py gemini-deep-ops analyze-log --file /var/log/cluster/service.log
```

Salida estructurada:

```text
=== REPORTE DE ANÁLISIS DE LOGS ===
Estado:        ÉXITO
Severidad:     CRITICAL
Diagnóstico:   Detección de fallo por agotamiento de memoria (OOM / Error 137).
Recomendaciones SRE:
  • Ajustar GOMEMLIMIT=80% en servicios Go o -XX:MaxRAMPercentage=75 en JVM.
  • Revisar límites de memoria en docker-compose y verificar fugas en buffers de streaming.
```

---

## 3. Integración con Post-Mortem 5W

Al ejecutar `aecb generate-postmortem` en cualquier rama `fix/*`, la sección diagnóstica de `gemini-deep-ops` puede insertarse automáticamente mediante:

```powershell
python3 scripts/py/aecb.py gemini-deep-ops postmortem --issue fix/cluster/oom-timeout --file path/to/crash.log >> doc/05-post-mortems/PM_fix_cluster_oom_timeout.md
```
