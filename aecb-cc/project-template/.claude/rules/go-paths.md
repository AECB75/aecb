---
paths:
  - "**/*.go"
  - "**/go.mod"
---

# Go Path-Scoped Rules

- Return wrapped errors (`fmt.Errorf("...: %w", err)`) and propagate `context.Context` across I/O boundaries.
- Run `go test ./...` and `go vet ./...` after modifying Go packages.
