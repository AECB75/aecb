#!/usr/bin/env python3
"""Configuración, carga segura del puerto tracker y extracción de IDs de Linear (aecb-factory).

Python 3.12+ stdlib, coste 0 $. Compone ``tracker_adapter.py`` del núcleo (o el que
viva junto a este script) sin duplicarlo; si falta, opera degradado y fail-closed.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
from types import ModuleType
from typing import Any

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import factory_core_bridge as bridge  # noqa: E402

FACTORY_ROOT = _HERE.parent.parent
DEFAULT_TOKEN_ENV = "LINEAR_API_KEY"
DEFAULT_OUTBOX = ".agents/factory-linear-outbox.json"
DEFAULT_LABEL_PREFIX = "factory"
_KEY_TOKEN_ENV = "token_env"
TRUST_REPO_CORE_ENV = "AECB_FACTORY_TRUST_REPO_CORE"
STATE_TYPES: tuple[str, ...] = ("triage", "backlog", "unstarted", "started", "completed", "canceled")
EV_BRANCH = "branch_created"
EV_PR_OPENED = "pr_opened"
EV_PR_MERGED = "pr_merged"
EV_CI_FAILED = "ci_failed"
EV_CI_PASSED = "ci_passed"
EV_PROMOTED = "promoted"
EV_GATE_FAILED = "deploy_gate_failed"
EV_GATE_PASSED = "deploy_gate_passed"
EV_AUDIT_FAILED = "llm_audit_failed"
EV_RELEASED = "released"
EVENTS: tuple[str, ...] = (
    EV_BRANCH, EV_PR_OPENED, EV_PR_MERGED, EV_CI_FAILED, EV_CI_PASSED,
    EV_PROMOTED, EV_GATE_FAILED, EV_GATE_PASSED, EV_AUDIT_FAILED, EV_RELEASED,
)
_STARTED = "started"
DEFAULT_TRANSITIONS: dict[str, dict[str, str]] = {
    EV_BRANCH: {"name": "In Progress", "type": _STARTED},
    EV_PR_OPENED: {"name": "In Review", "type": _STARTED},
    EV_GATE_FAILED: {"name": "In Progress", "type": _STARTED},
    EV_RELEASED: {"name": "Done", "type": "completed"},
}
DEFAULT_COMMENT_EVENTS: tuple[str, ...] = tuple(e for e in EVENTS if e not in (EV_BRANCH, EV_CI_PASSED))
# Prefijos que parecen IDs de Linear pero son normas, ADRs o checks del propio ecosistema.
DENIED_PREFIXES = frozenset({
    "ADR", "AES", "CA", "CI", "CVE", "CWE", "DOC", "ECMA", "GPT", "HTTP", "IEEE", "ISO", "MD",
    "OWASP", "PEP", "PR", "REQ", "RF", "RFC", "RNF", "RSA", "SHA", "TLS", "UTF", "WCAG",
})
_ID_UPPER_RE = re.compile(r"(?<![A-Za-z0-9_])([A-Z][A-Z0-9]{1,9})-([1-9]\d{0,6})(?![A-Za-z0-9_])")
_ID_ANY_RE = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z][A-Za-z0-9]{1,9})-([1-9]\d{0,6})(?![A-Za-z0-9])")
_ID_TOKEN = r"[A-Za-z][A-Za-z0-9]{1,9}-[1-9]\d{0,6}"
_CLOSING_RE = re.compile(
    r"(?i)\b(close[sd]?|closing|fix(?:e[sd])?|fixing|resolve[sd]?|resolving|complete[sd]?|completing)"
    rf"\s*:?\s+({_ID_TOKEN}(?:\s*(?:,|&|\band\b|\by\b)?\s*{_ID_TOKEN})*)"
)


@dataclass(frozen=True)
class LinearFactoryConfig:
    """Configuración efectiva e inmutable de la integración Linear de la fábrica."""

    provider: str = "github"
    team_keys: tuple[str, ...] = ()
    transitions: Mapping[str, Mapping[str, str]] = field(default_factory=lambda: dict(DEFAULT_TRANSITIONS))
    comment_events: tuple[str, ...] = DEFAULT_COMMENT_EVENTS
    label_prefix: str = DEFAULT_LABEL_PREFIX
    create_bug_issues: bool = False
    project_id: str = ""
    outbox: str = DEFAULT_OUTBOX
    token_env: str = DEFAULT_TOKEN_ENV
    cost: str = "free"
    issue_cap: int = 250
    warn_at: int = 200
    source: str = "defecto"

    @property
    def enabled(self) -> bool:
        return self.provider in ("linear", "dual")

    def label(self, suffix: str) -> str:
        return f"{self.label_prefix}:{suffix}" if self.label_prefix else suffix

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["transitions"] = {k: dict(v) for k, v in self.transitions.items()}
        data["enabled"] = self.enabled
        return data


def _trusted_roots(home: Path | None = None) -> list[Path]:
    base = (home or Path.home()).expanduser()
    roots = [FACTORY_ROOT, base / ".gemini" / "config" / "plugins", base / ".claude" / "plugins"]
    for var in ("AECB_PLUGIN_ROOT", "CLAUDE_CONFIG_DIR", "CLAUDE_PLUGIN_ROOT"):
        raw = (os.environ.get(var) or "").strip()
        if raw:
            roots.append(Path(raw).expanduser())
    return [r.resolve() for r in roots]


def is_trusted_module(path: Path, home: Path | None = None, trust_repo: bool = False) -> bool:
    """Solo se ejecuta código del núcleo instalado; el del repo consumidor exige confianza explícita."""
    if trust_repo or (os.environ.get(TRUST_REPO_CORE_ENV) or "").strip() == "1":
        return True
    resolved = path.resolve()
    for root in _trusted_roots(home):
        try:
            resolved.relative_to(root)
            return True
        except ValueError:
            continue
    return False


def load_tracker_module(
    start: Path | None = None,
    home: Path | None = None,
    trust_repo: bool = False,
) -> ModuleType | None:
    """Importa ``tracker_adapter.py`` (junto al addon o en el núcleo instalado) sin copiarlo."""
    local = _HERE / "tracker_adapter.py"
    path = local if local.is_file() else bridge.detect_core(start, home).modules.tracker_adapter
    if path is None or not is_trusted_module(path, home, trust_repo):
        return None
    spec = importlib.util.spec_from_file_location("aecb_factory_tracker_adapter", path)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except (ImportError, OSError, SyntaxError):
        sys.modules.pop(spec.name, None)
        return None
    return module


def _read_project_tracker(repo: Path) -> dict[str, Any]:
    cfg_path = repo / ".governance" / "aecb.json"
    try:
        data = json.loads(cfg_path.read_text(encoding=bridge.ENCODING))
    except (OSError, ValueError):
        return {}
    tracker = data.get("tracker") if isinstance(data, dict) else None
    return tracker if isinstance(tracker, dict) else {}


def _dig(data: Mapping[str, Any], dotted: str, default: Any = None) -> Any:
    node: Any = data
    for part in dotted.split("."):
        if not isinstance(node, Mapping) or part not in node:
            return default
        node = node[part]
    return node


def _tracker_view(repo: Path, tracker_mod: ModuleType | None) -> tuple[dict[str, Any], str]:
    """Devuelve el subárbol ``tracker`` efectivo y su origen (núcleo por capas o fichero de proyecto)."""
    cfg_mod = getattr(tracker_mod, "aecb_config", None) if tracker_mod else None
    if cfg_mod is not None:
        layered = cfg_mod.load(repo)
        view: dict[str, Any] = {}
        for key in ("provider", "cost", "linear"):
            value = layered.get(f"tracker.{key}", None)
            if value is not None:
                view[key] = value
        token_env = layered.get("tracker.linear.token_env", None)
        if token_env:
            view.setdefault("linear", {})
            view["linear"] = {**view["linear"], _KEY_TOKEN_ENV: token_env}
        return view, "aecb_config"
    project = _read_project_tracker(repo)
    linear = dict(project.get("linear") or {}) if isinstance(project.get("linear"), dict) else {}
    linear.pop(_KEY_TOKEN_ENV, None)  # ENV_ONLY: el repo consumidor no puede redirigir credenciales
    linear.pop("api_url", None)
    return {**project, "linear": linear}, "proyecto (degradado)"


def _as_tuple(raw: Any) -> tuple[str, ...]:
    if isinstance(raw, str):
        return tuple(p.strip() for p in raw.split(",") if p.strip())
    if isinstance(raw, Sequence):
        return tuple(str(p).strip() for p in raw if str(p).strip())
    return ()


def _merge_transitions(raw: Any) -> dict[str, dict[str, str]]:
    merged = {k: dict(v) for k, v in DEFAULT_TRANSITIONS.items()}
    if not isinstance(raw, Mapping):
        return merged
    for event, spec in raw.items():
        if event not in EVENTS:
            continue
        if spec in (None, False, ""):
            merged.pop(event, None)
            continue
        if isinstance(spec, Mapping):
            state_type = str(spec.get("type") or "").strip().lower()
            clean = {"name": str(spec.get("name") or "").strip()}
            clean["type"] = state_type if state_type in STATE_TYPES else ""
            merged[event] = {k: v for k, v in clean.items() if v}
    return merged


def build_config(tracker: Mapping[str, Any], source: str = "defecto") -> LinearFactoryConfig:
    """Construye la configuración desde el subárbol ``tracker`` (sin red ni efectos laterales)."""
    linear = tracker.get("linear") if isinstance(tracker.get("linear"), Mapping) else {}
    factory = linear.get(DEFAULT_LABEL_PREFIX) if isinstance(linear.get(DEFAULT_LABEL_PREFIX), Mapping) else {}
    team_keys = tuple(k.upper() for k in (_as_tuple(factory.get("team_keys")) or _as_tuple(linear.get("team_key"))))
    comment_events = _as_tuple(factory.get("comment_events")) or DEFAULT_COMMENT_EVENTS
    token_env = str(linear.get(_KEY_TOKEN_ENV) or DEFAULT_TOKEN_ENV).strip()
    if not re.fullmatch(r"[A-Z_][A-Z0-9_]{0,63}", token_env):
        token_env = DEFAULT_TOKEN_ENV
    return LinearFactoryConfig(
        provider=str(tracker.get("provider") or "github").strip().lower(),
        team_keys=team_keys,
        transitions=_merge_transitions(factory.get("transitions")),
        comment_events=tuple(e for e in comment_events if e in EVENTS),
        label_prefix=str(factory.get("label_prefix", DEFAULT_LABEL_PREFIX) or "").strip(),
        create_bug_issues=bool(factory.get("create_bug_issues", False)),
        project_id=str(factory.get("project_id") or "").strip(),
        outbox=str(factory.get("outbox") or DEFAULT_OUTBOX).strip(),
        token_env=token_env,
        cost=str(tracker.get("cost") or "free").strip().lower(),
        issue_cap=int(_dig(linear, "issue_cap_hard", 250) or 250),
        warn_at=int(_dig(linear, "issue_cap_warn", 200) or 200),
        source=source,
    )


def resolve_config(
    repo: Path,
    tracker_mod: ModuleType | None = None,
    override: Path | None = None,
) -> LinearFactoryConfig:
    """Resuelve la configuración efectiva; ``override`` (JSON ``{"tracker": {...}}``) gana sobre todo."""
    view, source = _tracker_view(repo, tracker_mod)
    if override is not None:
        data = json.loads(override.read_text(encoding=bridge.ENCODING))
        extra = data.get("tracker") if isinstance(data, dict) else None
        if isinstance(extra, dict):
            extra_linear = dict(extra.get("linear") or {})
            extra_linear.pop(_KEY_TOKEN_ENV, None)
            view = {**view, **extra, "linear": {**dict(view.get("linear") or {}), **extra_linear}}
            source = f"{source}+override"
    return build_config(view, source)


def _accept(prefix: str, team_keys: Sequence[str]) -> bool:
    if team_keys:
        return prefix in team_keys
    return prefix not in DENIED_PREFIXES


def extract_ids(
    texts: Iterable[str],
    team_keys: Sequence[str] = (),
    allow_lowercase: bool = False,
) -> list[str]:
    """Extrae identificadores ``TEAM-123`` únicos y en orden de aparición.

    Con ``team_keys`` solo acepta esos prefijos; sin ellos descarta prefijos normativos
    (``ADR-12``, ``DOC-17``, ``UTF-8``...). Minúsculas solo con ``allow_lowercase`` (ramas).
    """
    pattern = _ID_ANY_RE if allow_lowercase else _ID_UPPER_RE
    keys = tuple(k.upper() for k in team_keys)
    seen: list[str] = []
    for text in texts:
        for prefix, number in pattern.findall(text or ""):
            ident = f"{prefix.upper()}-{number}"
            if _accept(prefix.upper(), keys) and ident not in seen:
                seen.append(ident)
    return seen


def extract_branch_ids(branch: str, team_keys: Sequence[str] = ()) -> list[str]:
    """IDs en nombres de rama (``feat/aecb/aec-42-login`` -> ``AEC-42``)."""
    return extract_ids([branch.replace("/", " ")], team_keys, allow_lowercase=True)


def closing_ids(text: str, team_keys: Sequence[str] = ()) -> list[str]:
    """IDs precedidos por palabras mágicas de cierre de Linear (``Fixes AEC-1``, ``Closes AEC-2``)."""
    found: list[str] = []
    for _verb, group in _CLOSING_RE.findall(text or ""):
        for ident in extract_ids([group], team_keys, allow_lowercase=True):
            if ident not in found:
                found.append(ident)
    return found


def format_magic_refs(ids: Sequence[str], closing: bool = True) -> list[str]:
    """Líneas para cuerpo de PR que la integración GitHub de Linear entiende (cierre o referencia)."""
    verb = "Fixes" if closing else "Refs"
    return [f"{verb} {ident}" for ident in ids]
