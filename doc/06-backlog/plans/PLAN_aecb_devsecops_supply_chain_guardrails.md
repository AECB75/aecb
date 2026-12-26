# Fase 2: Plan de acción, diseño y TDD

> **ID de Tarea**: `feat/aecb/devsecops-supply-chain-guardrails`
> **Fecha**: `2026-11-29` | **Autor/Rol**: `Antigravity / Arquitecto DevSecOps`
> **Estado**: `LISTO PARA EJECUCIÓN (revisado 2026-12-02: ver sección 10)`
> **Ubicación en el repo**: `doc/06-backlog/plans/PLAN_aecb_devsecops_supply_chain_guardrails.md` (requisitos en `doc/06-backlog/plans/REQ_aecb_devsecops_supply_chain_guardrails.md`)

---

## 0. Estado actual

- **Piezas reutilizables existentes**:
  - Configuración por capas y catálogo Doctor (`scripts/py/aecb_config.py`, `scripts/py/doctor_core.py`, `scripts/py/aecb_doctor.py`, `claude/scripts/py/doctor_claude.py`).
  - Hooks multi-harness y parser de rutas (`hooks.json`, `claude/hooks/hooks.json`, `scripts/py/hook_safety.py`, `scripts/py/hook_post_write.py` con `extract_path`, `scripts/py/validate_branch.py`).
  - Auditorías e higiene CI (`scripts/py/ci_local.py`, `scripts/py/security_audit.py`, `scripts/py/sonar_audit.py`, `scripts/py/workspace_audit.py`, `scripts/py/consumer_refs.py`).
  - Espejo, paridad y mapa documental (`scripts/py/sync_harness.py`, `scripts/py/audit_plugin_parity.py`, `scripts/py/docs_map.py`, `scripts/sh/aecb-sync.sh`, `scripts/ps1/aecb-sync.ps1`).
  - Skills base existentes (`security-review`, `security-scan`, `mcp-dependency-review`, `safety-guard`, `production-audit`, `gateguard`, `error-handling`, `springboot-security`) y agente `agents/security-reviewer.md`.
- **Qué falta y estado observado en la rama**:
  - No existe `scripts/py/security_policy.py` (esquema `.governance/aecb-security.json`, logger estructurado M4 con rotación acotada y validadores de `EXCEPTIONS.md` / `VERIFICATION_MATRIX.md`), ni `scripts/py/hook_manifest_guard.py`, ni `scripts/py/supply_chain_audit.py`.
  - `ci_local.py` marca herramientas ausentes como `SKIP` (viola M1 1.6.5 *fail-closed* y M5 `Pendiente`) y solo busca scripts dentro del propio `repo_root/scripts/py/`, lo que impide invocar el gate en repositorios consumidores sin copiar scripts.
  - `templates/github-actions/ci-quality-gate.yml` usa `actions/checkout@v4`, `actions/setup-node@v4`, `actions/setup-python@v5` sin SHA y `npm install -g markdownlint-cli` / `pip install pytest` sin pin.
  - En la línea base actual (`ci_local.py run`), `security` y `workspace_audit` pasan, `markdownlint` marca `SKIP`, `mirror`/`parity` reportan deriva previa de `scripts/py/aecb_config.py` respecto a `claude/`, y `sonar` marca 7 avisos `MINOR S1192` preexistentes en `aecb_notify.py`, `aecb_ui.py` y `optimize_catalog_tokens.py`.

## 1. Contexto y objetivos

- **Problema**: Las protecciones actuales son reactivas y parciales (5 patrones de shell, 4 regex de secretos, 2 de inyección, sin control de cadena de suministro ni Política como Código), no cubren las 10 categorías **OWASP Top 10:2025**, permiten falsos verdes por omisión de herramientas (*fail-open*) y carecen de un circuito verificable de evidencias y decisión de release conforme a **IFCT122 Módulos 1 a 5**.
- **Objetivo**: Implementar un harness DevSecOps *policy-driven* de coste `$0` en `aecb` y `claude` que combine prevención en tiempo real (`< 200ms`), auditoría automatizada multi-stack SAST/SCA/Supply Chain con soporte *fail-closed*, diagnóstico `DOC-18` y gobernanza trazable en `doc/00-governance/security/`.
- **Alcance**:
  - Módulos Python compartidos (espejados 1:1 en `claude`): `security_policy.py`, `hook_manifest_guard.py`, `supply_chain_audit.py` y mejoras a `hook_safety.py`, `security_audit.py`, `ci_local.py`, `docs_map.py`, `aecb_config.py`, `doctor_core.py`, `workspace_audit.py`.
  - Hooks `PreToolUse` (`hooks.json`, `claude/hooks/hooks.json`) y Git `pre-commit` (`scripts/py/hooks/pre-commit`, `scripts/sh/hooks/pre-commit`).
  - Gobernanza inicializada y plantillas para `doc/00-governance/security/` (`README.md`, `SECURITY_BACKLOG.md`, `VERIFICATION_MATRIX.md`, `EXCEPTIONS.md`, `evidences/README.md`).
  - Actualización de `skills/security-review/`, `skills/security-scan/`, `agents/security-reviewer.md`, creación de `skills/supply-chain-security/`, `skills/devsecops-verification/`, `agents/supply-chain-auditor.md`, registro en `CORE_PROFILE` y *dogfooding* en `templates/github-actions/ci-quality-gate.yml`.
