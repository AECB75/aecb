# Fase 1: Toma de requisitos e impacto

> **ID de Tarea**: `feat/aecb/devsecops-supply-chain-guardrails`
> **Fecha**: `2026-11-29` | **Autor/Rol**: `Antigravity / Arquitecto DevSecOps`
> **Estado**: `APROBADO (refinado con brechas IFCT122 M1–M5; revisado 2026-12-02, ver sección 9)`
> **Ubicación en el repo**: `doc/06-backlog/plans/REQ_aecb_devsecops_supply_chain_guardrails.md`

---

## 0. Estado actual

| Pieza | Dónde | Hoy | Brecha detectada (IFCT122 M1–M5 + Auditoría) |
| :--- | :--- | :--- | :--- |
| Safety gate `PreToolUse` | `scripts/py/hook_safety.py`, `hooks.json`, `claude/hooks/hooks.json` | Bloquea 5 `DANGEROUS_PATTERNS` (`rm -rf /`, `mkfs`, `DROP DATABASE`, `/dev/sd*`, `dd`) y ramas inválidas (`validate_branch`). Fail-open ante errores. | No bloquea `curl\|bash`, `iwr\|iex`, `--no-verify`, `--insecure`/`-k`, `GIT_HOOKS_BYPASS=1`, `--extra-index-url` HTTP ni instalaciones sin pinning; carece de log estructurado M4 y de guardia sobre manifiestos/workflows/MCP (`hook_manifest_guard.py`). |
| Auditor estático SAST/config | `scripts/py/security_audit.py`, `scripts/py/sonar_audit.py` | 4 regex de secretos, 2 regex de inyección shell y AgentShield básico (`mcp_config.json`). `sonar_audit` solo analiza `.py`. | Ciego a `.java`, `.xml`, `.properties`, `.go`, `.html`, `Dockerfile`, `.sql`, `.tf`, `.mcp.json`/`.claude/` y secretos en `.md`/evidencias; sin distinción `Vulnerability` vs `Security Hotspot` (M3); sin cobertura OWASP 2025 (`A01`–`A10`), PII en logs/DTO ni *fail-open* (`A10`). |
| CI local ($0) y Workflows | `scripts/py/ci_local.py`, `templates/github-actions/ci-quality-gate.yml` | Ejecuta 8 pasos locales; si falta una herramienta externa emite `SKIP` y sale `0`. `ci-quality-gate.yml` usa `@v4`/`@v5` sin SHA y `pip/npm install` sin pin. | Viola la regla M1 (1.6.5) y M5 de *fail-closed* ante controles obligatorios no ejecutados (`Pendiente`); no ejecuta gate de cadena de suministro ni resuelve scripts desde `<PLUGIN>` en repos consumidores; las plantillas propias no fijan SHA. |
| Git hooks locales | `scripts/py/hooks/pre-commit`, `pre-push`, `scripts/sh/hooks/pre-commit` | `pre-commit` solo ejecuta `markdownlint` en `.md` y sugiere `--no-verify` o `GIT_HOOKS_BYPASS=1`. | No escanea secretos staged ni cambios sin pinning en manifiestos/workflows antes del commit e incita al bypass rutinario. |
| Config y Doctor | `scripts/py/aecb_config.py`, `doctor_core.py`, `aecb_doctor.py`, `doctor_claude.py` | Capas `AECB_*` / `.governance/aecb.json` / `env.json` (`DOC-01..17`). Sin contrato de seguridad por política. | `PROJECT_KEYS` rechazaría claves nuevas; falta esquema `.governance/aecb-security.json` y check de diagnóstico paritario `DOC-18`. |
| Agentes y skills de seguridad | `skills/security-review/`, `skills/security-scan/`, `agents/security-reviewer.md` | Orientados a Node/TS/Supabase y OWASP clásico; ejemplos con Actions sin SHA en `cloud-infrastructure-security.md`; 14 skills y 12 agentes en `CORE_PROFILE`. | Sin taxonomía OWASP Top 10:2025 (`A01`–`A10`), DAST básico/API (M3), privacidad/RGPD en flujos y logs (M4), supply chain (M1) ni verificación por riesgo y puerta de release (M5). |
| Gobernanza documental | `doc/00-governance/`, `.governance/docs-map.json`, `scripts/py/docs_map.py` | Tiene `references/` y `templates/`, más `doc/06-backlog/`. | Falta `paths.security_governance` (`doc/00-governance/security/`), backlog técnico de vulnerabilidades (fichas M3), matriz de verificación (M5), excepciones (M1) y evidencias sanitizadas. |

