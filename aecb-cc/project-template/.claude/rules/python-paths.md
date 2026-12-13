---
paths:
  - "**/*.py"
---

# Python Path-Scoped Rules

- Use Python 3 standard library before adding third-party dependencies; declare any new requirement explicitly.
- Keep modules concise, type-annotated, and compliant with SonarQube Quality Gate A (`S3776 <= 15`, `S107 <= 7`, `S1192`).
- Run targeted `pytest` suites after edits rather than guessing test outcomes.
