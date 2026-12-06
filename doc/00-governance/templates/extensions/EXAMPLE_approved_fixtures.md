## Patrón *Approved Fixtures* (Behaviour Harness)

Los *approved fixtures* fijan salidas doradas aprobadas por una persona (`tests/approved_fixtures/`, `*.approved.*` o globs en `quality_gates.approved_fixtures` dentro de `.governance/aecb.json`) para validar comportamiento funcional de extremo a extremo sin depender solo de aserciones autogeneradas.

```json
{
  "quality_gates": {
    "approved_fixtures": ["tests/approved_fixtures/**", "**/*.approved.*"]
  }
}
```

### Reglas operativas

1. Ningún agente modifica o reescribe un fixture aprobado para forzar que un test pase.
2. `hook_manifest_guard.py` protege estos ficheros en `PreToolUse`: bloquea (`deny`) en modo `auto` / épica activa y pide confirmación (`ask` / `force_ask`) en modo `manual`.
3. Cuando un cambio funcional requiere actualizar la salida dorada, la persona revisa el diff y autoriza con `AECB_APPROVE_FIXTURES=1` durante la regeneración controlada.
