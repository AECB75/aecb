# Manual: Addon de Desarrollo Seguro `aecb-secdev` (`MANUAL_aecb_secdev.md`)

> **Requisitos**: [`REQ_aecb_req_secure_dev_plugin.md`](../../06-backlog/plans/REQ_aecb_req_secure_dev_plugin.md) | **Plan**: [`PLAN_aecb_req_secure_dev_plugin.md`](../../06-backlog/plans/PLAN_aecb_req_secure_dev_plugin.md)
> **Decisión**: [`ADR-0009`](../../02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md) | **Doctor**: `DOC-20`
> **Estado**: Implementado y validado (`aecb-secdev/`, `claude plugin validate` y `pytest` en verde)

---

## 1. Qué hace y frontera `search-first`

`aecb-secdev` es un addon **opcional, agnóstico (`DOC-17`) y autocontenido** para ingeniería de desarrollo seguro de aplicaciones de principio a fin, con coste `0 $` y preparado tanto para integrarse con el núcleo `aecb` (`DOC-18`) como para operar en solitario.

No duplica ni sustituye los controles ya existentes en el núcleo de `aecb`:

| Área | Ya cubierto en núcleo `aecb` (NO se duplica) | Valor diferencial exclusivo de `aecb-secdev` |
| :--- | :--- | :--- |
| **SAST y secretos estáticos** | `sast_adapters.py`, `devsecops-verification`, `security_audit.py` | Revisión manual *taint* en 5 pasos, 8 patrones recurrentes, triaje FP/FN/`Security Hotspot`, reglas Semgrep YAML de proyecto y control contra evasión sintáctica post-fix. |
| **Supply chain y SCA** | `supply_chain_audit.py` (lockfiles, registros, Actions SHA, `:latest`, MCP, `pip-audit`/`npm audit`/`govulncheck`/`trivy`) | Evaluación de dependencias (8 criterios + 6 señales de abandono), *Dependency Confusion*, aislamiento de `install` scripts, protocolo VEX/CVE sin parche (`Mitigado`), actualización en 7 fases, SBOM (`CycloneDX`/`SPDX`), `Cosign`/`in-toto`/SLSA, runners CI y playbook de fuga en 8 pasos. |
| **Código seguro Web/API** | `security-review`, `springboot-security`, `api-design`, `error-handling`, `agent-security-hardening` | **OWASP Top 10:2025** (`A06`, `A08`, `A10` *fail-secure*), **OWASP API Top 10:2023** (`BOLA`, `BFLA`, `BOPLA`), OAuth 2.0/OIDC (`PKCE`, `state`, `nonce`), validación/trampas JWT, KDF (`Argon2id`), fijación de sesión, `XXE`, deserialización, `Prototype Pollution`, `TOCTOU` y memoria nativa (`C/C++/FFI`). |
| **Privacidad, claves y logging en apps** | `safety-guard`, `security_events.py` (hooks `.git/`), `scan_evidences()` (solo `/evidences/`) | Privacidad RGPD/LOPDGDD (inventario 7 preguntas, *Shadow Data*, Art. 25, Art. 32 *bloqueo*, pseudonimización vs anonimización EDPB), ciclo de claves **NIST SP 800-57**, rotación `A+B`, auditoría PII/dumps en código/fixtures/exports y esquema canónico + alertas anti-fatiga en apps consumidoras (`VC-05`). |
| **DAST pasivo, QA y release** | `security_policy.py`, `security_governance.py` ([`VERIFICATION_MATRIX.md`](../../00-governance/templates/security/VERIFICATION_MATRIX.md), `EXCEPTIONS.md`) | Light DAST pasivo (`secdev_http_audit.py` y guía ZAP), Ficha de alcance con invalidación por RBAC/esquema/sink, RACI, ASVS 5.0/SSDF, pruebas *canary* de minimización, purga `T-1h/T/T+1d` + *restore* aislado (`VC-04`), alertas E2E 4 etapas, custodia SHA-256, Informe/Resumen/`Acta` y Rollback seguro con contención previa. |

```mermaid
flowchart TB
    subgraph Core["Núcleo AECB / DOC-18 (No duplicado en aecb-secdev)"]
        POL["security_policy.py · supply_chain_audit.py · sast_adapters.py"]
        GOV["security_governance.py · safety-guard · security_events.py"]
    end

    subgraph SecDev["Addon opcional aecb-secdev/ (0 $ · ~264 tokens eager)"]
        SK["6 Skills lazy (M1-M5) + references/"]
        AG["3 Subagentes solo lectura + 3 Comandos /secdev-*"]
        PY["6 Módulos stdlib $0 + 5 Plantillas"]
    end

    DET["secdev_core_bridge.py"]
    Core -. "Si existe en el entorno" .-> DET
    SecDev --> DET
    DET -- "Integrado" --> GOV
    DET -- "Sin core" --> SOLO["100 % operativo en solitario con aviso informativo"]
```

---

## 2. Arquitectura, distribución propia e instalación