- **Fuera de alcance**:
  - Escáneres comerciales o SaaS de pago (`AECB_BUDGET=0`).
  - Toma de requisitos de modelos locales en `aecb`.
  - Remediación específica de repositorios consumidores concretos (se ejecutará posteriormente aplicando este estándar).

## 2. Diseño

### 2.1. Arquitectura general

```mermaid
flowchart LR
    Policy["Política (.governance/aecb-security.json)"] --> Core["security_policy.py (Esquema, Excepciones, Matriz M5, Log M4)"]
    Core --> PreCmd["hook_safety.py (PreToolUse Shell)"]
    Core --> PreFile["hook_manifest_guard.py (PreToolUse Manifiestos/MCP)"]
    PreCmd --> AuditLog["Log JSONL Rotado (.git/aecb-security/events.jsonl)"]
    PreFile --> AuditLog
    GitStage["git pre-commit (Staged Diff)"] --> FastScan["security_audit.py (Secretos/Pins/OWASP 2025)"]
    Policy --> CILocal["ci_local.py (Dual Plugin/Repo Resolver)"]
    CILocal --> FastScan
    CILocal --> SupplyGate["supply_chain_audit.py (Lockfiles, SCA, CI SHA, SBOM, M5)"]
    SupplyGate --> GovDir["doc/00-governance/security/ (Matrix, Exceptions, Evidences)"]
    Core --> Doctor18["DOC-18 (doctor_core / aecb_doctor / doctor_claude)"]
```

### 2.2. Patrones, tipado, inmutabilidad y calidad SonarQube A

- **Inmutabilidad y tipado estricto**: Modelos `@dataclass(frozen=True)` con `Tuple[...]` / `frozenset` para políticas (`SecurityPolicy`), eventos (`SecurityEvent`), hallazgos (`SecurityFinding`), excepciones (`ExceptionEntry`) y controles de matriz M5 (`VerificationControl`). Cero estructuras dinámicas sin validar ni diccionarios abiertos como contrato público.
- **Límites de complejidad y mantenibilidad (`sonar_audit.py`)**: Todo módulo Python `<= 400` líneas (extrayendo catálogo de reglas a `security_rules_catalog.py` si `security_audit.py` se acerca al umbral), complejidad ciclomática `<= 15` (`S3776`), máximo `7` parámetros (`S107`), constantes con nombre para evitar literales repetidos (`S1192`) y captura explícita de excepciones sin bloques vacíos (`S108`).
- **Seguridad *Fail-Secure* (IFCT122 M1 1.6.5 + M2 A10)**: Las rutas locales se normalizan y verifican con `Path.resolve().is_relative_to(repo_root)` (*path traversal*); las entradas al log M4 eliminan `\r`, `\n`, `\x00` (*CRLF/log injection*) y redactan secretos/tokens/PII; si el archivo de política JSON está corrupto en modo `enforce`, los gates de CI fallan explícitamente.

### 2.3. Contrato *Policy-as-Code* (`.governance/aecb-security.json`)

```json
{
  "schema_version": 1,
  "mode": "warn",
  "fail_closed_on_missing": false,
  "require_pinned_installs": false,
  "required_tools": {
    "python": ["pip-audit"],
    "node": ["npm"],
    "go": ["govulncheck"]
  },
  "allowed_registries": [
    "https://pypi.org/simple",
    "https://registry.npmjs.org",
    "https://repo.maven.apache.org"
  ],
  "severity_gate": {
    "block_on": ["CRITICAL", "HIGH"],
    "require_vex_or_reachability_for_waiver": true
  },
  "logging": {
    "audit_dir": ".git/aecb-security",
    "max_bytes": 2097152,
    "max_files": 3,
    "retention_days": 30
  },
  "governance": {
    "security_dir": "doc/00-governance/security",
    "exceptions_file": "doc/00-governance/security/EXCEPTIONS.md",
    "verification_matrix": "doc/00-governance/security/VERIFICATION_MATRIX.md",
    "require_separation_of_duties": true
  }
}
```

