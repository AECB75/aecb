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
import datetime
import json
from pathlib import Path, PureWindowsPath
import re
import subprocess
import sys
import tempfile
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import eval_split  # noqa: E402
import file_lock  # noqa: E402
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
_K_AGY_SDK_EVAL = "agy_sdk_eval"
_K_SPLITS = "splits"
_K_OVERFIT = "overfit_warning"
_K_GRADER = "grader_consistency"

EVAL_BANK_REL = Path(".governance") / "eval-bank.json"
_KIND_INCIDENT = "incident"
_KIND_REVERT = "revert"
_ASSERT_FILE_EXISTS = "file_exists"
_ASSERT_PATTERN_PRESENT = "pattern_present"
_ASSERT_PATTERN_ABSENT = "pattern_absent"
VALID_CASE_KINDS = frozenset({_KIND_INCIDENT, _KIND_REVERT})
VALID_ASSERTION_TYPES = frozenset({_ASSERT_FILE_EXISTS, _ASSERT_PATTERN_PRESENT, _ASSERT_PATTERN_ABSENT})
_K_CASES = "cases"
_K_ASSERTIONS = "assertions"
_K_PATH = "path"
_K_PATTERN = "pattern"
_K_KIND = "kind"
_K_SOURCE = "source"
_K_SUMMARY = "summary"
_K_POSTMORTEM = "postmortem"
_K_AFFECTED = "affected_files"
_K_STATUS = "status"
_DRIVE_PREFIX = re.compile(r"^[A-Za-z]:")
_PM_BRANCH_RE = re.compile(r"(?:\*\*ID de Tarea\*\*:\s*`([^`]+)`|^#\s*Post[- ]?Mortem[^:]*:\s*(\S+))", re.MULTILINE | re.IGNORECASE)
_PM_PROBLEM_RE = re.compile(r"^-\s*\*\*Problema\*\*:\s*(.+)$", re.MULTILINE)
_BACKTICK_PATH_RE = re.compile(r"`([A-Za-z0-9_./-]+\.[A-Za-z0-9]{1,8})`")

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


def _resolve_bank_path(repo_root: Path, bank_path: Optional[Path] = None) -> Path:
    root = Path(repo_root).resolve()
    if bank_path is None:
        return (root / EVAL_BANK_REL).resolve()
    candidate = Path(bank_path)
    return candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()


def _safe_repo_target(repo_root: Path, raw_rel: str) -> Optional[Path]:
    cleaned = str(raw_rel or "").strip().replace("\\", "/")
    if not cleaned or "\x00" in cleaned:
        return None
    if cleaned.startswith(("/", "\\")) or _DRIVE_PREFIX.match(cleaned) or PureWindowsPath(cleaned).is_absolute():
        return None
    root_resolved = Path(repo_root).resolve()
    candidate = (root_resolved / cleaned).resolve()
    try:
        candidate.relative_to(root_resolved)
    except ValueError:
        return None
    return candidate


def _now_utc_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_eval_bank(repo_root: Path, bank_path: Optional[Path] = None) -> Dict[str, Any]:
    """Carga el banco de evals ($0) o devuelve una estructura vacía si no existe."""
    target = _resolve_bank_path(repo_root, bank_path)
    if not target.is_file():
        return {"version": 1, _K_CASES: []}
    data = json.loads(target.read_text(encoding=UTF8))
    if not isinstance(data, dict) or not isinstance(data.get(_K_CASES), list):
        raise ValueError(f"Banco de evals inválido en {target}")
    return data


def _truncate_text(text: str, limit: int = 280) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    cut = cleaned[: limit - 3].rsplit(" ", 1)[0]
    return (cut or cleaned[: limit - 3]) + "..."


