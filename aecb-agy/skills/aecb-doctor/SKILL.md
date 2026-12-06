---
name: aecb-doctor
description: "Diagnose aecb in Antigravity (DOC-01..19, old-install leftovers); --harness all checks every harness."
metadata:
  origin: AECB
---

# aecb-doctor

Diagnóstico de la instalación de `aecb` en Google Antigravity / Gemini.

## Cuándo usarlo

- El usuario pide `/aecb-doctor`, "diagnostica aecb", "¿está bien instalado aecb?" o "revisa el plugin".
- Después de instalar o actualizar `aecb` (`install.ps1 -Target agy`, `aecb-sync`).
- Cuando un hook, una skill o las reglas Tier 1 no se comportan como se espera.

## Uso

El plugin instalado no incluye `scripts/`. Usa el repo de origen que registra el manifiesto de instalación:

1. Lee `~/.gemini/config/plugins/antigravity/.aecb-install.json` y toma `source_repo`.
2. Ejecuta, con salida JSON:

```bash
python "<source_repo>/scripts/py/aecb_doctor.py" --harness agy --json
```

Con `--harness all` valida todas las implementaciones del registro (`harnesses.json`).
Si DOC-19 da FAIL quedan restos de la instalación anterior: `--fix` lanza la migración
(`aecb_migrate.py`), que enseña el plan y pide confirmación antes de tocar nada.

Si no hay manifiesto (instalación anterior a esta versión), ejecútalo desde el
repo aecb o con el wrapper:

```powershell
pwsh -NoProfile -File <PLUGIN>/scripts/ps1/aecb.ps1 aecb-doctor          # informe legible
pwsh -NoProfile -File <PLUGIN>/scripts/ps1/aecb.ps1 aecb-doctor --json    # JSON
pwsh -NoProfile -File <PLUGIN>/scripts/ps1/aecb.ps1 aecb-doctor --fix     # arreglos con confirmación
```

```bash
<PLUGIN>/scripts/sh/aecb.sh aecb-doctor [--json] [--fix] [--only DOC-05,DOC-09]
```

## Qué hacer

1. Una línea de resumen: `N PASS · N WARN · N FAIL · N SKIP`.
2. Los FAIL y después los WARN, cada uno con su ID, el mensaje y la línea `Arreglo`.
3. Los SKIP solo si el usuario pregunta (suelen ser checks de repo o proyecto que no aplican).
4. Si hay arreglos, pregunta: "¿Aplico estos arreglos?". Solo con un sí, ejecuta `--fix --yes`.

## Reglas

1. **Delegar en el script**: nunca repitas los checks a mano con `find` o `grep`. Ejecuta el doctor.
2. **Solo lectura por defecto**: ejecuta primero sin `--fix`.
3. **Confirmación antes de arreglar**: si hay WARN o FAIL con arreglo, enséñaselos al usuario y pregunta antes de volver a ejecutar con `--fix --yes`.
4. **No ocultar fallos**: lista primero los FAIL, con su ID, el mensaje y el arreglo propuesto.
5. **Exit code**: `0` sin FAIL, `1` con algún FAIL (o WARN con `--strict`), `2` error interno del doctor.

## Paridad

Claude Code: comando `/aecb-doctor`. Los dos ejecutan el mismo catálogo `DOC-01` a `DOC-18` (`doctor_core.py`).
