# Dynamic Workflow Patterns Reference

Reference templates for the 6 canonical patterns implemented in `scripts/py/workflow_patterns.py` and consumed by `scripts/py/task_graph.py` (`plan`, `validate`, `status`, `verify`).

Generate any template directly:

```bash
python3 scripts/py/task_graph.py plan \
  --pattern fan-out-and-synthesize \
  --feature F-258 \
  --count 3 \
  --token-budget 6000 \
  --out .agents/task_graph.json \
  --json
```

## 1. `classify-and-act`

- **When to use**: Heterogeneous requests requiring classification before specialist execution.
- **Default roles**: `planner -> worker* -> synthesizer`.
- **DAG shape**: `classify` -> `act-1`, `act-2`, ..., `act-k` -> `finalize`.
- **Default budget**: `4000` tokens.

## 2. `fan-out-and-synthesize`

- **When to use**: Parallelizable audits, multi-module analysis, or independent edits merged by one synthesizer.
- **Default roles**: `planner -> worker* -> synthesizer`.
- **DAG shape**: `plan` -> `worker-1`, `worker-2`, ..., `worker-k` -> `synthesize`.
- **Default budget**: `8000` tokens.

## 3. `adversarial-verification`

- **When to use**: Security-critical, auth, or architectural changes requiring independent red-team verification (`adversarial verification`).
- **Default roles**: `worker -> reviewer -> synthesizer`.
- **DAG shape**: `implement` -> `verify-adversarial` -> `adjudicate`.
- **Default budget**: `6000` tokens.

## 4. `generate-and-filter`

- **When to use**: Producing multiple candidates filtered by deterministic tests, linters, or schema checks.
- **Default roles**: `worker* -> reviewer -> synthesizer`.
- **DAG shape**: `generate-1`, `generate-2`, ..., `generate-k` -> `filter` -> `select`.
- **Default budget**: `6000` tokens.

## 5. `tournament`

- **When to use**: Comparing competing proposals pairwise under a fixed rubric until one champion remains.
- **Default roles**: `worker* -> reviewer* -> synthesizer`.
- **DAG shape**: `candidate-1..k` -> `match-1..m` (pairwise) -> `champion`.
- **Default budget**: `10000` tokens.

## 6. `loop-until-done`

- **When to use**: Bounded iterative convergence (`loop until done`) without introducing DAG cycles.
- **Default roles**: `worker -> reviewer` repeated up to `max_iters` (capped at `10`), ending in `done-gate`.
- **DAG shape**: `iter-1 -> check-1 -> iter-2 -> check-2 -> ... -> done-gate`.
- **Default budget**: `8000` tokens.

## `token_budget` Contract

Optional fields in `task_graph.json`:

```json
{
  "version": 1,
  "pattern": "adversarial-verification",
  "token_budget": 6000,
  "nodes": [
    {
      "id": "implement",
      "feature_id": "F-258",
      "depends_on": [],
      "agent": "worker",
      "worktree": "",
      "verify_cmd": ["python3", "-m", "pytest", "-q"],
      "status": "pending",
      "evidence": "",
      "verified_at": "",
      "estimated_tokens": 2000,
      "tokens_used": 0
    }
  ]
}
```

- Legacy graphs without `token_budget` remain 100 % compatible (`within_budget: true`).
- `task_graph.py validate` rejects graphs whose `sum(estimated_tokens)` or `sum(tokens_used)` exceeds `token_budget`.
- `task_graph.py run_node_with_runner` enforces both pre-execution estimates and post-execution usage (`last_turn_usage` for SDK runners or flat `total_tokens` / `input_tokens + output_tokens` for CLI runners).

## Optional SQLite State Store for `backlog.py`

Default remains `.git/aecb-backlog/state.json`. Enable transactional SQLite (`.git/aecb-backlog/state.db`) only by explicit opt-in:

- Environment: `AECB_BACKLOG_STORE=sqlite` (optional `AECB_BACKLOG_SQLITE_WAL=0` to disable WAL).
- CLI flag: `python3 scripts/py/backlog.py --store sqlite ...`.
- Config (`.governance/aecb.json` or env layer): `{"backlog": {"store": "sqlite"}}`.
- Explicit migration helpers in `scripts/py/backlog_sqlite.py`: `migrate_json_to_sqlite` and `export_sqlite_to_json`.
