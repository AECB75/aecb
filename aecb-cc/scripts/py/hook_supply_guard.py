#!/usr/bin/env python3
"""
Guarda de comandos de cadena de suministro (hook_supply_guard.py), guarda ``supply`` de hook_pretool.py.

Complementa a hook_safety.py (borrados y destrucción) con lo que rompe la cadena
de suministro o desactiva controles:

- Ejecución remota sin verificar: ``curl|bash``, ``wget|sh``, ``bash <(curl ...)``,
  ``iwr|iex``, ``Invoke-Expression`` sobre una descarga.
- TLS desactivado: ``curl -k``/``--insecure``, ``wget --no-check-certificate``,
  ``NODE_TLS_REJECT_UNAUTHORIZED=0``, ``GIT_SSL_NO_VERIFY``, ``http.sslVerify false``,
  ``--trusted-host``, ``strict-ssl false``. ``-k`` solo cuenta con ``curl``:
  ``pytest -k``, ``sort -k`` o ``ssh-keygen -k`` no se tocan.
- Hooks saltados: ``GIT_HOOKS_BYPASS=1``, ``git commit|push|merge --no-verify``
  (``git commit -n``) y ``AECB_CI_SKIP=1``.
- Índices de paquetes: ``http://`` o fuera de ``allowed_registries``; con
  ``require_pinned_installs``, ``git+https://`` sin SHA de 40 caracteres.

Severidad según la política (security_policy.py, solo endurecer): ``off`` no
decide; ``warn`` deniega lo crítico y pregunta (``ask``) por ``--no-verify``,
``AECB_CI_SKIP`` y registros HTTPS no permitidos; ``enforce`` lo deniega todo.
Cada decisión deja un ``security-event`` (security_events.py).

Defensa en profundidad, no frontera: una regex se evade (``base64 -d | sh``).

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

from pathlib import Path
import re
import shlex
import sys
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))


if TYPE_CHECKING:  # pragma: no cover
    import security_policy as sp

DENY = "deny"
ASK = "ask"
CRITICAL = "critical"
REVIEW = "review"
PREFIX = "[SUPPLY-GUARD]"

_FETCH = r"(?:curl|wget|iwr|irm|Invoke-WebRequest|Invoke-RestMethod)"
_SHELLS = (r"(?:sudo\s+)?(?:ba|z|k|da|fi)?sh\b|pwsh\b|powershell\b|iex\b|Invoke-Expression\b|"
           r"(?:python3?|perl|ruby|node)(?:\s+-)?\s*(?:$|[;&|)])")
R_REMOTE = "ejecución remota sin verificar"
R_TLS = "TLS desactivado"
CRITICAL_PATTERNS: Tuple[Tuple[str, re.Pattern], ...] = (
    (R_REMOTE, re.compile(rf"\b{_FETCH}\b[^|;]*\|\s*(?:{_SHELLS})", re.I)),
    (R_REMOTE, re.compile(rf"\b(?:ba|z)?sh\s+<\(\s*{_FETCH}\b", re.I)),
    (R_REMOTE, re.compile(
        rf"\b(?:iex|Invoke-Expression)\b\s*\(?\s*(?:\(?\s*{_FETCH}\b|.*DownloadString)", re.I)),
    (R_TLS, re.compile(r"\bNODE_TLS_REJECT_UNAUTHORIZED\s*=\s*['\"]?0\b")),
    (R_TLS, re.compile(r"\bGIT_SSL_NO_VERIFY\s*=\s*['\"]?(?:1|true)\b", re.I)),
    (R_TLS, re.compile(r"\bPYTHONHTTPSVERIFY\s*=\s*['\"]?0\b")),
    (R_TLS, re.compile(r"\bgit\b.*\bconfig\b.*\bhttp\.sslVerify\s+(?:false|0)\b", re.I)),
    (R_TLS, re.compile(r"\b(?:npm|pnpm|yarn)\b.*\bconfig\s+set\s+strict-ssl\s+false\b", re.I)),
    (R_TLS, re.compile(r"--trusted-host\b")),
    ("hooks de git saltados", re.compile(r"\bGIT_HOOKS_BYPASS\s*=\s*['\"]?1\b")),
)
REVIEW_PATTERNS: Tuple[Tuple[str, re.Pattern], ...] = (
    ("CI local saltada", re.compile(r"\bAECB_CI_SKIP\s*=\s*['\"]?1\b")),
)
# Filtro barato: sin ninguna de estas palabras no hace falta cargar la política.
PREFILTER = re.compile(r"curl|wget|iwr|irm|iex|invoke-|tls|ssl|verify|trusted-host|bypass|git\b.*\bcommit|"
                       r"ci_skip|pip|\buv\b|poetry|npm|pnpm|yarn|\bbun\b", re.I)
SEGMENT_SPLIT = re.compile(r"\s*(?:&&|\|\||;|\||\r?\n)\s*")
_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_GIT_OPTS_WITH_VALUE = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--config-env"})
_INDEX_FLAGS = frozenset({"--index-url", "-i", "--extra-index-url", "--registry", "--find-links", "-f"})
_INSTALLERS = frozenset({"pip", "pip3", "uv", "poetry", "pipx", "npm", "pnpm", "yarn", "bun"})
_SHA40 = re.compile(r"@[0-9a-f]{40}\b")


def _words(segment: str) -> List[str]:
    try:
        words = shlex.split(segment, posix=True)
    except ValueError:
        words = segment.split()
    while words and (words[0] in ("sudo", "env", "command", "exec") or _ASSIGN.match(words[0])):
        words = words[1:]
    return words


def _tool(words: Sequence[str]) -> str:
    return words[0].lower().replace("\\", "/").rsplit("/", 1)[-1].removesuffix(".exe") if words else ""


def _curl_insecure(tool: str, words: Sequence[str]) -> bool:
    if tool == "curl":
        return any(w == "--insecure" or (re.fullmatch(r"-[A-Za-z]+", w) and "k" in w) for w in words[1:])
    return tool == "wget" and "--no-check-certificate" in words[1:]


def _git_subcommand(words: Sequence[str]) -> Tuple[str, Sequence[str]]:
    """Devuelve (subcomando, args) saltando opciones globales de git (p. ej. -C dir, -c k=v)."""
    i = 1
    while i < len(words):
        word = words[i]
        if word == "--":
            break
        if word in _GIT_OPTS_WITH_VALUE:
            i += 2
        elif word.startswith("-"):
            i += 1
        else:
            return word, words[i + 1:]
    return "", ()


def _git_no_verify(tool: str, words: Sequence[str]) -> bool:
    if tool != "git":
        return False
    sub, sub_args = _git_subcommand(words)
    if sub not in ("commit", "push", "merge", "rebase", "cherry-pick", "am"):
        return False
    flags: List[str] = []
    for arg in sub_args:
        if arg == "--":
            break
        flags.append(arg)
    return "--no-verify" in flags or (sub == "commit" and any(re.fullmatch(r"-[a-zA-Z]*n[a-zA-Z]*", w) for w in flags))


def _index_urls(words: Sequence[str]) -> List[str]:
    urls = []
    for i, word in enumerate(words):
        if word in _INDEX_FLAGS and i + 1 < len(words):
            urls.append(words[i + 1])
        elif "=" in word and word.split("=", 1)[0] in _INDEX_FLAGS:
            urls.append(word.split("=", 1)[1])
    return urls


def _registry_issue(tool: str, words: Sequence[str], policy: sp.SecurityPolicy) -> Optional[Tuple[str, str]]:
    if tool not in _INSTALLERS and not (tool.startswith("python") and "pip" in words[1:3]):
        return None
    for url in _index_urls(words):
        if url.lower().startswith("http://"):
            return CRITICAL, f"índice de paquetes sin TLS ({url})"
        if url.lower().startswith("https://"):
            import security_policy as sp  # noqa: PLC0415,F811 - carga perezosa

            if not sp.is_allowed_registry(url, policy.allowed_registries):
                return REVIEW, f"índice fuera de allowed_registries ({url})"
    if policy.require_pinned_installs:
        unpinned = [w for w in words if w.startswith("git+") and not _SHA40.search(w)]
        if unpinned:
            return REVIEW, f"dependencia git sin SHA fijado ({unpinned[0]})"
    return None


def segment_issues(segment: str, policy: sp.SecurityPolicy) -> List[Tuple[str, str]]:
    words = _words(segment)
    tool = _tool(words)
    issues: List[Tuple[str, str]] = []
    if _curl_insecure(tool, words):
        issues.append((CRITICAL, f"TLS desactivado en {tool}"))
    if _git_no_verify(tool, words):
        issues.append((REVIEW, "hooks de git saltados (--no-verify)"))
    registry = _registry_issue(tool, words, policy)
    if registry:
        issues.append(registry)
    return issues


# Comandos cuyo texto entre comillas es solo texto (mensajes de commit, títulos de PR).
TEXT_TOOLS = frozenset({"git", "echo", "printf", "gh"})
_QUOTED = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")
_SHELL_OPS = frozenset({"&&", "||", ";", "|", "\n", "\r\n"})
_SHELL_TOKEN = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"|&&|\|\||\r?\n|[;|]")


def _split_shell_ops(command: str) -> List[Tuple[str, str]]:
    """Divide un comando por &&, ||, ;, | y saltos de línea respetando comillas."""
    parts: List[Tuple[str, str]] = []
    start = 0
    for match in _SHELL_TOKEN.finditer(command):
        tok = match.group(0)
        if tok in _SHELL_OPS:
            parts.append((command[start:match.start()], tok))
            start = match.end()
    if start < len(command):
        parts.append((command[start:], ""))
    return parts


def _is_text_segment(segment: str, next_op: str) -> bool:
    if next_op == "|" or "$(" in segment or "`" in segment or _ASSIGN.match(segment.lstrip()):
        return False
    words = _words(segment)
    tool = _tool(words)
    if tool not in TEXT_TOOLS:
        return False
    return not (tool == "git" and _git_subcommand(words)[0] == "config")


def _scannable(command: str) -> str:
    """Quita el texto entre comillas solo en segmentos cuyo comando lo usa como texto."""
    out: List[str] = []
    for segment, op in _split_shell_ops(command):
        out.append(_QUOTED.sub("''", segment) if _is_text_segment(segment, op) else segment)
        out.append(op)
    return "".join(out)


def find_issues(command: str, policy: sp.SecurityPolicy) -> List[Tuple[str, str]]:
    """(nivel, motivo) de cada riesgo del comando; vacío si no hay ninguno."""
    command = _scannable(command)
    issues = [(CRITICAL, name) for name, pattern in CRITICAL_PATTERNS if pattern.search(command)]
    issues += [(REVIEW, name) for name, pattern in REVIEW_PATTERNS if pattern.search(command)]
    for segment, _ in _split_shell_ops(command):
        if segment.strip():
            issues.extend(segment_issues(segment, policy))
    return issues


def decide(command: str, policy: sp.SecurityPolicy) -> Optional[Tuple[str, str]]:
    """(deny|ask, motivo) según la política, o None."""
    import security_policy as sp  # noqa: PLC0415,F811 - carga perezosa: el hook no paga la política si no hace falta
    if not command or policy.mode == sp.MODE_OFF:
        return None
    issues = find_issues(command, policy)
    if not issues:
        return None
    blocking = any(level == CRITICAL for level, _ in issues) or policy.enforcing
    reasons = "; ".join(dict.fromkeys(reason for _, reason in issues))
    verdict = DENY if blocking else ASK
    tail = "" if blocking else " ¿Confirmas que es intencionado?"
    return verdict, f"{PREFIX} {reasons} (modo {policy.mode}).{tail}"


def project_root(payload: Dict[str, Any]) -> Path:
    import security_policy as sp  # noqa: PLC0415,F811

    cwd = payload.get("cwd") if isinstance(payload, dict) else None
    return sp._git_root(Path(cwd) if isinstance(cwd, str) and cwd else Path.cwd())  # noqa: SLF001


def guard(payload: Dict[str, Any], command: str, agent: str) -> Optional[Tuple[str, str]]:
    """Punto de entrada del despachador: decide y registra el security-event."""
    if not command or not PREFILTER.search(command):
        return None
    import security_policy as sp  # noqa: PLC0415,F811

    root = project_root(payload)
    decision = decide(command, sp.load_policy(root).policy)
    if decision:
        import security_events  # noqa: PLC0415 - solo si hay algo que registrar

        security_events.emit("tool_guard", "hook_supply_guard", decision[1],
                             "denied" if decision[0] == DENY else "warned", root,
                             resource_id=command, actor_id=agent,
                             correlation=str(payload.get("session_id") or ""))
    return decision
