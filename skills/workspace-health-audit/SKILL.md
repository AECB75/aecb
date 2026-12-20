---
name: workspace-health-audit
description: "Audit workspace hygiene, token budget, MCP/connector surface, rules and docs governance. Delegates to workspace_audit.py."
metadata:
  origin: AECB
---

# Workspace Health Audit

Operational skill to inspect workspace hygiene, verify token budgets and frontmatter compliance, inventory local capabilities (rules, skills, MCP servers, connectors, env keys without reading secrets), check rule consistency, and enforce documentation governance and SonarQube quality gates.

## Uso

Se carga sola cuando la tarea encaja con su `description`, o al pedirla por su nombre: `workspace-health-audit`.

## When to Use

- User asks to "auditar workspace", "comprobar estado del workspace", "limpiar temporales", "optimizar skills", or "verificar presupuesto de tokens".
- Auditing available capabilities, MCP servers, connectors, hooks, plugins, or `.env*` variable key presence (names only, never secret values) before planning work.
- Verifying whether rules, skills ($\le 140$ chars), and subagents ($\le 120$ chars, `flash`/`inherit`, minimum privilege) comply with `AGENTS.md`.
- Detecting and pruning shadowed skills or duplicate agents across projects.
- Verifying documentation links (`map_docs.py`), prompt quality (`prompt_audit.py`), harness guards (`harness_audit.py`), and SonarQube quality (`sonar_audit.py`).

## Non-Negotiable Rules

1. **Delegate Deterministic Work**: Run the canonical wrapper `python3 <PLUGIN>/scripts/py/aecb.py workspace-audit` (or `python3 scripts/py/workspace_audit.py`), `prompt_audit.py`, and `harness_audit.py` rather than ad-hoc find/grep scans.
2. **Safe Cleanup & Privacy**: Pass `--clean` / `--optimize` only for confirmed temporary residue or shadowed skills; inventory `.env*` variable names only — never print secret values.
3. **Report Exact Violations**: State exact file paths, missing surfaces, or violation reasons without guessing.

## Audit Workflow

### 1. Read-Only Health & Surface Inspection

Run the canonical workspace, prompt, and harness audits:

```bash
python3 scripts/py/workspace_audit.py
python3 scripts/py/prompt_audit.py --check
python3 scripts/py/harness_audit.py --check
python3 scripts/py/map_docs.py
```

### 2. Inspect the Seven Audit Phases

- **Phase 1: Workspace Hygiene**: Checks for stray `.bak`, `.tmp`, `.old` files and execution caches (`__pycache__`, `.pytest_cache`).
- **Phase 2: Token Budget & Frontmatter Compliance**: Evaluates rule sizes and verifies skills ($\le 140$c) and agents ($\le 120$c, `flash`/`inherit`, calibrated `effort:`).
- **Phase 3: Redundancy, Shadow Skills & Dead Artifacts**: Detects local shadow skills, overlapping pairs, orphan directories, and invalid agents.
- **Phase 4: Surface & Capability Inventory (Consolidated `workspace-surface-audit`)**: Inventories declared MCP servers, plugin descriptors, connectors, hook triggers, and `.env*` key names, classifying gaps into `missing tool`, `configured but not verified`, `permission/env mismatch`, or `available and ready`.
- **Phase 5: Documentation Governance**: Runs `map_docs.py` and `doc_templates.py` to ensure Markdown link and lifecycle integrity.
- **Phase 6: Prompt & Harness Quality Gates**: Runs `prompt_audit.py` and `harness_audit.py` for unhobbling checks and guard verification.
- **Phase 7: SonarQube Quality Gate**: Runs `sonar_audit.py` to verify rating A (zero cognitive/duplication violations).

### 3. Cleanup & Optimization Mode (When Requested)

When the user asks to clean up or optimize workspace hygiene:

```bash
python3 scripts/py/workspace_audit.py --clean
python3 scripts/py/optimize_catalog_tokens.py --apply
```

## Paridad

Claude Code: el mismo skill `workspace-health-audit` en el paquete `aecb-extras`, espejado desde la raíz por `sync_harness.py`.
