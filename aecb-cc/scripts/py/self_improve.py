#!/usr/bin/env python3
"""
Motor Unificado de Autodescubrimiento, Autoevaluación y Automejora para aecb (stdlib pura).

Unifica auto-evolve, instinct_manager y agent-self-evaluation con:
  1. Captura Híbrida Zero-Overhead (RF-01): Hook Stop (< 500 ms, 0 tokens, {}) + CLI manual.
  2. Persistencia a Doble Nivel (RF-02): <repo>/.agents/instincts/ y $PLUGIN_DATA/instincts/.
  3. Detección, Deduplicación y Redacción de Secretos / AgentShield (RF-03).
  4. Promoción Controlada con 4 Compuertas (RF-04): AgentShield, Budget Gate, Smoke-Test y Confirmación.
  5. Desacoplamiento Agnóstico (RF-05): Operación sobre cualquier repositorio (--repo-root).
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import io
import json
import logging
from pathlib import Path
import re
import sys
import threading
from typing import Any
from collections.abc import Sequence

_SCRIPT_DIR: str = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from file_lock import write_atomic  # noqa: E402
from self_improve_capture import (  # noqa: E402, F401
    CANDIDATES_FILENAME,
    DEFAULT_DOMAIN,
    DEFAULT_LIMIT,
    DEFAULT_MIN_OCCURRENCES,
    DIR_AGENTS,
    DIR_INSTINCTS,
    ENV_AGY_PLUGIN_DATA,
    KEEP_OBSERVATIONS,
    KEY_CANDIDATE_ID,
    KEY_COMMAND,
    KEY_CONFIDENCE,
    KEY_DOMAIN,
    KEY_LEARNING,
    KEY_OCCURRENCES,
    KEY_SCOPE,
    KEY_SOURCES,
    KEY_TRIGGER,
    LOCK_STALE_SECONDS,
    LOCK_SUFFIX,
    LOCK_WAIT_SECONDS,
    MAX_OBSERVATIONS_BYTES,
    OBSERVATIONS_FILENAME,
    PROPOSALS_SUBDIR,
    SCOPE_ALL,
    SCOPE_GLOBAL,
    SCOPE_PROJECT,
    SHELL_TOOL_NAMES,
    SKILL_MD_FILENAME,
    STATUS_GATE_FAILED,
    STATUS_NOT_FOUND,
    STATUS_PENDING_CONFIRMATION,
    STATUS_PROMOTED,
    TIER_AGENT,
    TIER_HOOK,
    TIER_RULE,
    TIER_SCRIPT,
    TIER_SKILL,
    TRANSCRIPT_TAIL_BYTES,
    TRANSCRIPT_TEXT_MAX,
    VALID_SCOPES,
    VALID_TIERS,
    AxisEvaluation,
    EvaluationReport,
    PromotionCandidate,
    PromotionResult,
    _collect_from_block,
    _fingerprint_pattern,
    _first_line,
    _ingest_explicit_learnings,
    _ingest_repeated_items,
    _ingest_single_learning,
    _lock_for,
    _observations_file,
    _payload_signals,
    _plugin_data_env,
    _read_transcript_tail,
    _tool_result_text,
    append_observation,
    extract_gemma_log_signals,
    extract_transcript_signals,
    logger,
    record_observation,
    resolve_plugin_data_dir,
)
from self_improve_promote import (  # noqa: E402, F401
    _load_observations,
    _merge_instincts_into_buckets,
    _merge_observations_into_buckets,
    _parse_observation_file,
    _recommend_tier,
    _render_draft_artifact,
    _resolve_target_path,
    _smoke_test_rule_in_stage,
    _validate_gates_and_smoketest,
    discover_candidates,
    promote_candidate,
)
import self_improve_score as cost_perf  # noqa: E402
import workflow_mode  # noqa: E402


def capture_stop_event(
    payload: dict[str, Any] | None = None,
    repo_root: Path | None = None,
    plugin_data_dir: Path | None = None,
) -> dict[str, Any]:
    """
    Hook pasivo Stop (RF-01 / CA-01):
    Ejecución sub-segundo (< 500 ms), 0 tokens en prompt, aislamiento total de fallos (devuelve {}).
    """
    data = payload if isinstance(payload, dict) else {}
    cwd_str = str(data.get("cwd") or "").strip()
    target_root = repo_root or (Path(cwd_str) if cwd_str else Path.cwd())

    try:
        if not target_root.is_dir():
            return {}
        _ingest_explicit_learnings(data.get("learnings"), target_root, plugin_data_dir)
        commands, errors = _payload_signals(data)
        _ingest_repeated_items(commands, "cmd", "workflow", target_root, plugin_data_dir)
        _ingest_repeated_items(errors, "err", "debugging", target_root, plugin_data_dir)
        candidates = discover_candidates(target_root, scope=SCOPE_ALL, plugin_data_dir=plugin_data_dir)
        if candidates:
            snap_dir = resolve_plugin_data_dir(plugin_data_dir) / DIR_INSTINCTS
            snap_dir.mkdir(parents=True, exist_ok=True)
            write_atomic(
                snap_dir / CANDIDATES_FILENAME,
                json.dumps({"candidates": [c.to_dict() for c in candidates]}, indent=2),
            )
    except Exception as exc:
        logger.debug("Aislamiento de fallo en hook Stop: %s", exc)

    return {}


def evaluate_agent_output(task: str | None, output: str) -> EvaluationReport:
    """Evalúa la respuesta del agente en los 5 ejes de agent-self-evaluation."""
    text = output.strip()
    words = len(text.split())

    acc_ev = ["+ Verified claims/tests"] if re.search(r"(?i)(passed|exit\s+code\s*0|verified)", text) else ["- No explicit test/exit code verification"]
    acc_ded = 1 if re.search(r"(?i)(should\s+work|probably|untested|TODO)", text) else 0
    acc_score = max(2, 5 - acc_ded - (0 if acc_ev[0].startswith("+") else 1))

    comp_ev = ["+ Edge cases/verification noted"] if re.search(r"(?i)(edge\s*case|error\s*handling|verified)", text) else ["- Minimal coverage evidence"]
    comp_score = 5 if comp_ev[0].startswith("+") else 4

    clar_ev = ["+ Structured markdown"] if re.search(r"(^#{1,3}\s+|```|^\s*[-*]\s+)", text, re.MULTILINE) else ["- Plain unstructured text"]
    clar_score = 5 if clar_ev[0].startswith("+") else 3

    act_ev = ["+ Actionable command or path"] if re.search(r"(?i)(run\s+|pwsh|python|pytest|PR\b)", text) else ["- No concrete next command"]
    act_score = 5 if act_ev[0].startswith("+") else 3

    task_words = len((task or "").split()) or 20
    conc_score = 3 if words > task_words * 25 else 5
    conc_ev = ["+ Concise information density"] if conc_score >= 4 else ["- Verbose relative to task"]

    axes = (
        AxisEvaluation("Accuracy", acc_score, tuple(acc_ev)),
        AxisEvaluation("Completeness", comp_score, tuple(comp_ev)),
        AxisEvaluation("Clarity", clar_score, tuple(clar_ev)),
        AxisEvaluation("Actionability", act_score, tuple(act_ev)),
        AxisEvaluation("Conciseness", conc_score, tuple(conc_ev)),
    )
    avg = round(sum(a.score for a in axes) / len(axes), 2)
    verdict = "Deliver as-is." if avg >= 4.0 else "Address weak axes before delivery."
    return EvaluationReport(overall_score=avg, verdict=verdict, axes=axes)


GOTCHA_SECTION_HEADING = "## Gotchas"
GOTCHA_DOMAINS = frozenset({"debugging", "error", "errors", "gotcha", "failure", "incident", "troubleshooting"})
_FAILURE_HINT_RE = re.compile(
    r"(?i)\b(error|fail(?:ed|ure)?|exception|traceback|timeout|denied|blocked|broken|mismatch|fallo|trampa|gotcha)\b"
)


@dataclass(frozen=True)
class GotchaCandidate:
    """Sugerencia de entrada ``## Gotchas`` derivada de fallos repetidos."""

    candidate_id: str
    occurrences: int
    domain: str
    summary: str
    markdown_bullet: str
    target_section: str = GOTCHA_SECTION_HEADING

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _is_failure_candidate(candidate: PromotionCandidate) -> bool:
    if candidate.candidate_id.startswith("err-"):
        return True
    if candidate.domain.lower() in GOTCHA_DOMAINS:
        return True
    return bool(_FAILURE_HINT_RE.search(f"{candidate.trigger}\n{candidate.learning}"))