Bajo [`ADR-0009`](../../02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md), `aecb-secdev/` comparte la misma estructura autocontenida que `aecb-agy/`, `aecb-cc/` y `aecb-llm/` para habilitar su distribución propia sin colisiones de nombre:

- **Manifiestos y activos de distribución**: `plugin.json` (Antigravity), `.claude-plugin/plugin.json` + `.claude-plugin/marketplace.json` (`aecb-secdev@aecb-secdev`), `.claude-plugin/icon.png` (`512x512`), `README.md` (`>= 40` palabras + comando `/plugin install`) y licencia `MIT` ([`LICENSE`](../../../LICENSE)).
- **Instalación opcional**:
  - Windows: `pwsh -NoProfile -File install.ps1 -Target aecb-secdev`
  - Linux / macOS: `./install.sh aecb-secdev`
  - Claude Code: `/plugin install aecb-secdev --marketplace ACB75/aecb`
  - Destino en Antigravity: `~/.gemini/config/plugins/aecb-secdev`
- **Modo autónomo vs modo integrado**:
  - **Con núcleo `aecb-agy` / `aecb-cc`**: enlaza resultados hacia `VERIFICATION_MATRIX.md` (`VC-04`, `VC-05`), `EXCEPTIONS.md` y `security_governance.py release-gate`, auditado por `DOC-18` y `DOC-20`.
  - **Instalado en solitario (sin núcleo)**: `secdev_core_bridge.py` detecta la ausencia de `security_governance.py`, emite un aviso informativo no bloqueante y ejecuta el 100 % de las skills, subagentes, plantillas y scripts locales `$0`.

---

## 3. Catálogo del bundle y presupuesto de contexto (`context-budget`)

El addon añade **0 bytes** a `rules/AGENTS.md` global y **0 tokens** si no está instalado. Cuando se activa en `aecb-agy` o `aecb-cc`, su carga eager medida por `workspace_audit.py` es de **`1.002` caracteres (`~264` tokens a `3,8 c/t`)** (`691c` en 6 skills + `311c` en 3 subagentes):

| Tipo | Identificador | Presupuesto `description` | Rol / Alcance |
| :--- | :--- | :---: | :--- |
| **Skill** | `secdev-requirements-risk` | `<= 140c` | Requisitos verificables, 5 pruebas negativas, escenarios `3x3`, CIDT, Design vs Default, Zero Trust, guardrails IA y referencia breve STRIDE + Trust Boundaries. |
| **Skill** | `secdev-appsec-controls` | `<= 140c` | OWASP Top 10:2025 (`A06`, `A08`, `A10`), API Top 10:2023, OAuth 2.0/OIDC, JWT, KDF/sesión, CmdI, Traversal, SSRF, XXE, deserialización, `Prototype Pollution`, `TOCTOU` y memoria `C/C++/FFI`. |
| **Skill** | `secdev-code-dast-triage` | `<= 140c` | Revisión *taint* en 5 pasos, 8 controles de código, FP/FN/`Hotspot`, Semgrep YAML local, VEX/CVE sin parche (`Mitigado`), upgrade en 7 fases, Light DAST pasivo/ZAP y TDD `RED -> GREEN`. |
| **Skill** | `secdev-supply-chain-ops` | `<= 140c` | Vetting 8 criterios, *Dependency Confusion*/hooks, SBOM `CycloneDX`/`SPDX`, `Cosign`/`in-toto`/SLSA + admisión, runners CI, playbook fuga de secretos en 8 pasos y rotación `A+B`. |
| **Skill** | `secdev-privacy-logging` | `<= 140c` | Privacidad RGPD/LOPDGDD (taxonomía, inventario 7 preguntas, *Shadow Data*, Art. 25, Art. 32 *bloqueo*, EDPB), ciclo claves NIST SP 800-57, retención, schema audit log y alertas anti-fatiga. |
| **Skill** | `secdev-qa-release-gate` | `<= 140c` | Ficha de alcance + invalidación, RACI, ASVS 5.0/SSDF, pruebas *canary* de minimización, purga `T-1h/T/T+1d` + *restore* aislado, alertas E2E 4 etapas, custodia SHA-256, `Acta` y Rollback seguro. |
| **Agente (RO)** | `secdev-appsec-reviewer` (`inherit`) | `<= 120c` | Inspección de solo lectura sobre flujos *taint*, OWASP/API, OAuth2/JWT, parsers y memoria. |
| **Agente (RO)** | `secdev-privacy-architect` (`inherit`) | `<= 120c` | Auditoría de solo lectura sobre PII, DTOs vs ORM, RGPD/LOPDGDD, claves, retención y audit logs. |
| **Agente (RO)** | `secdev-qa-evaluator` (`flash`) | `<= 120c` | Evaluación de solo lectura sobre alcance, pares pos/neg y *canary*, custodia SHA-256 y rollback seguro. |
| **Comando** | `/secdev-check`, `/secdev-triage`, `/secdev-gate` | `114c–125c` | Superficie slash en `aecb-cc` con paridad directa hacia las skills y scripts de `aecb-secdev`. |

---

