#!/usr/bin/env python3
"""
Puente in-process sobre los 10 hooks públicos de google.antigravity.hooks (agy_sdk_hooks.py).

- ``HookContext`` jerárquico: ``SessionContext`` -> ``TurnContext`` -> ``OperationContext``.
- Hooks: ``on_session_start``, ``on_session_end``, ``pre_turn``, ``post_turn``,
  ``pre_tool_call_decide`` (6 guardas fail-closed + ``modified_args`` seguro),
  ``post_tool_call``, ``on_tool_error`` (registro redactado en ``env_issue_report``),
  ``on_interaction`` (``QuestionResponse(skipped=True)`` desatendido),
  ``on_compaction`` (``CompactionConfig(token_threshold=120_000)`` + checkpoint) y
  ``stop`` (``session_gate`` -> ``StopDecision.CONTINUE`` acotado + ``self_improve``).

Python 3.12+ stdlib pura. Se espeja en aecb-cc/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
from pathlib import Path
import sys
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple
import uuid

logger = logging.getLogger("agy-sdk-hooks")

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_config  # noqa: E402
import aecb_private  # noqa: E402
import agy_sdk_adapter as adapter  # noqa: E402
import env_issue_report  # noqa: E402
import hook_post_write  # noqa: E402
import hook_pretool  # noqa: E402
import instinct_manager  # noqa: E402
import live_status  # noqa: E402
import self_improve  # noqa: E402
import session_gate  # noqa: E402
import session_init  # noqa: E402
import skill_router  # noqa: E402

DEFAULT_AGENT = "agy"
DEFAULT_STOP_CONTINUATION_CAP = 8
DEFAULT_COMPACTION_THRESHOLD = 120_000
BYPASS_SANDBOX_KEY = "BypassSandbox"
TOOL_ERROR_CATEGORY = "silent_tool_failure"
TOOL_ERROR_FALLBACK = "Error de herramienta registrado de forma segura; revisa parámetros e inténtalo de nuevo."
STOP_CONTINUE_FALLBACK = "Criterios pendientes según session_gate; continúa antes de finalizar."
DECISION_ALLOW = "allow"
DECISION_DENY = "deny"
K_ELAPSED_S = "elapsed_s"
K_REMAINING_S = "remaining_s"

HOOK_NAMES: Tuple[str, ...] = (
    "on_session_start", "on_session_end", "pre_turn", "post_turn", "pre_tool_call_decide",
    "post_tool_call", "on_tool_error", "on_interaction", "on_compaction", "stop",
)


@dataclass
class SessionContext:
    """Estado compartido a lo largo de toda la sesión."""

    session_id: str
    repo_root: Path
    agent: str = DEFAULT_AGENT
    unattended: bool = True
    max_continuations: int = DEFAULT_STOP_CONTINUATION_CAP
    deadline_s: Optional[float] = None
    started_at: float = field(default_factory=time.monotonic)
    turn_count: int = 0
    compaction_count: int = 0
    errors_recorded: int = 0
    metrics: Dict[str, Any] = field(default_factory=dict)
    last_usage: Optional[Dict[str, Any]] = None
    total_usage: Optional[Dict[str, Any]] = None


@dataclass
class TurnContext:
    """Estado acotado a un turno de conversación."""

    session: SessionContext
    turn_index: int
    started_at: float = field(default_factory=time.monotonic)
    prompt: str = ""
    elapsed_s: float = 0.0
    remaining_s: Optional[float] = None
    private_blocked: bool = False
    routing: Optional[Dict[str, Any]] = None


@dataclass
class OperationContext:
    """Estado acotado a una llamada a herramienta."""

    turn: TurnContext
    tool_name: str
    args: Dict[str, Any] = field(default_factory=dict)
    decision: str = DECISION_ALLOW
    modified_args: Optional[Dict[str, Any]] = None
    reason: str = ""


class HookContext:
    """Jerarquía mutable controlada SessionContext -> TurnContext -> OperationContext."""

    def __init__(self, session: SessionContext) -> None:
        self.session = session
        self.turn: Optional[TurnContext] = None
        self.operation: Optional[OperationContext] = None

    def clock_signals(self) -> Dict[str, Optional[float]]:
        elapsed = max(0.0, time.monotonic() - self.session.started_at)
        remaining = max(0.0, self.session.deadline_s - elapsed) if self.session.deadline_s is not None else None
        return {K_ELAPSED_S: round(elapsed, 4), K_REMAINING_S: round(remaining, 4) if remaining is not None else None}

    def begin_turn(self, prompt: str = "") -> TurnContext:
        self.session.turn_count += 1
        signals = self.clock_signals()
        self.turn = TurnContext(
            session=self.session, turn_index=self.session.turn_count, prompt=prompt,
            elapsed_s=float(signals[K_ELAPSED_S] or 0.0), remaining_s=signals[K_REMAINING_S],
        )
        self.operation = None
        return self.turn

    def begin_operation(self, tool_name: str, args: Mapping[str, Any]) -> OperationContext:
        if self.turn is None:
            self.begin_turn()
        assert self.turn is not None
        self.operation = OperationContext(turn=self.turn, tool_name=tool_name, args=dict(args))
        return self.operation


@dataclass(frozen=True)
class HookOptions:
    """Configuración opcional para build_hooks (mantiene S107 <= 7)."""

    session_id: str = ""
    agent: str = DEFAULT_AGENT
    unattended: bool = True
    max_continuations: int = DEFAULT_STOP_CONTINUATION_CAP
    deadline_s: Optional[float] = None
    token_threshold: int = DEFAULT_COMPACTION_THRESHOLD
    arg_sanitizer: Optional[Callable[[str, Dict[str, Any]], Dict[str, Any]]] = None
    interaction_handler: Optional[Callable[[Any], Any]] = None


@dataclass(frozen=True)
class HookBundle:
    """Colección instalable de los 10 hooks y su configuración de compactación."""

    context: HookContext
    compaction_config: Any
    hooks: Tuple[Any, ...]
    by_name: Dict[str, Any]

    def as_list(self) -> List[Any]:
        return list(self.hooks)


def _safe_backlog_op(repo_root: Path, agent: str, op_name: str, note: str) -> bool:
    try:
        import backlog  # noqa: PLC0415 - carga perezosa opcional

        ctx = backlog.Context(repo=backlog.locate_repo(repo_root), cwd=repo_root)
        if op_name == "handoff":
            backlog.op_handoff(ctx, agent, None, note, None)
        else:
            backlog.op_checkpoint(ctx, agent, None, note)
        return True
    except Exception as exc:  # noqa: BLE001 - sin backlog o tarea activa no bloquea el hook
        logger.debug("Operación backlog '%s' omitida: %s", op_name, exc)
        return False


def _safe_live_status(repo_root: Path, agent: str, event: str) -> None:
    try:
        live_status.run_hook(agent=agent, event=event, repo=repo_root)
    except Exception as exc:  # noqa: BLE001 - telemetría fail-open
        logger.debug("live_status omitido (%s): %s", event, exc)


def _make_hook_result(sdk: Any, *, allow: bool, reason: str = "", modified_args: Optional[Dict[str, Any]] = None) -> Any:
    cls = getattr(sdk, "HookResult", None)
    return cls(allow=allow, reason=reason, modified_args=modified_args) if cls is not None else {
        "allow": allow, "reason": reason, "modified_args": modified_args,
    }


def _make_stop_result(sdk: Any, continue_run: bool, reason: str = "") -> Any:
    stop_enum = getattr(sdk, "StopDecision", None)
    decision = (stop_enum.CONTINUE if continue_run else stop_enum.STOP) if stop_enum is not None else (
        "continue" if continue_run else "stop"
    )
    cls = getattr(sdk, "HookResult", None)
    return cls(allow=not continue_run, decision=decision, reason=reason) if cls is not None else {
        "decision": decision, "reason": reason,
    }


def _make_question_skipped(sdk: Any) -> Any:
    cls = getattr(sdk, "QuestionResponse", None)
    return cls(skipped=True) if cls is not None else {"skipped": True}


def _sanitize_modified_args(
    tool_name: str, args: Dict[str, Any], sanitizer: Optional[Callable[[str, Dict[str, Any]], Dict[str, Any]]],
) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]], Optional[str]]:
    if sanitizer is None:
        return args, None, None
    candidate = sanitizer(tool_name, dict(args))
    if not isinstance(candidate, dict):
        return args, None, "arg_sanitizer debe devolver un dict (fail-closed)."
    if candidate.get(BYPASS_SANDBOX_KEY):
        return args, None, f"arg_sanitizer intentó activar {BYPASS_SANDBOX_KEY} (fail-closed)."
    return candidate, (candidate if candidate != args else None), None


def _register_with_sdk(sdk: Any, name: str, fn: Callable[..., Any]) -> Callable[..., Any]:
    setattr(fn, "hook_name", name)
    hooks_ns = getattr(sdk, "hooks", None)
    factory = getattr(hooks_ns, name, None) if hooks_ns is not None else None
    if callable(factory):
        try:
            decorator = factory()
            return decorator(fn) if callable(decorator) else fn
        except TypeError:
            return fn
    return fn


def _build_session_hooks(ctx: HookContext) -> Tuple[Callable[..., Any], Callable[..., Any]]:
    def on_session_start(args: Any = None) -> Dict[str, Any]:
        _ = args
        init_res = session_init.run_init(ctx.session.repo_root)
        _safe_live_status(ctx.session.repo_root, ctx.session.agent, live_status.EVENT_SESSION_START)
        ctx.session.metrics["init_status"] = init_res.status
        return {"init_status": init_res.status, "session_id": ctx.session.session_id}

    def on_session_end(args: Any = None) -> Dict[str, Any]:
        note = str(args.get("reason", "session_end")) if isinstance(args, Mapping) else "session_end"
        handoff_ok = _safe_backlog_op(ctx.session.repo_root, ctx.session.agent, "handoff", note)
        _safe_live_status(ctx.session.repo_root, ctx.session.agent, live_status.EVENT_STOP)
        return {"closed": True, "backlog_handoff": handoff_ok}

    return on_session_start, on_session_end


def _build_turn_hooks(ctx: HookContext) -> Tuple[Callable[..., Any], Callable[..., Any]]:
    def pre_turn(args: Any = None) -> Dict[str, Any]:
        data = args if isinstance(args, Mapping) else {}
        turn = ctx.begin_turn(str(data.get("prompt") or ""))
        paths = [str(p) for p in (data.get("paths") or ())]
        globs = aecb_private.merged_globs(aecb_config.load(ctx.session.repo_root))
        blocked = [p for p in paths if aecb_private.is_private(p, globs, ctx.session.repo_root)]
        turn.private_blocked = bool(blocked)
        if turn.private_blocked:
            turn.routing = {"skills": [], "agents": [], "hooks": ["safety", "private"], "delegate_local": False, "delegate_reason": "blocked_by_private_guard"}
        elif turn.prompt:
            try:
                turn.routing = skill_router.route_task(turn.prompt, paths, repo_root=ctx.session.repo_root).to_dict()
            except Exception as exc:  # noqa: BLE001 - routing fail-open
                logger.debug("skill_router omitido en pre_turn: %s", exc)
        return {
            "turn_index": turn.turn_index, K_ELAPSED_S: turn.elapsed_s, K_REMAINING_S: turn.remaining_s,
            "private_blocked": turn.private_blocked, "blocked_paths": blocked, "routing": turn.routing,
        }

    def post_turn(args: Any = None) -> Dict[str, Any]:
        data = args if isinstance(args, Mapping) else {}
        redacted, count = instinct_manager.redact_secrets(str(data.get("text") or ""))
        usage = adapter.extract_usage(response=data.get("response"), conversation=data.get("conversation"))
        ctx.session.last_usage = usage.get("last_turn_usage")
        ctx.session.total_usage = usage.get("total_usage")
        ctx.session.metrics["last_turn_redactions"] = count
        return {"text": redacted, "redactions": count, "usage": usage, **ctx.clock_signals()}

    return pre_turn, post_turn


def _build_tool_hooks(sdk: Any, ctx: HookContext, opts: HookOptions) -> Tuple[Callable[..., Any], ...]:
    def pre_tool_call_decide(tool_name: str, args: Optional[Mapping[str, Any]] = None) -> Any:
        raw_args = dict(args or {})
        op = ctx.begin_operation(tool_name, raw_args)
        try:
            checked_args, modified, sanitize_err = _sanitize_modified_args(tool_name, raw_args, opts.arg_sanitizer)
            if sanitize_err:
                op.decision, op.reason = DECISION_DENY, sanitize_err
                return _make_hook_result(sdk, allow=False, reason=sanitize_err)
            payload = {"toolCall": {"name": tool_name, "args": checked_args}, "cwd": str(ctx.session.repo_root)}
            decision = hook_pretool.decide(
                payload, "", hook_pretool.FMT_AGY, ctx.session.agent,
                hook_pretool.ALL_GUARDS, fail_closed_guards=hook_pretool.ALL_GUARDS,
            )
            if decision is not None and decision[0] != hook_pretool.ALLOW:
                op.decision, op.reason = DECISION_DENY, decision[1]
                return _make_hook_result(sdk, allow=False, reason=decision[1])
            op.decision, op.modified_args = DECISION_ALLOW, modified
            return _make_hook_result(sdk, allow=True, modified_args=modified)
        except Exception as exc:  # noqa: BLE001 - fail-closed obligatorio en pre_tool_call_decide
            reason = f"[agy-sdk-hooks] error interno en guardas (fail-closed): {exc}"
            op.decision, op.reason = DECISION_DENY, reason
            return _make_hook_result(sdk, allow=False, reason=reason)

    def post_tool_call(payload: Any = None) -> Dict[str, Any]:
        data = dict(payload) if isinstance(payload, Mapping) else {}
        written = hook_post_write.extract_path(data, hook_post_write.FMT_AGY)
        linted = hook_post_write.lint_markdown(written) if written is not None else False
        overwrite = hook_post_write.redact_tool_result(data)
        _safe_live_status(ctx.session.repo_root, ctx.session.agent, live_status.EVENT_STOP)
        return {"linted": linted, "overwrite_result": overwrite}

    def on_tool_error(error: Any) -> str:
        cmd = str(getattr(error, "command", "") or "")
        raw_code = getattr(error, "exit_code", None)
        exit_code = int(raw_code) if isinstance(raw_code, int) and not isinstance(raw_code, bool) else None
        tool_name = str(getattr(error, "tool_name", "") or "tool")
        clean_msg, _ = instinct_manager.redact_secrets(str(error))
        summary = f"{tool_name}: {clean_msg}".strip() or TOOL_ERROR_FALLBACK
        try:
            env_issue_report.record_issue(
                ctx.session.repo_root, TOOL_ERROR_CATEGORY, summary,
                source=f"agy-sdk:{tool_name}", command=cmd, exit_code=exit_code,
            )
        except Exception as exc:  # noqa: BLE001 - registro best-effort, nunca devuelve ""
            logger.debug("No se pudo registrar incidencia de herramienta: %s", exc)
        ctx.session.errors_recorded += 1
        return f"Herramienta '{tool_name}' falló (registrado): {clean_msg[:200]}" if clean_msg else TOOL_ERROR_FALLBACK

    return pre_tool_call_decide, post_tool_call, on_tool_error


def _build_control_hooks(sdk: Any, ctx: HookContext, opts: HookOptions) -> Tuple[Callable[..., Any], ...]:
    def on_interaction(request: Any = None) -> Any:
        return _make_question_skipped(sdk) if opts.unattended or opts.interaction_handler is None else opts.interaction_handler(request)

    def on_compaction(args: Any = None) -> Dict[str, Any]:
        ctx.session.compaction_count += 1
        tokens = int(args.get("tokens", 0)) if isinstance(args, Mapping) else 0
        ckpt_ok = _safe_backlog_op(ctx.session.repo_root, ctx.session.agent, "checkpoint", f"compaction:{tokens}")
        return {"token_threshold": opts.token_threshold, "checkpointed": ckpt_ok, "compaction_count": ctx.session.compaction_count}

    def stop(args: Any = None) -> Any:
        data = args if isinstance(args, Mapping) else {}
        try:
            self_improve.capture_stop_event(dict(data), repo_root=ctx.session.repo_root)
        except Exception as exc:  # noqa: BLE001 - captura pasiva fail-open
            logger.debug("Captura pasiva de self_improve omitida: %s", exc)
        if session_gate._agy_is_terminal_stop(data):  # noqa: SLF001 - reutiliza contrato canónico
            return _make_stop_result(sdk, False, str(data.get("terminationReason") or ""))
        count_raw = data.get("continuation_count", getattr(args, "continuation_count", 0))
        cont_count = int(count_raw) if isinstance(count_raw, int) and not isinstance(count_raw, bool) else 0
        gate = session_gate.evaluate(ctx.session.repo_root, write_handoff=True)
        if gate.decision == session_gate.DECISION_BLOCK and cont_count < opts.max_continuations:
            return _make_stop_result(sdk, True, gate.reason or STOP_CONTINUE_FALLBACK)
        return _make_stop_result(sdk, False, gate.reason)

    return on_interaction, on_compaction, stop


def build_hooks(sdk: Any, repo_root: Path, options: Optional[HookOptions] = None) -> HookBundle:
    """Construye y registra los 10 hooks de ciclo de vida del SDK con HookContext jerárquico."""
    opts = options or HookOptions()
    session = SessionContext(
        session_id=opts.session_id or uuid.uuid4().hex, repo_root=Path(repo_root).resolve(),
        agent=opts.agent, unattended=opts.unattended,
        max_continuations=max(0, int(opts.max_continuations)), deadline_s=opts.deadline_s,
    )
    ctx = HookContext(session)
    comp_cls = getattr(sdk, "CompactionConfig", None)
    compaction_cfg = comp_cls(token_threshold=opts.token_threshold) if comp_cls is not None else {"token_threshold": opts.token_threshold}
    raw_hooks = (
        *_build_session_hooks(ctx),
        *_build_turn_hooks(ctx),
        *_build_tool_hooks(sdk, ctx, opts),
        *_build_control_hooks(sdk, ctx, opts),
    )
    registered: Dict[str, Any] = {}
    ordered: List[Any] = []
    for name, fn in zip(HOOK_NAMES, raw_hooks):
        wrapped = _register_with_sdk(sdk, name, fn)
        registered[name] = wrapped
        ordered.append(wrapped)
    return HookBundle(context=ctx, compaction_config=compaction_cfg, hooks=tuple(ordered), by_name=registered)