def suggest_gotcha_candidates(
    repo_root: Path,
    scope: str = SCOPE_ALL,
    min_occurrences: int = DEFAULT_MIN_OCCURRENCES,
    limit: int = DEFAULT_LIMIT,
    plugin_data_dir: Path | None = None,
) -> list[GotchaCandidate]:
    """Sugiere candidatos de ``## Gotchas`` tras fallos repetidos sin modificar skills."""
    candidates = discover_candidates(
        repo_root=repo_root,
        scope=scope,
        min_occurrences=min_occurrences,
        limit=max(limit * 4, 20),
        plugin_data_dir=plugin_data_dir,
    )
    gotchas: list[GotchaCandidate] = []
    for cand in candidates:
        if not _is_failure_candidate(cand):
            continue
        detail = cand.learning.strip() or cand.trigger.strip()
        prefix = f"[{cand.candidate_id} ({cand.occurrences}x)]"
        summary = f"{cand.trigger}: {detail}" if cand.trigger else detail
        gotchas.append(
            GotchaCandidate(
                candidate_id=cand.candidate_id,
                occurrences=cand.occurrences,
                domain=cand.domain,
                summary=summary,
                markdown_bullet=f"- **{prefix}**: {detail}",
            )
        )
        if len(gotchas) >= max(1, limit):
            break
    return gotchas


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Motor Unificado de Autodescubrimiento y Automejora (aecb)."
    )
    parser.add_argument("--repo-root", type=Path, default=Path("."), help="Raíz del repositorio objetivo.")
    parser.add_argument("--plugin-data", type=Path, default=None, help="Ruta a PLUGIN_DATA global.")
    parser.add_argument("--discover", action="store_true", help="Descubre y deduplica patrones candidatos.")
    parser.add_argument(
        "--suggest-gotchas",
        action="store_true",
        help="Sugiere candidatos para '## Gotchas' a partir de fallos repetidos (solo lectura).",
    )
    parser.add_argument("--review", type=str, default=None, help="Revisa un candidato y valida gates sin promover.")
    parser.add_argument("--promote", type=str, default=None, help="Promueve un candidato tras superar gates.")
    parser.add_argument("--confirm", action="store_true", help="Confirma explícitamente la escritura del artefacto.")
    parser.add_argument("--capture-stop", action="store_true", help="Modo pasivo para hook Stop (stdin JSON -> {}).")
    parser.add_argument("--evaluate", type=str, default=None, help="Evalúa un texto de salida en los 5 ejes.")
    parser.add_argument("--task", type=str, default=None, help="Descripción de tarea para --evaluate.")
    parser.add_argument("--scope", choices=list(VALID_SCOPES), default=SCOPE_ALL, help="Ámbito: project, global, all.")
    parser.add_argument("--tier", choices=list(VALID_TIERS), default=None, help="Filtra o fuerza el tier de artefacto.")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="Máximo de candidatos a listar.")
    parser.add_argument("--min-occurrences", type=int, default=DEFAULT_MIN_OCCURRENCES, help="Ocurrencias mínimas.")
    parser.add_argument("--dry-run", action="store_true", help="Modo simulación sin escritura final.")
    parser.add_argument("--ingest-gemma-log", type=Path, default=None, help="Analiza index.jsonl de gemma4 y registra fricciones sanitizadas.")
    parser.add_argument("--json", action="store_true", help="Produce salida en formato JSON.")
    return parser.parse_args(argv)


