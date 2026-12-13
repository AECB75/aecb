#!/usr/bin/env python3
"""Batería reproducible de evaluación $0 para auditorías y contratos críticos (RF-11).

Solo stdlib. Se espeja en aecb-cc/scripts/py/ mediante sync_harness.py.
Mide tokens estimados de instrucciones, hallazgos antes/después de
prompt_audit/harness_audit y contratos deterministas (session_gate,
autonomous_loop, hook_pretool).
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sys
import tempfile
from typing import Any, Dict, List, Optional, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import harness_audit  # noqa: E402
import hook_pretool  # noqa: E402
import prompt_audit  # noqa: E402
import session_gate  # noqa: E402

UTF8 = "utf-8"
_CHARS_PER_TOKEN = 4
_CHECK_PASS = "PASS"
_CHECK_FAIL = "FAIL"
_K_DETECTED_NOISE = "detected_noise"
_K_REPO_CLEAN = "repo_clean"
_CONTRACT_LOOP = "autonomous_loop_clock"

NOISY_PROMPT_FIXTURE = (
    "# Fixture ruidoso\n\n"
    "**IMPORTANT**: debes verificar todo.\n"
    "Usa un <scratchpad> interno para pensar.\n"
    "Must delegate every edit to a subagent.\n"
    "Ejecuta `scripts/claw.js` antes de responder.\n\n"
    "### CRITICAL -- Security\n"
    "Encabezado de severidad legítimo.\n"
)


@dataclass(frozen=True)
class ContractCheck:
    name: str
    status: str
    detail: str


def estimate_tokens(text: str) -> int:
    return (len(text) + _CHARS_PER_TOKEN - 1) // _CHARS_PER_TOKEN if text else 0


def _measure_instruction_tokens(root: Path) -> Dict[str, int]:
    targets = {
        "rules_agents_md": root / "rules" / "AGENTS.md",
        "template_claude_md": root / "aecb-cc" / "project-template" / "CLAUDE.md",
    }
    sizes: Dict[str, int] = {}
    for key, path in targets.items():
        if path.is_file():
            sizes[key] = estimate_tokens(path.read_text(encoding=UTF8, errors="replace"))
        else:
            sizes[key] = 0
    sizes["total"] = sum(sizes.values())
    return sizes


def _eval_prompt_audit_fixture(root: Path) -> Dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        sample = tmp_path / "noisy.md"
        sample.write_text(NOISY_PROMPT_FIXTURE, encoding=UTF8)
        noisy = prompt_audit.audit_repo(tmp_path, sample)
        clean = prompt_audit.audit_repo(root)
    noisy_high = sum(1 for item in noisy if item.severity == "HIGH")
    clean_high = sum(1 for item in clean if item.severity == "HIGH")
    return {
        "fixture_findings": len(noisy),
        "fixture_high": noisy_high,
        "repo_findings": len(clean),
        "repo_high": clean_high,
        _K_DETECTED_NOISE: len(noisy) >= 4,
        _K_REPO_CLEAN: clean_high == 0,
    }


def _eval_harness_audit_fixture(root: Path) -> Dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        hooks_dir = tmp_path / "aecb-cc" / "packs" / "mods" / "hooks"
        hooks_dir.mkdir(parents=True)
        (hooks_dir / "register.ts").write_text(
            'on("tool.call", { tool: "Bash" }, async (e, $, next) => next(e));\n',
            encoding=UTF8,
        )
        py_dir = tmp_path / "scripts" / "py"
        py_dir.mkdir(parents=True)
        (py_dir / "sample_budget.py").write_text("DEFAULT_THRESHOLD = 45_000\n", encoding=UTF8)
        noisy = harness_audit.audit_harness(tmp_path)
    clean = harness_audit.audit_harness(root)
    return {
        "fixture_findings": noisy["total"],
        "fixture_high": noisy["high"],
        "repo_findings": clean["total"],
        "repo_high": clean["high"],
        _K_DETECTED_NOISE: noisy["high"] >= 2,
        _K_REPO_CLEAN: clean["high"] == 0,
    }


def _check_session_gate_contract() -> ContractCheck:
    has_cap = hasattr(session_gate, "DEFAULT_STOP_BLOCK_CAP") or "CLAUDE_CODE_STOP_HOOK_BLOCK_CAP" in (
        Path(session_gate.__file__).read_text(encoding=UTF8, errors="replace")
    )
    return ContractCheck(
        "session_gate_stop_cap",
        _CHECK_PASS if has_cap else _CHECK_FAIL,
        "Soporte CLAUDE_CODE_STOP_HOOK_BLOCK_CAP presente." if has_cap else "Falta cap de Stop.",
    )


def _check_autonomous_loop_contract(root: Path) -> ContractCheck:
    loop_file = root / "scripts" / "py" / "autonomous_loop.py"
    if not loop_file.is_file():
        return ContractCheck(_CONTRACT_LOOP, _CHECK_FAIL, "Falta autonomous_loop.py.")
    text = loop_file.read_text(encoding=UTF8, errors="replace")
    required = ("{elapsed_s}", "{remaining_s}", "AECB_LOOP_ELAPSED_S")
    missing = [item for item in required if item not in text]
    if missing:
        return ContractCheck(_CONTRACT_LOOP, _CHECK_FAIL, f"Faltan: {', '.join(missing)}.")
    return ContractCheck(_CONTRACT_LOOP, _CHECK_PASS, "Señales de tiempo presentes.")


def _check_hook_pretool_contract() -> ContractCheck:
    def _boom(_payload: Dict[str, Any], _raw: str, _fmt: str, _agent: str) -> Optional[Any]:
        raise RuntimeError("fallo simulado")

    orig = hook_pretool.GUARDS["safety"]
    try:
        hook_pretool.GUARDS["safety"] = _boom
        decision = hook_pretool.decide(
            {"tool_name": "Bash", "tool_input": {"command": "echo ok"}},
            '{"tool_name": "Bash"}',
            "claude",
            "claude",
            guards=("safety",),
            fail_closed_guards=("safety",),
        )
    finally:
        hook_pretool.GUARDS["safety"] = orig

    ok = decision is not None and decision[0] == hook_pretool.DENY
    return ContractCheck(
        "hook_pretool_fail_closed",
        _CHECK_PASS if ok else _CHECK_FAIL,
        "DENY determinista ante excepción en guarda." if ok else f"Decisión inesperada: {decision}.",
    )


def run_eval(repo_root: Path) -> Dict[str, Any]:
    root = Path(repo_root).resolve()
    tokens = _measure_instruction_tokens(root)
    prompt_eval = _eval_prompt_audit_fixture(root)
    harness_eval = _eval_harness_audit_fixture(root)
    contracts = [
        _check_session_gate_contract(),
        _check_autonomous_loop_contract(root),
        _check_hook_pretool_contract(),
    ]
    all_ok = (
        prompt_eval[_K_DETECTED_NOISE]
        and prompt_eval[_K_REPO_CLEAN]
        and harness_eval[_K_DETECTED_NOISE]
        and harness_eval[_K_REPO_CLEAN]
        and all(c.status == _CHECK_PASS for c in contracts)
    )
    return {
        "ok": all_ok,
        "tokens": tokens,
        "prompt_audit": prompt_eval,
        "harness_audit": harness_eval,
        "contracts": [asdict(c) for c in contracts],
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark y regresión $0 de auditorías aecb (RF-11).")
    parser.add_argument("--repo", default=".", help="Raíz del repositorio.")
    parser.add_argument("--check", action="store_true", help="Devuelve 1 si falla algún contrato o auditoría.")
    parser.add_argument("--json", action="store_true", help="Emite salida JSON.")
    args = parser.parse_args(argv)

    report = run_eval(Path(args.repo))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = _CHECK_PASS if report["ok"] else _CHECK_FAIL
        print(f"[audit-eval] {status} | tokens={report['tokens']['total']}")
        print(
            f"- prompt_audit: fixture={report['prompt_audit']['fixture_findings']} "
            f"-> repo={report['prompt_audit']['repo_findings']} (HIGH={report['prompt_audit']['repo_high']})"
        )
        print(
            f"- harness_audit: fixture={report['harness_audit']['fixture_findings']} "
            f"-> repo={report['harness_audit']['repo_findings']} (HIGH={report['harness_audit']['repo_high']})"
        )
        for item in report["contracts"]:
            print(f"- [{item['status']}] {item['name']}: {item['detail']}")
    if args.check and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
