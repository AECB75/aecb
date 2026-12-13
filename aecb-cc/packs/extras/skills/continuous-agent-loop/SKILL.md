---
name: continuous-agent-loop
description: "Patterns for continuous autonomous agent loops: bounded loops, pipelines, RFC DAGs, and verify-fix failure recovery."
metadata:
  origin: AECB
---

# Continuous Agent Loop

Canonical skill for bounded autonomous agent loops (consolidates legacy `autonomous-loops` patterns).

## Cuándo usarlo

Use when orchestrating multi-step autonomous execution (`scripts/py/autonomous_loop.py`), sequential pipelines, RFC-driven DAGs, or CI/PR verify-fix cycles that require explicit progress logging, time awareness, and circuit breakers.

## Uso

Se carga sola cuando la tarea encaja con su `description`, o al pedirla por su nombre: `continuous-agent-loop`.

## Qué hacer

Sigue las secciones de abajo en orden: Loop Patterns, Loop Selection Flow, Combined Pattern, Failure Modes, Recovery.

## Reglas

- Si algo de aquí choca con `rules/AGENTS.md`, manda `rules/AGENTS.md`.
- No escribas datos de proyectos consumidores ni credenciales en el resultado.
- Ejecuta todos los loops acotados con límite explícito de iteraciones (`--max-iters`), tiempo (`--max-minutes`), señales de tiempo (`{elapsed_s}`, `{remaining_s}`) y circuit breaker (`--max-failures`).

## Loop Patterns

| Pattern | Scope | Strengths | Use When |
|---------|-------|-----------|----------|
| Sequential Pipeline | Multi-phase linear flow (`feature` -> `verify` -> `commit`) | Deterministic handoffs, low overhead | Defined step order with clear checkpoints |
| Continuous PR Loop | Single PR (`test` -> `lint` -> `fix` -> `merge-ready`) | Fast feedback against CI checks | Hardening a feature branch before review |
| Bounded Agent Loop | Backlog items in `.agents/feature_list.json` | Circuit breaker, session-init gate, monotonic clock | Autonomous backlog execution via `autonomous_loop.py` |
| Ralphinho DAG | Dependency-ordered RFC / task graph (`task_graph.py`) | Parallel independent units + topological unlock | Large multi-module changes with dependency edges |
| De-Sloppify Pass | Dedicated post-green cleanup pass | Keeps feature commits focused without premature refactor | Clearing dead code or lint residue after tests pass |

## Loop Selection Flow

```text
Start
  |
  +-- Need strict CI/PR control? -- yes --> Continuous PR Loop
  |
  +-- Need RFC / task DAG decomposition? -- yes --> Ralphinho DAG (`task_graph.py`)
  |
  +-- Executing tracked `.agents/feature_list.json` items? -- yes --> Bounded Agent Loop (`autonomous_loop.py`)
  |
  +-- default --> Sequential Pipeline
```

## Combined Pattern

Recommended production stack:

1. RFC/DAG decomposition (`task_graph.py`)
2. Bounded execution (`autonomous_loop.py run --max-iters N --max-minutes M`)
3. Quality gates (`prompt_audit.py --check`, `harness_audit.py --check`, `ci_local.py`)
4. Failure logging (`.agents/env-issues.jsonl` via `env_issue_report.py`)

## Failure Modes

- Loop churn without measurable progress or failing test deltas
- Repeated retries with the same root cause (mitigated by `max_consecutive_failures`)
- Silent tool/environment failures left unlogged
- Drift between prompt/harness timeouts and elapsed clock budget

## Recovery

- Freeze loop on circuit breaker (`STOP_CIRCUIT_BREAKER` / `STOP_MAX_MINUTES`)
- Inspect environment signals (`python3 scripts/py/env_issue_report.py list`) and run `python3 scripts/py/harness_audit.py --check`
- Reduce scope to the single failing acceptance criterion in `.agents/feature_list.json`
- Replay bounded iteration with verified evidence

## Paridad

Claude Code: el mismo skill `continuous-agent-loop` en el paquete `aecb-extras`, espejado desde la raíz por `sync_harness.py`.
