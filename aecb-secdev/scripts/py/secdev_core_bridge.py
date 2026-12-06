#!/usr/bin/env python3
"""
Puente opcional con el núcleo DOC-18 y utilidades compartidas de aecb-secdev (secdev_core_bridge.py).

Permite que `aecb-secdev` opere de forma 100 % autónoma (solo stdlib, coste 0 $)
y detecte si `security_governance.py` (`DOC-18`) está disponible en la máquina o repo.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import sys
from typing import Iterator, Optional, Sequence, Tuple

ENCODING = "utf-8"
EXCLUDED_DIRS = frozenset({
    ".git", "__pycache__", ".pytest_cache", "node_modules", "dist", "build", ".venv", ".mypy_cache",
})
TEXT_EXTS: Tuple[str, ...] = (
    ".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".go", ".rs", ".c", ".cpp", ".h",
    ".json", ".jsonl", ".yaml", ".yml", ".toml", ".ini", ".conf", ".env", ".csv", ".txt", ".md",
)

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|\x1b.")
_CTRL_RE = re.compile(r"[\r\n\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SECRET_RES: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{12,}"), "Bearer [REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b"), "[REDACTED:JWT]"),
    (re.compile(r"\b(?:sk_live|rk_live|ghp|gho|glpat|xoxb)_[A-Za-z0-9_\-]{10,}\b"), "[REDACTED:SECRET]"),
    (re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"), "[REDACTED:API_KEY]"),
    (re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b"), "[REDACTED:IBAN]"),
    (re.compile(r"\b(?:\d{8}|[XYZ]\d{7})[A-HJ-NP-TV-Z]\b"), "[REDACTED:ID_DOC]"),
)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@([A-Za-z0-9.\-]+\.[A-Za-z]{2,})\b")
_SYNTHETIC_DOMAINS = ("example.com", "example.org", "example.net")
_SYNTHETIC_TLDS = (".invalid", ".test", ".local", ".example")


@dataclass(frozen=True)
class CoreStatus:
    """Estado de detección del motor núcleo DOC-18."""
    core_present: bool
    standalone_degraded: bool
    governance_script: Optional[Path]
    notice: str


def configure_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding=ENCODING, errors="replace")
            except (AttributeError, ValueError):
                continue


def sanitize_text(text: str, max_len: int = 240) -> str:
    """Neutraliza CR/LF/NUL/ANSI antes de imprimir o registrar evidencia."""
    cleaned = _ANSI_RE.sub("", text or "")
    cleaned = _CTRL_RE.sub(" ", cleaned)
    return " ".join(cleaned.split())[:max_len]


def is_synthetic_domain(domain: str) -> bool:
    low = (domain or "").strip().lower()
    return low in _SYNTHETIC_DOMAINS or any(low.endswith(sfx) for sfx in _SYNTHETIC_TLDS)


def redact_sensitive(text: str) -> Tuple[str, int]:
    """Enmascara secretos, tokens y PII obvia antes de persistir salidas."""
    out = text or ""
    hits = 0
    for pattern, repl in _SECRET_RES:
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


def iter_repo_files(root: Path, extensions: Tuple[str, ...] = TEXT_EXTS) -> Iterator[Path]:
    """Recorre ficheros de texto seguros dentro de ``root`` sin seguir enlaces simbólicos."""
    if root.is_file():
        yield root
        return
    if not root.is_dir():
        return
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDED_DIRS)
        for name in sorted(filenames):
            candidate = Path(dirpath) / name
            if candidate.is_symlink():
                continue
            if not extensions or candidate.suffix.lower() in extensions or name in (".npmrc", ".gitignore"):
                yield candidate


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


_PLUGINS_DIR = "plugins"


def _core_candidates(start: Path, home: Optional[Path]) -> Iterator[Path]:
    rel = Path("scripts") / "py" / "security_governance.py"
    env_root = (os.environ.get("AECB_PLUGIN_ROOT") or "").strip()
    if env_root:
        yield Path(env_root).expanduser() / rel
    for parent in (start.resolve(), *start.resolve().parents[:4]):
        yield parent / rel
    base_home = (home or Path.home()).expanduser()
    yield base_home / ".gemini" / "config" / _PLUGINS_DIR / "aecb-agy" / rel
    for claude_dir in _claude_config_dirs(base_home):
        yield claude_dir / _PLUGINS_DIR / "aecb-cc" / rel
        cache = claude_dir / _PLUGINS_DIR / "cache"
        if cache.is_dir():
            for hit in sorted(cache.glob("*/aecb-cc/*/" + rel.as_posix()), reverse=True):
                yield hit


def detect_core(start: Optional[Path] = None, home: Optional[Path] = None) -> CoreStatus:
    """Detecta ``security_governance.py`` (DOC-18); en ausencia devuelve modo autónomo."""
    origin = (start or Path.cwd()).resolve()
    found = next((p.resolve() for p in _core_candidates(origin, home) if p.is_file()), None)
    if found is not None:
        return CoreStatus(True, False, found, f"Núcleo DOC-18 detectado en {found}.")
    return CoreStatus(
        False,
        True,
        None,
        "Aviso no bloqueante: núcleo DOC-18 (security_governance.py) ausente; "
        "aecb-secdev opera en modo autónomo degradado ($0 local).",
    )


def emit_degraded_notice(start: Optional[Path] = None, home: Optional[Path] = None,
                         stream=None) -> CoreStatus:
    """Invoca ``detect_core()`` y emite aviso no bloqueante por stderr en modo degradado."""
    status = detect_core(start=start, home=home)
    if status.standalone_degraded:
        target = sys.stderr if stream is None else stream
        print(f"[secdev-bridge] {status.notice}", file=target)
    return status


def main(argv: Optional[Sequence[str]] = None) -> int:
    configure_stdout()
    parser = argparse.ArgumentParser(description="Puente opcional de aecb-secdev con el núcleo DOC-18.")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--home", type=Path, default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    st = detect_core(args.root, args.home)
    if args.json:
        payload = asdict(st)
        payload["governance_script"] = str(st.governance_script) if st.governance_script else None
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(f"[secdev-bridge] {st.notice}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
