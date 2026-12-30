#!/usr/bin/env python3
"""
Compuerta de Architecture Fitness por perfil (arch_fitness.py, Bloque B: RF-08, CA-04).

Ejecuta ``quality_gates.arch_cmd`` si está declarado en ``.governance/aecb.json`` o
detecta recetas locales de fronteras estructurales (import-linter, dependency-cruiser,
ArchUnit, tests de arquitectura Go) cuando tanto su fichero de configuración como su
herramienta están disponibles. Sin receta activa devuelve ``SKIP`` (presupuesto 0 $).

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
from typing import Any
from collections.abc import Mapping, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
import factory_core_bridge as _fcb  # noqa: E402

_fcb.ensure_core_on_path()

import aecb_config  # noqa: E402
import hook_safety  # noqa: E402
from instinct_manager import redact_secrets  # noqa: E402
import stack_detect  # noqa: E402

ENCODING = "utf-8"
STATUS_OK = "OK"
STATUS_FAIL = "FAIL"
STATUS_SKIP = "SKIP"

KEY_ARCH_CMD = "quality_gates.arch_cmd"
KEY_ARCH_TIMEOUT = "quality_gates.arch_timeout_s"
DEFAULT_TIMEOUT_S = 120.0
MAX_MSG_CHARS = 300

PROFILE_PYTHON = "python"
PROFILE_ANGULAR = "angular"
PROFILE_JAVA = "java-spring"
PROFILE_GO = "go"


@dataclass(frozen=True)
class ArchResult:
    status: str
    profile: str
    command: tuple[str, ...]
    returncode: int
    message: str

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["command"] = list(self.command)
        return data


def _has_glob_file(root: Path, pattern: str) -> bool:
    for candidate in root.glob(f"**/{pattern}"):
        if ".git" not in candidate.parts and "node_modules" not in candidate.parts:
            return True
    return False


def _recipe_for_profile(root: Path, prof: str) -> tuple[str, ...]:
    if prof == PROFILE_PYTHON and (root / ".importlinter").is_file() and shutil.which("lint-imports"):
        return ("lint-imports",)
    if prof == PROFILE_ANGULAR and shutil.which("npx"):
        for cfg_name in (".dependency-cruiser.js", ".dependency-cruiser.cjs", ".dependency-cruiser.json"):
            if (root / cfg_name).is_file():
                return ("npx", "--no-install", "depcruise", "src")
    if prof == PROFILE_JAVA and shutil.which("mvn") and _has_glob_file(root, "*ArchTest.java"):
        return ("mvn", "-q", "test", "-Dtest=*ArchTest")
    if prof == PROFILE_GO and shutil.which("go") and _has_glob_file(root, "*arch_test.go"):
        return ("go", "test", "./...", "-run", "TestArch")
    return ()


def resolve_arch_command(root: Path, profile: str = "",
                         environ: Mapping[str, str] | None = None) -> tuple[str, tuple[str, ...]]:
    repo_root = root.resolve()
    cfg = aecb_config.load(repo_root, environ)
    raw = cfg.get(KEY_ARCH_CMD)
    if isinstance(raw, list):
        cmd = tuple(str(x).strip() for x in raw if str(x).strip())
        if cmd:
            return profile or "custom", cmd
    elif isinstance(raw, str) and raw.strip():
        cmd = tuple(shlex.split(raw.strip(), posix=(sys.platform != "win32")))
        if cmd:
            return profile or "custom", cmd
    candidates = (profile,) if profile else stack_detect.detect(repo_root)
    for prof in candidates:
        recipe = _recipe_for_profile(repo_root, prof)
        if recipe:
            return prof, recipe
    return profile or (candidates[0] if candidates else ""), ()


def _clip(text: str) -> str:
    cleaned, _ = redact_secrets(" ".join((text or "").split()))
    if len(cleaned) <= MAX_MSG_CHARS:
        return cleaned
    return cleaned[: MAX_MSG_CHARS - 3].rstrip() + "..."


def run_arch_fitness(root: Path, profile: str = "",
                     environ: Mapping[str, str] | None = None) -> ArchResult:
    repo_root = root.resolve()
    try:
        cfg = aecb_config.load(repo_root, environ)
        raw_to = cfg.get(KEY_ARCH_TIMEOUT)
        timeout_s = max(5.0, min(600.0, float(raw_to))) if raw_to is not None else DEFAULT_TIMEOUT_S
        eff_prof, cmd = resolve_arch_command(repo_root, profile, environ)
    except (aecb_config.ConfigError, OSError, ValueError) as exc:
        return ArchResult(STATUS_FAIL, profile, (), 1, _clip(str(exc)))

    if not cmd:
        return ArchResult(STATUS_SKIP, eff_prof, (), 0, "Sin tests estructurales ni quality_gates.arch_cmd declarados.")
    rejected = hook_safety.deny_reason(" ".join(cmd))
    if rejected:
        return ArchResult(STATUS_FAIL, eff_prof, cmd, 1, _clip(rejected))
    try:
        proc = subprocess.run(
            list(cmd), cwd=str(repo_root), capture_output=True, text=True,
            encoding=ENCODING, errors="replace", timeout=timeout_s, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return ArchResult(STATUS_FAIL, eff_prof, cmd, 1, _clip(str(exc)))
    combined = "\n".join(p for p in (proc.stdout, proc.stderr) if p).strip()
    status = STATUS_OK if proc.returncode == 0 else STATUS_FAIL
    return ArchResult(status, eff_prof, cmd, proc.returncode, _clip(combined or f"exit={proc.returncode}"))


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compuerta de Architecture Fitness por perfil.")
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--profile", default="")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    res = run_arch_fitness(args.repo, profile=args.profile)
    if args.json:
        print(json.dumps(res.to_dict(), ensure_ascii=False))
    else:
        print(f"[arch-fitness] {res.status} ({res.profile or 'none'}): {res.message}")
    return 1 if res.status == STATUS_FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
