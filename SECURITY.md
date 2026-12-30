<!-- security-md: v1 · revisado: 2026-12-20 · generado por security_md.py desde .governance/security-surface.json: no editar a mano -->

# Política de seguridad de `aecb`

## 1. Alcance

Cubre:

- Plugins de harness `aecb-cc` (Claude Code) y `aecb-agy` (Antigravity): hooks, reglas, skills, agentes y comandos.
- Addons opcionales `aecb-llm`, `aecb-secdev` y `aecb-factory`.
- Motor 100 % Python 3.12+ en `scripts/py/` y `aecb-factory/scripts/py/`, instalador `install.py`, `pyproject.toml` y scripts Python en `skills/*/scripts/`.
- Plantillas de gobernanza y de ciclo de vida que se copian a otros repos.

No cubre:

- Los repos que consumen aecb: cada uno tiene su propio `SECURITY.md`.
- Claude Code, Antigravity, Ollama y los modelos: se reportan a sus responsables.
- Configuración privada de cada máquina (`AECB_ENV_DIR`, `env.json`).

## 2. Versiones soportadas

| Versión | Soportada |
| :--- | :--- |
| 6.x (última minor) | Sí |
| < 6.0 | No |

## 3. Cómo reportar una vulnerabilidad

Usa el reporte privado de GitHub: [Report a vulnerability](https://github.com/AECB75/aecb/security/advisories/new). Solo el mantenedor ve el informe hasta que se publique el aviso. No abras una issue pública ni un PR con los detalles.

Incluye el componente, la ruta o el fichero, los pasos para reproducirlo y el impacto que esperas.

**No incluyas** secretos, tokens, contraseñas, dominios o IPs reales, ni datos personales. Si la prueba los necesita, descríbelos («un JWT válido de un usuario sin rol») en lugar de pegarlos.

## 4. Qué esperar

| Severidad (CVSS 4.0) | Acuse | Corrección o mitigación |
| :--- | :--- | :--- |
| Crítica | 72 h | 7 días |
| Alta | 72 h | 30 días |
| Media | 72 h | 90 días |
| Baja | 72 h | Backlog |

Los plazos son orientativos: el proyecto lo mantiene una sola persona. Cada hallazgo confirmado se clasifica con OWASP Top 10:2025 y CWE y se registra en `SECURITY_BACKLOG.md`. La corrección se publica antes que los detalles.

## 5. Superficie expuesta

| Componente | Exposición | Autenticación | Datos |
| :--- | :--- | :--- | :--- |
| `aecb-cc / aecb-agy` | No escucha en red: hooks que se ejecutan en la máquina del desarrollador en cada sesión de agente | No aplica (permisos del usuario local) | Estado del backlog en `.git/aecb-backlog/state.json` (o respaldo SQLite opt-in `state.db`), trazas redactadas en `.agents/` e instintos en el directorio de datos del usuario |
| `aecb-llm` | Servidor MCP por stdio hacia un endpoint compatible con OpenAI (por defecto Ollama en `127.0.0.1`); proxy MCP opcional apagado por defecto | Token del endpoint si lo exige (variable configurable) | Benchmarks y resultados de delegación en local |
| `aecb-secdev` | No escucha en red: skills y plantillas de desarrollo seguro | No aplica | Evidencias sanitizadas en el repo que lo usa |
| `aecb-factory` | No escucha en red salvo ejecución explícita de `factory_deploy_gate.py` contra URLs HTTP/HTTPS declaradas por el usuario (timeout 1..10s) | No aplica (secretos delegados en `from_secret:` dentro de plantillas CI y `${STITCH_API_KEY}`) | Workflow de implementación (17 skills, 14 comandos, rules, plantillas lifecycle), manifiestos de tarjetas, borradores LLM untrusted y refs locales Git |
| `scripts e instaladores` | No escucha en red; Python 3.12+ stdlib pura sin dependencias obligatorias de npm ni PyPI (solo adaptador opcional `google-antigravity`) | `gh` autenticado del usuario para issues y PR | Ninguno propio |

## 6. Secretos

Ningún secreto vive en este repositorio. Las claves se leen del entorno del usuario o de su `env.json` privado (`AECB_ENV_DIR`), fuera de git.

Una clave filtrada se revoca en su proveedor (GitHub, Anthropic, Google) y se sustituye en el entorno local; aecb no guarda copias.

| Componente | Variables (solo nombres) |
| :--- | :--- |
| `aecb-llm` | `ANTHROPIC_AUTH_TOKEN` |
| `scripts e instaladores` | `GH_TOKEN`, `ANTHROPIC_API_KEY` |

Si un secreto se filtra: rótalo primero, revoca las sesiones o tokens que firmaba, y después abre el reporte por el canal de la sección 3 sin incluir su valor.

## 7. Riesgos aceptados y hallazgos abiertos

- Cadena de suministro: los hooks se ejecutan con los permisos del usuario en cada sesión. Instala solo desde este repo o desde el marketplace `aecb`, y revisa los cambios de `hooks.json` antes de actualizar.
- Prompt injection: las skills leen ficheros, issues y páginas web; la regla Tier 1 los trata como datos, no como instrucciones.

## 8. Controles automáticos

- Hooks de aecb en cada sesión de agente: guardia de cadena de suministro y comandos peligrosos (`PreToolUse`).
- `security_audit.py`, `supply_chain_audit.py` y `sast_adapters.py` (pasos de `ci_local`).
- `security_governance.py`: política `.governance/aecb-security.json` y `EXCEPTIONS.md` (DOC-18).
- `security_md.py check`: este fichero existe, coincide con su manifiesto, no filtra datos y está revisado (DOC-21).
- `language_purity.py`: pureza 100 % Python 3.12+ sin scripts auxiliares `.ps1`, `.sh`, `.js` ni `.ts`.
- `security_audit.py` (`SEC-HTML-XSS`): escaneo estático anti-XSS en informes `--html` autocontenidos.
- `ci_local.py`: pytest, `markdown_lint.py`, paridad de plugins y espejo de `sync_harness.py`.
