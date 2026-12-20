# CLAUDE.md

Claude Code reads this file; Antigravity reads `AGENTS.md`. The project's own rules live in `AGENTS.md`:

@AGENTS.md

The global aecb rules (branch names, commit format, quality gates) arrive once, from the `aecb-cc`
plugin at `SessionStart`. Do not copy or import them here.

## Stopping rule

Pause only when essential information is missing or before a destructive action (irreversible
deletes, history rewrites, external writes). Otherwise, proceed autonomously and report results.
