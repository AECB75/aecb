#!/usr/bin/env python3
"""Fachada CLI de integración Linear para aecb-factory ($0 stdlib, MCP-first + headless opcional).

Compone ``tracker_adapter.py`` (cuota gratuita 200/250 y configuración por capas),
``factory_linear_config.py``, ``factory_linear_events.py``, ``factory_linear_outbox.py``
y el cliente GraphQL opcional ``factory_linear_client.py``.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import asdict
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import factory_core_bridge as bridge  # noqa: E402
import factory_linear_client as lclient  # noqa: E402
import factory_linear_config as lcfg  # noqa: E402
import factory_linear_events as levents  # noqa: E402
import factory_linear_outbox as lob  # noqa: E402

_CMD_STATUS = "status"
_CMD_EXTRACT = "extract"
_CMD_EVENT = "event"
_CMD_SYNC = "sync"
_CMD_ACK = "ack"
_CMD_QUOTA = "quota"
_ARG_ACTIVE = "--active"


def _emit(payload: Any, as_json: bool, summary: str) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(summary)


def _git_stdout(repo: Path, args: Sequence[str]) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, text=True, encoding=bridge.ENCODING, errors="replace", check=False,
    )
    return proc.stdout.strip() if proc.returncode == 0 else ""


def _read_json_file(path: Path | None) -> dict[str, Any] | None:
    if path is None:
        return None
    data = json.loads(path.read_text(encoding=bridge.ENCODING))
    if not isinstance(data, dict):
        raise ValueError(f"Se esperaba objeto JSON en '{path}'.")
    return data


def _quota_fn(tracker_mod: Any, cfg: lcfg.LinearFactoryConfig) -> levents.QuotaFn | None:
    if tracker_mod is None or not hasattr(tracker_mod, "evaluate_linear_quota"):
        return None

    def _check(active: int) -> tuple[bool, str]:
        status = tracker_mod.evaluate_linear_quota(active, warn_at=cfg.warn_at, hard_cap=cfg.issue_cap)
        return bool(status.allowed), str(status.message)

    return _check


def _gather_texts(args: argparse.Namespace, repo: Path) -> list[str]:
    texts: list[str] = list(getattr(args, "text", None) or [])
    commit_range = getattr(args, "commit_range", "") or ""
    if commit_range:
        log = _git_stdout(repo, ["log", "--format=%B", commit_range])
        if log:
            texts.append(log)
    src_file: Path | None = getattr(args, "file", None)
    if src_file is not None:
        texts.append(src_file.read_text(encoding=bridge.ENCODING, errors="replace"))
    texts.extend(getattr(args, "ids", None) or [])
    return texts


def _dedup_extend(target: list[str], items: Sequence[str]) -> None:
    for item in items:
        if item not in target:
            target.append(item)


def _collect_ids(args: argparse.Namespace, repo: Path, cfg: lcfg.LinearFactoryConfig) -> tuple[list[str], list[str]]:
    ids: list[str] = []
    closing: list[str] = []
    branch = getattr(args, "branch", "") or ""
    if getattr(args, "auto_branch", False) and not branch:
        branch = _git_stdout(repo, ["rev-parse", "--abbrev-ref", "HEAD"])
    if branch:
        _dedup_extend(ids, lcfg.extract_branch_ids(branch, cfg.team_keys))
    texts = _gather_texts(args, repo)
    _dedup_extend(ids, lcfg.extract_ids(texts, cfg.team_keys))
    for chunk in texts:
        _dedup_extend(closing, lcfg.closing_ids(chunk, cfg.team_keys))
    return ids, closing


def _cmd_status_run(args: argparse.Namespace, repo: Path, cfg: lcfg.LinearFactoryConfig, tracker_mod: Any) -> int:
    box = lob.Outbox.open(repo, cfg.outbox)
    payload: dict[str, Any] = {
        "config": cfg.to_dict(),
        "tracker_adapter_loaded": tracker_mod is not None,
        "outbox_path": str(box.path),
        "pending_ops": len(box.pending()),
        "acked_ops": len(box.acked),
    }
    if args.active is not None:
        qfn = _quota_fn(tracker_mod, cfg)
        if qfn is not None:
            allowed, msg = qfn(args.active)
            payload["quota"] = {"allowed": allowed, "active": args.active, "message": msg}
    summary = (
        f"[factory-linear] provider={cfg.provider} enabled={cfg.enabled} "
        f"pending={payload['pending_ops']} acked={payload['acked_ops']} source={cfg.source}"
    )
    _emit(payload, args.json, summary)
    return 0


def _cmd_extract_run(args: argparse.Namespace, repo: Path, cfg: lcfg.LinearFactoryConfig) -> int:
    ids, closing = _collect_ids(args, repo, cfg)
    refs = lcfg.format_magic_refs(ids, closing=not args.non_closing)
    payload = {"ids": ids, "closing_ids": closing, "magic_refs": refs, "team_keys": list(cfg.team_keys)}
    if args.format_refs:
        print("\n".join(refs))
        return 0
    _emit(payload, args.json, f"[factory-linear] ids={','.join(ids) or 'ninguno'} closing={','.join(closing) or 'ninguno'}")
    return 0


def _cmd_event_run(args: argparse.Namespace, repo: Path, cfg: lcfg.LinearFactoryConfig, tracker_mod: Any) -> int:
    ids, _ = _collect_ids(args, repo, cfg)
    ctx = levents.EventContext(
        sha=args.sha or "", pr_url=args.pr_url or "", ci_url=args.ci_url or "",
        environment=args.env or "", tag=args.tag or "", url=args.url or "",
        gate_report=_read_json_file(args.gate_report),
        audit_report=_read_json_file(args.audit_report),
        active_issues=args.active,
    )
    plan = levents.plan_event(args.event, ids, ctx, cfg, quota_fn=_quota_fn(tracker_mod, cfg))
    enqueued = 0
    if not args.dry_run and plan.ops:
        box = lob.Outbox.open(repo, cfg.outbox)
        enqueued = box.enqueue(plan.ops)
        box.save()
    payload: dict[str, Any] = {
        "event": args.event, "ids": ids, "dry_run": args.dry_run, "enqueued": enqueued,
        "ops": [op.to_dict() for op in plan.ops], "warnings": plan.warnings,
    }
    if args.mcp:
        payload["mcp_calls"] = [lob.to_mcp(op) for op in plan.ops]
    summary = f"[factory-linear] event={args.event} ops={len(plan.ops)} enqueued={enqueued} warnings={len(plan.warnings)}"
    _emit(payload, args.json or args.mcp, summary)
    return 0


def _cmd_sync_run(args: argparse.Namespace, repo: Path, cfg: lcfg.LinearFactoryConfig) -> int:
    box = lob.Outbox.open(repo, cfg.outbox)
    pending = box.pending()
    if not args.apply:
        payload = {"mode": "mcp-plan", "pending": len(pending), "mcp_calls": [lob.to_mcp(op) for op in pending]}
        _emit(payload, args.json or args.mcp, f"[factory-linear] {len(pending)} operación(es) pendiente(s) para MCP.")
        return 0
    if not pending:
        _emit({"mode": "apply", "applied": 0, "failed": 0, "results": []}, args.json, "[factory-linear] Sin operaciones pendientes.")
        return 0
    client = lclient.from_env(cfg.token_env, api_url=args.api_url)
    results = [client.apply(op) for op in pending]
    succeeded = [r.op_id for r in results if r.ok]
    if succeeded:
        box.ack(succeeded)
        box.save()
    failed = sum(1 for r in results if not r.ok)
    payload = {"mode": "apply", "applied": len(succeeded), "failed": failed, "results": [asdict(r) for r in results]}
    _emit(payload, args.json, f"[factory-linear] apply: {len(succeeded)} OK, {failed} fallo(s).")
    return 0 if failed == 0 else 1


def _cmd_ack_run(args: argparse.Namespace, repo: Path, cfg: lcfg.LinearFactoryConfig) -> int:
    box = lob.Outbox.open(repo, cfg.outbox)
    targets = [op.op_id for op in box.pending()] if args.all else list(args.op_ids)
    acked = box.ack(targets)
    if acked:
        box.save()
    payload = {"acked": acked, "remaining": len(box.pending())}
    _emit(payload, args.json, f"[factory-linear] confirmadas {acked}, pendientes {payload['remaining']}.")
    return 0


def _cmd_quota_run(args: argparse.Namespace, cfg: lcfg.LinearFactoryConfig, tracker_mod: Any) -> int:
    qfn = _quota_fn(tracker_mod, cfg)
    if qfn is not None:
        allowed, message = qfn(args.active)
        status = "blocked" if not allowed else ("warn" if args.active >= cfg.warn_at else "ok")
    else:
        allowed = args.active < cfg.issue_cap
        status = "blocked" if not allowed else ("warn" if args.active >= cfg.warn_at else "ok")
        message = f"Evaluación local ({args.active}/{cfg.issue_cap}, aviso {cfg.warn_at})."
    payload = {"status": status, "allowed": allowed, "active": args.active, "warn_at": cfg.warn_at, "hard_cap": cfg.issue_cap, "message": message}
    _emit(payload, args.json, f"[factory-linear:{status}] {message}")
    return 0 if allowed else 1


def _add_common_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--config", type=Path, default=None, help="JSON override opcional con clave 'tracker'.")
    parser.add_argument("--json", action="store_true")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Integración Linear para aecb-factory ($0 stdlib).")
    sub = parser.add_subparsers(dest="command", required=True)

    p_st = sub.add_parser(_CMD_STATUS, help="Configuración efectiva, puente núcleo y estado del outbox.")
    _add_common_args(p_st)
    p_st.add_argument(_ARG_ACTIVE, type=int, default=None)

    p_ex = sub.add_parser(_CMD_EXTRACT, help="Extrae IDs TEAM-123 de rama, commits, texto o fichero.")
    _add_common_args(p_ex)
    p_ex.add_argument("--branch", default="")
    p_ex.add_argument("--auto-branch", action="store_true")
    p_ex.add_argument("--commit-range", default="")
    p_ex.add_argument("--text", action="append", default=[])
    p_ex.add_argument("--file", type=Path, default=None)
    p_ex.add_argument("--format-refs", action="store_true")
    p_ex.add_argument("--non-closing", action="store_true")

    p_ev = sub.add_parser(_CMD_EVENT, help="Planifica y encola operaciones para un evento de la fábrica.")
    _add_common_args(p_ev)
    p_ev.add_argument("event", choices=lcfg.EVENTS)
    p_ev.add_argument("--ids", nargs="*", default=[])
    p_ev.add_argument("--branch", default="")
    p_ev.add_argument("--auto-branch", action="store_true")
    p_ev.add_argument("--commit-range", default="")
    p_ev.add_argument("--sha", default="")
    p_ev.add_argument("--pr-url", default="")
    p_ev.add_argument("--ci-url", default="")
    p_ev.add_argument("--env", default="")
    p_ev.add_argument("--tag", default="")
    p_ev.add_argument("--url", default="")
    p_ev.add_argument("--gate-report", type=Path, default=None)
    p_ev.add_argument("--audit-report", type=Path, default=None)
    p_ev.add_argument(_ARG_ACTIVE, type=int, default=None)
    p_ev.add_argument("--dry-run", action="store_true")
    p_ev.add_argument("--mcp", action="store_true")

    p_sy = sub.add_parser(_CMD_SYNC, help="Emite plan MCP o aplica operaciones pendientes vía API.")
    _add_common_args(p_sy)
    p_sy.add_argument("--mcp", action="store_true")
    p_sy.add_argument("--apply", action="store_true")
    p_sy.add_argument("--api-url", default=lclient.DEFAULT_API_URL)

    p_ak = sub.add_parser(_CMD_ACK, help="Marca operaciones del outbox como confirmadas.")
    _add_common_args(p_ak)
    p_ak.add_argument("op_ids", nargs="*")
    p_ak.add_argument("--all", action="store_true")

    p_qt = sub.add_parser(_CMD_QUOTA, help="Evalúa cuota gratuita de Linear (200 aviso / 250 bloqueo).")
    _add_common_args(p_qt)
    p_qt.add_argument(_ARG_ACTIVE, type=int, required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    bridge.configure_stdout()
    args = build_parser().parse_args(argv)
    repo = args.repo.resolve()
    try:
        tracker_mod = lcfg.load_tracker_module(start=repo)
        cfg = lcfg.resolve_config(repo, tracker_mod=tracker_mod, override=args.config)
        if args.command == _CMD_STATUS:
            return _cmd_status_run(args, repo, cfg, tracker_mod)
        if args.command == _CMD_EXTRACT:
            return _cmd_extract_run(args, repo, cfg)
        if args.command == _CMD_EVENT:
            return _cmd_event_run(args, repo, cfg, tracker_mod)
        if args.command == _CMD_SYNC:
            return _cmd_sync_run(args, repo, cfg)
        if args.command == _CMD_ACK:
            return _cmd_ack_run(args, repo, cfg)
        return _cmd_quota_run(args, cfg, tracker_mod)
    except (OSError, ValueError, lclient.LinearApiError) as exc:
        print(f"[factory-linear] ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
