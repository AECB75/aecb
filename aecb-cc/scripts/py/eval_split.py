#!/usr/bin/env python3
"""Helpers puros de partición train/held-out y consistencia de grader ($0).

Solo stdlib. Se espeja en aecb-cc/scripts/py/ mediante sync_harness.py.
Complementa a audit_eval.py manteniendo su tamaño bajo el límite S104 <= 800.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

SPLIT_TRAIN = "train"
SPLIT_HELD_OUT = "held-out"
VALID_SPLITS = frozenset({SPLIT_TRAIN, SPLIT_HELD_OUT})
DEFAULT_HELD_OUT_RATIO = 0.3
_HASH_DIVISOR = float(0xFFFFFFFF)
_CHECK_PASS = "PASS"
_K_SPLIT = "split"
_K_SCORE = "score"
_K_STATUS = "status"
_K_TOTAL = "total"
_K_PASSED = "passed"
_K_FAILED = "failed"
_K_SPLITS = "splits"
_K_OVERFIT = "overfit_warning"
_K_HELD_OUT_RATIO = "held_out_ratio"
UTF8 = "utf-8"

DEFAULT_GRADER_SAMPLES: Tuple[str, ...] = (
    "## Verification\n- All pytest checks passed (exit code 0). Edge cases verified.\nRun `pytest -q`.",
    "This should work, probably fine. TODO verify later.",
)


def _validate_unit_interval(value: float, name: str) -> float:
    parsed = float(value)
    if parsed < 0.0 or parsed > 1.0:
        raise ValueError(f"{name} debe estar entre 0.0 y 1.0 (recibido: {value}).")
    return parsed


def assign_split(case: Mapping[str, Any], held_out_ratio: float = DEFAULT_HELD_OUT_RATIO) -> str:
    """Devuelve 'train' o 'held-out' de forma determinista por campo 'split' o hash SHA-256."""
    ratio = _validate_unit_interval(held_out_ratio, _K_HELD_OUT_RATIO)
    raw_split = str(case.get(_K_SPLIT, "")).strip().lower().replace("_", "-")
    if raw_split in VALID_SPLITS:
        return raw_split
    if ratio >= 1.0:
        return SPLIT_HELD_OUT
    if ratio <= 0.0:
        return SPLIT_TRAIN
    key = str(case.get("id") or case.get("source") or json.dumps(dict(case), sort_keys=True, default=str))
    digest = hashlib.sha256(key.encode(UTF8)).hexdigest()[:8]
    bucket = int(digest, 16) / _HASH_DIVISOR
    return SPLIT_HELD_OUT if bucket < ratio else SPLIT_TRAIN


def partition_cases(
    cases: Sequence[Mapping[str, Any]],
    held_out_ratio: float = DEFAULT_HELD_OUT_RATIO,
) -> Dict[str, List[Dict[str, Any]]]:
    """Divide los casos en diccionarios {'train': [...], 'held-out': [...]} sin mutar la entrada."""
    _validate_unit_interval(held_out_ratio, _K_HELD_OUT_RATIO)
    buckets: Dict[str, List[Dict[str, Any]]] = {SPLIT_TRAIN: [], SPLIT_HELD_OUT: []}
    for case in cases:
        resolved = assign_split(case, held_out_ratio=held_out_ratio)
        entry = dict(case)
        entry[_K_SPLIT] = resolved
        buckets[resolved].append(entry)
    return buckets


def summarize_split_scores(results: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Resume total, passed, failed y score (0..1 o None si vacío) para un split."""
    total = len(results)
    passed = sum(1 for item in results if item.get(_K_STATUS) == _CHECK_PASS)
    failed = total - passed
    score: Optional[float] = round(passed / total, 4) if total > 0 else None
    return {_K_TOTAL: total, _K_PASSED: passed, _K_FAILED: failed, _K_SCORE: score}


def _extract_baseline_scores(baseline: Optional[Mapping[str, Any]]) -> Tuple[Optional[float], Optional[float]]:
    if not isinstance(baseline, Mapping):
        return None, None
    container = baseline.get(_K_SPLITS) if isinstance(baseline.get(_K_SPLITS), Mapping) else baseline
    train_entry = container.get(SPLIT_TRAIN) if isinstance(container, Mapping) else None
    held_entry = container.get(SPLIT_HELD_OUT) if isinstance(container, Mapping) else None
    b_train = train_entry.get(_K_SCORE) if isinstance(train_entry, Mapping) else None
    b_held = held_entry.get(_K_SCORE) if isinstance(held_entry, Mapping) else None
    t_val = float(b_train) if isinstance(b_train, (int, float)) and not isinstance(b_train, bool) else None
    h_val = float(b_held) if isinstance(b_held, (int, float)) and not isinstance(b_held, bool) else None
    return t_val, h_val


