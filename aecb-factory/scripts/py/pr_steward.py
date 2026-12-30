#!/usr/bin/env python3
"""
Automatización post-PR local $0 (`aecb pr-steward` / `/ship` local, #248).

Inspecciona una PR abierta (`gh pr view/checks`), detecta fallos de `ci_local.py`,
conflictos de rebase y comentarios pendientes, respeta `workflow.mode` (`manual`
propone y pregunta; `auto` corrige con tope `max_iters`, `spend_cap_usd` y
parada segura), y nunca fuerza merge si existen checks en rojo o bloqueos.

Solo stdlib. Espejado en ``aecb-cc/scripts/py/`` vía ``sync_harness.py``.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time
from typing import Any
from collections.abc import Callable, Mapping, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
import factory_core_bridge as _fcb  # noqa: E402

_fcb.ensure_core_on_path()

import hook_safety  # noqa: E402
import pr_steward_ops as ops  # noqa: E402
import workflow_mode  # noqa: E402

ENCODING = ops.ENCODING
_CMD_INSPECT = "inspect"
_CMD_RUN = "run"
_CMD_STOP = "stop"
_CMD_STATUS = "status"
_CMD_CLEAR_STOP = "clear-stop"
SUBCOMMANDS = (_CMD_INSPECT, _CMD_RUN, _CMD_STOP, _CMD_STATUS, _CMD_CLEAR_STOP)
_FLAG_ABORT = "--abort-rebase"
_GIT_REBASE = "rebase"
_GIT_ABORT = "--abort"

STOP_ALL_GREEN = "all_green"
STOP_MERGED = "merged"
STOP_AUTO_MERGE_QUEUED = "auto_merge_queued"
STOP_CLOSED = "pr_closed"
STOP_NO_PR = "no_open_pr"
STOP_USER_STOP = "stop_requested"
STOP_MANUAL_PROPOSED = "manual_proposed"
STOP_MAX_ITERS = ops.K_MAX_ITERS
STOP_MAX_MINUTES = ops.K_MAX_MINUTES
STOP_SPEND_CAP = "spend_cap_reached"
STOP_TOKEN_CAP = "token_cap_reached"
STOP_REBASE_CONFLICT = "rebase_conflict"
STOP_SECURITY = "security_violation"
STOP_ACTION_FAILED = "remediation_failed"


@dataclass(frozen=True)
class StewardHooks:
    run: ops.Runner | None = None
    gate_run: ops.Runner | None = None
    ask: Callable[[str], str] = input
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep


@dataclass
class _RunState:
    mode: str
    pr_number: int
    started: float
    spent_usd: float = 0.0
    tokens_used: int = 0
    last_info: ops.PrInspection | None = None
    history: list[ops.IterationRecord] = field(default_factory=list)


def _parse_fix_metrics(stdout: str) -> tuple[float, int]:
    for line in reversed((stdout or "").splitlines()):
        text = line.strip()
        if not text.startswith("{"):
            continue
        try:
            data = json.loads(text)
        except ValueError:
            continue
        if isinstance(data, dict):
            cost = float(data.get("cost_usd") or 0.0)
            tokens = int(data.get("tokens_used") or data.get("tokens") or 0)
            return max(0.0, cost), max(0, tokens)
    return 0.0, 0


def _run_fix_subprocess(
    cmd: Sequence[str],
    root: Path,
    info: ops.PrInspection,
    cfg: ops.StewardConfig,
    event: str,
) -> tuple[int, float, int, str]:
    env = os.environ.copy()
    env["AECB_STEWARD_PR"] = str(info.pr_number)
    env["AECB_STEWARD_EVENT"] = event
    env["AECB_STEWARD_MAX_ITERS"] = str(cfg.max_iters)
    env["AECB_STEWARD_SPEND_CAP_USD"] = str(cfg.spend_cap_usd)
    env["AECB_STEWARD_COMMENTS_JSON"] = json.dumps(
        [{"author": c.author, "path": c.path, "line": c.line, "body": c.body} for c in info.pending_comments],
        ensure_ascii=False,
    )
    try:
        proc = subprocess.run(  # noqa: S603
            list(cmd), cwd=str(root), capture_output=True, text=True,
            encoding=ENCODING, errors="replace", timeout=cfg.step_timeout_s, env=env, check=False,
        )
    except subprocess.TimeoutExpired:
        return 124, 0.0, 0, "Timeout ejecutando fix_cmd."
    except OSError as exc:
        return 127, 0.0, 0, str(exc)
    cost, tokens = _parse_fix_metrics(proc.stdout or "")
    return proc.returncode, cost, tokens, ops.sanitize_comment_text((proc.stderr or proc.stdout or ""), 200)


def _spend_exceeded(cfg: ops.StewardConfig, spent_usd: float) -> bool:
    return spent_usd >= cfg.spend_cap_usd if cfg.spend_cap_usd > 0.0 else spent_usd > 0.0


def _remediate_rebase(
    root: Path, info: ops.PrInspection, cfg: ops.StewardConfig, run: ops.Runner,
) -> tuple[bool, str, float, int]:
    if run(["git", "fetch", "origin", info.base_branch], root)[0] != 0:
        return False, STOP_ACTION_FAILED, 0.0, 0
    rc, _ = run(["git", _GIT_REBASE, f"origin/{info.base_branch}"], root)
    cost, tokens = 0.0, 0
    if rc != 0 and cfg.fix_cmd:
        if hook_safety.deny_reason(" ".join(cfg.fix_cmd)):
            run(["git", _GIT_REBASE, _GIT_ABORT], root)
            return False, STOP_SECURITY, 0.0, 0
        f_rc, cost, tokens, _ = _run_fix_subprocess(cfg.fix_cmd, root, info, cfg, "rebase_conflict")
        _, unmerged = run(["git", "diff", "--name-only", "--diff-filter=U"], root)
        if f_rc == 0 and not unmerged.strip():
            rc, _ = run(["git", _GIT_REBASE, "--continue"], root)
    if rc != 0:
        run(["git", _GIT_REBASE, _GIT_ABORT], root)
        return False, STOP_REBASE_CONFLICT, cost, tokens
    if run(["git", "push", "--force-with-lease", "origin", "HEAD"], root)[0] != 0:
        return False, STOP_ACTION_FAILED, cost, tokens
    return True, "rebase_ok", cost, tokens


def _commit_and_push_fix(root: Path, pr_number: int, run: ops.Runner) -> bool:
    _, dirty = run(["git", "status", "--porcelain"], root)
    if not dirty.strip():
        return True
    run(["git", "add", "-A"], root)
    title = f"[fix]-[aecb]: resolver incidencias post-PR #{pr_number}"
    body = "Corrección acotada ejecutada por pr-steward."
    if run(["git", "commit", "-m", title, "-m", body], root)[0] != 0:
        return False
    return run(["git", "push", "-u", "origin", "HEAD"], root)[0] == 0


def _finish(
    root: Path,
    state: _RunState,
    stop_reason: str,
    detail: str,
    exit_code: int,
    merged: bool = False,
) -> ops.StewardResult:
    result = ops.StewardResult(
        stop_reason=stop_reason,
        pr_number=state.pr_number,
        workflow_mode=state.mode,
        iterations_run=len(state.history),
        spent_usd=round(state.spent_usd, 6),
        tokens_used=state.tokens_used,
        merged=merged,
        inspection=state.last_info,
        history=tuple(state.history),
        detail=detail,
        exit_code=exit_code,
    )
    if (root / ops.AGENTS_DIR).parent.is_dir():
        ops.save_state(root, result.to_dict())
    return result


def _try_merge(root: Path, mode: str, info: ops.PrInspection, hooks: StewardHooks) -> tuple[bool, str]:
    use_auto = not info.is_green and info.can_queue_auto_merge
    if not info.is_green and not use_auto:
        return False, "No se fusiona: faltan checks remotos en verde, hay fallos, conflictos o comentarios."
    flags = ["--auto", "--squash", "--delete-branch"] if use_auto else ["--squash", "--delete-branch"]
    if mode != workflow_mode.MODE_AUTO:
        ans = hooks.ask(f"¿Fusionar PR #{info.pr_number} ({' '.join(flags)})? (s/N): ").strip().lower()
        if ans not in ("s", "si", "sí", "y", "yes"):
            return False, "Fusión omitida por el usuario (modo manual)."
    active_run = hooks.run or ops.default_runner
    rc, out = active_run(["gh", "pr", "merge", str(info.pr_number), *flags], root)
    if rc != 0:
        return False, f"gh pr merge falló: {ops.sanitize_comment_text(out, 160)}"
    if use_auto:
        return True, f"Auto-merge encolado para PR #{info.pr_number} (--auto --squash --delete-branch)."
    return True, f"PR #{info.pr_number} fusionada correctamente."


def _apply_iteration_step(
    root: Path, info: ops.PrInspection, cfg: ops.StewardConfig, hooks: StewardHooks,
) -> tuple[list[str], float, int, tuple[str, str] | None]:
    actions: list[str] = []
    step_cost, step_tokens = 0.0, 0
    active_run = hooks.run or ops.default_runner
    if (info.has_rebase_conflict or info.behind_base) and cfg.auto_rebase:
        ok, status, r_cost, r_tokens = _remediate_rebase(root, info, cfg, active_run)
        step_cost += r_cost
        step_tokens += r_tokens
        if not ok:
            return actions, step_cost, step_tokens, (status, f"Rebase detenido ({status}).")
        actions.append("rebase")
    needs_fix = not info.local_ci_ok or info.failing_remote_checks or info.pending_comments
    if cfg.fix_cmd and needs_fix:
        rejected = hook_safety.deny_reason(" ".join(cfg.fix_cmd))
        if rejected:
            return actions, step_cost, step_tokens, (STOP_SECURITY, f"Comando bloqueado: {rejected}")
        if _spend_exceeded(cfg, cfg.step_cost_usd):
            return actions, step_cost, step_tokens, (STOP_SPEND_CAP, "Tope de gasto superado antes de ejecutar fix_cmd.")
        rc, f_cost, f_tokens, f_msg = _run_fix_subprocess(cfg.fix_cmd, root, info, cfg, "ci_or_review")
        step_cost += max(f_cost, cfg.step_cost_usd)
        step_tokens += f_tokens
        actions.append(f"fix_cmd(rc={rc})")
        if rc != 0:
            return actions, step_cost, step_tokens, (STOP_ACTION_FAILED, f"fix_cmd falló (rc={rc}): {f_msg}")
        if not _commit_and_push_fix(root, info.pr_number, active_run):
            return actions, step_cost, step_tokens, (STOP_ACTION_FAILED, "Falló commit/push de la corrección.")
    return actions, step_cost, step_tokens, None


def _precheck_limits(
    root: Path, state: _RunState, cfg: ops.StewardConfig, clock: Callable[[], float],
) -> tuple[str, str, int] | None:
    stopped, stop_msg = ops.is_stop_requested(root, state.pr_number)
    if stopped:
        return STOP_USER_STOP, stop_msg, 0
    if (clock() - state.started) / 60.0 >= cfg.max_minutes:
        return STOP_MAX_MINUTES, f"Límite de tiempo ({cfg.max_minutes} min) alcanzado.", 1
    if _spend_exceeded(cfg, state.spent_usd):
        return STOP_SPEND_CAP, f"Steward spend cap alcanzado ({state.spent_usd:.4f} >= {cfg.spend_cap_usd:.4f} USD).", 1
    if cfg.token_cap > 0 and state.tokens_used >= cfg.token_cap:
        return STOP_TOKEN_CAP, f"Tope de tokens alcanzado ({state.tokens_used} >= {cfg.token_cap}).", 1
    return None


def _terminal_outcome(
    root: Path, state: _RunState, info: ops.PrInspection, cfg: ops.StewardConfig, hooks: StewardHooks,
) -> ops.StewardResult | None:
    if info.state == "MERGED":
        return _finish(root, state, STOP_MERGED, "La PR ya está fusionada.", 0, merged=True)
    if info.state == "CLOSED":
        return _finish(root, state, STOP_CLOSED, "La PR está cerrada.", 1)
    if not info.is_green:
        if cfg.auto_merge and info.can_queue_auto_merge:
            queued, msg = _try_merge(root, state.mode, info, hooks)
            reason = STOP_AUTO_MERGE_QUEUED if queued else (
                STOP_MANUAL_PROPOSED if state.mode != workflow_mode.MODE_AUTO else STOP_ACTION_FAILED
            )
            code = 0 if (queued or reason == STOP_MANUAL_PROPOSED) else 1
            return _finish(root, state, reason, msg, code, merged=False)
        return None
    if cfg.auto_merge:
        merged, msg = _try_merge(root, state.mode, info, hooks)
        reason = STOP_MERGED if merged else (STOP_MANUAL_PROPOSED if state.mode != workflow_mode.MODE_AUTO else STOP_ACTION_FAILED)
        code = 0 if (merged or reason == STOP_MANUAL_PROPOSED) else 1
        return _finish(root, state, reason, msg, code, merged=merged)
    return _finish(root, state, STOP_ALL_GREEN, f"PR #{info.pr_number} en verde y lista para merge.", 0)


def _run_one_iteration(
    repo_root: Path,
    state: _RunState,
    cfg: ops.StewardConfig,
    hooks: StewardHooks,
    iteration: int,
) -> ops.StewardResult | None:
    limit_hit = _precheck_limits(repo_root, state, cfg, hooks.clock)
    if limit_hit:
        return _finish(repo_root, state, limit_hit[0], limit_hit[1], limit_hit[2])
    insp_opts = ops.InspectOptions(gate_run=hooks.gate_run, fast_ci=cfg.fast_ci, base_override=cfg.base_branch)
    try:
        info = ops.inspect_pr(repo_root, pr_number=state.pr_number, run=hooks.run, options=insp_opts)
    except ops.StewardError as exc:
        return _finish(repo_root, state, STOP_NO_PR, str(exc), 1)
    state.last_info, state.pr_number = info, info.pr_number
    done = _terminal_outcome(repo_root, state, info, cfg, hooks)
    if done is not None:
        return done
    if state.mode != workflow_mode.MODE_AUTO:
        prompt = f"PR #{info.pr_number} requiere atención ({len(info.recommendations)} pasos). ¿Aplicar en modo manual? (s/N): "
        if hooks.ask(prompt).strip().lower() not in ("s", "si", "sí", "y", "yes"):
            return _finish(repo_root, state, STOP_MANUAL_PROPOSED, "Modo manual: propuesta generada sin cambios.", 0)

    actions, step_cost, step_tokens, err = _apply_iteration_step(repo_root, info, cfg, hooks)
    state.spent_usd += step_cost
    state.tokens_used += step_tokens
    state.history.append(ops.IterationRecord(
        iteration, tuple(actions), info.local_ci_ok, len(info.failing_remote_checks),
        len(info.pending_remote_checks), info.has_rebase_conflict, len(info.pending_comments),
        step_cost, step_tokens, err[1] if err else "",
    ))
    if err is not None:
        return _finish(repo_root, state, err[0], err[1], 1)
    if _spend_exceeded(cfg, state.spent_usd):
        return _finish(repo_root, state, STOP_SPEND_CAP, f"Steward spend cap alcanzado ({state.spent_usd:.4f} USD).", 1)
    if cfg.token_cap > 0 and state.tokens_used >= cfg.token_cap:
        return _finish(repo_root, state, STOP_TOKEN_CAP, f"Tope de tokens alcanzado ({state.tokens_used} >= {cfg.token_cap}).", 1)
    if not cfg.fix_cmd and not info.pending_remote_checks and not actions and cfg.poll_interval_s <= 0:
        return _finish(repo_root, state, STOP_ACTION_FAILED, "Fallos detectados sin comando remediador (--fix-cmd).", 1)
    return None


def run_steward(
    root: Path,
    pr_number: int = 0,
    config: ops.StewardConfig | None = None,
    hooks: StewardHooks | None = None,
    environ: Mapping[str, str] | None = None,
) -> ops.StewardResult:
    """Ejecuta el flujo post-PR respetando `workflow.mode`, límites y parada segura."""
    repo_root = Path(root).resolve()
    cfg = config or ops.resolve_config(repo_root, environ=environ)
    hk = hooks or StewardHooks()
    state = _RunState(mode=workflow_mode.resolve(repo_root, environ), pr_number=pr_number, started=hk.clock())
    for iteration in range(1, max(1, cfg.max_iters) + 1):
        res = _run_one_iteration(repo_root, state, cfg, hk, iteration)
        if res is not None:
            return res
        if cfg.poll_interval_s > 0 and iteration < cfg.max_iters:
            hk.sleep(cfg.poll_interval_s)
    return _finish(repo_root, state, STOP_MAX_ITERS, f"Tope de {cfg.max_iters} iteraciones alcanzado sin PR en verde.", 1)


def stop_steward(
    root: Path,
    pr_number: int = 0,
    reason: str = "Parada segura solicitada",
    abort_rebase: bool = False,
    run: ops.Runner | None = None,
) -> dict[str, Any]:
    """Activa la parada segura atómica en `.agents/` sin operaciones git destructivas."""
    repo_root = Path(root).resolve()
    active_run = run or ops.default_runner
    sentinel = ops.write_stop_signal(repo_root, pr_number=pr_number, reason=reason)
    aborted = False
    if abort_rebase and ((repo_root / ".git" / "rebase-merge").exists() or (repo_root / ".git" / "rebase-apply").exists()):
        aborted = active_run(["git", _GIT_REBASE, _GIT_ABORT], repo_root)[0] == 0
    return {"stopped": True, "pr": pr_number, "reason": reason, "sentinel": str(sentinel), "rebase_aborted": aborted}


def _normalize_argv(argv: Sequence[str] | None) -> list[str]:
    tokens = list(sys.argv[1:] if argv is None else argv)
    if not tokens:
        return [_CMD_INSPECT]
    for tok in tokens:
        if tok in ("-h", "--help"):
            return tokens
        if not tok.startswith("-"):
            return tokens if tok in SUBCOMMANDS else [_CMD_INSPECT, *tokens]
    return [_CMD_INSPECT, *tokens]


def _add_shared_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--pr", type=int, default=0)
    parser.add_argument("--json", action="store_true")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Automatización post-PR local $0 (aecb pr-steward).")
    sub = parser.add_subparsers(dest="command", required=True)

    p_insp = sub.add_parser(_CMD_INSPECT, help="Inspecciona PR abierta, ci_local, conflictos y comentarios.")
    _add_shared_args(p_insp)
    p_insp.add_argument("--fast", action="store_true")
    p_insp.add_argument("--skip-local-ci", action="store_true")
    p_insp.add_argument("--fail-on-issues", action="store_true")

    p_run = sub.add_parser(_CMD_RUN, help="Ejecuta el bucle acotado post-PR.")
    _add_shared_args(p_run)
    p_run.add_argument("--max-iters", type=int, default=None)
    p_run.add_argument("--max-minutes", type=float, default=None)
    p_run.add_argument("--spend-cap", type=float, default=None)
    p_run.add_argument("--token-cap", type=int, default=None)
    p_run.add_argument("--fix-cmd", default="")
    p_run.add_argument("--fast", action="store_true")
    p_run.add_argument("--merge", action="store_true")
    p_run.add_argument("--no-rebase", action="store_true")
    p_run.add_argument("--clear-stop", action="store_true")

    p_stop = sub.add_parser(_CMD_STOP, help="Activa parada segura sin mutar trabajo.")
    _add_shared_args(p_stop)
    p_stop.add_argument("--reason", default="Parada segura solicitada")
    p_stop.add_argument(_FLAG_ABORT, action="store_true")

    _add_shared_args(sub.add_parser(_CMD_STATUS, help="Muestra configuración, parada activa y último estado."))
    _add_shared_args(sub.add_parser(_CMD_CLEAR_STOP, help="Limpia la señal de parada segura."))
    return parser.parse_args(_normalize_argv(argv))


def _print_inspect(info: ops.PrInspection) -> None:
    print(f"[pr-steward] PR #{info.pr_number} ({info.state}) {info.head_branch} -> {info.base_branch}")
    print(f"  local_ci={info.local_ci_ok} ({info.local_ci_summary}) | conflict={info.has_rebase_conflict} | behind={info.behind_base}")
    print(f"  remote_fail={len(info.failing_remote_checks)} | remote_pending={len(info.pending_remote_checks)} | comments={len(info.pending_comments)}")
    for rec in info.recommendations:
        print(f"  -> {rec}")


def _cmd_inspect(args: argparse.Namespace, root: Path) -> int:
    try:
        info = ops.inspect_pr(root, pr_number=args.pr, options=ops.InspectOptions(fast_ci=args.fast, skip_local_ci=args.skip_local_ci))
    except ops.StewardError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False) if args.json else f"[pr-steward] ERROR: {exc}", file=sys.stdout if args.json else sys.stderr)
        return 1
    if args.json:
        print(json.dumps(info.to_dict(), indent=2, ensure_ascii=False))
    else:
        _print_inspect(info)
    return 1 if (args.fail_on_issues and not info.is_green) else 0


def _cmd_run(args: argparse.Namespace, root: Path) -> int:
    if args.clear_stop:
        ops.clear_stop_signal(root, pr_number=args.pr)
    fix_tokens = tuple(shlex.split(args.fix_cmd, posix=(sys.platform != "win32"))) if args.fix_cmd.strip() else ()
    overrides: dict[str, Any] = {"fast_ci": args.fast, "auto_merge": args.merge, ops.K_AUTO_REBASE: not args.no_rebase}
    if fix_tokens:
        overrides["fix_cmd"] = fix_tokens
    for key, val in ((ops.K_MAX_ITERS, args.max_iters), (ops.K_MAX_MINUTES, args.max_minutes), (ops.K_SPEND_CAP, args.spend_cap), (ops.K_TOKEN_CAP, args.token_cap)):
        if val is not None:
            overrides[key] = val
    res = run_steward(root, pr_number=args.pr, config=ops.resolve_config(root, overrides=overrides))
    if args.json:
        print(json.dumps(res.to_dict(), indent=2, ensure_ascii=False))
    else:
        print(f"[pr-steward] {res.stop_reason} (PR #{res.pr_number}, mode={res.workflow_mode}, iters={res.iterations_run}): {res.detail}")
    return res.exit_code


def main(argv: Sequence[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding=ENCODING)
    args = parse_args(argv)
    root = args.repo.resolve()
    if args.command == _CMD_INSPECT:
        return _cmd_inspect(args, root)
    if args.command == _CMD_RUN:
        return _cmd_run(args, root)
    if args.command == _CMD_STOP:
        payload = stop_steward(root, pr_number=args.pr, reason=args.reason, abort_rebase=args.abort_rebase)
        print(json.dumps(payload, indent=2, ensure_ascii=False) if args.json else f"[pr-steward] Parada segura activada ({payload['sentinel']}).")
        return 0
    if args.command == _CMD_CLEAR_STOP:
        cleared = ops.clear_stop_signal(root, pr_number=args.pr)
        print(json.dumps({"cleared": cleared}, ensure_ascii=False) if args.json else f"[pr-steward] Parada limpiada: {cleared}.")
        return 0
    cfg = ops.resolve_config(root)
    stopped, reason = ops.is_stop_requested(root, pr_number=args.pr)
    status_payload = {
        "workflow_mode": workflow_mode.resolve(root),
        "limits": {ops.K_MAX_ITERS: cfg.max_iters, ops.K_SPEND_CAP: cfg.spend_cap_usd, ops.K_MAX_MINUTES: cfg.max_minutes, ops.K_TOKEN_CAP: cfg.token_cap},
        "stop_requested": stopped,
        "stop_reason": reason,
        "last_state": ops.load_state(root),
    }
    print(json.dumps(status_payload, indent=2, ensure_ascii=False) if args.json else f"[pr-steward] mode={status_payload['workflow_mode']} stop={stopped} max_iters={cfg.max_iters} spend_cap=${cfg.spend_cap_usd:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
