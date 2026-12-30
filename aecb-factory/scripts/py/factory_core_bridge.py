#!/usr/bin/env python3
"""Puente opcional con el núcleo aecb y utilidades compartidas de aecb-factory.

Opera al 100 % en modo autónomo (Python 3.12+ stdlib, coste 0 $) y detecta
dinámicamente los motores del núcleo sin duplicarlos.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import sys

ENCODING = "utf-8"
_PLUGINS_DIR = "plugins"
_SCRIPTS_PY = Path("scripts") / "py"
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|\x1b.")
_CTRL_RE = re.compile(r"[\r\n\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@([A-Za-z0-9.\-]+\.[A-Za-z]{2,})\b")
_SYNTHETIC_DOMAINS = ("example.com", "example.org", "example.net")
_SYNTHETIC_TLDS = (".invalid", ".test", ".local", ".example")
_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{12,}"), "Bearer [REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b"), "[REDACTED:JWT]"),
    (re.compile(r"\b(?:sk_live|rk_live|ghp|gho|glpat|xoxb)_[A-Za-z0-9_\-]{10,}\b"), "[REDACTED:SECRET]"),
    (re.compile(r"\blin_api_[A-Za-z0-9_\-]{8,}\b"), "[REDACTED:LINEAR_KEY]"),
    (re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"), "[REDACTED:API_KEY]"),
)
CORE_MODULE_FILES: tuple[tuple[str, str], ...] = (
    ("ci_local", "ci_local.py"),
    ("ci_status", "ci_status.py"),
    ("tracker_adapter", "tracker_adapter.py"),
    ("pr_steward", "pr_steward.py"),
    ("doc_templates", "doc_templates.py"),
    ("backlog", "backlog.py"),
)


@dataclass(frozen=True)
class CoreModules:
    ci_local: Path | None = None
    ci_status: Path | None = None
    tracker_adapter: Path | None = None
    pr_steward: Path | None = None
    doc_templates: Path | None = None
    backlog: Path | None = None

    def as_dict(self) -> dict[str, str | None]:
        return {name: str(getattr(self, name)) if getattr(self, name) else None for name, _ in CORE_MODULE_FILES}


@dataclass(frozen=True)
class CoreStatus:
    core_present: bool
    standalone_degraded: bool
    detected_count: int
    modules: CoreModules
    notice: str


def configure_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding=ENCODING, errors="replace")
            except (AttributeError, ValueError):
                continue


def sanitize_text(text: str, max_len: int = 240) -> str:
    """Neutraliza secuencias ANSI y caracteres de control antes de registrar salidas."""
    cleaned = _ANSI_RE.sub("", text or "")
    cleaned = _CTRL_RE.sub(" ", cleaned)
    return " ".join(cleaned.split())[:max_len]


def is_synthetic_domain(domain: str) -> bool:
    low = (domain or "").strip().lower()
    return low in _SYNTHETIC_DOMAINS or any(low.endswith(sfx) for sfx in _SYNTHETIC_TLDS)


def redact_sensitive(text: str) -> tuple[str, int]:
    """Enmascara tokens, secretos y correos no sintéticos."""
    out = text or ""
    hits = 0
    for pattern, repl in _SECRET_PATTERNS:
        out, count = pattern.subn(repl, out)
        hits += count

    def _mask_email(match: re.Match[str]) -> str:
        nonlocal hits
        if is_synthetic_domain(match.group(1)):
            return match.group(0)
        hits += 1
        return "[REDACTED:EMAIL]"

    out = _EMAIL_RE.sub(_mask_email, out)
    return out, hits


def safe_path(root: Path, rel: str) -> Path:
    """Resuelve ``rel`` dentro de ``root`` rechazando escapes (path traversal)."""
    base = root.resolve()
    candidate = (base / rel).resolve()
    try:
        candidate.relative_to(base)
    except ValueError as exc:
        raise ValueError(f"Ruta fuera de la raíz permitida: {sanitize_text(rel)}") from exc
    return candidate


def _claude_config_dirs(base_home: Path) -> Iterator[Path]:
    env_claude = (os.environ.get("CLAUDE_CONFIG_DIR") or "").strip()
    seen: set[Path] = set()
    if env_claude:
        custom = Path(env_claude).expanduser()
        seen.add(custom)
        yield custom
    default_dir = base_home / ".claude"
    if default_dir not in seen:
        yield default_dir


def _candidate_script_dirs(start: Path, home: Path | None) -> list[Path]:
    dirs: list[Path] = []
    env_root = (os.environ.get("AECB_PLUGIN_ROOT") or "").strip()
    if env_root:
        dirs.append(Path(env_root).expanduser() / _SCRIPTS_PY)
    resolved = start.resolve()
    for parent in (resolved, *resolved.parents[:4]):
        dirs.append(parent / _SCRIPTS_PY)
    base_home = (home or Path.home()).expanduser()
    dirs.append(base_home / ".gemini" / "config" / _PLUGINS_DIR / "aecb-agy" / _SCRIPTS_PY)
    for claude_dir in _claude_config_dirs(base_home):
        dirs.append(claude_dir / _PLUGINS_DIR / "aecb-cc" / _SCRIPTS_PY)
        cache = claude_dir / _PLUGINS_DIR / "cache"
        if cache.is_dir():
            pattern = "*/aecb-cc/*/" + _SCRIPTS_PY.as_posix()
            dirs.extend(sorted((p for p in cache.glob(pattern) if p.is_dir()), reverse=True))
    return dirs


def detect_core(start: Path | None = None, home: Path | None = None) -> CoreStatus:
    """Detecta los motores del núcleo aecb sin requerir su instalación."""
    origin = (start or Path.cwd()).resolve()
    candidates = _candidate_script_dirs(origin, home)
    found: dict[str, Path | None] = {}
    for attr, filename in CORE_MODULE_FILES:
        hit = next((d / filename for d in candidates if (d / filename).is_file()), None)
        found[attr] = hit.resolve() if hit is not None else None
    modules = CoreModules(**found)
    count = sum(1 for value in found.values() if value is not None)
    if count > 0:
        return CoreStatus(
            True,
            False,
            count,
            modules,
            f"Núcleo aecb detectado ({count}/{len(CORE_MODULE_FILES)} módulos).",
        )
    return CoreStatus(
        False,
        True,
        0,
        modules,
        "Aviso no bloqueante: núcleo aecb ausente; aecb-factory opera en modo autónomo degradado ($0 local).",
    )


def emit_degraded_notice(
    start: Path | None = None,
    home: Path | None = None,
    stream=None,
) -> CoreStatus:
    """Emite aviso por stderr cuando el addon opera sin el núcleo aecb."""
    status = detect_core(start=start, home=home)
    if status.standalone_degraded:
        target = sys.stderr if stream is None else stream
        print(f"[factory-bridge] {status.notice}", file=target)
    return status


def ensure_core_on_path(start: Path | None = None, home: Path | None = None) -> Path | None:
    """Añade ``scripts/py`` del núcleo aecb a ``sys.path`` si está presente (repo o plugin hermano)."""
    origin = (start or Path(__file__).resolve().parent).resolve()
    own_py = Path(__file__).resolve().parent
    for cand in _candidate_script_dirs(origin, home):
        if cand.resolve() == own_py:
            continue
        if (cand / "harness_registry.py").is_file() or (cand / "docs_map.py").is_file():
            resolved = str(cand.resolve())
            if resolved not in sys.path:
                sys.path.append(resolved)
            return cand.resolve()
    return None


def main(argv: Sequence[str] | None = None) -> int:
    configure_stdout()
    parser = argparse.ArgumentParser(description="Puente opcional de aecb-factory con el núcleo aecb.")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--home", type=Path, default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    status = detect_core(args.root, args.home)
    if args.json:
        payload = asdict(status)
        payload["modules"] = status.modules.as_dict()
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(f"[factory-bridge] {status.notice}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
