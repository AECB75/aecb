---
name: verification-loop
description: "Run smoke-test, build, types, lint, tests, and security checks before done."
---

# Verification Loop Skill

A comprehensive verification system for Claude Code and Antigravity sessions.

## Uso

Se carga sola cuando la tarea encaja con su `description`, o al pedirla por su nombre: `verification-loop`.

## Qué hacer

Sigue las secciones de abajo en orden: When to Use, Verification Phases, Output Format, Continuous Mode, Integration with Hooks.

## Reglas

- Si algo de aquí choca con `rules/AGENTS.md`, manda `rules/AGENTS.md`.
- No escribas datos de proyectos consumidores ni credenciales en el resultado.

## When to Use

Invoke this skill:

- Immediately upon creating or synthesizing a new script, tool, skill, or agent
- After completing a feature or significant code change
- Before creating a PR or completing a turn
- When you want to ensure quality gates pass
- After refactoring

## Verification Phases

### Phase 0: Artifact Auto-Execution on Creation (Smoke-Test First)

Whenever a new script, tool, skill workflow, or subagent is created or modified, execute it immediately before running full verification:

```bash
# Python scripts:
python <script_path>.py --help
# Or run dedicated unit tests:
pytest <test_path>.py -v

# PowerShell wrappers:
pwsh -NoProfile -File <script_path>.ps1 -Help

# Bash wrappers:
bash <script_path>.sh --help
```

Verify exit code is `0` and there are no syntax, import, or runtime errors.

### Phase 1: Build Verification

```bash
set -o pipefail  # report the build's exit status, not tail's
# Check if project builds
npm run build 2>&1 | tail -20
# OR
pnpm build 2>&1 | tail -20
```

If build fails, STOP and fix before continuing.

### Phase 2: Type Check

```bash
set -o pipefail
# TypeScript projects
npx --no-install tsc --noEmit 2>&1 | sed -n '1,30p'

# Python projects
pyright . 2>&1 | sed -n '1,30p'
```

Report all type errors. Fix critical ones before continuing.

### Phase 3: Lint Check

Use `sed` to limit displayed output while consuming the whole stream. This keeps a
successful linter from failing on SIGPIPE when `pipefail` is enabled.

```bash
set -o pipefail
# JavaScript/TypeScript
npm run lint 2>&1 | sed -n '1,30p'

# Python
ruff check . 2>&1 | sed -n '1,30p'
```

### Phase 4: Test Suite

```bash
set -o pipefail
# Run tests with coverage
npm run test -- --coverage 2>&1 | tail -50

# Check coverage threshold
# Target: 80% minimum
```

Report:

- Total tests: X
- Passed: X
- Failed: X
- Coverage: X%

### Phase 5: Security Scan

```bash
# Check for secrets
grep -rn "sk-" --include="*.ts" --include="*.js" . 2>/dev/null | head -10
grep -rn "api_key" --include="*.ts" --include="*.js" . 2>/dev/null | head -10

# Check for console.log
grep -rn "console.log" --include="*.ts" --include="*.tsx" src/ 2>/dev/null | head -10
```

### Phase 6: Diff Review

```bash
# Show what changed
git diff --stat
git diff HEAD~1 --name-only
```

Review each changed file for:

- Unintended changes
- Missing error handling
- Potential edge cases

### Approved Fixtures

When tests rely on golden/approved outputs (`approved_fixtures/` or `*.approved.*`), treat them as human-owned contracts: never overwrite an approved fixture without explicit human review (`AECB_APPROVE_FIXTURES=1`).

## Output Format

After running all phases, produce a verification report:

```
VERIFICATION REPORT
==================

Artifacts: [PASS/FAIL] (Smoke test on creation)
Build:     [PASS/FAIL]
Types:     [PASS/FAIL] (X errors)
Lint:      [PASS/FAIL] (X warnings)
Tests:     [PASS/FAIL] (X/Y passed, Z% coverage)
Security:  [PASS/FAIL] (X issues)
Diff:      [X files changed]

Overall:   [READY/NOT READY] for PR

Issues to Fix:
1. ...
2. ...
```

## Continuous Mode

For long sessions, run verification every 15 minutes or after major changes:

```markdown
Set a mental checkpoint:
- After creating any script or tool (run smoke test)
- After completing each function
- After finishing a component
- Before moving to next task

Run: /verify
```

## Integration with Hooks

This skill complements PostToolUse hooks but provides deeper verification.
Hooks catch issues immediately; this skill provides comprehensive review.

## Paridad

Claude Code: el mismo skill `verification-loop` en el núcleo de `claude`, espejado desde la raíz por `sync_harness.py`.
