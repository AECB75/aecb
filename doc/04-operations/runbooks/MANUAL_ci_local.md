# Manual: CI Local y Presupuesto 0 $ (`MANUAL_ci_local.md`)

> **Motor**: [`ci_local.py`](../../../scripts/py/ci_local.py) | **Hook**: [`pre-push`](../../../scripts/py/hooks/pre-push) | **Regla**: `Budget $0` en `rules/AGENTS.md`

---

## 1. Qué cambia

Nada del repo cuesta dinero por defecto. Las comprobaciones de calidad se ejecutan
en el equipo antes de cada `git push`, no en GitHub Actions. Las Actions quedan como
plantillas opcionales en `templates/github-actions/`, apagadas, y la de calidad solo
llama a `ci_local.py`, así que lo local y lo remoto nunca divergen.

## 2. Puesta en marcha (una vez por clon)

```powershell
python3 scripts/py/install_git_hooks.py   # pre-commit, commit-msg y pre-push
```

```bash
python3 scripts/py/install_git_hooks.py
```

## 3. Uso

```text
python scripts/py/ci_local.py run            # todo (markdownlint, pytest, auditorías, plantillas, espejo, paridad)
python scripts/py/ci_local.py run --fast     # sin la suite de tests
python scripts/py/ci_local.py run --only pytest,sonar
python scripts/py/ci_local.py list           # pasos configurados
```

Un paso se salta (`SKIP`) si su herramienta o su script no existen. Un repo consumidor
puede declarar sus propios pasos en `.governance/aecb.json`:

```json
{ "ci": { "steps": ["npm test", "python -m pytest -q"], "private": true } }
```

Saltar el hook una vez: `GIT_HOOKS_BYPASS=1 git push`.

## 3.1. Política de seguridad y cadena de suministro

El paso `supply_chain` ejecuta [`supply_chain_audit.py`](../../../scripts/py/supply_chain_audit.py)
(lockfiles, registros, Actions por SHA, imágenes, MCP, herramientas SCA y `EXCEPTIONS.md`).
Los scripts de seguridad se buscan en el repo y, si no están, en el plugin, así que el
gate también corre en un repo consumidor.

- La política es `.governance/aecb-security.json` (plantilla en
  `doc/00-governance/templates/security/`). Regla **solo endurecer**: el repo puede subir
  `mode` o añadir controles, nunca relajarlos. Relajar solo desde la clave `security` de
  `env.json` o `AECB_SECURITY_MODE`.
- Con `mode: enforce` y `fail_closed_on_missing: true`, una herramienta de
  `required_tools` que no esté instalada da `FAIL`, no `SKIP`.
- Sin red o con timeout de una herramienta SCA, el paso queda `DEGRADED` (salida 75): no
  es un `OK` ni bloquea.
- `python scripts/py/security_governance.py check` (o `DOC-18` en los doctores) valida la
  política y las excepciones.
- El paso `security_md` ejecuta `security_md.py check` (o `DOC-21`): el `SECURITY.md` del
  repo existe, coincide con `.governance/security-surface.json`, no filtra datos y está revisado
  ([manual](MANUAL_security_md.md)). Sin manifiesto da `WARN` y no bloquea.
- El paso `sast` ejecuta [`sast_adapters.py`](../../../scripts/py/sast_adapters.py): delega el
  análisis OWASP en `semgrep`, `bandit`, `gosec`, `gitleaks` y `trivy config` si están instalados
  (sin ninguno, `SKIP`) y clasifica cada hallazgo por `owasp_2025`, `cwe` y `kind`
  (`vulnerability` bloquea en `enforce`; `hotspot` pide revisión). Las reglas de `semgrep` salen
  de `security.semgrep_config` en `env.json` (por defecto `p/owasp-top-ten`, que necesita red).
- Antes de una release: `python scripts/py/security_governance.py release-gate` evalúa
  `VERIFICATION_MATRIX.md` y sale con `1` si la decisión es `BLOQUEAR`.

## 4. Actions opcionales

```text
python scripts/py/ci_local.py actions status
python scripts/py/ci_local.py actions on    # copia las plantillas a .github/workflows/
python scripts/py/ci_local.py actions off   # quita solo las copiadas por aecb
```

- `audit_plugin_parity.py` falla si la plantilla de calidad ejecuta algo que no sea `ci_local.py`.
- Con `ci.private: true`, DOC-17 avisa si hay workflows: en un repo privado gastan minutos.

## 5. Dependencias de pago

- Las skills que usen una API de pago deben declarar `cost: paid` en su frontmatter
  (actualmente el catálogo no incluye skills de pago). `audit_plugin_parity.py` lo comprueba.
- Con `AECB_BUDGET` sin definir o `0` (`budget` en las capas de `aecb_config`), `aecb-sync`
  no las instala y `toggle_gemini_mcp.py --enable` se niega.
- `gemini_deep_ops.py` no usa la API de Gemini: análisis heurístico más el resumen del
  modelo local (`llm_run`) si está disponible.

## 6. Sin referencias a proyectos consumidores

El plugin no nombra a ningún proyecto, máquina ni usuario que lo use (RF-14, DOC-17).
`scripts/py/consumer_refs.py` busca en los ficheros versionados con dos capas:

1. **Patrones genéricos versionados** en el propio script, que funcionan en cualquier
   máquina y en CI: rutas absolutas de usuario (`C:\Users\<x>`, `/home/<x>/`,
   `/Users/<x>/`), UUIDs en `doc/` (IDs locales de sesión) y sufijos de dominio privados
   (`.lan`, `.home.arpa`, `.ts.net`, `duckdns`). Ignora los nombres de ejemplo (`user`,
   `you`…) y los ficheros bajo `tests/` o `fixtures/`.
2. **Términos concretos** (nombres de proyectos, hosts, rutas de tu máquina): no se
   versionan. Se declaran en `consumer_refs` de la capa de entorno
   (`~/.config/aecb/env.json` / `%APPDATA%\aecb\env.json`, override opcional `AECB_ENV_DIR`); un repo consumidor puede añadir los suyos en
   `.governance/aecb.json`, que es el único fichero excluido de la búsqueda.

```json
{ "consumer_refs": ["nombre-de-mi-proyecto", "mi-host"] }
```

Lo ejecutan `workspace_audit.py` (paso de auditoría de `ci_local.py`) y
`audit_plugin_parity.py` (solo en los árboles de los plugins). Sin términos declarados,
se aplican solo los patrones genéricos. Los checks propios de un consumidor (paridad de SDK, bloqueos de migraciones,
rutas de ingress) viven en su repo y se declaran en `checks` de
`.governance/docs-map.json`; `complete_task_pr.py` los ejecuta sin conocerlos.
