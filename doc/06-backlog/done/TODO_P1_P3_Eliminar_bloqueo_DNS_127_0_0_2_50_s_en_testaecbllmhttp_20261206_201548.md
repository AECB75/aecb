---
title: "**[P1/P3] Eliminar bloqueo DNS `127.0.0.2` (~50 s) en `test_aecb_llm_http.py` y dar fidelidad real a `ci_local.py`**"
status: COMPLETED
completed_at: "2026-12-06 20:15:48"
---

# TODO: **[P1/P3] Eliminar bloqueo DNS `127.0.0.2` (~50 s) en `test_aecb_llm_http.py` y dar fidelidad real a `ci_local.py`**

## 1. Descripción de la Tarea

- **Estado**: COMPLETED
- **Fecha de Finalización**: 2026-12-06 20:15:48

### Detalle Original

  <!-- aecb-task: id=audit-p1-http-dns-ci-accuracy deps=audit-p0-consumer-refs-context epic=auditoria-integral-2026-12-06 issue=219 -->
- **Motivación**: `test_aecb_llm_http.py` usa `HTTPServer(("127.0.0.2", 0))` y provoca `socket.getfqdn('127.0.0.2')` (~4.95 s x 10 tests = ~50 s en `pytest`); `test_doctor_agy.py` y `test_git_hooks.py` saltan en Windows pese a existir Git Bash; `skills/skill-comply/tests` (87 tests) queda fuera de `ci_local.py`; y `ci_local.py` reporta `OK` cuando pasos como `sast`/`arch`/`mutation` devuelven `SKIP` además de omitir fallback `npx` para `markdownlint`.
- **Criterios de aceptación**: Rama sugerida `perf/tests/http-dns-and-ci-accuracy`; tiempo de `pytest` reducido en >=45 s sin relajar aserciones de redirección cross-origin, tests POSIX ejecutándose con `posix_shell` en Windows, `skill-comply/tests` integrado y `ci_local.py` diferenciando `SKIP` real y validando `markdownlint`.
- **Paridad**: Ejecución fiel y homogénea en Windows 11 y Linux/macOS.
- **Artefactos**: `aecb-llm/scripts/py/tests/test_aecb_llm_http.py`, `scripts/py/tests/test_doctor_agy.py`, `scripts/py/tests/test_git_hooks.py`, `scripts/py/ci_local.py`, `scripts/py/tests/test_ci_local.py`.

## 2. Verificación y Criterios de Aceptación

- [x] Tarea implementada y verificada contra criterios de aceptación.

## 4. Metadatos de Integración y Commit

- **Rama / PR**: `perf/tests/http-dns-and-ci-accuracy`
- **Commit SHA**: `902f299`
- **Fecha**: `2026-12-06 20:15:48`
- **Gobernanza**: Quality Gate A / markdownlint OK