## 4. Scripts deterministas `$0` (Python stdlib) y plantillas

Todos los scripts usan exclusivamente librería estándar de Python (`>= 3.10`, complejidad `<= 15`, `<= 400` líneas por módulo, cobertura `>= 80 %`):

1. **`secdev_privacy_audit.py`**: Analiza código fuente, configuraciones, fixtures y exportaciones CSV/JSON buscando dumps (`request.body`, `request.POST`, `req.headers`, `.__dict__`), JWT/cookies en logs, ORM/`SELECT *` sin DTO y PII real sin marcador sintético.
2. **`secdev_log_schema_check.py`**: Verifica muestras JSONL o esquemas de audit logs de aplicaciones frente al esquema canónico (UTC Z, `event_id`, `correlation_id` no secreto, vocabulario controlado, sin secretos/PII/CRLF, reconciliación `esperados == recibidos` y ausencia de duplicados en reintentos).
3. **`secdev_http_audit.py`**: Inspector HTTP **100 % pasivo y de solo lectura** (`GET`/`HEAD`/`OPTIONS`, sin payloads activos), limitado por defecto a `127.0.0.1`/`localhost` (staging remoto solo con `--allow-nonlocal-staging`, nunca producción): revisa `Set-Cookie`, cabeceras de seguridad y ausencia de *stack traces*/SQL en `401`/`403`/`404`/`405`/`500`.
4. **`secdev_supply_hygiene.py`**: Complementa `supply_chain_audit.py` auditando *Dependency Confusion* (`--extra-index-url`, `.npmrc` sin `@scope:registry` o `ignore-scripts`), higiene de runners CI (`--privileged`, `self-hosted`, `pull_request_target`) y verificación del Manifiesto de custodia `SHA-256` sobre `evidences/`.
5. **`secdev_report_scaffold.py`**: Genera y valida las 5 plantillas (`TEMPLATE_SECURITY_REQUIREMENT_AND_SCOPE.md`, `TEMPLATE_RISK_AND_PRIVACY_INVENTORY.md`, `TEMPLATE_FIX_RECORD_AND_ROLLBACK.md`, `TEMPLATE_VERIFICATION_REPORT_AND_ACTA.md`, `TEMPLATE_EVIDENCE_CUSTODY_MANIFEST.md`) aplicando filtrado previo anti-PII/secretos.

---

## 5. Flujo E2E de verificación y rollback seguro

```mermaid
sequenceDiagram
    participant DevQA as "Dev / QA / Ops"
    participant SecDev as "aecb-secdev"
    participant Gate as "DOC-18 (Opcional)"

    DevQA->>SecDev: "Alcance + Req. verificables + Taint / DAST pasivo / Privacidad / Logs"
    SecDev-->>DevQA: "Evidencias sanitizadas + Custodia SHA-256"
    alt "Core instalado"
        SecDev->>Gate: "VERIFICATION_MATRIX.md (VC-04, VC-05)"
        Gate-->>DevQA: "release-gate sin promediar"
    else "Modo autónomo"
        SecDev-->>DevQA: "Informe + Acta con aviso no bloqueante"
    end
```

- **Regla de Rollback Seguro**: si un fallo obliga a revertir una release y la versión previa reabre una vulnerabilidad confirmada, **es obligatorio contener o deshabilitar primero la superficie afectada** antes de restaurar el artefacto anterior, verificando después tanto la contención como las rutas funcionales válidas.
- **Rollback del plugin (`< 2` min)**: retirar `~/.gemini/config/plugins/aecb-secdev` y desinstalar `aecb-secdev` en Claude Code (`claude plugin uninstall aecb-secdev`); ningún perfil base (`minimal`/`generic`) depende de él.

---

## 6. Diagramas y referencias

- [`DGRM_aecb_multi_plugin_architecture.mmd`](../../01-architecture/dgrms/DGRM_aecb_multi_plugin_architecture.mmd)
- [`DGRM_aecb_secdev_frontier_and_flow.mmd`](../../01-architecture/dgrms/DGRM_aecb_secdev_frontier_and_flow.mmd)
- [`DGRM_aecb_secdev_verification_gate_sequence.mmd`](../../01-architecture/dgrms/DGRM_aecb_secdev_verification_gate_sequence.mmd)
- [`DGRM_aecb_plugin_migration_lifecycle.mmd`](../../01-architecture/dgrms/DGRM_aecb_plugin_migration_lifecycle.mmd)
- [`ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md`](../../02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md)
- [`REQ_aecb_req_secure_dev_plugin.md`](../../06-backlog/plans/REQ_aecb_req_secure_dev_plugin.md)
- [`DAFO_PLAN_aecb_req_secure_dev_plugin.md`](../../06-backlog/plans/DAFO_PLAN_aecb_req_secure_dev_plugin.md)
- [`PLAN_aecb_req_secure_dev_plugin.md`](../../06-backlog/plans/PLAN_aecb_req_secure_dev_plugin.md)
- [`doc/00-governance/templates/security/README.md`](../../00-governance/templates/security/README.md)
