---
name: factory-deploy-and-llm-gate
description: "Gate post-despliegue de tarjetas UI/endpoints sin promedios y auditoría determinista de borradores LLM untrusted."
---

# Deploy Card Gate y Auditoría LLM (`factory-deploy-and-llm-gate`)

## Cuándo usarla

Tras desplegar un entorno (`sandbox` / `live`) para comprobar todas las tarjetas de la interfaz y antes de revisar cualquier informe o borrador generado por un LLM local en el pipeline.

## Uso

- `python "<FACTORY_ROOT>/scripts/py/factory_deploy_gate.py" --manifest deploy-cards.json [--dry-run] --json`
- `python "<FACTORY_ROOT>/scripts/py/factory_llm_audit.py" --input draft.md --repo . --require-citations --json`

## Qué hacer

1. Validar primero el manifiesto de tarjetas en modo `--dry-run` (esquema `http`/`https`, sin credenciales embebidas, timeout `1..10s`).
2. Ejecutar `factory_deploy_gate.py` contra el entorno desplegado y exigir `0` fallos en tarjetas obligatorias (`required: true`).
3. Auditar todo borrador LLM con `factory_llm_audit.py --repo . --require-citations` para detectar secretos/PII, autopublicación, rutas inexistentes y afirmaciones sin cita.
4. Consolidar el veredicto de salida con `factory-release-evaluator`.

## Reglas

- Sin promedios: una única tarjeta obligatoria en fallo bloquea el despliegue hasta corregir la causa raíz de su endpoint.
- Toda salida de LLM local es `untrusted`: un fallo del modelo no frena el despliegue, pero nunca se autopublica.

## Paridad

Claude Code: skill homónima `factory-deploy-and-llm-gate` en `aecb-factory`, comando `/factory-gate` y subagente `factory-release-evaluator`.

## Gotchas

- `factory_deploy_gate.py` rechaza URLs con `user:pass@` o timeouts fuera del rango `1..10s`.
- Las líneas con `vX.Y` o puertos (`:8080`, `port 8080`) requieren `[ref:...]` o `ruta:línea` cuando `--require-citations` está activo.
