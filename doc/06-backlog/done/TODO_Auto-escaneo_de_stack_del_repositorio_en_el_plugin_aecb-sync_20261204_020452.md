---
title: "**Auto-escaneo de stack del repositorio en el plugin (`aecb-sync --auto` / `SessionStart`)**"
status: COMPLETED
completed_at: "2026-12-04 02:04:52"
---

# TODO: **Auto-escaneo de stack del repositorio en el plugin (`aecb-sync --auto` / `SessionStart`)**

## 1. Descripción de la Tarea

- **Estado**: COMPLETED
- **Fecha de Finalización**: 2026-12-04 02:04:52

### Detalle Original

<!-- aecb-task: id=auto-repo-scan epic=plugin-autonomo-y-modos issue=173 -->
- **Motivación**: Que al incorporar el plugin en cualquier repo sin configuración previa, detecte automáticamente el stack (`pom.xml`/`build.gradle`, `angular.json`, `go.mod`, `pyproject.toml`, `Dockerfile`/K8s, etc.) y active solo las skills y agentes necesarios.
- **Criterios de aceptación**: Detección determinista en `repo_profiles.py`, respeto a `.governance/aecb-profiles.json` cuando exista, 0 escritura no autorizada en el repo, tests unitarios en verde.
- **Paridad**: Mismo motor Python compartido en `aecb` y `claude`.
- **Artefactos**: `scripts/py/repo_profiles.py`, `scripts/py/tests/test_repo_profiles.py`, `doc/02-adr/`.

## 2. Verificación y Criterios de Aceptación

- [x] Tarea implementada y verificada contra criterios de aceptación.

## 4. Metadatos de Integración y Commit

- **Rama / PR**: `feat/aecb/auto-repo-scan`
- **Commit SHA**: `227db9f`
- **Fecha**: `2026-12-04 02:04:52`
- **Gobernanza**: Quality Gate A / markdownlint OK
