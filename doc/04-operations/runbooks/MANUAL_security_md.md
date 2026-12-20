# Manual: `SECURITY.md` como código (`security_md.py`)

Cada repo del ecosistema (aecb, fractal, home-lab) publica su política de seguridad en un `SECURITY.md` generado, nunca escrito a mano. Origen: épica [#237](https://github.com/AECB75/aecb/issues/237).

## 1. Piezas

| Pieza | Dónde | Para qué |
| :--- | :--- | :--- |
| Plantilla raíz | `doc/00-governance/templates/security/SECURITY.md.tmpl` | Secciones fijas: alcance, versiones, canal de reporte, plazos, superficie, secretos, riesgos y controles |
| Plantilla de componente | `doc/00-governance/templates/security/SECURITY.component.md.tmpl` | Ficha corta en la carpeta de cada componente, enlazada a la raíz |
| Manifiesto | `.governance/security-surface.json` (en cada repo) | Datos del repo: canal, versiones, componentes, nombres de secretos, riesgos y reglas de cobertura |
| Generador | `scripts/py/security_md.py write\|check` | Escribe los ficheros y los valida (`DOC-21` y paso `security_md` de `ci_local`) |

Las plantillas y el script se espejan en `aecb-cc` con `sync_harness.py`.

```mermaid
flowchart LR
  T[Plantillas en aecb] --> W[security_md.py write]
  M[.governance/security-surface.json] --> W
  W --> R[SECURITY.md raíz]
  W --> C[SECURITY.md por componente]
  R --> K{security_md.py check}
  C --> K
  K -->|PASS / WARN| OK[exit 0]
  K -->|FAIL| X[exit 1]
```

## 2. Uso

```text
python scripts/py/security_md.py write          # genera o actualiza los SECURITY.md
python scripts/py/security_md.py check [--json] # SM-01..SM-05; exit 1 si hay FAIL
```

En un repo consumidor, usa el script del plugin (`<PLUGIN>/scripts/py/security_md.py`). Un repo que copia el script (home-lab lo hace en `scripts/py/aecb/`) copia también las dos plantillas a su `doc/00-governance/templates/security/`: el script las busca junto a sí y, si no, en ese directorio del repo.

## 3. Reglas

| Regla | Falla si… | Nivel |
| :--- | :--- | :--- |
| `SM-00` | El manifiesto no es JSON válido, le faltan `project`, `reviewed` o `channel`, o repite un `id` de componente | `FAIL` |
| `SM-01` | Falta el `SECURITY.md` raíz, el de un componente con `path` o el `exceptions_file` declarado (sin manifiesto: `WARN`) | `FAIL` |
| `SM-02` | Un fichero no coincide con lo que genera el manifiesto | `FAIL` |
| `SM-03` | El manifiesto o un fichero contiene algo con forma de secreto (`ghp_`, `AKIA`, `sk-`, PEM), un correo, una IP pública o una cadena prohibida de confianza | `FAIL` |
| `SM-04` | `reviewed` tiene más de `review_days` días (90 por defecto) | `WARN` |
| `SM-05` | Un nombre que captura una regla `coverage` (p. ej. un router de Traefik) no pertenece a ningún componente ni a `coverage_ignore` | `WARN` (`FAIL` con `"level": "fail"`) |

**Cadenas prohibidas de confianza** (`SM-03`): el dominio real, correos o nombres de host que no deben salir del home lab se declaran en la máquina, nunca en el repo: clave `security.forbidden_strings` de `~/.config/aecb/env.json` / `%APPDATA%\aecb\env.json` (override opcional `AECB_ENV_DIR`) o la variable `AECB_SECURITY_FORBIDDEN` (separadas por `;`). El informe dice «cadena prohibida de confianza n.º N» sin repetir el valor.

## 4. Manifiesto

```json
{
  "schema_version": 1,
  "project": "home-lab",
  "repo": "AECB75/home-lab",
  "reviewed": "2026-12-13",
  "review_days": 90,
  "channel": "issue",
  "supported": "Solo `main` y el commit desplegado en LIVE.",
  "scope": {"in": ["..."], "out": ["..."]},
  "components": [
    {"id": "citadel", "path": "services/citadel", "summary": "Motor ReBAC.",
     "exposure": "...", "auth": "...", "data": ["citadel_db"],
     "secrets": ["CITADEL_DB_PASSWORD"], "routers": ["citadel", "citadel-policies"], "issues": [459]}
  ],
  "secrets": {"store": "...", "rotation": "...", "names": []},
  "exceptions_file": "doc/00-governance/security/EXCEPTIONS.md",
  "risks": ["..."],
  "issues": [459],
  "controls": ["..."],
  "coverage": [{"glob": "platform/tofu/**/*.tf", "pattern": "traefik\\.http\\.routers\\.([A-Za-z0-9_-]+)\\.rule", "level": "warn"}],
  "coverage_ignore": []
}
```

- `channel`: `pvr` (repo público con *Private vulnerability reporting*) o `issue` (repo privado: issue con label `security`).
- `supported`: texto o lista de `{"version", "supported"}`.
- Un componente sin `path` aparece en la tabla de superficie pero no tiene ficha propia.
- `issues`: un número es una issue del mismo repo; `"AECB75/otro#12"` para otro repo.

## 5. Verificación y rollback

- Verificación: `python scripts/py/security_md.py check` da `PASS` y `python scripts/py/aecb_doctor.py --only DOC-21` lo repite.
- Rollback (<2 min): borrar `.governance/security-surface.json` deja `DOC-21` en `WARN` sin bloquear; `git revert` del PR quita el check.