## 1. Contexto y objetivos

- **Problema**: El plugin protege frente a comandos destructivos puntuales y fugas básicas de secretos, pero presenta brechas críticas frente a los 5 módulos de referencia **IFCT122 (Desarrollo seguro de aplicaciones)** y **OWASP Top 10:2025**: ejecución y cambios sin pinning en cadena de suministro, ausencia de Política como Código (*Policy-as-Code*), *fail-open* cuando faltan herramientas en `ci_local.py`, falta de detección SAST/RGPD/logging estructurado, ausencia de puerta de verificación y decisión de release (M5), y deriva en plantillas propias de CI.
- **Objetivo**: Incorporar un **harness DevSecOps *policy-driven*** multi-harness (`aecb` y `claude`) con presupuesto de contexto propio, guardarailes `PreToolUse` + Git `pre-commit` (`< 200ms`), auditoría automatizada SAST/SCA/Supply Chain `$0` con modo *fail-closed*, trazabilidad de evidencias sanitizadas y matriz de verificación/decisión de salida M5 bajo `doc/00-governance/security/`.
- **Alcance**:
  - Propuesta combinada **A + C** (Core DevSecOps + Supply Chain Gate + *Policy-as-Code* en `.governance/aecb-security.json`).
  - Implementación agnóstica en `aecb` y espejo completo en `claude` (`sync_harness.py`, `audit_plugin_parity.py`, `DOC-18`), además de *dogfooding* sobre las propias plantillas y repositorios del plugin.
  - Despliegue progresivo en repositorios consumidores (`warn` -> `enforce`) por perfil de stack (`python`, `angular`, `java-spring`, `go`, `network-infra`, `generic`).
  - Nueva carpeta estándar `doc/00-governance/security/` registrada en `.governance/docs-map.json` v2 y en `V2_DEFAULTS`.
- **Fuera de alcance**:
  - Servicios SaaS de pago, escáneres comerciales o runners cloud obligatorios (se mantiene presupuesto `$0` por defecto con `AECB_BUDGET=0`).
  - Toma de requisitos de modelos locales en `aecb` (tarea independiente en el backlog).
  - Endurecimiento específico de aplicaciones concretas en repositorios consumidores (se ejecutará posteriormente aplicando este estándar por repositorio).

## 2. Requisitos funcionales