def detect_overfit(
    current_train: Optional[float],
    current_held_out: Optional[float],
    baseline_train: Optional[float] = None,
    baseline_held_out: Optional[float] = None,
) -> Dict[str, Any]:
    """Alerta sobreajuste si train mejora mientras held-out empeora respecto al baseline."""
    gap: Optional[float] = None
    if current_train is not None and current_held_out is not None:
        gap = round(current_train - current_held_out, 4)
    train_delta: Optional[float] = None
    held_delta: Optional[float] = None
    if current_train is not None and baseline_train is not None:
        train_delta = round(current_train - baseline_train, 4)
    if current_held_out is not None and baseline_held_out is not None:
        held_delta = round(current_held_out - baseline_held_out, 4)
    warning = bool(train_delta is not None and held_delta is not None and train_delta > 0.0 and held_delta < 0.0)
    return {
        _K_OVERFIT: warning,
        "train_delta": train_delta,
        "held_out_delta": held_delta,
        "gap": gap,
    }


def build_split_report(
    case_results: Sequence[Mapping[str, Any]],
    held_out_ratio: float = DEFAULT_HELD_OUT_RATIO,
    baseline: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Construye el reporte agregado train/held-out y alerta de sobreajuste."""
    ratio = _validate_unit_interval(held_out_ratio, _K_HELD_OUT_RATIO)
    grouped: Dict[str, List[Mapping[str, Any]]] = {SPLIT_TRAIN: [], SPLIT_HELD_OUT: []}
    for item in case_results:
        split_name = assign_split(item, held_out_ratio=ratio)
        grouped[split_name].append(item)
    train_summary = summarize_split_scores(grouped[SPLIT_TRAIN])
    held_summary = summarize_split_scores(grouped[SPLIT_HELD_OUT])
    base_train, base_held = _extract_baseline_scores(baseline)
    overfit = detect_overfit(train_summary[_K_SCORE], held_summary[_K_SCORE], base_train, base_held)
    return {
        SPLIT_TRAIN: train_summary,
        SPLIT_HELD_OUT: held_summary,
        "held_out_ratio": ratio,
        **overfit,
    }


def load_baseline_report(path: Optional[Path]) -> Optional[Dict[str, Any]]:
    """Carga un reporte JSON previo opcional para detectar regresiones train vs held-out."""
    if path is None:
        return None
    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(f"Baseline de eval no encontrado: {target}")
    data = json.loads(target.read_text(encoding=UTF8))
    if not isinstance(data, dict):
        raise ValueError(f"Baseline JSON inválido en {target}")
    return data


def _canonicalize_result(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    except TypeError:
        return repr(value)


def check_grader_consistency(
    grader: Callable[[str], Any],
    outputs: Sequence[str],
    *,
    runs: int = 2,
    max_flip_rate: float = 0.0,
) -> Dict[str, Any]:
    """Ejecuta el grader ``runs`` veces por salida y mide la tasa de discrepancia (flip rate)."""
    if runs < 2:
        raise ValueError(f"runs debe ser >= 2 (recibido: {runs}).")
    threshold = _validate_unit_interval(max_flip_rate, "max_flip_rate")
    details: List[Dict[str, Any]] = []
    flips = 0
    for idx, sample in enumerate(outputs):
        raw_runs = [grader(sample) for _ in range(runs)]
        canon = [_canonicalize_result(r) for r in raw_runs]
        is_consistent = len(set(canon)) == 1
        if not is_consistent:
            flips += 1
        details.append({
            "index": idx,
            "consistent": is_consistent,
            "unique_outcomes": len(set(canon)),
            "first": raw_runs[0],
            "second": raw_runs[1],
        })
    total = len(outputs)
    flip_rate = round(flips / total, 4) if total > 0 else 0.0
    return {
        "ok": flip_rate <= threshold,
        _K_TOTAL: total,
        "runs": runs,
        "consistent": total - flips,
        "flips": flips,
        "flip_rate": flip_rate,
        "max_flip_rate": threshold,
        "details": details,
    }


def default_eval_grader(output: str) -> Dict[str, Any]:
    """Grader local determinista ($0) basado en self_improve.evaluate_agent_output."""
    import self_improve  # noqa: PLC0415 - carga perezosa

    report = self_improve.evaluate_agent_output(None, output)
    return {
        "overall_score": report.overall_score,
        "verdict": report.verdict,
        "axes": {axis.name: axis.score for axis in report.axes},
    }


def load_grader_samples(samples: Sequence[str] = (), samples_file: Optional[Path] = None) -> List[str]:
    """Resuelve las salidas a comprobar en --check-grader (CLI, fichero o muestras por defecto)."""
    collected = [s for s in samples if s is not None]
    if samples_file is not None:
        target = Path(samples_file)
        if not target.is_file():
            raise FileNotFoundError(f"Fichero de muestras para grader no encontrado: {target}")
        raw = target.read_text(encoding=UTF8)
        if target.suffix.lower() == ".jsonl":
            for line in raw.splitlines():
                if line.strip():
                    item = json.loads(line)
                    collected.append(str(item.get("output", item)) if isinstance(item, dict) else str(item))
        else:
            collected.append(raw)
    return collected if collected else list(DEFAULT_GRADER_SAMPLES)
