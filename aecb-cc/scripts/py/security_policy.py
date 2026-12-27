#!/usr/bin/env python3
"""
Política de seguridad como código (security_policy.py).

Carga la política efectiva de un repo a partir de dos fuentes:

1. **Capa de confianza** (la máquina): clave ``security`` de ``env.json``
   (``AECB_ENV_DIR``) y variables ``AECB_SECURITY_*``, que ganan a ``env.json``.
2. **Capa del repo**: ``.governance/aecb-security.json`` en el repo consumidor.

Regla "solo endurecer": el repo solo puede hacer la política más estricta
(subir ``mode``, activar ``fail_closed_on_missing``, añadir herramientas
obligatorias, quitar registros permitidos). Si intenta relajarla, ese valor se
ignora y se devuelve un aviso que el doctor (DOC-18) muestra. Relajar solo se
puede desde la capa de confianza.

Uso::

    python security_policy.py show [--repo <raíz>]

EXCEPTIONS.md y el check DOC-18 están en security_governance.py.

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field, replace
import json
import os
from pathlib import Path
import sys
from typing import Any
from collections.abc import Mapping, Sequence
import urllib.parse

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_config  # noqa: E402

ENCODING = "utf-8"
SCHEMA_VERSION = 1
POLICY_FILE = Path(".governance") / "aecb-security.json"
ENV_KEY = "security"
VAR_PREFIX = "AECB_SECURITY_"

MODE_OFF = "off"
MODE_WARN = "warn"
MODE_ENFORCE = "enforce"
MODES: tuple[str, ...] = (MODE_OFF, MODE_WARN, MODE_ENFORCE)

STATUS_PASS = "PASS"
STATUS_WARN = "WARN"
STATUS_FAIL = "FAIL"
STATUS_SKIP = "SKIP"

DEFAULT_SECURITY_DIR = "doc/00-governance/security"
DEFAULT_EXCEPTIONS = f"{DEFAULT_SECURITY_DIR}/EXCEPTIONS.md"
DEFAULT_MATRIX = f"{DEFAULT_SECURITY_DIR}/VERIFICATION_MATRIX.md"
DEFAULT_REGISTRIES: tuple[str, ...] = (
    "https://pypi.org/simple",
    "https://files.pythonhosted.org",
    "https://registry.npmjs.org",
    "https://repo.maven.apache.org",
    "https://proxy.golang.org",
)
_DEFAULT_HTTPS_PORT = 443


def _has_forbidden_url_chars(raw: str) -> bool:
    return "\\" in raw or any(ord(c) < 0x20 or ord(c) == 0x7F or c.isspace() for c in raw)


def _parse_registry_url(
    raw: str, *, allow_query_fragment: bool = True
) -> tuple[str, str, int, tuple[str, ...]] | None:
    """Analiza una URL HTTPS de registro y devuelve (scheme, host, port, path_segments) o None."""
    if not isinstance(raw, str) or not raw or _has_forbidden_url_chars(raw):
        return None
    try:
        parsed = urllib.parse.urlsplit(raw)
    except ValueError:
        return None
    scheme = parsed.scheme.lower()
    if scheme != "https":
        return None
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        return None
    if parsed.netloc.endswith(":"):
        return None
    host = parsed.hostname
    if not host:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    if port is not None and not (1 <= port <= 65535):
        return None
    if not allow_query_fragment and (parsed.query or parsed.fragment):
        return None
    segments: list[str] = []
    for seg in parsed.path.split("/"):
        if not seg:
            continue
        decoded = urllib.parse.unquote(seg)
        if (
            seg in (".", "..")
            or decoded in (".", "..")
            or "/" in decoded
            or "\\" in decoded
            or any(ord(c) < 0x20 or ord(c) == 0x7F for c in decoded)
        ):
            return None
        segments.append(seg)
    return scheme, host.lower(), _DEFAULT_HTTPS_PORT if port is None else port, tuple(segments)


def normalize_registry_url(raw: str) -> str | None:
    """Devuelve la forma canónica ``https://host[:port][/path]`` de un registro, o None si no es válida."""
    parsed = _parse_registry_url(raw.strip() if isinstance(raw, str) else raw, allow_query_fragment=False)
    if parsed is None:
        return None
    scheme, host, port, segments = parsed
    host_fmt = f"[{host}]" if ":" in host else host
    port_fmt = "" if port == _DEFAULT_HTTPS_PORT else f":{port}"
    path_fmt = f"/{'/'.join(segments)}" if segments else ""
    return f"{scheme}://{host_fmt}{port_fmt}{path_fmt}"