- **Regla "solo endurecer" (misma que #141, `ENV_ONLY_KEYS`)**: la política efectiva es la fusión de la del entorno (`env.json` clave `security`, o `AECB_SECURITY_MODE`) y la del repo, quedándose siempre con el valor **más estricto**: `mode` = máximo de `off < warn < enforce`; `fail_closed_on_missing` = OR; `require_pinned_installs` = OR; `required_tools` = unión; `allowed_registries` = intersección si ambas capas lo declaran; `severity_gate.block_on` = unión. Si el repo intenta relajar, se ignora ese valor y `DOC-18` avisa.
- **Retrocompatibilidad**: Si no existe `.governance/aecb-security.json`, `security_policy.load_policy(repo_root)` devuelve una instancia por defecto con `mode="warn"` y `fail_closed_on_missing=False`.
- **`aecb_config.py`**: Se añade `"security"` a `PROJECT_KEYS` por si algún proyecto declara metadatos auxiliares en `.governance/aecb.json`, manteniendo `.governance/aecb-security.json` como contrato principal para evitar sobrecargar `DOC-17`.
- **Nuevo check `DOC-18` ("Política y gobernanza de seguridad")**: Registrado en `DOC_CATALOG` de `scripts/py/doctor_core.py` e implementado simétricamente en `scripts/py/aecb_doctor.py` y `claude/scripts/py/doctor_claude.py`. Valida: JSON válido (`schema_version == 1`), existencia de `doc/00-governance/security/` si está declarada en `.governance/docs-map.json`, ausencia de excepciones caducadas y validez del triplete en `VERIFICATION_MATRIX.md` (`SKIP` limpio si el repo aún no adopta `.governance/aecb-security.json`, `FAIL`/`WARN` según `mode`).

### 2.4. Módulos y responsabilidades técnicas

1. **`scripts/py/security_policy.py` (Nuevo, `<= 350` líneas)**:
   - Carga y validación estricta de `.governance/aecb-security.json`.
   - **`emit_security_event(...)`** (evento neutro `security-event`; el mapeo a IFCT122 M4 vive solo en la documentación): `timestamp` (UTC `YYYY-MM-DDTHH:MM:SSZ`), `event_id`, `event_type` (`tool_guard|manifest_guard|git_hook|ci_gate|audit_degradation`), `source`, `actor_type`, `actor_id`, `action`, `resource_type`, `resource_id`, `result` (`allowed|warned|denied|passed|failed|degraded`), `correlation_id` (UUID/hash corto no secreto). Sanitiza CRLF y tokens/secretos antes de serializar JSONL, rota al superar `max_bytes` bajo el lock entre procesos de `file_lock.py` (#142, sin crear otro módulo) y ante error de disco emite un aviso no bloqueante a `stderr` sin perder trazabilidad ni colgar el flujo (*DoS-safe*).
   - **Parser de `EXCEPTIONS.md`**: Valida columnas obligatorias M1 (1.6.5.6) + M4 (4.8.6): `id`, `control_or_cve`, `justification`, `risk`, `compensating_control`, `owner`, `approver`, `review_date`, `expiry_date`, `remediation_plan`. Marca fallo en `enforce` ante fecha caducada, campo `compensating_control` vacío o `owner == approver` cuando `require_separation_of_duties=true`.
   - **Evaluador M5 de `VERIFICATION_MATRIX.md`**: Compara `git_commit` (`HEAD`) y `policy_sha256` contra los registrados en la matriz; si difieren, degrada controles dependientes a estado **`Pendiente`**. Evalúa los 4 estados (`Cumple`, `Incumple`, `Pendiente`, `No aplicable` con justificación obligatoria) y calcula la decisión de salida `release-gate` sin promediar controles obligatorios: `Incumple` o `Pendiente` en control obligatorio => **`BLOQUEAR`**; solo hallazgos opcionales mitigados con fecha y responsable => **`APROBAR CON CONDICIONES`**; todos los obligatorios `Cumple` (o `No aplicable` justificado) => **`APROBAR`**.

2. **Guardarailes en tiempo real (`< 200ms`, solo stdlib, PR 1)**: todas las guardas se importan en el **despachador único `PreToolUse` de #141**; no se añade ningún proceso Python por llamada.
   - **`scripts/py/hook_safety.py`**: Conserva las 5 reglas destructivas actuales y `validate_branch.command_rejection`, añadiendo 3 grupos compilados:
     - *Remote untrusted execution*: `curl|bash/sh`, `wget|sh`, `iwr|iex`, `Invoke-Expression`, `<(curl...)` / `<(wget...)`.
     - *Security control / TLS bypass*: `git commit/push --no-verify`, `GIT_HOOKS_BYPASS=1`, `AECB_CI_SKIP=1` en flujos productivos, `curl`/`wget` con `-k`/`--insecure`/`--no-check-certificate` (nunca `-k` suelto: `pytest -k`, `sort -k` y `ssh-keygen -k` son legítimos), `--no-verify` en `ask` (modo `warn`) o `deny` (`enforce`), `NODE_TLS_REJECT_UNAUTHORIZED=0`, `--trusted-host`.
     - *Supply chain risk flags*: `pip install` con `--index-url`/`--extra-index-url` usando `http://` o dominio fuera de `allowed_registries`, URLs `git+https://` sin `@<40-hex>`, `--unsafe-perm`, y avisos/bloqueos ante `npm install` / `pip install` sin lockfile o `--require-hashes` cuando `require_pinned_installs=true`.
     - Soporta `--format agy` (`toolCall.args.CommandLine`) y `--format claude` (`tool_input.command`) registrando siempre `emit_security_event` en `deny`/`warn`.
   - **`scripts/py/hook_manifest_guard.py` (Nuevo, `<= 250` líneas)**:
     - Guarda importada por el despachador `PreToolUse` sobre `write_file` / `edit_file` (agy) y `Write|Edit|MultiEdit` (Claude); no se registra como hook propio en `hooks.json`.
     - Filtra por extensión/ruta en `< 5ms` y solo analiza: manifiestos (`package.json`, `requirements*.txt`, `pyproject.toml`, `pom.xml`, `go.mod`, `.npmrc`, `pip.conf`), contenedores (`Dockerfile*`, `docker-compose*.yml`), workflows (`.github/workflows/*.yml`), configs agentic/MCP (`.mcp.json`, `mcp_config.json`, `.vscode/mcp.json`, `.cursor/mcp.json`, `.claude/settings*.json`) y `.env*`.
     - Inspecciona el payload entrante (`content`/`Replacement`/`new_string`/`TargetFile`): bloquea en `enforce` (advierte en `warn`) imágenes `:latest`, `uses:` en Actions sin SHA de 40 caracteres hexadecimales, `permissions: write-all`, overrides `ANTHROPIC_BASE_URL` no confiables (referencia CVE-2026-21852 en `the-security-guide.md`), secretos en claro o registros `npm`/`pip` HTTP.
   - **Git Hooks locales (`scripts/py/hooks/pre-commit`, `scripts/sh/hooks/pre-commit`)**:
     - Añade ejecución rápida sobre ficheros staged (`security_audit.py --staged`) detectando secretos o líneas `:latest` / Actions sin SHA antes del commit.
     - Elimina mensajes que sugieran usar `--no-verify` o `GIT_HOOKS_BYPASS=1` como atajo normal.

3. **Motor SAST / OWASP 2025 y Supply Chain (`ci_local.py` y CLI $0)**:
   - **SAST delegado (PR 3, sin SAST ad-hoc)**: el plugin no reimplementa OWASP Top 10:2025 con regex. `scripts/py/sast_adapters.py` (nuevo) ejecuta las herramientas OSS instaladas (`semgrep --config p/owasp-top-ten --json`, `bandit -f json`, `gosec -fmt json`, `gitleaks detect --report-format json`, `trivy config -f json`) con timeout por herramienta y normaliza su salida a `SecurityFinding` (`tool`, `rule_id`, `owasp_2025`, `cwe`, `severity`, `kind`) a partir de los metadatos de cada herramienta. Sin herramienta: `SKIP`, o `FAIL` si está en `required_tools` con `fail_closed_on_missing`.
   - **`scripts/py/security_audit.py`** amplía solo lo propio del arnés: `.mcp.json`/`.claude/settings*.json` (overrides `ANTHROPIC_BASE_URL`, secretos en claro), secretos en `doc/00-governance/security/evidences/**` y CRLF/PII en logs del plugin. Añade `--staged` para `pre-commit`.
   - **`scripts/py/supply_chain_audit.py` (Nuevo, `<= 380` líneas)**:
     - Detecta stacks presentes y audita: lockfiles requeridos por stack, `.npmrc`/`pip.conf` (dependency confusion / `ignore-scripts` en Node), workflows `.github/workflows/*.yml` (`uses:` SHA de 40 hex, `permissions:` explícito sin `write-all`, prohibición de `${{ github.event.* }}` directo dentro de `run:`), contenedores (`:latest`), servidores MCP en `.mcp.json`/`mcp_config.json`.
     - Ejecuta, con timeout por herramienta (resultado `degraded` sin red, nunca falso `PASS`), herramientas SCA gratuitas detectadas (`pip-audit`, `npm audit --audit-level=high`, `govulncheck`, `trivy fs`, `mvn`); aplica política *fail-closed* si falta alguna herramienta listada en `required_tools` cuando `fail_closed_on_missing=true`.
     - Soporte opcional `--sbom` (CycloneDX/SPDX JSON mediante herramienta local como `cyclonedx-py`/`trivy`) calculando SHA-256 (distinguiendo hash de firma digital verificable) y guardando evidencia sanitizada en `doc/00-governance/security/evidences/`.
     - Ejecuta validación de `EXCEPTIONS.md` y del estado de `VERIFICATION_MATRIX.md` (con flag `--release-check` para emitir veredicto `APROBAR|APROBAR CON CONDICIONES|BLOQUEAR`).
   - **`scripts/py/ci_local.py`**:
     - Incorpora `_plugin_script(root, name)` que busca primero en `root/scripts/py/<name>` y en su defecto en `_HERE/<name>` (permitiendo correr `ci_local.py run --only security,supply_chain` sobre repositorios consumidores desde `<PLUGIN>`).
     - Añade campo `required: bool = False` a `Step` (y lectura de `.governance/aecb-security.json`) para que herramientas obligatorias ausentes marquen `FAIL` cuando `fail_closed_on_missing=true`.
     - Registra el paso `Step("supply_chain", (PY, _plugin_script(root, "supply_chain_audit.py")))`.
     - Actualiza `templates/github-actions/ci-quality-gate.yml` fijando `actions/checkout`, `actions/setup-node` y `actions/setup-python` a SHA completos con comentario `# vX.Y.Z`, `permissions: contents: read` e instalación reproducible respetando `_ALLOWED_RUN` en `audit_plugin_parity.py`.

4. **Gobernanza documental, Skills, Agentes y Paridad**:
   - **`.governance/docs-map.json` + `scripts/py/docs_map.py`**: Añadir `"security_governance": "doc/00-governance/security"` en `V2_DEFAULTS` y en `.governance/docs-map.json` de `aecb`.
   - **Carpeta `doc/00-governance/security/` (inicializada en `aecb` y plantillas espejadas en `claude`)**:
     - `README.md`: alcance, política de clasificación/retención y matriz RACI simplificada (M4 4.8.11: Desarrollo, Plataforma/Operaciones, Seguridad, Responsable funcional/datos).
     - `SECURITY_BACKLOG.md`: tabla + ficha estándar M3 (5.4.3) con estados oficiales (`Identificado|En análisis|Confirmado|En corrección|Mitigado|Corregido|Verificado`).
     - `VERIFICATION_MATRIX.md`: ficha de **triplete candidato** (`git_commit`, `artifact`, `policy_sha256`), controles obligatorios y opcionales con **4 estados** (`Cumple|Incumple|Pendiente|No aplicable`), columnas de prueba **positiva + negativa**, verificación de **destinos secundarios y restauración de backups** (M5 T4), verificación **end-to-end del pipeline de auditoría/degradación** (M5 T5), regla de **rollback seguro** (M5 T3) y veredicto final (`APROBAR|APROBAR CON CONDICIONES|BLOQUEAR`).
     - `EXCEPTIONS.md`: tabla con campos obligatorios M1+M4 (`id`, `control_or_cve`, `justification`, `risk`, `compensating_control`, `owner`, `approver`, `review_date`, `expiry_date`, `remediation_plan`).
     - `evidences/README.md`: regla estricta de sanitización (valores ficticios/hashes, sin credenciales, cookies ni PII real).
   - **Plantilla `doc/00-governance/templates/TEMPLATE_POSTMORTEM.md`**: Añadir recordatorio en la sección de remediación/rollback sobre verificación de *rollback seguro* (M5 T3: contención si la reversión reabre vulnerabilidad).
   - **Skills y Agentes**:
     - Actualizar `skills/security-review/SKILL.md`, `skills/security-review/cloud-infrastructure-security.md`, `skills/security-scan/SKILL.md` y `agents/security-reviewer.md` a OWASP Top 10:2025 (`A01`–`A10`), APIs (`BOLA`/listados/DTO mínimo), DAST ligero (cabeceras HTTP, cookies, 401 vs 403), privacidad RGPD (*shadow data*, copias temporales, retención/backups) y *fail-secure* (`A10`).
     - Crear `skills/supply-chain-security/SKILL.md` (`description <= 140c`), `skills/devsecops-verification/SKILL.md` (`description <= 140c`) y `agents/supply-chain-auditor.md` (`description <= 120c`, `model: flash`, sin herramientas de escritura). Ampliar `READ_ONLY_AGENT_REGEX` en `scripts/py/workspace_audit.py` para incluir `auditor`.
     - Incorporar las dos nuevas skills y el nuevo agente en `CORE_PROFILE` (`generic`) de `scripts/sh/aecb-sync.sh` y `scripts/ps1/aecb-sync.ps1` para reflejarlos en `claude/` vía `sync_harness.py`, verificando que los tokens *eager* totales se mantienen por debajo de `3000` (estimado ~`2600` frente a `2524` actuales) y `rules/AGENTS.md <= 12 KB`.

## 3. Pasos (TDD)

- [ ] **RED**: Crear tests que fallen antes de implementar:
  - `scripts/py/tests/test_security_policy.py`: carga de `.governance/aecb-security.json` (default vs estricto vs JSON inválido), `emit_security_event` (esquema M4, redacción de tokens/PII, sanitización CRLF, rotación por tamaño), `EXCEPTIONS.md` (caducada, sin control compensatorio, `owner == approver`), `VERIFICATION_MATRIX.md` (triplete inválido -> `Pendiente`, `Incumple`/`Pendiente` obligatorio -> `BLOQUEAR`, nunca promedio).
  - `scripts/py/tests/test_hook_safety.py`: casos positivos y negativos de `curl|bash`, `iwr|iex`, `--no-verify`, `GIT_HOOKS_BYPASS=1`, `--insecure`/`-k`, `--extra-index-url http://`, instalaciones sin pin, formatos `--format agy` y `--format claude`, y verificación de latencia `< 200ms` y evento JSONL emitido.
  - `scripts/py/tests/test_hook_manifest_guard.py`: detección y bloqueo/aviso en `Dockerfile`, `.github/workflows/*.yml` (sin SHA / `write-all`), `package.json` / `requirements.txt`, y `.mcp.json` / `.claude/settings.json` (`ANTHROPIC_BASE_URL` / secreto), respetando modo `warn` vs `enforce`.
  - `scripts/py/tests/test_supply_chain_audit.py`: lockfiles faltantes, dependency confusion / `.npmrc`, workflows con SHA vs tag `@v4`, inyección `${{ github.event.pull_request.title }}` en `run:`, fail-closed ante `required_tools` ausente (`Pendiente` -> exit != 0), SBOM SHA-256 y `EXCEPTIONS.md`.
  - Ampliar `test_security_audit.py` (OWASP 2025 `A01`–`A10`, `.java`/`.go`/`Dockerfile`/`.mcp.json`, `logger.debug(request)`, `except: pass`, fuga en `evidences/*.md`, `kind="hotspot"` vs `"vulnerability"`), `test_ci_local.py` (paso `supply_chain`, resolución dual `<PLUGIN>`/`repo`, `fail_closed_on_missing`), `test_docs_map.py` (`security_governance`), `test_doctor_core.py` y `test_doctor_parity.py` (`DOC-18`), `test_git_hooks.py` (`pre-commit` con secreto/pin staged), `test_github_templates.py` (SHA pinning en `ci-quality-gate.yml`) y `test_workspace_audit.py` (`auditor` read-only).
- [ ] **GREEN**: Implementar secuencialmente:
  1. `security_policy.py` + `aecb_config.py` + `docs_map.py` + `.governance/docs-map.json` + carpeta inicial `doc/00-governance/security/` (espejada en `claude`).
  2. `hook_safety.py` + `hook_manifest_guard.py` + `hooks.json` + `claude/hooks/hooks.json` + `pre-commit` hooks.
  3. `security_rules_catalog.py` + `security_audit.py` + `supply_chain_audit.py` + `ci_local.py` + `templates/github-actions/ci-quality-gate.yml`.
  4. `doctor_core.py` (`DOC-18`) + `aecb_doctor.py` + `doctor_claude.py` + `workspace_audit.py`.
  5. Skills y agentes actualizados/nuevos + `aecb-sync.sh` / `aecb-sync.ps1` + `sync_harness.py` (`MIRRORED_PY_MODULES`, `SECURITY_TEMPLATES`).
- [ ] **REFACTOR**: Revisar complejidad ciclomática `<= 15`, tamaño de cada módulo `<= 400` líneas, extracción de constantes (`S1192`), normalización CRLF/UTF-8 y ejecución de `python scripts/py/sync_harness.py --fix`.
- [ ] **VERIFY**: Ejecutar `pytest`, `sonar_audit.py`, `security_audit.py`, `supply_chain_audit.py`, `workspace_audit.py`, `doc_templates.py check`, `consumer_refs.py`, `lint-markdown.ps1`, `audit_plugin_parity.py` y `ci_local.py run` en verde sobre los componentes nuevos y modificados.

## 4. Decisiones y costes

| Decisión | Alternativa descartada | Coste visible | Coste oculto |
| :--- | :--- | :--- | :--- |
| Contrato dedicado `.governance/aecb-security.json` | Embeber todo en `.governance/aecb.json` | Un archivo extra opt-in por repositorio | Ninguno; mantiene `DOC-17` limpio y permite rollout independiente por repo (`DOC-18`). |
| Agente `supply-chain-auditor.md` separado (`model: flash`, read-only) | Sobrecargar `security-reviewer.md` | ~110 chars extra en catálogo *eager* | Requiere mantener actualizado `CORE_PROFILE` en `.sh` y `.ps1`; a cambio acota contexto por especialidad. |
| Hooks `PreToolUse` en Python stdlib puro (`< 200ms`) + análisis pesado en `ci_local.py` | Ejecutar SCA/Semgrep dentro de `PreToolUse` | Mayor código propio para patrones rápidos | Evita bloquear la edición del agente segundos por tool call y preserva experiencia fluida. |
| Paso explícito `fail_closed_on_missing` (opt-in por repo, `false` por defecto) | Mantener `SKIP` siempre o romper todos los repos de golpe | Requiere configurar `.governance/aecb-security.json` al pasar a `enforce` | Riesgo nulo de ruptura inmediata mientras cumple IFCT122 M1 (1.6.5) y M5 (`Pendiente` bloquea salida). |
| Carpeta `doc/00-governance/security/` con fichas M3/M5 en Markdown | Herramienta web/BD externa | ~5 plantillas Markdown en repo consumidor | 100% versionado en Git, coste `$0`, auditable por `supply_chain_audit.py` sin infraestructura adicional. |

## 5. Riesgos y rollback

- **Riesgo 1 — Falsos positivos bloqueando comandos legítimos en `hook_safety.py` o `hook_manifest_guard.py`**:
  - **Mitigación**: Inicio en `"mode": "warn"` por defecto, diferenciación entre `Vulnerability` y `Security Hotspot`, pruebas de regresión sobre comandos válidos (`git push`, `pip install` local en editable `-e .`, URLs `localhost`/`127.0.0.1`) y excepciones documentadas con caducidad.
- **Riesgo 2 — Superar el presupuesto de contexto (`3000` tokens *eager* o `12 KB` en `rules/AGENTS.md`)**:
  - **Mitigación**: Descripciones concisas (`<= 120c` agentes, `<= 140c` skills), cero cambios innecesarios a `rules/AGENTS.md` (política lazy en skills y scripts deterministas) y verificación automática con `workspace_audit.py`.
- **Riesgo 3 — Regla M5 de rollback seguro ante parches de seguridad (`fix/*`)**:
  - **Mitigación**: Si el cambio introducido en un parche de seguridad genera regresión funcional, **no se revierte ciegamente** a la versión vulnerable sin aplicar primero una medida de contención temporal (p. ej. deshabilitar el endpoint/flujo afectado o imponer `"mode": "enforce"` en un control compensatorio) y registrar la nueva evidencia en `VERIFICATION_MATRIX.md`.
- **Riesgo 4 — Desincronización de paridad `antigravity ↔ claude` o Windows/POSIX**:
  - **Mitigación**: `MIRRORED_PY_MODULES` + `CORE_PROFILE` + `test_hook_parity.py` + `test_doctor_parity.py` y uso exclusivo de `\n` en scripts `.sh`.
- **Plan de rollback (`< 1 min`)**: En la máquina afectada, fijar `security.mode = "off"` en `env.json` o `AECB_SECURITY_MODE=off` (el repo consumidor no puede relajar la política). En `aecb`, `git revert <sha-del-squash>` sobre el commit de la feature (previa contención si hubiera algún bug crítico abierto).

## 6. Criterios de aceptación

- [ ] **CA-01**: Cubierto por `scripts/py/tests/test_hook_safety.py` (bloqueo `deny` de `curl|bash`, `iwr|iex`, `--no-verify`, `GIT_HOOKS_BYPASS=1`, `--insecure`, `--extra-index-url http://`, soporte `--format agy|claude`, `< 200ms` y emisión M4 sanitizada).
- [ ] **CA-02**: Cubierto por `scripts/py/tests/test_hook_manifest_guard.py` y `scripts/py/tests/test_github_templates.py` (tags `:latest`, Actions sin SHA, overrides MCP/env y `ci-quality-gate.yml` fijado por SHA).
- [ ] **CA-03**: Cubierto por `scripts/py/tests/test_supply_chain_audit.py` y `test_ci_local.py` (`enforce` + `fail_closed_on_missing=true` falla ante herramienta ausente en `required_tools`, estado M5 `Pendiente`).
- [ ] **CA-04**: Cubierto por `scripts/py/tests/test_security_policy.py` y `test_supply_chain_audit.py` (`EXCEPTIONS.md` caducada, sin `compensating_control` o con `owner == approver` -> `FAIL`).
- [ ] **CA-05**: Cubierto por `scripts/py/tests/test_sast_adapters.py` (normalización de salidas JSON de `semgrep`/`bandit`/`gosec`/`gitleaks` a `owasp_2025`/`cwe`/`kind`, `SKIP`/`FAIL` sin herramienta, timeout) y `test_security_audit.py` (secretos en `evidences/*.md`, overrides MCP, CRLF/PII).
- [ ] **CA-06**: Cubierto por `scripts/py/tests/test_security_policy.py` y `test_supply_chain_audit.py` (triplete candidato M5 invalida evidencias al cambiar `HEAD` o `policy_sha256`, 4 estados y decisión `BLOQUEAR` si falta control obligatorio).
- [ ] **CA-07**: Cubierto por `scripts/py/tests/test_git_hooks.py`, `test_doctor_core.py` y `test_doctor_parity.py` (`pre-commit` bloquea secreto/pin staged y `DOC-18` opera con paridad 1:1 en ambos plugins).
- [ ] **CA-08**: Cubierto por `ci_local.py run`, `test_sync_harness.py`, `test_audit_plugin_parity.py`, `test_hook_parity.py`, `test_workspace_audit.py` y `test_consumer_refs.py` (en verde, `< 3000` tokens *eager*, `0` consumer refs).

## 7. Paridad antigravity ↔ claude

- **Ficheros espejados 1:1 (`sync_harness.py`)**:
  - `MIRRORED_PY_MODULES`: se añaden `security_policy.py`, `security_rules_catalog.py`, `hook_manifest_guard.py`, `supply_chain_audit.py` junto a los ya espejados (`hook_safety.py`, `security_audit.py`, `ci_local.py`, `aecb_config.py`, `docs_map.py`, `doctor_core.py`, `workspace_audit.py`).
  - Plantillas de `doc/00-governance/security/` (`README.md`, `SECURITY_BACKLOG.md`, `VERIFICATION_MATRIX.md`, `EXCEPTIONS.md`, `evidences/README.md`) espejadas en `claude/templates/security/` mediante nueva constante `SECURITY_TEMPLATES` en `sync_harness.py`.
  - Skills y agentes de `CORE_PROFILE` (`generic`): `supply-chain-security`, `devsecops-verification`, `security-review`, `security-scan`, `supply-chain-auditor.md`, `security-reviewer.md`.
- **Asimetrías declaradas**:
  - `hooks.json` (`aecb`): top-level nombrado por grupo (`aecb-safety-gate`, `aecb-manifest-guard`), matchers `run_command` / `write_file` / `edit_file`, `--format agy`.
  - `claude/hooks/hooks.json` (`claude`): objeto `hooks` estándar con matchers `Bash|PowerShell` y `Write|Edit|MultiEdit`, `--format claude`. Ambos ejecutan exactamente los mismos módulos `hook_safety.py` y `hook_manifest_guard.py` (verificado por `test_hook_parity.py`).
  - Doctors (`aecb_doctor.py` vs `doctor_claude.py`): implementan idéntico catálogo `DOC-01..DOC-18` desde `doctor_core.py` (verificado por `test_doctor_parity.py`).

## 8. Preguntas abiertas

- **P-01**: ¿Qué hacer con los avisos preexistentes no bloqueantes detectados en la línea base (`7` S1192 `MINOR` en `aecb_notify.py`/`aecb_ui.py`/`optimize_catalog_tokens.py` y la deriva previa de `aecb_config.py`)? **Por defecto**: sincronizar `claude` con `sync_harness.py --fix` al implementar esta tarea; los 7 `MINOR` previos quedan documentados fuera de alcance salvo que coincidan con ficheros tocados.
- **P-02**: ¿Cuándo activar `"mode": "enforce"` tras la implementación? **Por defecto**: el plugin se despliega compatible con `"warn"` por defecto, y el endurecimiento de cada repositorio consumidor se aborda en su propia sesión de backlog dedicada.

## 9. Referencias

- Requisitos: `doc/06-backlog/plans/REQ_aecb_devsecops_supply_chain_guardrails.md`.
- Issue de seguimiento: `#139` (`https://github.com/AECB75/aecb/issues/139`).
- Especialidad IFCT122 — *Desarrollo seguro de aplicaciones* (Módulos 1 a 5).
- OWASP Top 10:2025 (`A01`–`A10`), OWASP API Security Top 10:2023, OWASP ASVS 5.0, NIST SP 800-218 (SSDF), NIST SP 800-161, NIST SP 800-92.
- Guía interna de seguridad agentic: `doc/00-governance/references/the-security-guide.md`.
- ADRs: `doc/02-adr/ADR_aecb_0001_two_tier_global_plugin_and_project_scaffolding.md`, `doc/02-adr/ADR_aecb_0004_stack_profiles_declared_by_consumer_repo.md`.

## 10. Revisión 2026-12-02 y entrega en 3 PRs

Cambios aprobados respecto a la versión del 2026-11-29 (detalle en la sección 9 del REQ):

- SAST OWASP delegado en herramientas existentes (`sast_adapters.py`); se descarta `security_rules_catalog.py`.
- Regla "solo endurecer" para `.governance/aecb-security.json` (sección 2.3).
- Nombres neutros: `security-event`, `release-gate`.
- `-k` solo con `curl`/`wget`; `--no-verify` en `ask` con `warn`.
- Guardas nuevas dentro del despachador único `PreToolUse` de #141; log con `file_lock.py` de #142.
- Timeout por herramienta SCA/SAST y resultado `degraded` sin red.

| PR | Rama | Alcance | Depende de |
| :--- | :--- | :--- | :--- |
| 1 | `feat/aecb/realtime-guardrails` | CA-01, CA-02: `hook_safety.py`, `hook_manifest_guard.py`, `pre-commit`, `ci-quality-gate.yml` por SHA | PR de guardas de #141 (despachador) y `file_lock.py` (#142) |
| 2 | `feat/aecb/security-policy-supply-chain` | CA-03, CA-04, CA-07: `security_policy.py`, `supply_chain_audit.py`, `ci_local.py`, `DOC-18`, plantillas `doc/00-governance/security/` | — |
| 3 | `feat/aecb/release-gate-sast` | CA-05, CA-06: `sast_adapters.py`, `security_audit.py`, matriz `release-gate` | PR 2 |

CA-08 (paridad, tokens *eager*, `0` referencias a consumidores) se comprueba en los tres.

Ajustes al implementar (2026-12-03):

- `security_policy.py` se queda en la carga de la política; `EXCEPTIONS.md`, DOC-18 y la puerta `release-gate` viven en `security_governance.py` (cada módulo por debajo de 400 líneas).
- Las reglas de `semgrep` (`semgrep_config`) solo se fijan en la máquina: un repo no puede cambiarlas.
- En lugar de dos skills y un agente nuevos (sección 2.4.4) se crea una sola skill lazy, `devsecops-verification` (perfil `generic`), para no inflar el catálogo *eager*; `security-reviewer` ya cubre la revisión. Va en el PR 3.
- Orden real: PR 2 (#158), PR 3 (#159, apilado sobre #158) y PR 1 sobre el despachador `hook_pretool.py` de #141 (#156).
