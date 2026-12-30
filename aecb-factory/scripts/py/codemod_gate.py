#!/usr/bin/env python3
"""
Guides computacionales: diagnóstico LSP y codemods deterministas (codemod_gate.py, Bloque C: RF-09).

- ``lsp``: detecta disponibilidad local de servidores LSP según los stacks del repo.
- ``check`` / ``apply``: ejecuta ``ci.codemod_cmd`` o herramientas deterministas
  instaladas (``ruff``, ``gofmt``, ``eslint``) sin ``shell=True``.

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
KEY_CODEMOD_CMD = "ci.codemod_cmd"
DEFAULT_TIMEOUT_S = 120.0
MAX_MSG_CHARS = 300

PROFILE_PYTHON = "python"
PROFILE_GO = "go"
PROFILE_ANGULAR = "angular"
PROFILE_JAVA = "java-spring"

LSP_BY_STACK: dict[str, tuple[str, ...]] = {
    PROFILE_PYTHON: ("pyright-langserver", "ruff", "pylsp"),
    PROFILE_GO: ("gopls",),
    PROFILE_ANGULAR: ("typescript-language-server",),
    PROFILE_JAVA: ("jdtls",),
}


@dataclass(frozen=True)
class LspStatus:
    stack: str
    server: str
    installed: bool
    binary: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CodemodResult:
    status: str
    command: tuple[str, ...]
    returncode: int
    message: str

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["command"] = list(self.command)
        return data


def detect_lsp_servers(root: Path, stacks: Sequence[str] | None = None) -> tuple[LspStatus, ...]:
    detected = tuple(stacks) if stacks is not None else stack_detect.detect(root.resolve())
    results: list[LspStatus] = []
    for stack in detected:
        candidates = LSP_BY_STACK.get(stack)
        if not candidates:
            continue
        found_bin = ""
        found_name = candidates[0]
        for candidate in candidates:
            resolved = shutil.which(candidate)
            if resolved:
                found_bin = resolved
                found_name = candidate
                break
        results.append(LspStatus(stack=stack, server=found_name, installed=bool(found_bin), binary=found_bin))
    return tuple(results)


def _has_eslint_config(root: Path) -> bool:
    return any(
        (root / name).is_file()
        for name in (".eslintrc", ".eslintrc.json", ".eslintrc.js", "eslint.config.js", "eslint.config.mjs")
    )


def _stack_codemod(root: Path, apply: bool) -> tuple[str, ...]:
    for stack in stack_detect.detect(root):
        if stack == PROFILE_PYTHON and shutil.which("ruff"):
            return ("ruff", "check", "--fix", ".") if apply else ("ruff", "check", ".")
        if stack == PROFILE_GO and shutil.which("gofmt"):
            return ("gofmt", "-w", ".") if apply else ("gofmt", "-l", ".")
        if stack == PROFILE_ANGULAR and _has_eslint_config(root) and shutil.which("npx"):
            return ("npx", "--no-install", "eslint", "--fix", ".") if apply else ("npx", "--no-install", "eslint", ".")
    return ()


def resolve_codemod_command(root: Path, apply: bool = False,
                            environ: Mapping[str, str] | None = None) -> tuple[str, ...]:
    repo_root = root.resolve()
    raw = aecb_config.load(repo_root, environ).get(KEY_CODEMOD_CMD)
    if isinstance(raw, list):
        cmd = tuple(str(x).strip() for x in raw if str(x).strip())
        if cmd:
            return cmd
    elif isinstance(raw, str) and raw.strip():
        cmd = tuple(shlex.split(raw.strip(), posix=(sys.platform != "win32")))
        if cmd:
            return cmd
    return _stack_codemod(repo_root, apply)


def _clip(text: str) -> str:
    cleaned, _ = redact_secrets(" ".join((text or "").split()))
    if len(cleaned) <= MAX_MSG_CHARS:
        return cleaned
    return cleaned[: MAX_MSG_CHARS - 3].rstrip() + "..."


def run_codemod(root: Path, apply: bool = False,
                environ: Mapping[str, str] | None = None) -> CodemodResult:
    repo_root = root.resolve()
    try:
        cmd = resolve_codemod_command(repo_root, apply=apply, environ=environ)
    except (aecb_config.ConfigError, OSError, ValueError) as exc:
        return CodemodResult(STATUS_FAIL, (), 1, _clip(str(exc)))
    if not cmd:
        return CodemodResult(STATUS_SKIP, (), 0, "Sin codemod configurado o herramienta instalada.")
    rejected = hook_safety.deny_reason(" ".join(cmd))
    if rejected:
        return CodemodResult(STATUS_FAIL, cmd, 1, _clip(rejected))
    try:
        proc = subprocess.run(
            list(cmd), cwd=str(repo_root), capture_output=True, text=True,
            encoding=ENCODING, errors="replace", timeout=DEFAULT_TIMEOUT_S, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return CodemodResult(STATUS_FAIL, cmd, 1, _clip(str(exc)))
    combined = "\n".join(p for p in (proc.stdout, proc.stderr) if p).strip()
    gofmt_unformatted = cmd[0] == "gofmt" and not apply and bool(proc.stdout.strip())
    ok = proc.returncode == 0 and not gofmt_unformatted
    return CodemodResult(STATUS_OK if ok else STATUS_FAIL, cmd, 1 if gofmt_unformatted else proc.returncode,
                         _clip(combined or f"exit={proc.returncode}"))


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Guides computacionales: LSP y codemods.")
    parser.add_argument("action", choices=("lsp", "check", "apply"))
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    root = args.repo.resolve()
    if args.action == "lsp":
        items = detect_lsp_servers(root)
        if args.json:
            print(json.dumps([item.to_dict() for item in items], ensure_ascii=False))
        elif items:
            for item in items:
                tag = "OK" if item.installed else "MISSING"
                print(f"[lsp] {tag:<7} {item.stack}: {item.server}")
        else:
            print("[lsp] Sin stacks con servidor LSP declarado.")
        return 0
    res = run_codemod(root, apply=(args.action == "apply"))
    if args.json:
        print(json.dumps(res.to_dict(), ensure_ascii=False))
    else:
        print(f"[codemod] {res.status}: {res.message}")
    return 1 if res.status == STATUS_FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