def is_allowed_registry(url: str, allowed_registries: Sequence[str]) -> bool:
    """Comprueba si ``url`` coincide en esquema, host, puerto y frontera de ruta con ``allowed_registries``."""
    candidate = _parse_registry_url(url, allow_query_fragment=True)
    if candidate is None:
        return False
    c_scheme, c_host, c_port, c_segments = candidate
    for entry in allowed_registries:
        allowed = _parse_registry_url(entry, allow_query_fragment=False)
        if allowed is None:
            continue
        a_scheme, a_host, a_port, a_segments = allowed
        if (c_scheme, c_host, c_port) != (a_scheme, a_host, a_port):
            continue
        if len(c_segments) >= len(a_segments) and c_segments[: len(a_segments)] == a_segments:
            return True
    return False
DEFAULT_TOOL_TIMEOUT_S = 120
DEFAULT_SEMGREP_CONFIG = "p/owasp-top-ten"
KEY_SEMGREP = "semgrep_config"
MIN_TOOL_TIMEOUT_S = 5
MAX_TOOL_TIMEOUT_S = 1800

KEY_FAIL_CLOSED = "fail_closed_on_missing"
KEY_PINNED = "require_pinned_installs"
KEY_TIMEOUT = "tool_timeout_s"
KEY_REGISTRIES = "allowed_registries"
KEY_TOOLS = "required_tools"
KEY_SOD = "require_separation_of_duties"
KEY_VEX_WAIVER = "require_vex_or_reachability_for_waiver"


@dataclass(frozen=True)
class SecurityPolicy:
    """Política efectiva (inmutable)."""
    mode: str = MODE_WARN
    fail_closed_on_missing: bool = False
    require_pinned_installs: bool = False
    require_separation_of_duties: bool = True
    require_vex_or_reachability_for_waiver: bool = False
    required_tools: tuple[tuple[str, tuple[str, ...]], ...] = ()
    allowed_registries: tuple[str, ...] = DEFAULT_REGISTRIES
    block_on: tuple[str, ...] = ("CRITICAL", "HIGH")
    tool_timeout_s: int = DEFAULT_TOOL_TIMEOUT_S
    exceptions_file: str = DEFAULT_EXCEPTIONS
    verification_matrix: str = DEFAULT_MATRIX
    semgrep_config: str = DEFAULT_SEMGREP_CONFIG

    @property
    def enforcing(self) -> bool:
        return self.mode == MODE_ENFORCE

    @property
    def fail_closed(self) -> bool:
        """Una herramienta obligatoria ausente hace fallar el gate."""
        return self.enforcing and self.fail_closed_on_missing

    def tools_for(self, stacks: Sequence[str]) -> tuple[str, ...]:
        """Herramientas obligatorias de los stacks presentes (``any`` vale para todos)."""
        wanted = set(stacks) | {"any"}
        found: list[str] = []
        for stack, tools in self.required_tools:
            if stack in wanted:
                found.extend(t for t in tools if t not in found)
        return tuple(found)

    def all_required_tools(self) -> tuple[str, ...]:
        found: list[str] = []
        for _stack, tools in self.required_tools:
            found.extend(t for t in tools if t not in found)
        return tuple(found)


@dataclass
class LoadedPolicy:
    """Política efectiva más lo que pasó al cargarla."""
    policy: SecurityPolicy
    repo_file: Path | None = None
    declared: bool = False
    errors: list[str] = field(default_factory=list)
    ignored: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- carga


def _as_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("1", "true", "yes", "on"):
        return True
    if isinstance(value, str) and value.strip().lower() in ("0", "false", "no", "off"):
        return False
    return None


def _as_tools(value: Any) -> tuple[tuple[str, tuple[str, ...]], ...] | None:
    if isinstance(value, list):
        value = {"any": value}
    if not isinstance(value, Mapping):
        return None
    out = []
    for stack, tools in sorted(value.items()):
        if isinstance(tools, list) and all(isinstance(t, str) and t.strip() for t in tools):
            out.append((str(stack), tuple(t.strip() for t in tools)))
    return tuple(out)


def _merge_tools(base, extra):
    merged: dict[str, list[str]] = {stack: list(tools) for stack, tools in base}
    for stack, tools in extra:
        bucket = merged.setdefault(stack, [])
        bucket.extend(t for t in tools if t not in bucket)
    return tuple((stack, tuple(tools)) for stack, tools in sorted(merged.items()))


def _str_list(value: Any) -> tuple[str, ...] | None:
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return tuple(v.strip().rstrip("/") for v in value if v.strip())
    return None


def _governance(data: Mapping[str, Any]) -> Mapping[str, Any]:
    gov = data.get("governance")
    return gov if isinstance(gov, Mapping) else {}