def _read_stdin_nonblocking(timeout_sec: float = 0.05) -> str:
    if sys.stdin is None or sys.stdin.isatty():
        return ""
    if isinstance(sys.stdin, io.TextIOBase) and not hasattr(sys.stdin, "fileno"):
        return sys.stdin.read()

    buf: list[str] = []

    def _reader() -> None:
        try:
            buf.append(sys.stdin.read())
        except Exception as exc:
            logger.debug("Lectura stdin interrumpida: %s", exc)

    worker = threading.Thread(target=_reader, daemon=True)
    worker.start()
    worker.join(timeout=timeout_sec)
    return buf[0] if buf else ""


def _handle_capture_stop_cli(repo_root: Path, plugin_data: Path | None) -> int:
    payload: dict[str, Any] = {}
    try:
        raw = _read_stdin_nonblocking()
        if raw and raw.strip():
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                payload = parsed
    except Exception as exc:
        logger.debug("Stdin no JSON en --capture-stop: %s", exc)

    res = capture_stop_event(payload=payload, repo_root=repo_root, plugin_data_dir=plugin_data)
    print(json.dumps(res))
    return 0


def _run_promote_or_review_cli(args: argparse.Namespace, repo_root: Path, target_id: str) -> int:
    # En modo auto las 4 compuertas siguen: la confirmación humana la sustituye el modo (#175).
    confirmed = args.confirm or workflow_mode.is_auto(repo_root)
    is_confirmed = bool(confirmed and args.promote and not args.dry_run)
    result = promote_candidate(
        repo_root=repo_root,
        candidate_id=target_id,
        target_tier=args.tier,
        confirmed=is_confirmed,
        plugin_data_dir=args.plugin_data,
    )
    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
        return 0 if result.gate_passed else 1

    logger.info("[%s] Candidato '%s' (%s) -> %s", result.status, result.candidate_id, result.target_tier, result.target_path)
    for violation in result.violations:
        logger.warning("  [GATE] %s", violation)
    return 0 if result.gate_passed else 1


