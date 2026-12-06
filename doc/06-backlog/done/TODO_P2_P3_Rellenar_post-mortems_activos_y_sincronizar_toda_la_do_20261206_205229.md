---
title: "**[P2/P3] Rellenar post-mortems activos y sincronizar toda la documentación, ADRs, manifiestos y `.gitignore`**"
status: COMPLETED
completed_at: "2026-12-06 20:52:29"
---

# TODO: **[P2/P3] Rellenar post-mortems activos y sincronizar toda la documentación, ADRs, manifiestos y `.gitignore`**

## 1. Descripción de la Tarea

- **Estado**: COMPLETED
- **Fecha de Finalización**: 2026-12-06 20:52:29

### Detalle Original

  <!-- aecb-task: id=audit-p2-sync-active-docs-postmortems deps=audit-p0-consumer-refs-context,audit-p0-pretool-ask-bypasses,audit-p1-wrappers-install-wsl-tests,audit-p1-doctor-llm-latency,audit-p1-secdev-release-gate-guards,audit-p1-http-dns-ci-accuracy,audit-p2-parity-exclusions-dead-code,audit-p2-dedup-split-oversized epic=auditoria-integral-2026-12-06 issue=222 -->
- **Motivación**: Persisten 2 post-mortems activos sin rellenar (`doc/05-post-mortems/PM_fix_*`), contradicciones de métricas/límites en `README.md`, `rules/AGENTS.md` (`12 KB` vs `24 KB`), `doc/STATUS.md` (telemetría `2026-11-25`, 10 vs 14 pasos CI), `doc/INDEX.md` (`ADR-0009 proposed`, `DOC-01..19`, typo `aecb y aecb`), `ADR-0009` (`5` scripts vs `6`), `aecb-cc/README.md` (`166` skills vs `164`, `/tdd`, `/llm`), `.git/llm/` en manuales/diagramas, referencias antiguas en `AGENTS.md`, `CLAUDE.md`, `MANUAL_*`, footers `claude-*` en skills/agentes/comandos, `harnesses.json` (`asymmetries`) y `.gitignore` (`.pytest_cache/`).
- **Criterios de aceptación**: Rama sugerida `docs/aecb/sync-active-docs-and-postmortems`; post-mortems 5W completados, todas las métricas/conteos/rutas consistentes entre docs y código, `map_docs.py`, `audit-docs.py --scope full`, `lint-markdown.ps1 -CheckOnly`, `audit_plugin_parity.py`, `claude plugin validate` y `ci_local.py run` en verde.
- **Paridad**: Documentación de `aecb-agy`, `aecb-cc` (+ packs), `aecb-llm` y `aecb-secdev` totalmente alineada.
- **Artefactos**: `README.md`, `AGENTS.md`, `CLAUDE.md`, `rules/AGENTS.md`, `harnesses.json`, `.gitignore`, `doc/INDEX.md`, `doc/STATUS.md`, `doc/00-governance/`, `doc/01-architecture/`, `doc/02-adr/`, `doc/04-operations/`, `doc/05-post-mortems/`, `aecb-agy/`, `aecb-cc/`, `aecb-llm/`, `skills/`, `agents/`.

## 2. Verificación y Criterios de Aceptación

- [x] Tarea implementada y verificada contra criterios de aceptación.

## 4. Metadatos de Integración y Commit

- **Rama / PR**: `docs/aecb/sync-active-docs-and-postmortems`
- **Commit SHA**: `d9b0977`
- **Fecha**: `2026-12-06 20:52:29`
- **Gobernanza**: Quality Gate A / markdownlint OK