def _normalized_registries(registries: Sequence[str], errors: list[str]) -> tuple[str, ...]:
    """URLs canónicas sin duplicados; las no válidas se descartan y se anotan en ``errors``."""
    normalized: list[str] = []
    for raw in registries:
        norm = normalize_registry_url(raw)
        if norm is None:
            errors.append(f"allowed_registries contiene URL no válida '{raw}'.")
        elif norm not in normalized:
            normalized.append(norm)
    return tuple(normalized)


def _apply_trusted(policy: SecurityPolicy, data: Mapping[str, Any], errors: list[str]) -> SecurityPolicy:
    """La capa de confianza fija cualquier valor (también relajarlo)."""
    changes: dict[str, Any] = {}
    mode = data.get("mode")
    if mode is not None:
        if mode in MODES:
            changes["mode"] = mode
        else:
            errors.append(f"mode '{mode}' no válido (usa {', '.join(MODES)}).")
    for key in (KEY_FAIL_CLOSED, KEY_PINNED):
        flag = _as_bool(data.get(key))
        if flag is not None:
            changes[key] = flag
    gov_data = _governance(data)
    sod = _as_bool(gov_data.get(KEY_SOD))
    if sod is not None:
        changes[KEY_SOD] = sod
    vex_raw = gov_data.get(KEY_VEX_WAIVER)
    vex = _as_bool(vex_raw if vex_raw is not None else data.get(KEY_VEX_WAIVER))
    if vex is not None:
        changes[KEY_VEX_WAIVER] = vex
    tools = _as_tools(data.get(KEY_TOOLS))
    if tools is not None:
        changes[KEY_TOOLS] = tools
    registries = _str_list(data.get(KEY_REGISTRIES))
    if registries is not None:
        changes[KEY_REGISTRIES] = _normalized_registries(registries, errors)
    semgrep = data.get(KEY_SEMGREP)
    if isinstance(semgrep, str) and semgrep.strip():
        changes[KEY_SEMGREP] = semgrep.strip()
    timeout = data.get(KEY_TIMEOUT)
    if isinstance(timeout, int) and not isinstance(timeout, bool):
        changes[KEY_TIMEOUT] = max(MIN_TOOL_TIMEOUT_S, min(MAX_TOOL_TIMEOUT_S, timeout))
    return replace(policy, **changes)


def _tighten_mode(policy: SecurityPolicy, mode: Any, ignored: list[str], errors: list[str]) -> dict[str, Any]:
    if mode is None:
        return {}
    if mode not in MODES:
        errors.append(f"mode '{mode}' no válido (usa {', '.join(MODES)}).")
        return {}
    if MODES.index(mode) < MODES.index(policy.mode):
        ignored.append(f"mode '{mode}' relajaría '{policy.mode}'")
        return {}
    return {"mode": mode}


def _tighten_flag(current: bool, key: str, value: Any, ignored: list[str]) -> dict[str, Any]:
    flag = _as_bool(value)
    if flag is None or flag == current:
        return {}
    if not flag:
        ignored.append(f"{key}=false relajaría la política")
        return {}
    return {key: True}


def _tighten_registries(policy: SecurityPolicy, value: Any, ignored: list[str]) -> dict[str, Any]:
    registries = _str_list(value)
    if registries is None:
        return {}
    allowed_canon = tuple(dict.fromkeys(
        norm for r in policy.allowed_registries if (norm := normalize_registry_url(r)) is not None
    ))
    allowed_set = set(allowed_canon)
    extra: list[str] = []
    requested: set[str] = set()
    for raw in registries:
        norm = normalize_registry_url(raw)
        if norm is None or norm not in allowed_set:
            extra.append(raw)
        else:
            requested.add(norm)
    if extra:
        ignored.append(f"allowed_registries añade {', '.join(extra)}")
    return {KEY_REGISTRIES: tuple(r for r in allowed_canon if r in requested)}


def _repo_path(root: Path, raw: Any, fallback: str, errors: list[str]) -> str:
    if not isinstance(raw, str) or not raw.strip():
        return fallback
    candidate = (root / raw).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        errors.append(f"ruta '{raw}' fuera del repo: se usa {fallback}.")
        return fallback
    return raw.strip()