- **RF-01 · Guardarailes preventivos en tiempo real (`PreToolUse` y Git `pre-commit`, stdlib, `< 200ms`)**:
  - Ampliar `scripts/py/hook_safety.py` para interceptar ejecución remota sin verificar (`curl|bash`, `wget|sh`, `iwr|iex`, sustitución `<(curl...)`), desactivación de TLS/controles (`--no-verify`, `curl`/`wget` con `--insecure`/`-k`/`--no-check-certificate`, `NODE_TLS_REJECT_UNAUTHORIZED=0`, `GIT_HOOKS_BYPASS=1`). `-k` solo cuenta en el contexto de `curl`/`wget`: `pytest -k`, `sort -k` o `ssh-keygen -k` no se bloquean. `--no-verify` pide confirmación (`ask`) en modo `warn` y se deniega en `enforce`, repositorios/índices inseguros (`--index-url`/`--extra-index-url` HTTP o fuera de *allowlist*) e instalaciones sin pinning cuando `.governance/aecb-security.json` lo exija.
  - Incorporar `scripts/py/hook_manifest_guard.py` como guarda **importada por el despachador único `PreToolUse` de #141** (un solo proceso Python por llamada; no se registra como hook propio) sobre `write_file`/`edit_file` y `Write|Edit|MultiEdit`, actuando solo sobre manifiestos (`package.json`, `requirements*.txt`, `pyproject.toml`, `pom.xml`, `go.mod`), contenedores (`Dockerfile*`, `docker-compose*.yml`), workflows (`.github/workflows/*`), ficheros `.env*` y configuraciones MCP/agente (`.mcp.json`, `.vscode/mcp.json`, `.cursor/mcp.json`, `.claude/settings*.json`, `mcp_config.json`) para alertar o bloquear tags `:latest`, GitHub Actions sin SHA de 40 caracteres, scripts de ciclo de vida sin restricción o overrides peligrosos (`ANTHROPIC_BASE_URL`, secretos en claro).
  - Reforzar `scripts/py/hooks/pre-commit` y `scripts/sh/hooks/pre-commit` con escaneo rápido en staged de secretos y líneas sin pinning (`:latest`/Actions sin SHA), eliminando mensajes que recomienden el bypass rutinario y auditando cualquier bypass de emergencia.
  - Emitir eventos de decisión `security-event` (mapeo a IFCT122 M4 solo en la documentación) (`timestamp` UTC ISO-8601, `event_id`, `event_type`, `source`, `actor_type`, `actor_id`, `action`, `resource_type`, `resource_id`, `result`, `correlation_id`) en almacenamiento local rotado y acotado (*DoS-safe*, sin secretos, PII ni saltos CRLF), reutilizando el lock entre procesos y la escritura atómica de `file_lock.py` (#142).
  - Las regex son defensa en profundidad (se evaden con `base64 -d | sh`); la documentación no las presenta como control suficiente.

- **RF-02 · Auditoría de Cadena de Suministro y Procedencia (`scripts/py/supply_chain_audit.py`)**:
  - Nuevo paso `supply_chain` en `scripts/py/ci_local.py` (ejecutable también desde `<PLUGIN>` sobre repos consumidores resolviendo rutas de script dualmente), gobernado por `.governance/aecb-security.json` (`mode: off|warn|enforce`).
  - Verificar presencia y coherencia de lockfiles por stack (`package-lock.json`, `pnpm-lock.yaml`, `uv.lock`, `poetry.lock`, `go.sum`, propiedades/dependencias fijadas en `pom.xml`) y señales de *typosquatting*, *dependency confusion* (`.npmrc`, `pip.conf`, registros no declarados) o scripts `install`/`postinstall` activos sin justificación.
  - Ejecutar SCA local gratuito según stack detectado (`pip-audit`, `npm audit --audit-level=high`, `govulncheck`, `trivy fs`, `mvn dependency:tree`/OWASP si aplica) considerando alcance real y reglas de aplicabilidad/VEX de la política; si una herramienta declarada en `required_tools` no está instalada y `fail_closed_on_missing=true`, el paso **falla** (`FAIL` / estado `Pendiente`, nunca `SKIP` verde — IFCT122 M1 1.6.5). Cada herramienta tiene timeout propio; si no hay red o vence el timeout, el resultado es `degraded` (ni `PASS` ni `FAIL`).
  - Auditar `.github/workflows/*` (pinning por SHA completo en `uses:`, `permissions:` mínimos explícitos, detección de inyección `${{ github.event.* }}` directo en `run:`), contenedores (`Dockerfile`/`docker-compose*.yml` sin `:latest` ni `USER root` sin justificación) y manifiestos MCP.
  - Soportar generación/verificación opcional de SBOM (CycloneDX/SPDX), diferenciando comprobación de *hash* (integridad frente a referencia confiable) frente a *firma digital* (autenticidad), dejando hash SHA-256 del reporte como evidencia sanitizada en `doc/00-governance/security/evidences/`.
  - **Dogfooding en `aecb`**: actualizar `templates/github-actions/ci-quality-gate.yml` (y validar `project-auto-sync.yml`) para fijar todas las Actions por SHA completo, fijar herramientas instaladas y cumplir `audit_plugin_parity.py`.

- **RF-03 · SAST delegado en herramientas existentes y auditoría propia del arnés (`scripts/py/security_audit.py`)**:
  - **Sin SAST ad-hoc**: el plugin no reimplementa OWASP Top 10:2025 con regex. El análisis genérico multi-stack se **delega** en adaptadores opcionales de herramientas OSS gratuitas ya existentes (`semgrep`, `bandit`, `gosec`, `gitleaks`, `trivy config`) y en `sonar_audit.py`, invocados desde `ci_local.py` bajo el mismo contrato *fail-closed* configurable. El adaptador normaliza su salida a hallazgos tipados (`owasp_2025`, `cwe`, `severity`, `kind: vulnerability|hotspot`) usando los metadatos que la propia herramienta publica.
  - `security_audit.py` amplía solo lo propio del arnés: hooks (`hooks.json`), configuración MCP/agente (`.mcp.json`, `.vscode/mcp.json`, `.cursor/mcp.json`, `.claude/settings*.json`), secretos en `evidences/`, CRLF y PII en logs del propio plugin.

- **RF-04 · Harness *Policy-as-Code*, Diagnóstico (`DOC-18`), Skills y Agentes**:
  - **Regla de confianza ("solo endurecer", misma causa raíz que #141)**: el repo consumidor solo puede **endurecer** la política (subir `mode`, activar `fail_closed_on_missing`, añadir `required_tools`, quitar registros permitidos). Relajarla (`off`/`warn` por debajo del valor del entorno, `fail_closed_on_missing=false`, añadir registros) solo se permite desde `env.json` o variables `AECB_*`; si el repo intenta relajar, se ignora y `DOC-18` avisa.
  - Definir esquema versionado `.governance/aecb-security.json` (`schema_version: 1`) por repositorio: `mode` (`off|warn|enforce`), `fail_closed_on_missing`, `required_tools`, `allowed_registries`, `severity_gate` (con soporte de contexto/alcanzabilidad, nunca CVSS ciego — M3), `logging_retention_days`, `pii_redaction` y ruta a `EXCEPTIONS.md` / `VERIFICATION_MATRIX.md`.
  - Crear nuevo check de diagnóstico **`DOC-18`** ("Política y gobernanza de seguridad") en `doctor_core.py`, `aecb_doctor.py` y `doctor_claude.py` con paridad 1:1 verificada por tests, y habilitar clave opcional `"security"` en `aecb_config.py` si un repo declara ajustes auxiliares en `.governance/aecb.json`.
  - Actualizar `skills/security-review/SKILL.md`, `skills/security-scan/SKILL.md`, `skills/security-review/cloud-infrastructure-security.md` y `agents/security-reviewer.md` a OWASP Top 10:2025, API Security (`BOLA`/`BFLA`, filtrado de listas, DTO mínimo), DAST ligero (headers CSP/HSTS/XCTO/XFO/Referrer-Policy, cookies, 401 vs 403), privacidad RGPD (inventario, *shadow data*, copias temporales, anonimización/seudonimización, restauración de backups) y *fail-secure* (M2 A10).
  - Crear skills lazy `skills/supply-chain-security/` y `skills/devsecops-verification/` (M5) más el agente read-only `agents/supply-chain-auditor.md` (con `"auditor"` protegido en `READ_ONLY_AGENT_REGEX` de `workspace_audit.py`), registrándolos en `CORE_PROFILE` (`generic`) de `scripts/sh/aecb-sync.sh` y `scripts/ps1/aecb-sync.ps1`, manteniendo `rules/AGENTS.md <= 12 KB` y tokens *eager* `< 3000`.

- **RF-05 · Gobernanza documental, Excepciones y Matriz de Verificación/Release (IFCT122 M1, M3, M4, M5)**:
  - Registrar `paths.security_governance: "doc/00-governance/security"` en `.governance/docs-map.json` v2 y en `V2_DEFAULTS` (`docs_map.py`).
  - Provisionar plantillas (espejadas en `claude`) e inicializar en `aecb` (*dogfooding*) la estructura `doc/00-governance/security/`:
    - `README.md`: alcance, roles/RACI (Desarrollo, Plataforma/Operaciones, Seguridad, Responsable funcional/datos — M4 4.8.11) y política de retención/evidencias.
    - `SECURITY_BACKLOG.md`: fichas de vulnerabilidad M3 (`id`, `fecha`, `componente/archivo`, `hallazgo`, `owasp_2025`, `cwe`, `riesgo_real`, `prioridad`, `causa`, `corrección`, `evidencia`, `estado`: `Identificado|En análisis|Confirmado|En corrección|Mitigado|Corregido|Verificado`).
    - `VERIFICATION_MATRIX.md` (IFCT122 M5): vinculación al **triplete candidato** (`git_commit`, `artifact`, `policy_sha256`), controles obligatorios y opcionales con **4 estados** (`Cumple` | `Incumple` | `Pendiente` | `No aplicable`), exigencia de pruebas **positivas + negativas**, regresión post-corrección, verificación de destinos secundarios/backups (M5 T4) y colector/alertado (M5 T5), y tabla de **Decisión de salida** (`APROBAR` | `APROBAR CON CONDICIONES` | `BLOQUEAR`) sin promedio de controles obligatorios, además de regla de **rollback seguro** (M5 T3: no revertir a versión vulnerable sin contención).
    - `EXCEPTIONS.md`: tabla estructurada con campos obligatorios (`id`, `control_or_cve`, `justification`, `risk`, `compensating_control`, `owner`, `approver`, `review_date`, `expiry_date`, `remediation_plan`); `supply_chain_audit.py` valida expiración, presencia de `compensating_control` y separación de funciones (`owner != approver` en `enforce`).
    - `evidences/`: `README.md` con regla de sanitización obligatoria (prohibido guardar secretos, cookies, tokens ni PII real — M3 5.4.7 / M5 4.3).

## 3. Requisitos no funcionales

- **Rendimiento**: Hooks `PreToolUse` (`hook_safety.py`, `hook_manifest_guard.py`) y `pre-commit` en `< 200ms` p95 (timeout máximo `5s`) usando exclusivamente Python stdlib. Herramientas pesadas (SCA/SAST/SBOM/DAST) corren en `ci_local.py` / `pre-push`.
- **Seguridad y Robustez (*Fail-Secure*)**: *Fail-closed* configurable cuando falten controles obligatorios (`Pendiente` bloquea `enforce`); Cero secretos, PII o referencias a repositorios consumidores en logs ni en el código/plantillas de `aecb`; validación estricta de rutas (prevención de *path traversal*) y redacción de entradas de log (prevención de CRLF).
- **Coste**: `0 $` por defecto (`AECB_BUDGET=0`); únicamente stdlib y herramientas OSS locales gratuitas.
- **Presupuesto de contexto**: Skills lazy (`description <= 140c`), agente read-only (`description <= 120c`, `model: flash|inherit`), `rules/AGENTS.md <= 12 KB` y presupuesto *eager* total `< 3000` tokens verificado por `workspace_audit.py`.

## 4. Impacto y retrocompatibilidad

- **Contratos afectados**: `hooks.json`, `claude/hooks/hooks.json`, `scripts/py/ci_local.py`, `scripts/py/hook_safety.py`, `scripts/py/security_audit.py`, `scripts/py/workspace_audit.py`, `scripts/py/docs_map.py`, `scripts/py/aecb_config.py`, `scripts/py/doctor_core.py`, `scripts/py/aecb_doctor.py`, `claude/scripts/py/doctor_claude.py`, `scripts/py/sync_harness.py`, `scripts/py/hooks/pre-commit`, `scripts/sh/hooks/pre-commit`, `scripts/sh/aecb-sync.sh`, `scripts/ps1/aecb-sync.ps1`, `.governance/docs-map.json`, `templates/github-actions/ci-quality-gate.yml`.
- **¿Rompe algo?**: `NO` en repositorios consumidores existentes si no tienen `.governance/aecb-security.json`, ya que inician con `"mode": "warn"` y `"fail_closed_on_missing": false` por defecto hasta su adopción gradual. En `aecb` propio se sincronizan todos los espejos antes de cerrar.
- **Rollback**: Fijar `security.mode = "off"` en `env.json` (o `AECB_SECURITY_MODE=off`) o desactivar el paso `supply_chain` (`< 1 min`). El repo consumidor no puede relajar la política (regla "solo endurecer"). En caso de corrección de seguridad en `fix/*`, aplicar contención temporal documentada antes de revertir si el commit previo reabre exposición (IFCT122 M5).

## 5. Criterios de aceptación

- [ ] **CA-01**: Dado `curl ... | bash`, `iwr ... | iex`, `curl -k`/`--insecure`, `GIT_HOOKS_BYPASS=1` o `pip install --index-url http://...`, cuando se invoca el despachador `PreToolUse` (`--format agy` y `--format claude`), entonces devuelve `deny` (`git commit --no-verify`: `ask` en `warn`, `deny` en `enforce`) y registra un `security-event` JSONL sin secretos, PII ni CRLF, con rotación acotada bajo lock. `pytest -k`, `sort -k` y `ssh-keygen -k` **no** se bloquean (tests negativos).
- [ ] **CA-02**: Dado un cambio en `Dockerfile`, `docker-compose.yml`, `.github/workflows/*.yml`, `package.json` o `.mcp.json` con `:latest`, Action sin SHA de 40 caracteres o URL de override peligrosa, cuando se invoca `hook_manifest_guard.py`, entonces advierte o bloquea según `.governance/aecb-security.json` y `templates/github-actions/ci-quality-gate.yml` cumple pinning por SHA completo.
- [ ] **CA-03**: Dado un proyecto en `"mode": "enforce"` con `"fail_closed_on_missing": true` donde falta una herramienta declarada en `required_tools`, cuando se ejecuta `supply_chain_audit.py` o `ci_local.py run`, entonces el gate falla (`exit != 0`, nunca `SKIP` verde). Sin red o con timeout de una herramienta, el resultado es `degraded`, nunca un falso `PASS`.
- [ ] **CA-04**: Dado `doc/00-governance/security/EXCEPTIONS.md` con una excepción caducada, sin `compensating_control` o con `owner == approver` en `enforce`, cuando se ejecuta `supply_chain_audit.py`, entonces falla con detalle accionable.
- [ ] **CA-05**: Dado un repo con `semgrep`/`bandit`/`gosec`/`gitleaks` instalados, cuando corre el paso SAST de `ci_local.py`, entonces delega en ellos y normaliza los hallazgos con `owasp_2025`, `cwe` y `kind` (`vulnerability|hotspot`); sin ellas, `SKIP` o `FAIL` según `required_tools`/`fail_closed_on_missing`. `security_audit.py` detecta por sí mismo solo lo propio del arnés: secretos en `evidences/`, overrides peligrosos en `.mcp.json`/`.claude/settings*.json`, CRLF y PII en logs del plugin.
- [ ] **CA-06**: Dado un `VERIFICATION_MATRIX.md` (puerta `release-gate`) con cambio de `git_commit` o `policy_sha256` o con un control obligatorio en estado `Incumple` o `Pendiente`, cuando se evalúa la puerta de release M5, entonces invalida evidencias obsoletas y exige decisión `BLOQUEAR` (impidiendo `APROBAR` y exigiendo prueba positiva+negativa y rollback seguro).
- [ ] **CA-07**: Dado `git commit` con un secreto simulado o tag `:latest` staged, el hook `pre-commit` lo rechaza antes del commit; y `aecb_doctor.py` / `doctor_claude.py` validan `DOC-18` con paridad 1:1.
- [ ] **CA-08**: Dado el repositorio `aecb`, cuando se ejecuta `ci_local.py run` y los tests nuevos de `scripts/py/tests/`, entonces los checks nuevos y de paridad (`mirror`, `parity`, `workspace_audit`, `security`, `supply_chain`, `templates`) pasan en verde (`< 3000` tokens *eager*, `rules/AGENTS.md <= 12 KB` y `0` referencias a repositorios consumidores).

## 6. Paridad antigravity ↔ claude

Todos los scripts Python (`hook_safety.py`, `hook_manifest_guard.py`, `supply_chain_audit.py`, `security_audit.py`, `security_policy.py`), el check `DOC-18` (`doctor_core.py`, `aecb_doctor.py`, `doctor_claude.py`), plantillas de seguridad (`doc/00-governance/security/`), skills (`supply-chain-security`, `devsecops-verification`, `security-review`, `security-scan`) y el agente `supply-chain-auditor.md` se mantienen en `aecb` como fuente única y se espejan en `claude` mediante `sync_harness.py` y `CORE_PROFILE` (`aecb-sync.sh`/`aecb-sync.ps1`), verificando cobertura idéntica de hooks y CLI con `audit_plugin_parity.py`.

## 7. Preguntas abiertas

- **P-01**: ¿Se crea el agente aislado `supply-chain-auditor.md` o se amplía `security-reviewer.md`? **Resolución**: crear `supply-chain-auditor.md` (*read-only*, `model: flash`, descripción `<= 120c`) especializado en A03/A08/CI/SBOM/procedencia y actualizar `security-reviewer.md` a OWASP 2025 + M3/M4/M5, midiendo en `workspace_audit.py` que los tokens *eager* totales no superen `3000`.
- **P-02**: ¿Qué modo inicial aplica a repositorios consumidores sin `.governance/aecb-security.json`? **Resolución**: `"mode": "warn"` y `"fail_closed_on_missing": false` por defecto, con transición explícita por repo a `"enforce"` y `"fail_closed_on_missing": true` en controles obligatorios (lockfiles + Actions SHA + secretos + excepciones).
- **P-03**: ¿Debe existir un archivo separado `.governance/aecb-security.json` o integrarse en `.governance/aecb.json`? **Resolución**: archivo dedicado `.governance/aecb-security.json` (Policy-as-Code independiente, sin ensuciar `aecb.json`, validado por `DOC-18`) más soporte opcional de clave `"security"` en `PROJECT_KEYS` de `aecb_config.py`.

## 8. Referencias

- Especialidad IFCT122 — *Desarrollo seguro de aplicaciones* (Módulos 1 a 5: SSDLC/DevSecOps/Supply Chain, OWASP Top 10:2025, SAST/SCA/DAST, Privacidad/Secretos/Logging/Alertado y Verificación por riesgo/Release Gate).
- OWASP Top 10:2025 (`A01`–`A10`), OWASP API Security Top 10:2023, OWASP ASVS 5.0, NIST SP 800-218 (SSDF), NIST SP 800-161, NIST SP 800-92.
- Guía interna de seguridad de agentes: `doc/00-governance/references/the-security-guide.md`.
- ADRs de arquitectura del plugin: `doc/02-adr/ADR_aecb_0001_two_tier_global_plugin_and_project_scaffolding.md`, `doc/02-adr/ADR_aecb_0004_stack_profiles_declared_by_consumer_repo.md`.
- Issue de seguimiento: `#139` (`https://github.com/AECB75/aecb/issues/139`).

## 9. Revisión 2026-12-02 (aprobada)

Ajustes aprobados tras la revisión del plan en la issue #139:

| Ajuste | Decisión |
| :--- | :--- |
| SAST OWASP ad-hoc (CA-05) | Se delega en `semgrep`/`bandit`/`gosec`/`gitleaks`/`trivy` y `sonar_audit.py`. `security_audit.py` cubre solo lo propio del arnés. |
| Política en el repo consumidor | Regla "solo endurecer": relajar solo desde `env.json`/`AECB_*` (misma regla que #141). |
| Agnosticismo | Claves, eventos y mensajes neutros (`security-event`, `release-gate`); el mapeo a IFCT122/OWASP queda en la documentación. |
| `-k` | Solo en el contexto de `curl`/`wget`. Tests negativos: `pytest -k`, `sort -k`, `ssh-keygen -k`. |
| `--no-verify` | `ask` en `warn`, `deny` en `enforce`. |
| Rendimiento | Las guardas nuevas se importan en el despachador único `PreToolUse` de #141 (un proceso por llamada). |
| Log JSONL | Reutiliza el lock y la escritura atómica de `file_lock.py` (#142). |
| SCA en red | Timeout por herramienta y resultado `degraded` sin red. |

**Entrega en 3 PRs** (CA-08 aplica a los tres):

1. Guardarraíles en tiempo real: CA-01 y CA-02 sobre el despachador único de #141 (se integra después de #141).
2. Política, cadena de suministro y excepciones: CA-03, CA-04 y CA-07.
3. Matriz de verificación y SAST delegado: CA-05 y CA-06.

Orden real: los PR 2 y 3 no tocan los hooks y pueden ir antes; el PR 1 se rebasa sobre el PR de guardas de #141.
