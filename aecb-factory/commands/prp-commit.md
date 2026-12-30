---
description: "Quick commit with natural language file targeting — describe what to commit in plain English"
argument-hint: "[target description] (blank = all changes)"
disable-model-invocation: true
---

# Smart Commit

> Adapted from PRPs-agentic-eng by Wirasm. Part of the PRP workflow series.

## Cuándo usarlo

Quick commit with natural language file targeting — describe what to commit in plain English

## Qué hacer

Sigue las secciones de abajo en orden: Phase 1 — ASSESS, Phase 2 — INTERPRET & STAGE, Phase 3 — COMMIT, Phase 4 — OUTPUT, Examples.

## Reglas

- Si algo de aquí choca con `rules/AGENTS.md`, manda `rules/AGENTS.md`.
- No escribas datos de proyectos consumidores ni credenciales en el resultado.

**Input**: $ARGUMENTS

---

## Phase 1 — ASSESS

```bash
git status --short
```

If output is empty → stop: "Nothing to commit."

Show the user a summary of what's changed (added, modified, deleted, untracked).

---

## Phase 2 — INTERPRET & STAGE

Interpret `$ARGUMENTS` to determine what to stage:

| Input | Interpretation | Git Command |
|---|---|---|
| *(blank / empty)* | Stage everything | `git add -A` |
| `staged` | Use whatever is already staged | *(no git add)* |
| `*.ts` or `*.py` etc. | Stage matching glob | `git add '*.ts'` |
| `except tests` | Stage all, then unstage tests | `git add -A && git reset -- '**/*.test.*' '**/*.spec.*' '**/test_*' 2>/dev/null \|\| true` |
| `only new files` | Stage untracked files only | `git ls-files --others --exclude-standard \| grep . && git ls-files --others --exclude-standard \| xargs git add` |
| `the auth changes` | Interpret from status/diff — find auth-related files | `git add <matched files>` |
| Specific filenames | Stage those files | `git add <files>` |

For natural language inputs (like "the auth changes"), cross-reference the `git status` output and `git diff` to identify relevant files. Show the user which files you're staging and why.

```bash
git add <determined files>
```

After staging, verify:

```bash
git diff --cached --stat
```

If nothing staged, stop: "No files matched your description."

---

## Phase 3 — COMMIT

Craft a multi-line commit message compliant with `rules/AGENTS.md` (header plus mandatory explanatory body):

```text
[type]-[projects]: <concise title>

- Why: problem solved or capability added
- What: concrete modules/changes touched
```

Allowed types: `feat`, `fix`, `refactor`, `infra`, `chore`, `docs`, `test`.

Rules:

- Imperative mood in the title (no trailing period, <= 72 chars)
- Never use a bare `<type>: <description>` header without `[type]-[projects]` and explanatory body
- Validate before committing:

```bash
python3 scripts/py/format_commit.py --validate "$MSG" --strict
git commit -m "$MSG"
```

---

## Phase 4 — OUTPUT

Report to user:

```text
Committed: {hash_short}
Message:   [type]-[projects]: {title}
Files:     {count} file(s) changed

Next steps:
  - git push           → push to remote
  - /pr                → create a pull request
  - /code-review       → review before pushing
```

---

## Examples

| You say | What happens |
|---|---|
| `/prp-commit` | Stages all, auto-generates message |
| `/prp-commit staged` | Commits only what's already staged |
| `/prp-commit *.ts` | Stages all TypeScript files, commits |
| `/prp-commit except tests` | Stages everything except test files |
| `/prp-commit the database migration` | Finds DB migration files from status, stages them |
| `/prp-commit only new files` | Stages untracked files only |

## Paridad

Asimetría: comando propio de Claude Code (`claude/commands/`); Antigravity no tiene comandos slash.