def _apply_repo(policy: SecurityPolicy, data: Mapping[str, Any], root: Path,
                ignored: list[str], errors: list[str]) -> SecurityPolicy:
    """El repo solo endurece."""
    changes: dict[str, Any] = {}
    changes.update(_tighten_mode(policy, data.get("mode"), ignored, errors))
    for key in (KEY_FAIL_CLOSED, KEY_PINNED):
        changes.update(_tighten_flag(getattr(policy, key), key, data.get(key), ignored))
    gov = _governance(data)
    changes.update(_tighten_flag(policy.require_separation_of_duties, KEY_SOD,
                                 gov.get(KEY_SOD), ignored))
    vex_val = gov.get(KEY_VEX_WAIVER)
    changes.update(_tighten_flag(policy.require_vex_or_reachability_for_waiver, KEY_VEX_WAIVER,
                                 vex_val if vex_val is not None else data.get(KEY_VEX_WAIVER), ignored))
    tools = _as_tools(data.get(KEY_TOOLS))
    if tools:
        changes[KEY_TOOLS] = _merge_tools(policy.required_tools, tools)
    changes.update(_tighten_registries(policy, data.get(KEY_REGISTRIES), ignored))
    gate = data.get("severity_gate")
    block_on = _str_list(gate.get("block_on")) if isinstance(gate, Mapping) else None
    if block_on:
        changes["block_on"] = tuple(dict.fromkeys(policy.block_on + tuple(b.upper() for b in block_on)))
    timeout = data.get(KEY_TIMEOUT)
    if isinstance(timeout, int) and not isinstance(timeout, bool) and timeout > policy.tool_timeout_s:
        changes[KEY_TIMEOUT] = min(MAX_TOOL_TIMEOUT_S, timeout)
    if data.get(KEY_SEMGREP) not in (None, policy.semgrep_config):
        ignored.append(f"{KEY_SEMGREP} solo se fija en la máquina (env.json)")
    changes["exceptions_file"] = _repo_path(root, gov.get("exceptions_file"), policy.exceptions_file, errors)
    changes["verification_matrix"] = _repo_path(root, gov.get("verification_matrix"),
                                                policy.verification_matrix, errors)
    return replace(policy, **changes)


def _trusted_data(root: Path, environ: Mapping[str, str] | None) -> tuple[dict[str, Any], list[str]]:
    cfg = aecb_config.load(root, environ)
    data: dict[str, Any] = {}
    errors: list[str] = []
    env_section = cfg.env.data.get(ENV_KEY)
    if isinstance(env_section, Mapping):
        data.update(env_section)
    elif env_section is not None:
        errors.append("la clave 'security' de env.json debe ser un objeto.")
    variables = {
        "mode": "MODE", KEY_FAIL_CLOSED: "FAIL_CLOSED_ON_MISSING",
        KEY_PINNED: "REQUIRE_PINNED_INSTALLS", KEY_TIMEOUT: "TOOL_TIMEOUT_S",
    }
    for key, suffix in variables.items():
        raw = cfg.environ.get(VAR_PREFIX + suffix, "").strip()
        if raw:
            data[key] = int(raw) if key == KEY_TIMEOUT and raw.isdigit() else raw.lower()
    return data, errors


def _read_repo_file(path: Path, errors: list[str]) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding=ENCODING))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        errors.append(f"{POLICY_FILE.as_posix()} ilegible o no es JSON: {exc}")
        return None
    if not isinstance(data, dict):
        errors.append(f"{POLICY_FILE.as_posix()} debe ser un objeto JSON.")
        return None
    version = data.get("schema_version")
    if version != SCHEMA_VERSION:
        errors.append(f"schema_version {version!r} no soportado (se espera {SCHEMA_VERSION}).")
    return data


def load_policy(root: Path, environ: Mapping[str, str] | None = None) -> LoadedPolicy:
    """Política efectiva: confianza (env.json + AECB_SECURITY_*) endurecida por el repo."""
    trusted, errors = _trusted_data(root, environ)
    loaded = LoadedPolicy(SecurityPolicy(), errors=errors)
    loaded.policy = _apply_trusted(loaded.policy, trusted, loaded.errors)
    repo_file = root / POLICY_FILE
    if repo_file.is_file():
        loaded.repo_file = repo_file
        loaded.declared = True
        data = _read_repo_file(repo_file, loaded.errors)
        if data is not None:
            loaded.policy = _apply_repo(loaded.policy, data, root, loaded.ignored, loaded.errors)
    loaded.declared = loaded.declared or bool(trusted)
    return loaded


# --------------------------------------------------------------------------- utilidades


def _git_root(start: Path) -> Path:
    current = start.resolve()
    for folder in (current, *current.parents):
        if (folder / ".git").exists():
            return folder
    return current


# --------------------------------------------------------------------------- CLI


def _to_json(loaded: LoadedPolicy) -> dict[str, Any]:
    data = asdict(loaded.policy)
    data[KEY_TOOLS] = {stack: list(tools) for stack, tools in loaded.policy.required_tools}
    return {"policy": data, "declared": loaded.declared, "errors": loaded.errors, "ignored": loaded.ignored}


def main(argv: Sequence[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding=ENCODING)
    parser = argparse.ArgumentParser(description="Política de seguridad del repo (solo endurecer).")
    parser.add_argument("command", choices=("show",))
    parser.add_argument("--repo", type=Path, default=None)
    args = parser.parse_args(argv)
    root = _git_root(args.repo or Path.cwd())
    print(json.dumps(_to_json(load_policy(root, os.environ)), indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
