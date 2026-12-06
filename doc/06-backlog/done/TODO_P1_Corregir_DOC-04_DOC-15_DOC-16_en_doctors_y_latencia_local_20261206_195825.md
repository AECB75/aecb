---
title: "**[P1] Corregir `DOC-04`/`DOC-15`/`DOC-16` en doctors y latencia `localhost` IPv6 / `AECB_ENV_DIR` en `aecb-llm`**"
status: COMPLETED
completed_at: "2026-12-06 19:58:25"
---

# TODO: **[P1] Corregir `DOC-04`/`DOC-15`/`DOC-16` en doctors y latencia `localhost` IPv6 / `AECB_ENV_DIR` en `aecb-llm`**

## 1. Descripción de la Tarea

- **Estado**: COMPLETED
- **Fecha de Finalización**: 2026-12-06 19:58:25

### Detalle Original

  <!-- aecb-task: id=audit-p1-doctor-llm-latency epic=auditoria-integral-2026-12-06 issue=217 -->
- **Motivación**: `doctor_claude.py:253` busca `plugin.json` en raíz (anulando el cruce de versión `DOC-04`), ambos doctors pasan `ctx.repo_root` en lugar de `ctx.project_dir` en `DOC-15`, `DOC-07` en `doctor_agy.py` omite `scripts/`/`templates/` y `DOC-16` ignora `--home`; además `http://localhost:11434/v1` sufre ~864–2,134 ms de espera IPv6 `::1` frente a ~44 ms en `127.0.0.1` y `aecb_config.py` no recurre a HKCU si `AECB_ENV_DIR` de proceso apunta a un directorio inexistente.
- **Criterios de aceptación**: Rama sugerida `fix/scripts/doctor-and-aecb-llm-latency`; `DOC-04`, `DOC-07`, `DOC-15` y `DOC-16` verificados con tests unitarios en ambos doctors, probe de `aecb-llm` bajo `<100 ms` por defecto y fallback seguro de `AECB_ENV_DIR` cuando la ruta de proceso no existe.
- **Paridad**: Mismo comportamiento de `DOC-04`/`DOC-07`/`DOC-15`/`DOC-16` en `doctor_agy.py`, `doctor_claude.py` y `doctor_core.py`, y resolución homogénea en `aecb_config.py` / `aecb_llm_env.py`.
- **Artefactos**: `scripts/py/doctor_agy.py`, `aecb-cc/scripts/py/doctor_claude.py`, `scripts/py/doctor_core.py`, `aecb-llm/scripts/py/aecb_llm.py`, `scripts/py/aecb_config.py`, `aecb-llm/scripts/py/aecb_llm_env.py`, `scripts/py/tests/test_doctor_agy.py`, `scripts/py/tests/test_doctor_claude.py`.

## 2. Verificación y Criterios de Aceptación

- [x] Tarea implementada y verificada contra criterios de aceptación.

## 4. Metadatos de Integración y Commit

- **Rama / PR**: `fix/scripts/doctor-and-aecb-llm-latency`
- **Commit SHA**: `9956dde`
- **Fecha**: `2026-12-06 19:58:25`
- **Gobernanza**: Quality Gate A / markdownlint OK
