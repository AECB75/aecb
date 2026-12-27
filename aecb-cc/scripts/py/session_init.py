#!/usr/bin/env python3
"""
Contrato de inicialización de sesión (session_init.py, Bloque A: RF-02, CA-03).

Ejecuta `.governance/init.sh` / `.governance/init.ps1` o `session.init_cmd`
de `.governance/aecb.json` con timeout acotado (<= 30s) y sin `shell=True`.
Sin contrato declarado devuelve `skip` en < 50ms sin tocar el disco.

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import shlex
import subprocess
import sys
import time
from typing import Any
from collections.abc import Mapping, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_config  # noqa: E402
import aecb_private  # noqa: E402
import hook_safety  # noqa: E402
import install_git_hooks  # noqa: E402
from instinct_manager import redact_secrets  # noqa: E402

ENCODING = "utf-8"
FMT_AGY = "agy"
FMT_CLAUDE = "claude"
STATUS_OK = "ok"
STATUS_FAIL = "fail"
STATUS_SKIP = "skip"

MIN_TIMEOUT_S = 1.0
MAX_TIMEOUT_S = 30.0
ONE_LINE_MAX = 160
MAX_OUTPUT_CHARS = 400

CONFIG_CMD_KEY = "session.init_cmd"
CONFIG_TIMEOUT_KEY = "session.init_timeout_s"
REL_INIT_SH = Path(".governance") / "init.sh"
REL_INIT_PS1 = Path(".governance") / "init.ps1"


@dataclass(frozen=True)
class InitResult:
    status: str
    command: tuple[str, ...]
    returncode: int
    duration_ms: int
    output: str

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["command"] = list(self.command)
        return data


def _clamp_timeout(raw: Any) -> float:
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return MAX_TIMEOUT_S
    return max(MIN_TIMEOUT_S, min(MAX_TIMEOUT_S, val))


def _configured_command(cfg: aecb_config.Config) -> tuple[str, ...]:
    raw = cfg.get(CONFIG_CMD_KEY)
    if isinstance(raw, list):
        return tuple(str(x).strip() for x in raw if str(x).strip())
    if isinstance(raw, str) and raw.strip():
        return tuple(shlex.split(raw.strip(), posix=(sys.platform != "win32")))
    return ()


def _script_command(repo_root: Path, rel: Path, launcher: tuple[str, ...]) -> tuple[str, ...]:
    candidate = repo_root / rel
    if not candidate.is_file():
        return ()
    resolved = candidate.resolve()
    if not aecb_private.within(resolved, repo_root):
        return ()
    return launcher + (str(resolved),)


def resolve_init_command(root: Path, environ: Mapping[str, str] | None = None) -> tuple[str, ...]:
    repo_root = root.resolve()
    explicit: tuple[str, ...] = ()
    try:
        cfg = aecb_config.load(repo_root, environ)
        explicit = _configured_command(cfg)
    except (aecb_config.ConfigError, OSError, ValueError):
        explicit = ()
    if explicit:
        return explicit
    if sys.platform == "win32":
        ps_cmd = _script_command(repo_root, REL_INIT_PS1, ("pwsh", "-NoProfile", "-File"))
        if ps_cmd:
            return ps_cmd
    return _script_command(repo_root, REL_INIT_SH, ("bash",))


def _clip(text: str, limit: int) -> str:
    cleaned, _ = redact_secrets(" ".join((text or "").split()))
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(0, limit - 3)].rstrip() + "..."


def run_init(root: Path, timeout_s: float | None = None,
             environ: Mapping[str, str] | None = None) -> InitResult:
    repo_root = root.resolve()
    cmd = resolve_init_command(repo_root, environ)
    if not cmd:
        return InitResult(STATUS_SKIP, (), 0, 0, "")
    rejected = hook_safety.deny_reason(" ".join(cmd))
    if rejected:
        return InitResult(STATUS_FAIL, cmd, 1, 0, _clip(rejected, MAX_OUTPUT_CHARS))
    if timeout_s is None:
        try:
            raw_to = aecb_config.load(repo_root, environ).get(CONFIG_TIMEOUT_KEY)
            effective_to = _clamp_timeout(raw_to)
        except (aecb_config.ConfigError, OSError, ValueError):
            effective_to = MAX_TIMEOUT_S
    else:
        effective_to = _clamp_timeout(timeout_s)
    start = time.monotonic()
    try:
        proc = subprocess.run(
            list(cmd), cwd=str(repo_root), capture_output=True, text=True,
            encoding=ENCODING, errors="replace", timeout=effective_to, check=False,
        )
        elapsed = int((time.monotonic() - start) * 1000)
        combined = "\n".join(p for p in (proc.stdout, proc.stderr) if p).strip()
        status = STATUS_OK if proc.returncode == 0 else STATUS_FAIL
        return InitResult(status, cmd, proc.returncode, elapsed, _clip(combined, MAX_OUTPUT_CHARS))
    except subprocess.TimeoutExpired:
        elapsed = int((time.monotonic() - start) * 1000)
        return InitResult(STATUS_FAIL, cmd, 124, elapsed, f"Timeout tras {effective_to:.1f}s")
    except OSError as exc:
        elapsed = int((time.monotonic() - start) * 1000)
        return InitResult(STATUS_FAIL, cmd, 127, elapsed, _clip(str(exc), MAX_OUTPUT_CHARS))


def _hook_line(res: InitResult) -> str:
    if res.status == STATUS_OK:
        return _clip(f"[session-init] OK ({res.duration_ms}ms)", ONE_LINE_MAX)
    detail = f": {res.output}" if res.output else ""
    return _clip(f"[session-init] FAIL (exit {res.returncode}){detail}", ONE_LINE_MAX)


def _pre_push_notice(repo: Path) -> str:
    """Aviso de una línea si el clon no tiene el ``pre-push`` que protege sus ramas (#324)."""
    try:
        missing = install_git_hooks.pre_push_missing(repo)
    except (OSError, ValueError):
        return ""
    return "[git-hooks] Este clon no tiene pre-push: ejecuta /aecb-doctor --fix para activarlo." if missing else ""


def _emit_hook(res: InitResult, notice: str, fmt: str) -> None:
    lines = [line for line in (_hook_line(res) if res.status != STATUS_SKIP else "", notice) if line]
    if not lines:
        return
    if fmt == FMT_CLAUDE:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                                 "additionalContext": "\n".join(lines)}}, ensure_ascii=True))
    elif res.status == STATUS_FAIL or notice:
        print("\n".join(lines), file=sys.stderr)


