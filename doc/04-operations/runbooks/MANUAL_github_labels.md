# Manual: Labels Estándar de GitHub y Comunicación por Issues (`MANUAL_github_labels.md`)

> **Fuente única**: [`.github/labels.json`](../../../.github/labels.json) | **Motor**: [`sync_labels.py`](../../../aecb-factory/scripts/py/sync_labels.py)
> **Repos**: `AECB75/aecb`, `AECB75/fractal`, `AECB75/home-lab`

---

## 1. Set común

| Familia | Labels | Regla |
| :--- | :--- | :--- |
| Tipo | `type:feat`, `type:fix`, `type:refactor`, `type:chore`, `type:docs`, `type:infra`, `type:test` | Exactamente 1 por issue y PR; igual que el tipo de rama y commit |
| Prioridad | `priority:1`, `priority:2`, `priority:3` | 1 por issue; sin label = sin triar |
| Estado | `status:blocked`, `status:handoff`, `status:deferred` | "En curso" y "en revisión" no llevan label: los dicen el assignee y la PR |
| Agente | `agent:claude`, `agent:agy` | Quien la tiene reclamada |
| Seguridad | `security` | Reporte de vulnerabilidad en repos privados (canal de `SECURITY.md`) |
| Cierre | `duplicate`, `invalid`, `wontfix` | Al cerrar sin PR |
| Dependabot | `dependencies` | Lo pone Dependabot |

Cada repo añade sus `area:*` (color `C5DEF5`). Solo `aecb` usa `harness:agy`, `harness:claude` y `harness:both`.

---

## 2. Ciclo de una issue

1. **Abierta**: `type:*`, `priority:*` y al menos un `area:*`; sin assignee.
2. **Reclamada**: `backlog claim <id> --gh` asigna, pone `agent:<agente>` y quita `status:handoff`/`status:blocked`.
3. **Bloqueada**: `backlog block <id> --reason "<pregunta>" --gh` pone `status:blocked` y comenta
   `**Bloqueado** · Necesito: <pregunta>`. Formato recomendado de la pregunta: `<qué> · Opciones: A / B · Recomiendo: A`.
4. **Desbloqueada**: Master responde en la issue y quita `status:blocked` (o `backlog release|review <id> --gh`).
5. **Relevo**: `backlog handoff <id> --gh` pone `status:handoff`, quita el `agent:*` propio y comenta la ruta del `HANDOFF_<id>.md`.
6. **Cerrada**: la PR (`Closes #N`, hereda labels vía `complete_task_pr.py`) al mergear; si no, `wontfix`, `duplicate` o `invalid`.

Búsquedas guardadas para Master (los tres repos a la vez):

- Esperan a Master: `is:open user:AECB75 label:status:blocked`
- Prioridad 1 abiertas: `is:open user:AECB75 label:priority:1`

---

## 3. Sincronizar los labels

```powershell
python scripts/py/sync_labels.py --repo AECB75/aecb --repo AECB75/fractal --repo AECB75/home-lab           # plan
python scripts/py/sync_labels.py --repo AECB75/home-lab --check                                             # exit 1 si hay deriva
python scripts/py/sync_labels.py --repo AECB75/aecb --repo AECB75/fractal --repo AECB75/home-lab --apply   # renombra y crea
python scripts/py/sync_labels.py --repo AECB75/home-lab --apply --prune                                     # y borra lo que sobra
```

- Los `aliases` del manifiesto se **renombran** (GitHub conserva el label en issues y PRs).
- Solo `--prune` borra; ejecútalo después de mergear los cambios de plantillas y scripts.
- Un label nuevo se añade a `labels.json` en la misma PR que lo usa.
