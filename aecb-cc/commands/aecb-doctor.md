---
description: Diagnose aecb in Claude Code (plugin, hooks, commands, parity) with checks DOC-01..21; --harness all checks every harness.
---

# aecb-doctor

Diagnóstico de la instalación de `claude` en Claude Code.

## Cuándo usarlo

Tras instalar o actualizar el plugin, o cuando un hook, comando o skill no hace lo que debe.

## Uso

```text
/aecb-doctor            # informe completo
/aecb-doctor --fix      # además, propone arreglos y los aplica tras confirmarlos
/aecb-doctor --only DOC-09,DOC-11
/aecb-doctor --harness all   # valida todas las implementaciones (agy, claude…) desde el repo aecb
```

## Qué hacer

1. Ejecuta el doctor en solo lectura, con salida JSON, pasando los argumentos del usuario salvo `--fix`:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/py/aecb_doctor.py" --harness claude --json $ARGUMENTS
   ```

   Si `python3` no existe (Windows), usa `python`. Si `${CLAUDE_PLUGIN_ROOT}` no está
   disponible y estás en el repo aecb, usa `scripts/py/aecb_doctor.py`. Si el usuario pasa
   `--harness <id>` o `--harness all`, úsalo en lugar de `--harness claude`.

2. Resume el resultado en español:
   - Una línea: `N PASS · N WARN · N FAIL · N SKIP`.
   - Los FAIL y después los WARN, cada uno con su ID, el mensaje y el arreglo (`fix`).
   - Los SKIP solo si el usuario lo pide.

3. Si el usuario pasó `--fix` y hay arreglos, enséñale la lista y pregunta antes de aplicar.
   Solo con un sí explícito ejecuta:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/py/aecb_doctor.py" --harness claude --fix --yes
   ```

## Reglas

- Nunca apliques arreglos sin confirmación. Sin `--fix`, el doctor es de solo lectura.
- Exit code: `0` sin FAIL, `1` con algún FAIL (o WARN con `--strict`), `2` error interno.

## Paridad

Antigravity: skill `aecb-doctor`. Los dos ejecutan el mismo catálogo `DOC-01..DOC-18, DOC-20, DOC-21, DOC-22` (`doctor_core.py`; `DOC-19` retirado).
