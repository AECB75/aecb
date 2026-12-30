#!/usr/bin/env python3
"""
Compuerta opcional de mutation testing por perfil (mutation_gate.py, Bloque B: RF-06, CA-04).

Adapta herramientas locales gratuitas según stack (mutmut, pitest, stryker, go-mutesting)
o ejecuta ``quality_gates.mutation_cmd`` si el repositorio lo declara en ``.governance/aecb.json``.
Si la herramienta no está instalada ni configurada, responde ``SKIP`` sin fallar (presupuesto 0 $).

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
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

KEY_CMD = "quality_gates.mutation_cmd"
KEY_MIN_SCORE = "quality_gates.mutation_min_score"
KEY_TIMEOUT = "quality_gates.mutation_timeout_s"

DEFAULT_MIN_SCORE = 60.0
DEFAULT_TIMEOUT_S = 120.0
MIN_TIMEOUT_S = 5.0
MAX_TIMEOUT_S = 600.0
MAX_MSG_CHARS = 300

PROFILE_PYTHON = "python"
PROFILE_JAVA = "java-spring"
PROFILE_ANGULAR = "angular"
PROFILE_GO = "go"

_SCORE_LABEL_RE = re.compile(r"mutation\s+score\s*[:=]\s*(\d+(?:\.\d+)?)\s*%", re.IGNORECASE)
_KILLED_SURVIVED_RE = re.compile(r"killed\s*[:=]\s*(\d+)\b.*?survived\s*[:=]\s*(\d+)", re.IGNORECASE | re.DOTALL)
_PERCENT_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*%")


@dataclass(frozen=True)
class MutationResult:
    status: str
    profile: str
    tool: str
    score: float | None
    min_score: float
    returncode: int
    message: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_mutation_score(output: str) -> float | None:
    text = output or ""
    labeled = _SCORE_LABEL_RE.search(text)
    if labeled:
        return round(float(labeled.group(1)), 2)
    ks = _KILLED_SURVIVED_RE.search(text)
    if ks:
        killed, survived = int(ks.group(1)), int(ks.group(2))
        total = killed + survived
        return round(100.0 * killed / total, 2) if total > 0 else 100.0
    matches = _PERCENT_RE.findall(text)
    if matches:
        return round(float(matches[-1]), 2)
    return None


def _has_python_mutmut_config(root: Path) -> bool:
    for name, marker in (("pyproject.toml", "[tool.mutmut]"), ("setup.cfg", "[mutmut]")):
        target = root / name
        if target.is_file() and marker in target.read_text(encoding=ENCODING, errors="replace"):
            return True
    return False


def _has_stryker_config(root: Path) -> bool:
    return any(
        (root / name).is_file()
        for name in ("stryker.conf.json", "stryker.conf.mjs", "stryker.conf.js", "stryker.config.json", "stryker.config.mjs")
    )


def _adapter_for_profile(root: Path, prof: str) -> tuple[str, tuple[str, ...]]:
    if prof == PROFILE_PYTHON and shutil.which("mutmut") and _has_python_mutmut_config(root):
        return "mutmut", ("mutmut", "run")
    if prof == PROFILE_JAVA and (root / "pom.xml").is_file() and shutil.which("mvn"):
        pom = (root / "pom.xml").read_text(encoding=ENCODING, errors="replace")
        if "pitest" in pom.lower():
            return "pitest", ("mvn", "-q", "org.pitest:pitest-maven:mutationCoverage")
    if prof == PROFILE_ANGULAR and _has_stryker_config(root) and shutil.which("npx"):
        return "stryker", ("npx", "--no-install", "stryker", "run")
    go_tool = "go-mutesting"
    if prof == PROFILE_GO and shutil.which(go_tool):
        return go_tool, (go_tool, "./...")
    return "", ()


def resolve_mutation_command(root: Path, profile: str = "",
                             environ: Mapping[str, str] | None = None) -> tuple[str, str, tuple[str, ...]]:
    repo_root = root.resolve()
    cfg = aecb_config.load(repo_root, environ)
    raw = cfg.get(KEY_CMD)
    if isinstance(raw, list):
        cmd = tuple(str(x).strip() for x in raw if str(x).strip())
        if cmd:
            return profile or "custom", Path(cmd[0]).name, cmd
    elif isinstance(raw, str) and raw.strip():
        cmd = tuple(shlex.split(raw.strip(), posix=(sys.platform != "win32")))
        if cmd:
            return profile or "custom", Path(cmd[0]).name, cmd
    candidates = (profile,) if profile else stack_detect.detect(repo_root)
    for prof in candidates:
        tool, cmd = _adapter_for_profile(repo_root, prof)
        if cmd:
            return prof, tool, cmd
    return profile or (candidates[0] if candidates else ""), "", ()


def _float_value(raw: Any, default: float, low: float, high: float) -> float:
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, val))


def _clip(text: str) -> str:
    cleaned, _ = redact_secrets(" ".join((text or "").split()))
    if len(cleaned) <= MAX_MSG_CHARS:
        return cleaned
    return cleaned[: MAX_MSG_CHARS - 3].rstrip() + "..."


def run_mutation_gate(root: Path, profile: str = "", min_score: float | None = None,
                      environ: Mapping[str, str] | None = None) -> MutationResult:
    repo_root = root.resolve()
    try:
        cfg = aecb_config.load(repo_root, environ)
        eff_min = _float_value(min_score if min_score is not None else cfg.get(KEY_MIN_SCORE), DEFAULT_MIN_SCORE, 0.0, 100.0)
        eff_to = _float_value(cfg.get(KEY_TIMEOUT), DEFAULT_TIMEOUT_S, MIN_TIMEOUT_S, MAX_TIMEOUT_S)
        eff_prof, tool, cmd = resolve_mutation_command(repo_root, profile, environ)
    except (aecb_config.ConfigError, OSError, ValueError) as exc:
        return MutationResult(STATUS_FAIL, profile, "", None, DEFAULT_MIN_SCORE, 1, _clip(str(exc)))

    if not cmd:
        return MutationResult(STATUS_SKIP, eff_prof, "", None, eff_min, 0, "Sin adaptador de mutation testing configurado o instalado.")
    rejected = hook_safety.deny_reason(" ".join(cmd))
    if rejected:
        return MutationResult(STATUS_FAIL, eff_prof, tool, None, eff_min, 1, _clip(rejected))
    try:
        proc = subprocess.run(
            list(cmd), cwd=str(repo_root), capture_output=True, text=True,
            encoding=ENCODING, errors="replace", timeout=eff_to, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return MutationResult(STATUS_FAIL, eff_prof, tool, None, eff_min, 1, _clip(str(exc)))

    combined = "\n".join(p for p in (proc.stdout, proc.stderr) if p).strip()
    score = parse_mutation_score(combined)
    below_min = score is not None and score < eff_min
    passed = proc.returncode == 0 and not below_min
    msg = _clip(combined or f"{tool}: exit={proc.returncode}")
    if below_min:
        msg = f"Mutation score {score:.1f}% < {eff_min:.1f}% requerido. {msg}"
    return MutationResult(STATUS_OK if passed else STATUS_FAIL, eff_prof, tool, score, eff_min, proc.returncode, msg)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compuerta opcional de mutation testing.")
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--profile", default="")
    parser.add_argument("--min-score", type=float, default=None)
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    res = run_mutation_gate(args.repo, profile=args.profile, min_score=args.min_score)
    if args.json:
        print(json.dumps(res.to_dict(), ensure_ascii=False))
    else:
        print(f"[mutation-gate] {res.status} ({res.profile or 'none'}): {res.message}")
    return 1 if res.status == STATUS_FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
