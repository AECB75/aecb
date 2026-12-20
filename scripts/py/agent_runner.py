#!/usr/bin/env python3
"""
Contrato común AgentRunner multi-harness (agent_runner.py, Issue #273).

- Backends: ``AgySdkRunner`` (in-process), ``AgyCliRunner`` (agy -p json/stream-json)
  y ``ClaudeCliRunner`` (claude -p json con earlier_results v2.1.352+).
- Factory ``select_runner(mode="cli"|"agy-sdk"|"auto", ...)`` con degradación limpia.
- Validador AST ``validate_workflow_source`` para ``beta.workflows``.
- Helper periódico ``run_periodic_trigger`` acoplado a ``bookmarks.py``.

Python 3.12+ stdlib pura. Se espeja en aecb-cc/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import ast, asyncio, inspect, json, shutil, subprocess, sys, time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Protocol, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import agy_sdk_adapter as adapter  # noqa: E402
import agy_sdk_hooks as sdk_hooks  # noqa: E402
import bookmarks  # noqa: E402

ENCODING = "utf-8"
MODE_CLI, MODE_AGY_SDK, MODE_AUTO = "cli", "agy-sdk", "auto"
VALID_MODES: Tuple[str, ...] = (MODE_CLI, MODE_AGY_SDK, MODE_AUTO)
BACKEND_AGY_SDK, BACKEND_AGY_CLI, BACKEND_CLAUDE_CLI = "agy-sdk", "agy-cli", "claude-cli"
FMT_TEXT, FMT_JSON, FMT_STREAM_JSON = "text", "json", "stream-json"
VALID_EFFORTS: Tuple[str, ...] = ("low", "medium", "high", "xhigh", "max")
SESSIONS_REL = Path(".agents") / "sessions"
DEFAULT_TIMEOUT_S, DEFAULT_MODEL, DEFAULT_BASE_URL = 120.0, "gemma4:12b", "http://127.0.0.1:11434/v1"
TRIGGER_PREFIX = "trigger:"
K_SESSION_ID, K_CONV_ID, K_STOP_REASON = "session_id", "conversation_id", "stop_reason"
K_STRUCTURED, K_EARLIER, K_LAST_RUN_TS = "structured_output", "earlier_results", "last_run_ts"
K_OUTPUT_FMT, K_INPUT_FMT, K_JSON_SCHEMA, K_EFFORT = "--output-format", "--input-format", "--json-schema", "--effort"


@dataclass(frozen=True)
class RunnerResult:
    """Resultado normalizado de un turno en cualquier backend AgentRunner."""
    backend: str
    output: str = ""
    usage: Dict[str, Any] = field(default_factory=dict)
    session_id: str = ""
    sandbox_status: Dict[str, Any] = field(default_factory=dict)
    earlier_results: Tuple[Dict[str, Any], ...] = ()
    stop_reason: str = ""
    returncode: int = 0
    structured_output: Any = None
    error: str = ""

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data[K_EARLIER] = list(self.earlier_results)
        return data


@dataclass(frozen=True)
class RunnerOptions:
    """Opciones compartidas para configurar backends y select_runner (S107 <= 7)."""
    repo_root: Path = Path(".")
    cli_backend: str = BACKEND_AGY_CLI
    model: str = DEFAULT_MODEL
    base_url: str = DEFAULT_BASE_URL
    model_path: str = ""
    api_key: str = adapter.DEFAULT_LOCAL_API_KEY
    sdk_backend: str = adapter.BACKEND_OPENAI
    output_format: str = FMT_JSON
    input_format: str = ""
    json_schema: str = ""
    effort: str = ""
    sandbox: bool = True
    print_timeout_s: Optional[float] = None
    timeout_s: float = DEFAULT_TIMEOUT_S
    save_dir: Optional[Path] = None
    persist_session: bool = False
    conversation_id: Optional[str] = None
    executable: str = ""
    sdk: Any = None
    hooks: Tuple[Any, ...] = ()
    environ: Optional[Mapping[str, str]] = None


class AgentRunner(Protocol):
    """Contrato común para ejecutar un turno de agente."""

    backend: str
    def run_turn(self, prompt: str) -> RunnerResult: ...


def validate_effort(effort: str) -> str:
    cleaned = effort.strip().lower()
    if cleaned and cleaned not in VALID_EFFORTS:
        raise ValueError(f"Nivel effort inválido '{effort}'; válidos: {', '.join(VALID_EFFORTS)}.")
    return cleaned

def _merge_usage(acc: Dict[str, int], raw: Any) -> None:
    if not isinstance(raw, Mapping):
        return
    for key in ("input_tokens", "output_tokens", "prompt_tokens", "completion_tokens", "total_tokens"):
        val = raw.get(key)
        if isinstance(val, int) and not isinstance(val, bool):
            acc[key] = acc.get(key, 0) + val

def _safe_json_loads(raw: str) -> Optional[Dict[str, Any]]:
    try:
        parsed = json.loads(raw)
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None

def _run_subprocess(cmd: Sequence[str], cwd: Path, timeout_s: float, stdin_text: Optional[str] = None) -> Tuple[int, str, str]:
    try:
        proc = subprocess.run(list(cmd), cwd=str(cwd), input=stdin_text, capture_output=True, text=True, encoding=ENCODING, errors="replace", timeout=timeout_s, check=False)
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except subprocess.TimeoutExpired:
        return 124, "", f"Timeout tras {timeout_s:.1f}s"
    except OSError as exc:
        return 127, "", str(exc)

def parse_agy_json(raw: str, returncode: int = 0, stderr: str = "") -> RunnerResult:
    """Parsea la salida de ``agy -p --output-format json``."""
    data = _safe_json_loads(raw.strip())
    if data is None:
        return RunnerResult(backend=BACKEND_AGY_CLI, output=raw.strip(), returncode=returncode, error=stderr.strip())
    usage = dict(data["usage"]) if isinstance(data.get("usage"), Mapping) else {}
    output = str(data.get("result") or data.get("output") or data.get("text") or "")
    sandbox = dict(data["sandbox_status"]) if isinstance(data.get("sandbox_status"), Mapping) else {}
    return RunnerResult(
        backend=BACKEND_AGY_CLI, output=output, usage=usage, session_id=str(data.get(K_SESSION_ID) or data.get(K_CONV_ID) or ""),
        sandbox_status=sandbox, stop_reason=str(data.get(K_STOP_REASON) or ""), returncode=returncode, structured_output=data.get(K_STRUCTURED), error=stderr.strip(),
    )

def _apply_stream_event(state: Dict[str, Any], evt: Mapping[str, Any], chunks: List[str]) -> None:
    etype = str(evt.get("type") or evt.get("event") or "")
    _merge_usage(state["usage"], evt.get("usage"))
    if etype == "init":
        state[K_SESSION_ID] = str(evt.get(K_SESSION_ID) or evt.get(K_CONV_ID) or state[K_SESSION_ID])
    elif etype == "step_update":
        text = str(evt.get("delta") or evt.get("text") or "")
        if text:
            chunks.append(text)
    elif etype == "result":
        state[K_SESSION_ID] = str(evt.get(K_SESSION_ID) or state[K_SESSION_ID])
        state["output"] = str(evt.get("result") or evt.get("output") or state["output"])
        state[K_STOP_REASON] = str(evt.get(K_STOP_REASON) or state[K_STOP_REASON])
        if K_STRUCTURED in evt:
            state[K_STRUCTURED] = evt.get(K_STRUCTURED)

def parse_agy_stream_json(raw: str, returncode: int = 0, stderr: str = "") -> RunnerResult:
    """Parsea eventos NDJSON (``init``, ``step_update``, ``result``) de ``agy -p``."""
    state: Dict[str, Any] = {K_SESSION_ID: "", K_STOP_REASON: "", "output": "", K_STRUCTURED: None, "usage": {}}
    chunks: List[str] = []
    for line in raw.splitlines():
        evt = _safe_json_loads(line.strip())
        if evt is not None:
            _apply_stream_event(state, evt, chunks)
    return RunnerResult(
        backend=BACKEND_AGY_CLI, output=state["output"] or "".join(chunks), usage=state["usage"],
        session_id=state[K_SESSION_ID], stop_reason=state[K_STOP_REASON], returncode=returncode, structured_output=state[K_STRUCTURED], error=stderr.strip(),
    )

def parse_claude_json(raw: str, returncode: int = 0, stderr: str = "") -> RunnerResult:
    """Parsea ``claude -p --output-format json`` incluyendo ``earlier_results`` (v2.1.352+)."""
    data = _safe_json_loads(raw.strip())
    if data is None:
        return RunnerResult(backend=BACKEND_CLAUDE_CLI, output=raw.strip(), returncode=returncode, error=stderr.strip())
    raw_earlier = data.get(K_EARLIER)
    earlier = tuple(dict(item) for item in raw_earlier if isinstance(item, Mapping)) if isinstance(raw_earlier, list) else ()
    usage = dict(data["usage"]) if isinstance(data.get("usage"), Mapping) else {}
    output = str(data.get("result") or data.get("output") or data.get("text") or "")
    return RunnerResult(
        backend=BACKEND_CLAUDE_CLI, output=output, usage=usage, session_id=str(data.get(K_SESSION_ID) or ""), earlier_results=earlier,
        stop_reason=str(data.get(K_STOP_REASON) or ""), returncode=returncode, structured_output=data.get(K_STRUCTURED), error=stderr.strip(),
    )


async def _collect_async_iter(stream: Any) -> str:
    return "".join([str(tok) async for tok in stream])


def _extract_response_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if hasattr(value, "text"):
        return str(getattr(value, "text") or "")
    return asyncio.run(_collect_async_iter(value)) if hasattr(value, "__aiter__") else str(value)


class AgySdkRunner:
    """Runner in-process sobre google-antigravity reutilizando agy_sdk_adapter y agy_sdk_hooks."""

    backend = BACKEND_AGY_SDK

    def __init__(self, options: Optional[RunnerOptions] = None) -> None:
        self.options = options or RunnerOptions()

    def _build_config(self, sdk: Any) -> Tuple[Any, sdk_hooks.HookBundle]:
        opts = self.options
        root = Path(opts.repo_root).resolve()
        bundle = sdk_hooks.build_hooks(sdk, root, sdk_hooks.HookOptions(deadline_s=opts.timeout_s))
        save_dir = opts.save_dir if opts.save_dir is not None else ((root / SESSIONS_REL) if opts.persist_session else None)
        agent_opts = adapter.AgentOptions(
            workspaces=(root,), repo_root=root, hooks=opts.hooks or bundle.hooks,
            compaction_config=bundle.compaction_config, timeout_seconds=opts.timeout_s,
            save_dir=save_dir, conversation_id=opts.conversation_id,
        )
        if opts.sdk_backend == adapter.BACKEND_LITERT:
            return adapter.build_litert_config(opts.model_path, sdk=sdk, options=agent_opts), bundle
        if opts.sdk_backend == adapter.BACKEND_LOCAL:
            return adapter.build_local_agent_config(opts.model, sdk=sdk, options=agent_opts, environ=opts.environ), bundle
        return adapter.build_openai_config(opts.model, opts.base_url, api_key=opts.api_key, sdk=sdk, options=agent_opts), bundle

    def run_turn(self, prompt: str) -> RunnerResult:
        sdk = self.options.sdk if self.options.sdk is not None else adapter.load_sdk()
        cfg, bundle = self._build_config(sdk)
        agent = getattr(sdk, "Agent")(cfg)
        sandbox = adapter.read_sandbox_status(agent)
        method = getattr(agent, "run", None) or getattr(agent, "chat", None)
        if not callable(method):
            return RunnerResult(backend=self.backend, sandbox_status=sandbox, returncode=1, error="Agent sin run()/chat().")
        raw_resp = method(prompt)
        resp = asyncio.run(raw_resp) if inspect.iscoroutine(raw_resp) else raw_resp
        conv = getattr(agent, "conversation", None)
        usage = adapter.extract_usage(response=resp, conversation=conv)
        bundle.context.session.last_usage = usage.get("last_turn_usage")
        bundle.context.session.total_usage = usage.get("total_usage")
        conv_id = str(getattr(conv, K_CONV_ID, "") or self.options.conversation_id or "")
        return RunnerResult(
            backend=self.backend, output=_extract_response_text(resp), usage=usage,
            session_id=conv_id, sandbox_status=sandbox, stop_reason=str(getattr(resp, K_STOP_REASON, "") or ""),
        )


class AgyCliRunner:
    """Runner CLI para ``agy -p`` en modo ``text``, ``json`` y ``stream-json`` multi-turno."""

    backend = BACKEND_AGY_CLI

    def __init__(self, options: Optional[RunnerOptions] = None) -> None:
        self.options = options or RunnerOptions()

    def build_command(self, prompt: str) -> List[str]:
        opts = self.options
        exe = opts.executable or shutil.which("agy") or "agy"
        fmt = FMT_STREAM_JSON if opts.input_format == FMT_STREAM_JSON else opts.output_format
        cmd = [exe, "-p", prompt, K_OUTPUT_FMT, fmt]
        if opts.input_format:
            cmd.extend([K_INPUT_FMT, opts.input_format])
        if opts.json_schema:
            cmd.extend([K_JSON_SCHEMA, opts.json_schema])
        if effort := validate_effort(opts.effort):
            cmd.extend([K_EFFORT, effort])
        if opts.sandbox:
            cmd.append("--sandbox")
        if opts.print_timeout_s is not None:
            cmd.extend(["--print-timeout", str(int(opts.print_timeout_s))])
        return cmd

    def run_turn(self, prompt: str) -> RunnerResult:
        opts = self.options
        stdin_text = (json.dumps({"type": "user", "prompt": prompt}) + "\n") if opts.input_format == FMT_STREAM_JSON else None
        rc, out, err = _run_subprocess(self.build_command(prompt), Path(opts.repo_root).resolve(), opts.timeout_s, stdin_text)
        if FMT_STREAM_JSON in (opts.input_format, opts.output_format):
            return parse_agy_stream_json(out, returncode=rc, stderr=err)
        if opts.output_format == FMT_JSON:
            return parse_agy_json(out, returncode=rc, stderr=err)
        return RunnerResult(backend=self.backend, output=out.strip(), returncode=rc, error=err.strip())


class ClaudeCliRunner:
    """Runner CLI para ``claude -p --output-format json`` (lee ``earlier_results`` v2.1.352+)."""

    backend = BACKEND_CLAUDE_CLI

    def __init__(self, options: Optional[RunnerOptions] = None) -> None:
        self.options = options or RunnerOptions()

    def build_command(self, prompt: str) -> List[str]:
        opts = self.options
        exe = opts.executable or shutil.which("claude") or "claude"
        cmd = [exe, "-p", prompt, K_OUTPUT_FMT, FMT_JSON]
        if opts.json_schema:
            cmd.extend([K_JSON_SCHEMA, opts.json_schema])
        if effort := validate_effort(opts.effort):
            cmd.extend([K_EFFORT, effort])
        return cmd

    def run_turn(self, prompt: str) -> RunnerResult:
        rc, out, err = _run_subprocess(self.build_command(prompt), Path(self.options.repo_root).resolve(), self.options.timeout_s)
        return parse_claude_json(out, returncode=rc, stderr=err)


def select_runner(mode: str = MODE_CLI, options: Optional[RunnerOptions] = None) -> AgentRunner:
    """Selecciona runner; en ``auto`` exige SDK disponible y backend permitido por AECB_BUDGET."""
    opts = options or RunnerOptions()
    chosen = (mode or MODE_CLI).strip().lower()
    if chosen not in VALID_MODES:
        raise ValueError(f"Modo runner inválido '{mode}'; válidos: {', '.join(VALID_MODES)}.")
    if chosen == MODE_AGY_SDK:
        return AgySdkRunner(opts)
    if chosen == MODE_AUTO:
        status = adapter.sdk_status(sdk=opts.sdk, start=opts.repo_root, environ=opts.environ)
        if status.available and opts.sdk_backend in status.supported_backends:
            return AgySdkRunner(opts)
    return ClaudeCliRunner(opts) if opts.cli_backend == BACKEND_CLAUDE_CLI else AgyCliRunner(opts)


def _is_workflow_decorator(dec: ast.expr) -> bool:
    target = dec.func if isinstance(dec, ast.Call) else dec
    return (isinstance(target, ast.Name) and target.id == "define") or (
        isinstance(target, ast.Attribute) and target.attr == "define"
    )


def _scan_workflow_body(node: ast.AST, issues: List[str], in_func: bool, in_workflow: bool) -> None:
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            wf = in_workflow or any(_is_workflow_decorator(d) for d in child.decorator_list)
            args = child.args
            if wf and not in_func and (args.posonlyargs or args.args or args.kwonlyargs or args.vararg or args.kwarg):
                issues.append(f"Línea {child.lineno}: @workflows.define '{child.name}' no admite parámetros.")
            _scan_workflow_body(child, issues, in_func=True, in_workflow=wf)
            continue
        if isinstance(child, ast.Call) and isinstance(child.func, ast.Name) and child.func.id == "print":
            issues.append(f"Línea {child.lineno}: llamada prohibida a print() en workflow.")
        elif isinstance(child, ast.Return) and not in_func:
            issues.append(f"Línea {child.lineno}: return de nivel superior fuera de función.")
        elif isinstance(child, (ast.Yield, ast.YieldFrom)) and in_workflow:
            issues.append(f"Línea {child.lineno}: yield/yield from prohibido dentro de workflow.")
        _scan_workflow_body(child, issues, in_func=in_func, in_workflow=in_workflow)


def validate_workflow_source(source: str) -> List[str]:
    """Valida por AST reglas de Dynamic Workflows (``beta.workflows``)."""
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [f"SyntaxError: {exc.msg} (línea {exc.lineno})."]
    issues: List[str] = []
    _scan_workflow_body(tree, issues, in_func=False, in_workflow=False)
    return issues


def run_periodic_trigger(
    name: str, interval_s: float, repo_root: Path, callback: Callable[[], Any],
    *, now: Optional[float] = None, metadata: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Ejecuta ``callback`` solo si transcurrió ``interval_s`` usando cursores idempotentes de bookmarks.py."""
    if interval_s <= 0:
        raise ValueError("interval_s debe ser > 0.")
    source = name if name.startswith(TRIGGER_PREFIX) else f"{TRIGGER_PREFIX}{name}"
    bookmarks.validate_source(source)
    current_ts = float(time.time() if now is None else now)
    entry = bookmarks.get_bookmark(repo_root, source)
    last_ts = entry.metadata.get(K_LAST_RUN_TS) if entry is not None else None
    if isinstance(last_ts, (int, float)) and not isinstance(last_ts, bool) and (current_ts - float(last_ts)) < interval_s:
        rem = interval_s - (current_ts - float(last_ts))
        return {"ran": False, "source": source, "cursor": entry.cursor if entry else "", "next_in_s": round(rem, 3)}
    cb_result = callback()
    meta = dict(metadata or {})
    meta[K_LAST_RUN_TS] = current_ts
    res = bookmarks.advance_bookmark(repo_root, source, str(int(current_ts)), metadata=meta, force=True)
    return {"ran": True, "source": source, "cursor": res.entry.cursor, "result": cb_result, "changed": res.changed}
