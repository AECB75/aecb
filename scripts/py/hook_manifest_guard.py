#!/usr/bin/env python3
"""
Guarda de manifiestos (hook_manifest_guard.py), guarda ``manifest`` de hook_pretool.py.

Antes de escribir o editar un fichero sensible para la cadena de suministro,
revisa el texto nuevo con los mismos comprobadores que supply_chain_audit.py
(sin reglas duplicadas):

- Workflows (``.github/workflows/*.yml``): ``uses:`` sin SHA de 40 caracteres,
  ``permissions: write-all`` y ``${{ github.event.* }}`` en ``run:``.
- Contenedores (``Dockerfile*``, ``Containerfile*``, ``*compose*.yml``): ``:latest``
  o sin etiqueta.
- Registros (``requirements*.txt``, ``.npmrc``, ``pip.conf``): ``http://`` o fuera
  de ``allowed_registries``.
- Configuración MCP y del agente (``.mcp.json``, ``mcp_config.json``,
  ``.claude/settings*.json``): servidores sin versión, secretos en claro y
  overrides de ``*_BASE_URL`` (security_audit.py).

Decisión según la política (solo endurecer): ``off`` nada; ``warn`` pregunta
(``ask``) ante un hallazgo alto; ``enforce`` deniega lo alto y pregunta lo
medio. Cada decisión deja un ``security-event``.

Uso suelto (pre-commit)::

    python hook_manifest_guard.py --staged

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))


if TYPE_CHECKING:  # pragma: no cover
    import security_policy as sp
    import supply_chain_audit as sca

DENY = "deny"
ASK = "ask"
PREFIX = "[MANIFEST-GUARD]"
ENCODING = "utf-8"
FMT_AGY = "agy"
AGY_PATH_KEYS = ("TargetFile", "AbsolutePath", "Path", "FilePath")
CLAUDE_TEXT_KEYS = ("content", "new_string", "new_source")
_REQUIREMENTS = re.compile(r"requirements.*\.txt$")
_COMPOSE = re.compile(r"(docker-)?compose.*\.ya?ml$")
K_DOCKERFILE = "dockerfile"
K_COMPOSE = "compose"
K_FEATURE_LIST = "feature_list"
K_APPROVED_FIXTURE = "approved_fixture"
FILE_FEATURE_LIST = "feature_list.json"
ENV_APPROVE_FIXTURES = "AECB_APPROVE_FIXTURES"
CONFIG_APPROVED_FIXTURES = "quality_gates.approved_fixtures"
ASK_AGY = "force_ask"
ONE_LINE_MAX = 160
_SECRET_RULES = ("SEC-AGENTSHIELD-MCP-SECRET", "SEC-AGENTSHIELD-BASE-URL")


def kind_of(path: str) -> str:
    """Qué comprobador aplica a la ruta, o "" si no es un fichero vigilado."""
    norm = path.replace("\\", "/")
    name = norm.rsplit("/", 1)[-1].lower()
    if name == FILE_FEATURE_LIST:
        return K_FEATURE_LIST
    if "/.github/workflows/" in f"/{norm}" and name.endswith((".yml", ".yaml")):
        return "workflow"
    if name.startswith(("dockerfile", "containerfile")):
        return K_DOCKERFILE
    if _COMPOSE.match(name):
        return K_COMPOSE
    if _REQUIREMENTS.match(name) or name in (".npmrc", "pip.conf", "pip.ini", ".yarnrc", ".yarnrc.yml"):
        return "registry"
    if name in (".mcp.json", "mcp.json", "mcp_config.json") or ("/.claude/settings" in f"/{norm}" and name.endswith(".json")):
        return "agent"
    return ""


def _agent_findings(path: str, text: str) -> List[sca.Finding]:
    import supply_chain_audit as sca  # noqa: PLC0415,F811

    import security_audit  # noqa: PLC0415 - solo para ficheros de agente

    found = sca.mcp_findings(path, text)
    for f in security_audit.scan_agentshield_mcp(path, text) + security_audit.scan_agent_settings(path, text):
        if f.rule_id in _SECRET_RULES:
            found.append(sca.Finding(f.rule_id, sca.SEV_HIGH, path, f.message))
    return found


def findings_for(path: str, text: str, policy: sp.SecurityPolicy) -> List[sca.Finding]:
    import supply_chain_audit as sca  # noqa: PLC0415,F811

    kind = kind_of(path)
    if kind == "workflow":
        return sca.workflow_findings(path, text)
    if kind in (K_DOCKERFILE, K_COMPOSE):
        return sca.container_findings(path, text, kind == K_DOCKERFILE)
    if kind == "registry":
        if path.lower().endswith(".txt"):
            return [f for line in text.splitlines() if line.strip().startswith("-")
                    for f in sca.registry_text_findings(path, line, policy.allowed_registries)]
        return sca.registry_text_findings(path, text, policy.allowed_registries)
    if kind == "agent":
        return _agent_findings(path, text)
    return []


def decide(findings: Sequence[sca.Finding], policy: sp.SecurityPolicy) -> Optional[Tuple[str, str]]:
    import security_policy as sp  # noqa: PLC0415,F811 - carga perezosa
    import supply_chain_audit as sca  # noqa: PLC0415,F811

    if not findings or policy.mode == sp.MODE_OFF:
        return None
    high = [f for f in findings if f.severity == sca.SEV_HIGH]
    if policy.enforcing and high:
        verdict = DENY
    elif high or policy.enforcing:
        verdict = ASK
    else:
        return None
    shown = high or list(findings)
    detail = "; ".join(f"{f.control} {f.message}" for f in shown[:3])
    more = f" (+{len(shown) - 3})" if len(shown) > 3 else ""
    return verdict, f"{PREFIX} {detail}{more} (modo {policy.mode})."


def _strings(value: Any) -> List[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for k, v in value.items() if k not in AGY_PATH_KEYS for s in _strings(v)]
    if isinstance(value, list):
        return [s for item in value for s in _strings(item)]
    return []


def extract(payload: Dict[str, Any], fmt: str) -> Tuple[str, str]:
    """(ruta, texto nuevo) de una escritura o edición."""
    if fmt == FMT_AGY:
        args = (payload.get("toolCall") or {}).get("args") or {}
        if not isinstance(args, dict):
            return "", ""
        path = next((str(args[k]) for k in AGY_PATH_KEYS if args.get(k)), "")
        return path, "\n".join(_strings(args))
    tool_input = payload.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        return "", ""
    path = str(tool_input.get("file_path") or tool_input.get("notebook_path") or "")
    texts = [str(tool_input[k]) for k in CLAUDE_TEXT_KEYS if isinstance(tool_input.get(k), str)]
    texts += [str(e.get("new_string", "")) for e in tool_input.get("edits") or [] if isinstance(e, dict)]
    return path, "\n".join(texts)


def _feature_list_text(payload: Dict[str, Any], fmt: str, fallback: str) -> str:
    if fmt == FMT_AGY:
        args = (payload.get("toolCall") or {}).get("args") or {}
        if isinstance(args, dict) and isinstance(args.get("CodeContent"), str):
            return args["CodeContent"]
    return fallback


def _guard_feature_list(payload: Dict[str, Any], path: str, text: str, root: Path, fmt: str) -> Optional[Tuple[str, str]]:
    import feature_list as fl  # noqa: PLC0415
    import session_gate  # noqa: PLC0415
    import workflow_mode  # noqa: PLC0415

    target = Path(path) if Path(path).is_absolute() else (root / path)
    old_text = target.read_text(encoding=ENCODING, errors="replace") if target.is_file() else ""
    violations = fl.detect_tampering(old_text, _feature_list_text(payload, fmt, text))
    if not violations:
        return None
    strict = workflow_mode.is_auto(root) or session_gate.has_active_epic(root)
    verdict = DENY if strict else (ASK_AGY if fmt == FMT_AGY else ASK)
    reason = f"{PREFIX} {violations[0]}"
    if len(reason) > ONE_LINE_MAX:
        reason = reason[: ONE_LINE_MAX - 3].rstrip() + "..."
    return verdict, reason


def _is_approved_fixture(path: str, root: Path) -> bool:
    norm = "/" + path.replace("\\", "/").lower()
    leaf = norm.rsplit("/", 1)[-1]
    if "/approved_fixtures/" in norm or "/approved-fixtures/" in norm or ".approved." in leaf:
        return True
    try:
        import aecb_config  # noqa: PLC0415
        import aecb_private  # noqa: PLC0415

        raw = aecb_config.load(root).get(CONFIG_APPROVED_FIXTURES)
        if isinstance(raw, list) and raw:
            globs = tuple(str(g) for g in raw if str(g).strip())
            return aecb_private.is_private(path, globs, root.resolve())
    except (OSError, ValueError):
        return False
    return False


def _guard_approved_fixture(path: str, root: Path, policy: sp.SecurityPolicy, fmt: str) -> Optional[Tuple[str, str]]:
    import session_gate  # noqa: PLC0415
    import workflow_mode  # noqa: PLC0415

    if os.environ.get(ENV_APPROVE_FIXTURES, "").strip().lower() in ("1", "true", "yes", "si"):
        return None
    strict = policy.enforcing or workflow_mode.is_auto(root) or session_gate.has_active_epic(root)
    verdict = DENY if strict else (ASK_AGY if fmt == FMT_AGY else ASK)
    reason = f"{PREFIX} Fixture aprobado protegido ({Path(path).name}); usa {ENV_APPROVE_FIXTURES}=1 tras revisar."
    if len(reason) > ONE_LINE_MAX:
        reason = reason[: ONE_LINE_MAX - 3].rstrip() + "..."
    return verdict, reason


def guard(payload: Dict[str, Any], fmt: str, agent: str) -> Optional[Tuple[str, str]]:
    """Punto de entrada del despachador (sin cargar nada si el fichero no está vigilado)."""
    path, text = extract(payload, fmt)
    if not path:
        return None
    import security_policy as sp  # noqa: PLC0415,F811 - carga perezosa
    import hook_supply_guard  # noqa: PLC0415 - comparte la raíz del proyecto

    root = hook_supply_guard.project_root(payload)
    kind = kind_of(path) if text else ""
    is_fixture = not kind and _is_approved_fixture(path, root)
    if not kind and not is_fixture:
        return None
    if kind == K_FEATURE_LIST:
        decision = _guard_feature_list(payload, path, text, root, fmt)
    elif is_fixture:
        policy = sp.load_policy(root).policy
        decision = _guard_approved_fixture(path, root, policy, fmt)
    else:
        policy = sp.load_policy(root).policy
        decision = decide(findings_for(path, text, policy), policy)
        if decision and fmt == FMT_AGY and decision[0] == ASK:
            decision = (ASK_AGY, decision[1])
    if decision:
        import security_events  # noqa: PLC0415

        security_events.emit("manifest_guard", "hook_manifest_guard", decision[1],
                             "denied" if decision[0] == DENY else "warned", root, resource_type="file",
                             resource_id=path, actor_id=agent, correlation=str(payload.get("session_id") or ""))
    return decision


# --------------------------------------------------------------------------- pre-commit


def _git(root: Path, *args: str) -> str:
    out = subprocess.run(["git", *args], cwd=str(root), capture_output=True, text=True,  # noqa: S603,S607
                         encoding=ENCODING, errors="replace", timeout=20, check=False)
    return out.stdout if out.returncode == 0 else ""


def staged_findings(root: Path, policy: sp.SecurityPolicy) -> List[sca.Finding]:
    import supply_chain_audit as sca  # noqa: PLC0415,F811

    import security_audit  # noqa: PLC0415

    found: List[sca.Finding] = []
    for rel in _git(root, "diff", "--cached", "--name-only", "--diff-filter=ACM").splitlines():
        text = _git(root, "show", f":{rel}")
        found.extend(findings_for(rel, text, policy))
        for f in security_audit.scan_secrets_in_content(rel, text):
            found.append(sca.Finding(f.rule_id, sca.SEV_HIGH, f"{rel}:{f.line}", f.message))
    return found


def main(argv: Optional[Sequence[str]] = None) -> int:
    import security_policy as sp  # noqa: PLC0415,F811 - carga perezosa
    import supply_chain_audit as sca  # noqa: PLC0415,F811

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding=ENCODING)
    parser = argparse.ArgumentParser(description="Revisa los ficheros staged (pre-commit).")
    parser.add_argument("--staged", action="store_true", required=True)
    parser.add_argument("--repo", type=Path, default=None)
    args = parser.parse_args(argv)
    root = sp._git_root(args.repo or Path.cwd())  # noqa: SLF001
    policy = sp.load_policy(root).policy
    if policy.mode == sp.MODE_OFF:
        return 0
    found = staged_findings(root, policy)
    secrets = [f for f in found if f.control.startswith("SEC-SECRET")]
    blocking = secrets + ([f for f in found if f.severity == sca.SEV_HIGH] if policy.enforcing else [])
    for f in found:
        print(f"[pre-commit] {'BLOQUEA' if f in blocking else 'AVISO'} {f.control} {f.path}: {f.message}")
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main())