def _run_suggest_gotchas_cli(args: argparse.Namespace, repo_root: Path) -> int:
    gotchas = suggest_gotcha_candidates(
        repo_root=repo_root,
        scope=args.scope,
        min_occurrences=args.min_occurrences,
        limit=args.limit,
        plugin_data_dir=args.plugin_data,
    )
    if args.json:
        print(json.dumps({"gotchas": [g.to_dict() for g in gotchas]}, indent=2))
        return 0
    logger.info("=== CANDIDATOS PARA %s (%d) ===", GOTCHA_SECTION_HEADING, len(gotchas))
    for item in gotchas:
        logger.info("  %s", item.markdown_bullet)
    return 0


def _run_discover_cli(args: argparse.Namespace, repo_root: Path) -> int:
    candidates = discover_candidates(
        repo_root=repo_root,
        scope=args.scope,
        min_occurrences=args.min_occurrences,
        limit=args.limit,
        tier_filter=args.tier,
        plugin_data_dir=args.plugin_data,
    )
    ranked = cost_perf.rank(candidates)
    if args.json:
        print(json.dumps({"candidates": [{**c.to_dict(), "cost_perf": s.to_dict()} for c, s in ranked]}, indent=2))
        return 0

    logger.info("=== CANDIDATOS DE AUTOMEJORA DETECTADOS (%d, por coste/rendimiento) ===", len(ranked))
    for cand, balance in ranked:
        logger.info(
            "  • [%s/%s] %s (%dx, conf=%.2f -> %s, ratio=%.2f %s): %s",
            cand.scope,
            cand.domain,
            cand.candidate_id,
            cand.occurrences,
            cand.confidence,
            cand.recommended_tier,
            balance.ratio,
            balance.verdict,
            cand.trigger,
        )
    return 0


def _run_ingest_gemma_cli(args: argparse.Namespace, repo_root: Path) -> int:
    stats = extract_gemma_log_signals(args.ingest_gemma_log)
    if not args.dry_run:
        for sig in stats["signals"]:
            sig_id = sig.split(":", 1)[0]
            record_observation(repo_root, sig_id, "gemma4 log audit", sig, "local-llm", SCOPE_PROJECT, args.plugin_data)
    if args.json:
        print(json.dumps(stats, indent=2, ensure_ascii=False))
        return 0
    logger.info(
        "[gemma4] %d llamadas (%d pending, %d ok, %d partial, %d wrong, %d sin model)",
        stats["total"], stats["pending"], stats["ok"], stats["partial"], stats["wrong"], stats["missing_model"],
    )
    for sig in stats["signals"]:
        logger.info("  • %s", sig)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout, force=True)
    repo_root = args.repo_root.resolve()

    if args.capture_stop:
        return _handle_capture_stop_cli(repo_root, args.plugin_data)

    if args.ingest_gemma_log is not None:
        return _run_ingest_gemma_cli(args, repo_root)

    if args.evaluate is not None:
        report = evaluate_agent_output(args.task, args.evaluate)
        if args.json:
            print(json.dumps(report.to_dict(), indent=2))
        else:
            logger.info("Overall Self-Evaluation Score: %.2f/5 — %s", report.overall_score, report.verdict)
        return 0

    if args.suggest_gotchas:
        return _run_suggest_gotchas_cli(args, repo_root)

    target_id = args.promote or args.review
    if target_id:
        return _run_promote_or_review_cli(args, repo_root, target_id)

    return _run_discover_cli(args, repo_root)


if __name__ == "__main__":
    sys.exit(main())