def _read_stdin_cwd() -> Path | None:
    try:
        raw = sys.stdin.read() if sys.stdin is not None and not sys.stdin.isatty() else ""
        data = json.loads(raw) if raw.strip() else {}
    except (OSError, ValueError):
        return None
    if isinstance(data, dict) and data.get("cwd"):
        return Path(str(data["cwd"]))
    return None


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Contrato de inicialización de sesión (session-init).")
    parser.add_argument("--repo", type=Path, default=None, help="Raíz del repositorio.")
    parser.add_argument("--hook", action="store_true", help="Modo hook fail-open para SessionStart.")
    parser.add_argument("--format", choices=(FMT_AGY, FMT_CLAUDE), default=FMT_AGY)
    parser.add_argument("--json", action="store_true", help="Salida JSON estructurada.")
    parser.add_argument("--timeout", type=float, default=None, help="Timeout en segundos (1..30).")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    stdin_cwd = _read_stdin_cwd() if args.hook and args.repo is None else None
    repo = (args.repo or stdin_cwd or Path.cwd()).resolve()
    res = run_init(repo, timeout_s=args.timeout)
    if args.hook:
        _emit_hook(res, _pre_push_notice(repo), args.format)
        return 0
    if args.json:
        print(json.dumps(res.to_dict(), ensure_ascii=False))
    elif res.status != STATUS_SKIP:
        print(_hook_line(res))
    else:
        print("[session-init] SKIP (sin contrato init declarado).")
    return 1 if res.status == STATUS_FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