def _normalize_assertions(
    repo_root: Path,
    raw_assertions: Sequence[Mapping[str, Any]],
    postmortem: str,
    affected_files: Sequence[str],
) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    seen: set[Tuple[str, str, str]] = set()

    def _add(entry: Dict[str, str]) -> None:
        key = (entry["type"], entry[_K_PATH], entry.get(_K_PATTERN, ""))
        if key not in seen:
            seen.add(key)
            out.append(entry)

    if postmortem and _safe_repo_target(repo_root, postmortem):
        _add({"type": _ASSERT_FILE_EXISTS, _K_PATH: postmortem.replace("\\", "/")})
    for item in raw_assertions:
        entry = {"type": str(item.get("type", "")).strip(), _K_PATH: str(item.get(_K_PATH, "")).strip().replace("\\", "/")}
        if _K_PATTERN in item and item[_K_PATTERN] is not None:
            entry[_K_PATTERN] = str(item[_K_PATTERN])
        _add(entry)
    if not raw_assertions:
        for rel in affected_files:
            safe = _safe_repo_target(repo_root, rel)
            if safe is not None and safe.is_file():
                _add({"type": _ASSERT_FILE_EXISTS, _K_PATH: rel.replace("\\", "/")})
    return out


def register_regression_case(
    repo_root: Path,
    case: Mapping[str, Any],
    bank_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Registra o actualiza (idempotente) un caso de regresión incidente/revert en el banco $0."""
    case_id = str(case.get("id", "")).strip()
    kind = str(case.get(_K_KIND, _KIND_INCIDENT)).strip().lower()
    source = str(case.get(_K_SOURCE, "")).strip()
    if not case_id or not source:
        raise ValueError("El caso de regresión requiere 'id' y 'source' no vacíos.")
    if kind not in VALID_CASE_KINDS:
        raise ValueError(f"Tipo de caso inválido '{kind}' (usa: {', '.join(sorted(VALID_CASE_KINDS))}).")

    postmortem = str(case.get(_K_POSTMORTEM, "")).strip().replace("\\", "/")
    affected = [str(f).strip().replace("\\", "/") for f in (case.get(_K_AFFECTED) or []) if str(f).strip()]
    assertions = _normalize_assertions(repo_root, case.get(_K_ASSERTIONS) or (), postmortem, affected)
    entry: Dict[str, Any] = {
        "id": case_id,
        _K_KIND: kind,
        _K_SOURCE: source,
        _K_SUMMARY: str(case.get(_K_SUMMARY, "")).strip(),
        "split": str(case.get("split", "held-out")).strip() or "held-out",
        "commit": str(case.get("commit", "")).strip(),
        _K_POSTMORTEM: postmortem,
        _K_AFFECTED: affected,
        "created_utc": str(case.get("created_utc") or _now_utc_iso()),
        _K_ASSERTIONS: assertions,
    }

    target = _resolve_bank_path(repo_root, bank_path)
    lock_path = target.with_suffix(".lock")
    with file_lock.file_lock(lock_path):
        bank = load_eval_bank(repo_root, target)
        cases = [c for c in bank[_K_CASES] if str(c.get("id", "")) != case_id]
        cases.append(entry)
        bank[_K_CASES] = sorted(cases, key=lambda c: str(c.get("id", "")))
        file_lock.write_atomic(target, json.dumps(bank, ensure_ascii=False, indent=2) + "\n", encoding=UTF8)
    return entry


def register_from_postmortem(
    repo_root: Path,
    pm_path: Path,
    bank_path: Optional[Path] = None,
    kind: str = _KIND_INCIDENT,
    extra_assertions: Sequence[Mapping[str, Any]] = (),
) -> Dict[str, Any]:
    """Extrae metadatos de un postmortem 5W y lo registra como caso de regresión."""
    root = Path(repo_root).resolve()
    resolved_pm = pm_path.resolve() if pm_path.is_absolute() else (root / pm_path).resolve()
    if not resolved_pm.is_file():
        raise FileNotFoundError(f"Post-mortem no encontrado: {pm_path}")
    text = resolved_pm.read_text(encoding=UTF8, errors="replace")
    branch_match = _PM_BRANCH_RE.search(text)
    source = (branch_match.group(1) or branch_match.group(2)) if branch_match else resolved_pm.stem
    prob_match = _PM_PROBLEM_RE.search(text)
    summary = prob_match.group(1).strip() if prob_match else f"Regresión derivada de {resolved_pm.name}"
    try:
        rel_pm = resolved_pm.relative_to(root).as_posix()
    except ValueError:
        rel_pm = resolved_pm.name
    affected = sorted({
        m.group(1) for m in _BACKTICK_PATH_RE.finditer(text)
        if (safe := _safe_repo_target(root, m.group(1))) is not None and safe.is_file() and safe != resolved_pm
    })
    case_id = re.sub(r"[^a-z0-9]+", "_", source.lower()).strip("_") or resolved_pm.stem.lower()
    return register_regression_case(
        root,
        {
            "id": case_id,
            _K_KIND: kind,
            _K_SOURCE: source,
            _K_SUMMARY: _truncate_text(summary),
            _K_POSTMORTEM: rel_pm,
            _K_AFFECTED: affected,
            _K_ASSERTIONS: list(extra_assertions),
        },
        bank_path=bank_path,
    )


def register_from_git_revert(
    repo_root: Path,
    rev: str = "HEAD",
    bank_path: Optional[Path] = None,
    postmortem: str = "",
    extra_assertions: Sequence[Mapping[str, Any]] = (),
) -> Dict[str, Any]:
    """Registra un commit (o revert) de git como caso de regresión en el banco $0."""
    root = Path(repo_root).resolve()
    meta_proc = subprocess.run(
        ["git", "-C", str(root), "show", "--no-patch", "--format=%h%n%s", rev],
        capture_output=True, text=True, encoding=UTF8, check=False,
    )
    if meta_proc.returncode != 0 or not meta_proc.stdout.strip():
        raise ValueError(f"No se pudo inspeccionar el commit '{rev}' en {root}.")
    lines = meta_proc.stdout.strip().splitlines()
    short_sha = lines[0].strip()
    subject = lines[1].strip() if len(lines) > 1 else rev
    files_proc = subprocess.run(
        ["git", "-C", str(root), "diff-tree", "--no-commit-id", "--name-only", "-r", rev],
        capture_output=True, text=True, encoding=UTF8, check=False,
    )
    affected = [ln.strip().replace("\\", "/") for ln in files_proc.stdout.splitlines() if ln.strip()]
    return register_regression_case(
        root,
        {
            "id": f"revert_{short_sha}",
            _K_KIND: "revert",
            _K_SOURCE: f"git:{short_sha}",
            _K_SUMMARY: _truncate_text(subject),
            "commit": short_sha,
            _K_POSTMORTEM: postmortem,
            _K_AFFECTED: affected,
            _K_ASSERTIONS: list(extra_assertions),
        },
        bank_path=bank_path,
    )


def _eval_assertion(repo_root: Path, item: Mapping[str, Any]) -> Tuple[bool, str]:
    atype = str(item.get("type", "")).strip()
    raw_rel = str(item.get(_K_PATH, "")).strip()
    if atype not in VALID_ASSERTION_TYPES:
        return False, f"aserción desconocida '{atype}'"
    target = _safe_repo_target(repo_root, raw_rel)
    if target is None:
        return False, f"ruta insegura o fuera del repo: '{raw_rel}'"
    if atype == _ASSERT_FILE_EXISTS:
        return (True, "") if target.is_file() else (False, f"falta fichero esperado: {raw_rel}")
    if not target.is_file():
        return False, f"falta fichero para comprobar patrón: {raw_rel}"
    pattern = str(item.get(_K_PATTERN, ""))
    if not pattern:
        return False, f"patrón vacío en '{raw_rel}'"
    text = target.read_text(encoding=UTF8, errors="replace")
    if atype == _ASSERT_PATTERN_PRESENT:
        return (True, "") if pattern in text else (False, f"patrón ausente en {raw_rel}: '{pattern}'")
    return (True, "") if pattern not in text else (False, f"regresión detectada en {raw_rel}: reapareció '{pattern}'")


def evaluate_regression_bank(repo_root: Path, bank_path: Optional[Path] = None) -> Dict[str, Any]:
    """Evalúa todos los casos registrados en .governance/eval-bank.json a coste 0 $."""
    target = _resolve_bank_path(repo_root, bank_path)
    if not target.is_file():
        return {"total": 0, "passed": 0, "failed": 0, _K_CASES: [], "ok": True}
    try:
        bank = load_eval_bank(repo_root, target)
    except (OSError, ValueError) as exc:
        err_case = {"id": "eval-bank", _K_STATUS: _CHECK_FAIL, "failures": [str(exc)]}
        return {"total": 1, "passed": 0, "failed": 1, _K_CASES: [err_case], "ok": False}

    results: List[Dict[str, Any]] = []
    for case in bank[_K_CASES]:
        cid = str(case.get("id", "?"))
        assertions = case.get(_K_ASSERTIONS) or []
        failures = [f"caso '{cid}' sin aserciones"] if not assertions else [
            msg for ok, msg in (_eval_assertion(repo_root, item) for item in assertions) if not ok
        ]
        results.append({
            "id": cid,
            _K_KIND: case.get(_K_KIND, _KIND_INCIDENT),
            "split": str(case.get("split", "")).strip(),
            _K_STATUS: _CHECK_PASS if not failures else _CHECK_FAIL,
            "failures": failures,
        })
    passed = sum(1 for r in results if r[_K_STATUS] == _CHECK_PASS)
    failed = len(results) - passed
    return {"total": len(results), "passed": passed, "failed": failed, _K_CASES: results, "ok": failed == 0}


def _pair_diff_sign(a: float, b: float) -> int:
    return 1 if a > b else (-1 if a < b else 0)


def kendall_tau(rank_a: Sequence[float], rank_b: Sequence[float]) -> float:
    """Calcula correlación Kendall tau-b entre dos rankings o vectores de puntuaciones."""
    if len(rank_a) != len(rank_b):
        raise ValueError("rank_a y rank_b deben tener la misma longitud.")
    n = len(rank_a)
    if n < 2:
        raise ValueError("Se requieren al menos 2 elementos para calcular Kendall tau.")
    concordant = discordant = ties_a = ties_b = 0
    for i in range(n - 1):
        for j in range(i + 1, n):
            sa = _pair_diff_sign(rank_a[i], rank_a[j])
            sb = _pair_diff_sign(rank_b[i], rank_b[j])
            ties_a += int(sa == 0)
            ties_b += int(sb == 0)
            prod = sa * sb
            concordant += int(prod > 0)
            discordant += int(prod < 0)
    total_pairs = n * (n - 1) / 2.0
    denom = ((total_pairs - ties_a) * (total_pairs - ties_b)) ** 0.5
    return 0.0 if denom == 0.0 else (concordant - discordant) / denom


def check_proxy_fidelity(
    proxy_scores: Sequence[float],
    eval_scores: Sequence[float],
    min_tau: float = 0.5,
) -> Dict[str, Any]:
    """Evalúa fidelidad del proxy estilo DuoDiscover exigiendo Kendall tau >= min_tau."""
    tau = kendall_tau(proxy_scores, eval_scores)
    drift = tau < min_tau
    return {
        "ok": not drift,
        "drift": drift,
        "tau": round(tau, 4),
        "min_tau": float(min_tau),
        "n": len(proxy_scores),
    }


def run_agy_sdk_eval(repo_root: Path, sdk: Any = None) -> Dict[str, Any]:
    """Ejecuta evaluación opcional ``.eval()`` del SDK; sin SDK devuelve ``SKIP`` limpio (ok=True)."""
    try:
        import agy_sdk_adapter as adapter  # noqa: PLC0415 - carga perezosa
    except ImportError as exc:
        return {_K_STATUS: "SKIP", "ok": True, "reason": str(exc), "cases": 0}
    status = adapter.sdk_status(sdk=sdk, start=repo_root)
    if not status.available:
        return {_K_STATUS: "SKIP", "ok": True, "reason": status.reason, "cases": 0}
    mod = sdk if sdk is not None else adapter.load_sdk()
    eval_fn = getattr(mod, "eval", None)
    if not callable(eval_fn):
        return {_K_STATUS: "SKIP", "ok": True, "reason": "El SDK instalado no expone .eval().", "cases": 0}
    raw = eval_fn(repo_root=str(repo_root))
    if isinstance(raw, Mapping):
        ok = bool(raw.get("ok", True))
        cases = int(raw.get("cases", 0)) if isinstance(raw.get("cases"), int) else 0
        return {_K_STATUS: _CHECK_PASS if ok else _CHECK_FAIL, "ok": ok, "cases": cases, "result": dict(raw)}
    return {_K_STATUS: _CHECK_PASS, "ok": True, "cases": 1, "result": raw}


def run_eval(
    repo_root: Path,
    bank_path: Optional[Path] = None,
    with_agy_sdk: bool = False,
    sdk: Any = None,
    held_out_ratio: float = eval_split.DEFAULT_HELD_OUT_RATIO,
    baseline: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    root = Path(repo_root).resolve()
    tokens = _measure_instruction_tokens(root)
    prompt_eval = _eval_prompt_audit_fixture(root)
    harness_eval = _eval_harness_audit_fixture(root)
    contracts = [
        _check_session_gate_contract(),
        _check_autonomous_loop_contract(root),
        _check_hook_pretool_contract(),
    ]
    regression = evaluate_regression_bank(root, bank_path)
    splits = eval_split.build_split_report(regression[_K_CASES], held_out_ratio=held_out_ratio, baseline=baseline)
    sdk_eval = run_agy_sdk_eval(root, sdk=sdk) if with_agy_sdk else None
    all_ok = (
        prompt_eval[_K_DETECTED_NOISE]
        and prompt_eval[_K_REPO_CLEAN]
        and harness_eval[_K_DETECTED_NOISE]
        and harness_eval[_K_REPO_CLEAN]
        and all(c.status == _CHECK_PASS for c in contracts)
        and regression["ok"]
        and (sdk_eval is None or bool(sdk_eval["ok"]))
    )
    report: Dict[str, Any] = {
        "ok": all_ok,
        "tokens": tokens,
        "prompt_audit": prompt_eval,
        "harness_audit": harness_eval,
        "contracts": [asdict(c) for c in contracts],
        "regression_bank": regression,
        _K_SPLITS: splits,
        _K_OVERFIT: splits[_K_OVERFIT],
    }
    if sdk_eval is not None:
        report[_K_AGY_SDK_EVAL] = sdk_eval
    return report


def _parse_pattern_specs(specs: Sequence[str], kind: str) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    for spec in specs:
        if "::" not in spec:
            raise ValueError(f"Usa el formato 'ruta::patrón' en '{spec}'.")
        rel, pat = spec.split("::", 1)
        if not rel.strip() or not pat:
            raise ValueError(f"Especificación vacía en '{spec}'.")
        out.append({"type": kind, _K_PATH: rel.strip(), _K_PATTERN: pat})
    return out


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Benchmark y regresión $0 de auditorías aecb (RF-11, #247).")
    parser.add_argument("--repo", default=".", help="Raíz del repositorio.")
    parser.add_argument("--bank", type=Path, default=None, help="Ruta opcional del banco eval-bank.json.")
    parser.add_argument("--check", action="store_true", help="Devuelve 1 si falla algún contrato, auditoría o eval.")
    parser.add_argument("--with-agy-sdk", action="store_true", help="Ejecuta evaluación opcional .eval() del SDK (SKIP si falta).")
    parser.add_argument("--regressions-only", action="store_true", help="Evalúa únicamente el banco de regresiones $0.")
    parser.add_argument("--json", action="store_true", help="Emite salida JSON.")
    parser.add_argument("--html", nargs="?", const="-", default=None, metavar="RUTA",
                        help="Emite reporte HTML estático (stdout si se omite ruta).")
    parser.add_argument("--list-cases", action="store_true", help="Lista los casos de regresión registrados.")
    parser.add_argument("--register-incident", action="store_true", help="Registra un incidente manual en el banco.")
    parser.add_argument("--register-postmortem", type=Path, default=None, help="Registra desde un PM_*.md.")
    parser.add_argument("--register-revert", nargs="?", const="HEAD", default=None, help="Registra un commit/revert git.")
    parser.add_argument("--case-id", default="", help="Identificador único del caso.")
    parser.add_argument("--source", default="", help="Rama, commit o origen del incidente.")
    parser.add_argument("--kind", default=_KIND_INCIDENT, choices=sorted(VALID_CASE_KINDS), help="Tipo de caso.")
    parser.add_argument("--summary", default="", help="Resumen corto del fallo.")
    parser.add_argument("--postmortem", default="", help="Ruta relativa al postmortem 5W asociado.")
    parser.add_argument("--file", action="append", default=[], help="Fichero cuya existencia debe mantenerse.")
    parser.add_argument("--pattern-present", action="append", default=[], help="Aserción 'ruta::patrón' esperado.")
    parser.add_argument("--pattern-absent", action="append", default=[], help="Aserción 'ruta::patrón' prohibido.")
    parser.add_argument("--held-out-ratio", type=float, default=eval_split.DEFAULT_HELD_OUT_RATIO, help="Proporción held-out (0..1).")
    parser.add_argument("--baseline", type=Path, default=None, help="Reporte JSON previo para detectar sobreajuste.")
    parser.add_argument("--check-grader", action="store_true", help="Ejecuta el evaluador dos veces y reporta flip rate.")
    parser.add_argument("--grader-sample", action="append", default=[], help="Salida a comprobar en --check-grader.")
    parser.add_argument("--grader-file", type=Path, default=None, help="Fichero texto/JSONL para --check-grader.")
    parser.add_argument("--max-flip-rate", type=float, default=0.0, help="Tasa máxima tolerada de discrepancia.")
    return parser


def _handle_register(args: argparse.Namespace, root: Path) -> Optional[Dict[str, Any]]:
    assertions = (
        [{"type": _ASSERT_FILE_EXISTS, _K_PATH: f} for f in args.file]
        + _parse_pattern_specs(args.pattern_present, _ASSERT_PATTERN_PRESENT)
        + _parse_pattern_specs(args.pattern_absent, _ASSERT_PATTERN_ABSENT)
    )
    if args.register_postmortem is not None:
        return register_from_postmortem(root, args.register_postmortem, args.bank, args.kind, assertions)
    if args.register_revert is not None:
        return register_from_git_revert(root, args.register_revert, args.bank, args.postmortem, assertions)
    if args.register_incident:
        return register_regression_case(
            root,
            {
                "id": args.case_id,
                _K_KIND: args.kind,
                _K_SOURCE: args.source,
                _K_SUMMARY: args.summary,
                _K_POSTMORTEM: args.postmortem,
                _K_AFFECTED: args.file,
                _K_ASSERTIONS: assertions,
            },
            bank_path=args.bank,
        )
    return None


def _render_registered(registered: Mapping[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(registered, ensure_ascii=False, indent=2))
        return
    print(f"[audit-eval] Registrado '{registered['id']}' ({registered[_K_KIND]}) -> {len(registered[_K_ASSERTIONS])} aserciones")


def _render_case_list(bank: Mapping[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(bank, ensure_ascii=False, indent=2))
        return
    for case in bank[_K_CASES]:
        print(f"- {case['id']} [{case.get(_K_KIND, _KIND_INCIDENT)}] ({case.get(_K_SOURCE, '')}): {case.get(_K_SUMMARY, '')}")


def _render_regressions(reg: Mapping[str, Any], as_json: bool, splits: Optional[Mapping[str, Any]] = None) -> None:
    if as_json:
        payload = dict(reg) if splits is None else {**reg, _K_SPLITS: splits, _K_OVERFIT: splits[_K_OVERFIT]}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    print(f"[audit-eval] regresiones={reg['passed']}/{reg['total']} ({_CHECK_PASS if reg['ok'] else _CHECK_FAIL})")
    if splits is not None:
        _render_splits(splits)


def _render_splits(splits: Mapping[str, Any]) -> None:
    tr = splits[eval_split.SPLIT_TRAIN]
    ho = splits[eval_split.SPLIT_HELD_OUT]
    print(f"- splits: train={tr['passed']}/{tr['total']} (score={tr['score']}) | held-out={ho['passed']}/{ho['total']} (score={ho['score']})")
    if splits.get(_K_OVERFIT):
        print(f"- [WARN] {_K_OVERFIT}: train_delta={splits.get('train_delta')} held_out_delta={splits.get('held_out_delta')}")


def _render_grader(res: Mapping[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return
    status = _CHECK_PASS if res["ok"] else _CHECK_FAIL
    print(f"[audit-eval] {_K_GRADER} {status} | flip_rate={res['flip_rate']} ({res['flips']}/{res['total']}, runs={res['runs']})")


def _render_eval_report(report: Mapping[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    status = _CHECK_PASS if report["ok"] else _CHECK_FAIL
    reg = report["regression_bank"]
    print(f"[audit-eval] {status} | tokens={report['tokens']['total']} | regresiones={reg['passed']}/{reg['total']}")
    print(
        f"- prompt_audit: fixture={report['prompt_audit']['fixture_findings']} "
        f"-> repo={report['prompt_audit']['repo_findings']} (HIGH={report['prompt_audit']['repo_high']})"
    )
    print(
        f"- harness_audit: fixture={report['harness_audit']['fixture_findings']} "
        f"-> repo={report['harness_audit']['repo_findings']} (HIGH={report['harness_audit']['repo_high']})"
    )
    for item in report["contracts"]:
        print(f"- [{item[_K_STATUS]}] {item['name']}: {item['detail']}")
    for item in reg[_K_CASES]:
        if item[_K_STATUS] != _CHECK_PASS:
            print(f"- [FAIL] eval:{item['id']}: {'; '.join(item['failures'])}")
    if _K_SPLITS in report:
        _render_splits(report[_K_SPLITS])
    if _K_AGY_SDK_EVAL in report:
        se = report[_K_AGY_SDK_EVAL]
        detail = se.get("reason") or f"cases={se.get('cases', 0)}"
        print(f"- [{se[_K_STATUS]}] {_K_AGY_SDK_EVAL}: {detail}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    root = Path(args.repo).resolve()
    try:
        registered = _handle_register(args, root)
        baseline = eval_split.load_baseline_report(args.baseline)
        if args.check_grader:
            samples = eval_split.load_grader_samples(args.grader_sample, args.grader_file)
            res = eval_split.check_grader_consistency(eval_split.default_eval_grader, samples, max_flip_rate=args.max_flip_rate)
            _render_grader(res, args.json)
            return 1 if (args.check and not res["ok"]) else 0
    except (OSError, ValueError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    if registered is not None:
        _render_registered(registered, args.json)
        if not args.check:
            return 0
    if args.list_cases:
        _render_case_list(load_eval_bank(root, args.bank), args.json)
        return 0
    if args.regressions_only:
        reg = evaluate_regression_bank(root, args.bank)
        splits = eval_split.build_split_report(reg[_K_CASES], held_out_ratio=args.held_out_ratio, baseline=baseline)
        if args.html is not None:
            import audit_html  # noqa: PLC0415
            audit_html.emit_html(audit_html.render_eval_report(reg, title="Regresiones $0 (audit_eval)"), args.html)
        else:
            _render_regressions(reg, args.json, splits=splits)
        return 1 if (args.check and not reg["ok"]) else 0

    report = run_eval(root, args.bank, with_agy_sdk=args.with_agy_sdk, held_out_ratio=args.held_out_ratio, baseline=baseline)
    if args.html is not None:
        import audit_html  # noqa: PLC0415
        audit_html.emit_html(audit_html.render_eval_report(report), args.html)
    else:
        _render_eval_report(report, args.json)
    return 1 if (args.check and not report["ok"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
