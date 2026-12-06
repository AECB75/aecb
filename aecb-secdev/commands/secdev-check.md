---
description: "Chequeo integral SDLC de desarrollo seguro $0: privacidad, logs de auditoría, higiene supply-chain y estado DOC-18."
---

# Comando `/secdev-check`

## Cuándo usarlo

Cuando se quiera ejecutar una pasada rápida y determinista `$0` de requisitos, privacidad, logs de auditoría e higiene supply-chain en el repositorio actual.

## Uso

```text
/secdev-check [--root <ruta>] [--log <audit.jsonl>]
```

## Qué hacer

> Intérprete portátil: usa `python3`, o `python` si `python3` no está disponible en `PATH` (p. ej. Windows).

1. Detectar si el núcleo `DOC-18` está presente ejecutando `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/py/secdev_core_bridge.py" --root .` (o `python`; emite aviso no bloqueante si opera en modo autónomo).
2. Ejecutar en local los controles `$0`:
   - `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/py/secdev_privacy_audit.py" --root .` (o `python`)
   - `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/py/secdev_supply_hygiene.py" scan --root .` (o `python`)
   - Si se aporta log JSONL: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/py/secdev_log_schema_check.py" --input <ruta>` (o `python`)
3. Delegar si procede revisión en `secdev-privacy-architect` siguiendo `secdev-requirements-risk`, `secdev-supply-chain-ops` y `secdev-privacy-logging`.

## Reglas

- Operar con presupuesto estricto `0 $` y sin exponer PII o secretos reales en salida.
- No reimplementar `supply_chain_audit.py`; si `DOC-18` está instalado, ejecutarlo en paralelo al chequeo complementario.

## Paridad

Antigravity: cubierto por las skills `secdev-requirements-risk`, `secdev-supply-chain-ops` y `secdev-privacy-logging` más los mismos scripts en `aecb-secdev/scripts/py/` (asimetría declarada de comandos slash en Claude Code).
