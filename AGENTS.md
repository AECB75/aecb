# Anything Everything Can Believe (`aecb`) Workspace Rules (`AGENTS.md`)

<!-- GEMINI CONTEXT CACHING: STATIC PREFIX INVARIANT -->

## 1. Core Engineering Invariants & Universal Architecture (Deterministic Context-Caching Prefix)

- **Source of Truth**: Canonical rules live in [rules/AGENTS.md](rules/AGENTS.md) (Two-Tier Architecture: the repo root is generic and each harness implementation, `aecb-agy` and `aecb-cc`, consumes it with parity; see `harnesses.json`).
- **Google 5-Pillars & SRE**: Hermetic Builds, Single Ingress, Centralized PostgreSQL LTS, Reactive Web, and Lightweight Observability (`GOMEMLIMIT=80%`).

## 2. Dynamic Task Lifecycle, Governance & Workflow (Contextual Suffix)

- **Branch Naming**: Create and push only `<type>/<project>/<name>` branches (`fix`, `feat`, `refactor`, `infra`, `chore`, `docs`, `test`; e.g. `fix/aecb-cc/branch-naming`), validated by `scripts/py/validate_branch.py`. The PreToolUse safety hooks of `aecb-agy` and `aecb-cc` deny `git checkout -b`, `git switch -c`, `git branch` and `git push` with any other name.
- **Lifecycle & Quality Gates**: Follow Trunk-Based Development (`feat/*`, `fix/*`, `refactor/*`), 4-phase lifecycle (`.governance/docs-map.json`), SonarQube Rating A, and write-time markdownlint (`python scripts/py/markdown_lint.py`).
- **Local & CI Verification Parity**: Install pinned CI test dependencies with `python -m pip install -r requirements-ci.txt` and run `python scripts/py/ci_local.py run` locally before pushing (identical to `.github/workflows/ci-quality-gate.yml`).
- **Automated PR Integration**: Close tasks via `python scripts/py/complete_task_pr.py` (launcher `python scripts/py/aecb.py complete-task-pr`) using `[type]-[projects]: <title>` and mandatory explanatory body. No auto-merge, except in the opt-in `auto` operation mode with every gate green (#175).
- **Mandatory Local LLM (`gemma4:12b`), `.md` Log & Triple Verification (`llm.mode=on`)**: Route every local LLM delegation through `gemma4:12b` exclusively via `gemma-delegate` on `PATH` (or override `llm.delegate_script` / `AECB_LLM_DELEGATE_SCRIPT` in `~/.config/aecb/env.json` / `%APPDATA%\aecb\env.json`; optional `AECB_ENV_DIR` override) (writes `log/GEMMA_LOG.md` and `log/calls/<callId>.md` with `sessionId | prompt | request | response | error | solution | audit | status`, thinking, tokens, timings and redacted secrets). Before accepting any output: (1) run a second validator pass on `gemma4:12b` (also logged), (2) audit as the main model via `gemma-delegate audit <callId> --status ok|partial|wrong --audit "..." --solution "..."` (redo with the main model if wrong/truncated; check `pending`), and (3) run repo tests/linters whenever code or docs are produced. Export training/metrics batches to Token-Hill (`token-hill/v2`) with `export-token-hill`.
