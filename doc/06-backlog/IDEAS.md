# Catálogo de Propuestas e Ideas de Ingeniería (`IDEAS.md`)

> **Protocolo de Ingesta:**
>
> 1. Añade propuestas con el formato estructurado a continuación.
> 2. Cuando una propuesta sea aprobada para desarrollo, cambia su estado a `- Status: Approved`.
> 3. Ejecuta `pwsh -File scripts/ps1/aecb.ps1 sync-ideas-todo` para transformarla mediante la metodología de 7 fases e inyectarla en `doc/06-backlog/TODO.md`.

---

## Plantilla de Propuesta

```markdown
## Idea N: Nombre Conciso de la Propuesta

- Status: Draft | Approved
- Sector: <Dominio / Stack>
- DataType: <Formatos de datos / Artefactos>
- Objective: <Objetivo medible>
- Description: <Detalle del problema y solución planteada>

```

---

## Idea 1: Telemetría para autodescubrimiento y automejora

- Status: Draft
- Sector: <Dominio / Stack>
- DataType: <Formatos de datos / Artefactos>
- Objective: <Implementar un sistema de telemetría que permita el autodescubrimiento y la automejora del clúster>
- Description: <Implementar un sistema de telemetría que permita el autodescubrimiento y la automejora del clúster.>

## Idea 2: Quitar los workflows de GitHub Actions que cuesten dinero

- Status: Approved (2026-11-24, issue #105 de la épica #103: Actions opcionales, apagadas por defecto y con paridad con la CI local)
- Sector: CI/CD / GitHub Actions
- DataType: `.github/workflows/*.yml`
- Objective: Que el repo no consuma minutos de pago de GitHub Actions.
- Description: Revisar los workflows actuales (`ci-quality-gate.yml`, `project-auto-sync.yml`) y quitar o sustituir los que gasten minutos facturables. Las comprobaciones que aporten valor pueden pasar a hooks locales (pre-commit / PreToolUse) o ejecutarse en local con los scripts de `scripts/`.

## Idea 3: Quitar `gh` de los nombres de ramas y PRs

- Status: Draft
- Sector: Gobernanza Git / Lifecycle scripts
- DataType: Nombres de rama, títulos de PR, `.governance/active-issue.json`
- Objective: Que ramas y PRs no lleven el prefijo `gh-<N>`.
- Description: Hoy `new_lifecycle_task.py` crea ramas `<type>/<project>/gh-<N>-<slug>`, y `aecb complete-task-pr` y `backlog.py` (`GH_ID_RE`, `gh-sync`) detectan la issue a partir de ese `gh-<N>`. Hay que quitar `gh` del nombre y mantener el vínculo con la issue por otra vía (por ejemplo `.governance/active-issue.json` o `Closes #N` en el cuerpo del PR), con paridad en `claude`.

## Idea 4: Renombrar los plugins `claude` y `claude-*`, nombres reservados en Claude Code

- Status: Implemented (2026-12-06, [ADR-0009](../02-adr/ADR_aecb_0009_plugin_naming_and_multi_addon_contract.md) — `aecb-agy`, `aecb-cc`, 7 packs `aecb-<perfil>`, `aecb-llm` y `aecb-secdev` pasando `claude plugin validate --profile directory` a `0` errores y `0` avisos)
- Sector: Plugin Claude Code / Marketplace
- DataType: `aecb-cc/.claude-plugin/plugin.json`, `aecb-cc/.claude-plugin/marketplace.json`, packs `aecb-<perfil>`, doctor (`DOC-19`/`DOC-20`), docs
- Objective: Que `claude plugin validate claude` pase sin errores y que el plugin no dependa de un nombre que Claude Code reserva.
- Description: Desde Claude Code 2.1.332, `claude plugin validate` rechaza los nombres `claude`, `claude-*`, `anthropic-*`, `cc-plugin-*` y similares (8 errores: `claude` y los packs `claude-go`, `claude-python`, `claude-java-spring`, `claude-angular`, `claude-network-infra`, `claude-shared`, `claude-extras`). El plugin instalado (`claude@aecb` 6.0.0) sigue cargando, pero hay que elegir un nombre propio (por ejemplo `aecb` y `aecb-<perfil>`), actualizar manifiestos, scripts de instalación, `aecb_doctor.py` (DOC-02, DOC-19 para detectar el nombre viejo como resto), docs y la reinstalación en los repos consumidores, con paridad en `antigravity`. Añadir también `claude plugin validate` al doctor y un `icon.png` cuadrado (aviso ICON_MISSING). Detectado al verificar la instalación desde home-lab el 2026-12-04 (doctor 15 PASS · 3 WARN · 0 FAIL).
