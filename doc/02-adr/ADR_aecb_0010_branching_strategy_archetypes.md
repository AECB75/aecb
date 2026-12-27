# ADR-0010: Arquetipos de Estrategia de Ramas Git y Promoción Fast-Forward

**Date**: 2026-12-25  
**Status**: accepted  
**Deciders**: mantenedor  
**Relacionado**: [ADR-0006](ADR_aecb_0006_agent_worktrees.md) (worktrees por agente), [`MANUAL_multitier_deployment.md`](../04-operations/runbooks/MANUAL_multitier_deployment.md), [`MANUAL_git_hooks.md`](../04-operations/setup-guides/MANUAL_git_hooks.md)

---

## Context

Hasta la fecha, los documentos del arnés citaban `ADR-0006` para referirse a la estrategia de ramificación, cuando en `aecb` `ADR-0006` corresponde a los worktrees fijos por agente (`ADR_aecb_0006_agent_worktrees.md`). Además, existen dos tipos de repositorios consumidores con necesidades operativas distintas bajo presupuesto `$0`:

1. **Repositorios de plugin, librería o configuración de host** sin ramas de entorno persistentes: solo requieren `main` siempre verde, ramas de tarea efímeras y etiquetas SemVer anotadas (`vX.Y.Z`).
2. **Monorepos multi-servicio y multi-entorno** con pipelines de despliegue fijados a ramas persistentes (`main`, `sandbox`, `live`) y artefactos inmutables por digest (`sha-<commit>@sha256:...`): necesitan reservar `sandbox` y `live`, admitir backports de seguridad `patch/*` y garantizar que las promociones `main -> sandbox -> live` sean estrictamente *Fast-Forward* (`--ff-only`) sin crear burbujas de merge.

En repositorios privados bajo GitHub Free (`$0`), GitHub devuelve `HTTP 403` para *branch protection* y *rulesets*, por lo que la barrera obligatoria debe vivir en los hooks locales (`pre-push`), en `validate_branch.py` y en los ajustes gratuitos del repositorio (`delete_branch_on_merge=true`, solo *Squash & Merge*).

---

## Decision

Formalizar dos arquetipos de estrategia de ramas declarables en `.governance/aecb.json` bajo la clave `"git"`:

```json
{
  "git": {
    "model": "tbd-tags",
    "protected_branches": ["main", "master"],
    "allow_patch": false
  }
}
```

### 1. Arquetipo `tbd-tags` (por defecto)

- **Rama persistente única**: `main`.
- **Ramas efímeras**: `<type>/<project>/<name>` (`feat`, `fix`, `refactor`, `infra`, `chore`, `docs`, `test`), vida máxima `<= 48 h` (`feat`) o `<= 24 h` (resto).
- **Fusión**: exclusivamente **Squash & Merge** con auto-borrado de rama tras merge (`delete_branch_on_merge=true`).
- **Publicación**: etiquetas SemVer anotadas e inmutables (`vX.Y.Z`, y opcionalmente `vX.Y.Z-sandbox`) en `main`.

### 2. Arquetipo `tbd-env-ff` (monorepo multi-entorno)

- **Ramas persistentes**: `main` (trunk), `sandbox` (QA) y `live` (producción), declaradas en `git.protected_branches`.
- **Ramas efímeras hacia `main`**: igual que `tbd-tags`, añadiendo `patch/<project>/<cve-o-id>` (`git.allow_patch=true`, vida `<= 12 h`) para backports críticos de seguridad con retroportado obligatorio a `main`.
- **Promoción entre entornos**: **exclusivamente Fast-Forward** (`git_flow_helper.py --action promote-ff` o comando equivalente del repositorio consumidor), **prohibiendo** PRs de promoción con merge commit que rompan `--first-parent`.
- **Identidad operativa vs. editorial**: la identidad de despliegue inmutable son los digests de artefacto (`sha-<commit>@sha256:...`); las etiquetas SemVer anotadas (`vX.Y.Z-sandbox`, `vX.Y.Z`) quedan como marcadores editoriales opcionales.

### 3. Reglas comunes e implementación

- **`validate_branch.py`**: lee `.governance/aecb.json` (`git.protected_branches` y `git.allow_patch`) en Python stdlib puro; exime `dependabot/*` únicamente en `git push` (nunca al crear ramas manuales).
- **`format_commit.py`**: incluye `infra` y `patch` en `ALLOWED_TYPES` para paridad exacta con `validate_branch.py`.
- **`scripts/py/hooks/pre-push`**: bloquea el borrado y el push directo a cualquier rama de `git.protected_branches` (permitiendo solo promociones fast-forward verificadas con `AECB_PROMOTE_FF=1` y `git merge-base --is-ancestor`), valida los nombres de las ramas publicadas y ejecuta `ci_local.py run`.

---

## Consequences

### Positive

- Elimina la colisión documental con `ADR-0006` y las copias divergentes de `validate_branch.py`.
- Mantiene un historial 100 % lineal en ambos arquetipos, facilitando `git bisect` y rollback en `< 2 min`.
- Protege las ramas persistentes en repositorios privados a coste `$0` mediante hooks locales verificables.

### Negative

- Cada clon nuevo debe instalar los hooks locales (`install_git_hooks.py` o `core.hooksPath`) para activar la guarda `pre-push`.

### Mitigations (#324)

- **Clones nuevos**: `install_git_hooks.py --global-template` deja un `pre-push` ligero en `init.templateDir`. Se ejecuta una vez por máquina y llama al `pre-push` que versiona cada repositorio.
- **Clones que ya existen**: `aecb-doctor` (`DOC-22`) y `SessionStart` avisan si falta `pre-push`; `aecb-doctor --fix` lo activa.
- **Agentes**: `push_guard.py`, dentro de `hook_safety.py`, rechaza `--no-verify` y el push directo a las ramas de `git.protected_branches`, aunque el clon no tenga hooks. La promoción con `AECB_PROMOTE_FF=1` sigue permitida si no fuerza ni borra la rama.
- **Lo que no cubre**: una persona que use `--no-verify` en un clon, o un comando que oculte la llamada a Git. Eso solo lo impide una regla en el servidor.

### Rollback

- `< 2 min`: `git revert` del squash en `main` y `python scripts/py/sync_harness.py`.
