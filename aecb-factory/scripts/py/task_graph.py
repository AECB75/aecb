#!/usr/bin/env python3
"""
Motor declarativo de grafo de tareas DAG multi-agente (task_graph.py, Bloque D: RF-13, CA-08).

Valida aciclicidad sobre ``.agents/task_graph.json``, resuelve orden topológico y
nodos listos para fan-out en paralelo sobre worktrees aislados de ``agent_worktree``,
verifica nodos (fan-in) con redacción de secretos y genera resumen de estado.

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, replace
from datetime import datetime, UTC
import heapq
import json
from pathlib import Path
import subprocess
import sys
from typing import Any
from collections.abc import Mapping, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
import factory_core_bridge as _fcb  # noqa: E402

_fcb.ensure_core_on_path()

import aecb_private  # noqa: E402
import agent_runner as ar  # noqa: E402
import agent_worktree_base as awb  # noqa: E402
from file_lock import file_lock, write_atomic  # noqa: E402
import hook_safety  # noqa: E402
from instinct_manager import redact_secrets  # noqa: E402
import skill_router  # noqa: E402
import workflow_patterns as wp  # noqa: E402

ENCODING = "utf-8"
LOCK_SUFFIX = ".lock"
DEFAULT_REL_PATH = Path(".agents") / "task_graph.json"
DEFAULT_TIMEOUT_S = 60.0
EVIDENCE_MAX_CHARS = 400
ARG_REPO = "--repo"
ARG_GRAPH = "--graph"
ARG_JSON = "--json"

STATUS_PENDING = "pending"
STATUS_RUNNING = "running"
STATUS_DONE = "done"
STATUS_FAILED = "failed"
VALID_STATUSES = (STATUS_PENDING, STATUS_RUNNING, STATUS_DONE, STATUS_FAILED)

K_VERSION = "version"
K_PATTERN = "pattern"
K_TOKEN_BUDGET = "token_budget"
K_NODES = "nodes"
K_ID = "id"
K_FEATURE_ID = "feature_id"
K_DEPENDS = "depends_on"
K_AGENT = "agent"
K_WORKTREE = "worktree"
K_VERIFY_CMD = "verify_cmd"
K_STATUS = "status"
K_EVIDENCE = "evidence"
K_VERIFIED_AT = "verified_at"
K_ESTIMATED_TOKENS = "estimated_tokens"
K_TOKENS_USED = "tokens_used"


class TaskGraphError(ValueError):
    """Error de esquema, ruta, ciclo o validación en task_graph.json."""


class TokenBudgetExceededError(TaskGraphError):
    """Se superó ``token_budget`` antes o después de ejecutar un nodo."""

    def __init__(self, message: str, tokens_used: int = 0) -> None:
        super().__init__(message)
        self.tokens_used = tokens_used


@dataclass(frozen=True)
class TaskNode:
    id: str
    feature_id: str = ""
    depends_on: tuple[str, ...] = ()
    agent: str = ""
    worktree: str = ""
    verify_cmd: tuple[str, ...] = ()
    status: str = STATUS_PENDING
    evidence: str = ""
    verified_at: str = ""
    estimated_tokens: int = 0
    tokens_used: int = 0

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            K_ID: self.id,
            K_FEATURE_ID: self.feature_id,
            K_DEPENDS: list(self.depends_on),
            K_AGENT: self.agent,
            K_WORKTREE: self.worktree,
            K_VERIFY_CMD: list(self.verify_cmd),
            K_STATUS: self.status,
            K_EVIDENCE: self.evidence,
            K_VERIFIED_AT: self.verified_at,
        }
        if self.estimated_tokens > 0:
            payload[K_ESTIMATED_TOKENS] = self.estimated_tokens
        if self.tokens_used > 0:
            payload[K_TOKENS_USED] = self.tokens_used
        return payload


@dataclass(frozen=True)
class TaskGraph:
    version: int = 1
    nodes: tuple[TaskNode, ...] = ()
    pattern: str = ""
    token_budget: int | None = None

    def by_id(self) -> dict[str, TaskNode]:
        return {node.id: node for node in self.nodes}

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {K_VERSION: self.version}
        if self.pattern:
            payload[K_PATTERN] = self.pattern
        if self.token_budget is not None:
            payload[K_TOKEN_BUDGET] = self.token_budget
        payload[K_NODES] = [node.to_dict() for node in self.nodes]
        return payload


@dataclass(frozen=True)
class NodeVerifyResult:
    node_id: str
    passed: bool
    returncode: int
    evidence: str
    verified_at: str
    routing: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _utc_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def _truncate_redacted(text: str, max_chars: int = EVIDENCE_MAX_CHARS) -> str:
    cleaned, _ = redact_secrets(text.strip())
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max(0, max_chars - 3)].rstrip() + "..."


def resolve_path(root: Path, override: Path | None = None) -> Path:
    repo_root = root.resolve()
    raw = override if override is not None else DEFAULT_REL_PATH
    candidate = (raw if raw.is_absolute() else (repo_root / raw)).resolve()
    if not aecb_private.within(candidate, repo_root):
        raise TaskGraphError(f"Ruta de task_graph fuera del repositorio: '{candidate}'.")
    return candidate


def _str_tuple(raw: Any, field_name: str, node_id: str) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise TaskGraphError(f"'{field_name}' debe ser lista en nodo '{node_id}'.")
    items: list[str] = []
    for item in raw:
        text = str(item).strip() if isinstance(item, str) else ""
        if not text:
            raise TaskGraphError(f"Elemento inválido en '{field_name}' del nodo '{node_id}'.")
        items.append(text)
    return tuple(items)


def _parse_nonneg_int(raw: Any, field_name: str, context: str) -> int:
    if raw is None:
        return 0
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
        raise TaskGraphError(f"'{field_name}' debe ser entero >= 0 en {context}.")
    return raw


def _parse_token_budget(raw: Any) -> int | None:
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
        raise TaskGraphError(f"'{K_TOKEN_BUDGET}' debe ser un entero positivo (recibido: {raw!r}).")
    return raw


def _parse_pattern(raw: Any) -> str:
    if raw is None or str(raw).strip() == "":
        return ""
    try:
        return wp.normalize_pattern_name(str(raw))
    except ValueError as exc:
        raise TaskGraphError(str(exc)) from exc


def _parse_node(entry: Any, seen: set) -> TaskNode:
    if not isinstance(entry, dict):
        raise TaskGraphError("Cada entrada de 'nodes' debe ser un objeto JSON.")
    raw_id = entry.get(K_ID)
    node_id = raw_id.strip() if isinstance(raw_id, str) else ""
    if not node_id or node_id in seen:
        raise TaskGraphError(f"ID de nodo vacío o duplicado: '{raw_id}'.")
    seen.add(node_id)
    status = str(entry.get(K_STATUS) or STATUS_PENDING).strip()
    if status not in VALID_STATUSES:
        raise TaskGraphError(f"Estado inválido '{status}' en nodo '{node_id}'.")
    ctx = f"nodo '{node_id}'"
    return TaskNode(
        id=node_id,
        feature_id=str(entry.get(K_FEATURE_ID) or "").strip(),
        depends_on=_str_tuple(entry.get(K_DEPENDS), K_DEPENDS, node_id),
        agent=str(entry.get(K_AGENT) or "").strip().lower(),
        worktree=str(entry.get(K_WORKTREE) or "").strip(),
        verify_cmd=_str_tuple(entry.get(K_VERIFY_CMD), K_VERIFY_CMD, node_id),
        status=status,
        evidence=str(entry.get(K_EVIDENCE) or ""),
        verified_at=str(entry.get(K_VERIFIED_AT) or ""),
        estimated_tokens=_parse_nonneg_int(entry.get(K_ESTIMATED_TOKENS), K_ESTIMATED_TOKENS, ctx),
        tokens_used=_parse_nonneg_int(entry.get(K_TOKENS_USED), K_TOKENS_USED, ctx),
    )


def load(path: Path) -> TaskGraph | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding=ENCODING))
    except (OSError, ValueError) as exc:
        raise TaskGraphError(f"No se pudo leer '{path}': {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get(K_NODES), list):
        raise TaskGraphError(f"'{path}' debe contener un objeto JSON con lista '{K_NODES}'.")
    raw_ver = data.get(K_VERSION, 1)
    if not isinstance(raw_ver, int) or raw_ver < 1:
        raise TaskGraphError(f"'{K_VERSION}' inválido en '{path}'.")
    seen: set = set()
    nodes = tuple(_parse_node(entry, seen) for entry in data[K_NODES])
    return TaskGraph(
        version=raw_ver,
        nodes=nodes,
        pattern=_parse_pattern(data.get(K_PATTERN)),
        token_budget=_parse_token_budget(data.get(K_TOKEN_BUDGET)),
    )


def save(path: Path, graph: TaskGraph) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(graph.to_dict(), ensure_ascii=False, indent=2) + "\n"
    with file_lock(path.with_suffix(LOCK_SUFFIX)):
        write_atomic(path, payload)
    return path


def _build_dependencies(graph: TaskGraph) -> tuple[dict[str, int], dict[str, list[str]]]:
    by_id = graph.by_id()
    in_degree: dict[str, int] = {node.id: 0 for node in graph.nodes}
    children: dict[str, list[str]] = {node.id: [] for node in graph.nodes}
    for node in graph.nodes:
        for dep in dict.fromkeys(node.depends_on):
            if dep == node.id:
                raise TaskGraphError(f"Autodependencia detectada en nodo '{node.id}'.")
            if dep not in by_id:
                raise TaskGraphError(f"Dependencia inexistente '{dep}' en nodo '{node.id}'.")
            in_degree[node.id] += 1
            children[dep].append(node.id)
    return in_degree, children


def topological_order(graph: TaskGraph) -> tuple[str, ...]:
    in_degree, children = _build_dependencies(graph)
    heap: list[str] = [nid for nid, deg in in_degree.items() if deg == 0]
    heapq.heapify(heap)
    order: list[str] = []
    while heap:
        current = heapq.heappop(heap)
        order.append(current)
        for child in children[current]:
            in_degree[child] -= 1
            if in_degree[child] == 0:
                heapq.heappush(heap, child)

    if len(order) != len(graph.nodes):
        ordered_set = set(order)
        cyclic = sorted(node.id for node in graph.nodes if node.id not in ordered_set)
        raise TaskGraphError(f"Ciclo detectado en task_graph.json: {', '.join(cyclic)}.")
    return tuple(order)


def ready_nodes(graph: TaskGraph) -> tuple[TaskNode, ...]:
    order = topological_order(graph)
    by_id = graph.by_id()
    ready: list[TaskNode] = []
    for nid in order:
        node = by_id[nid]
        if node.status != STATUS_PENDING:
            continue
        if all(by_id[dep].status == STATUS_DONE for dep in node.depends_on):
            ready.append(node)
    return tuple(ready)


def resolve_worktree_map(graph: TaskGraph, root: Path, use_git: bool = False) -> dict[str, Path]:
    repo_root = root.resolve()
    layout = awb.find_layout(repo_root, use_git=use_git)
    resolved: dict[str, Path] = {}
    for node in graph.nodes:
        if node.worktree:
            raw = Path(node.worktree)
            resolved[node.id] = (raw if raw.is_absolute() else (repo_root / raw)).resolve()
        elif layout is not None and node.agent in layout.worktrees:
            resolved[node.id] = layout.worktrees[node.agent].resolve()
        else:
            resolved[node.id] = repo_root
    return resolved


def _run_cmd(cmd: Sequence[str], cwd: Path, timeout_s: float) -> tuple[bool, int, str]:
    try:
        proc = subprocess.run(
            list(cmd), cwd=str(cwd), capture_output=True, text=True,
            encoding=ENCODING, errors="replace", timeout=timeout_s, check=False,
        )
        raw = "\n".join(part for part in (proc.stdout, proc.stderr) if part).strip()
        return proc.returncode == 0, proc.returncode, _truncate_redacted(raw or f"exit={proc.returncode}")
    except subprocess.TimeoutExpired:
        return False, 124, f"Timeout tras {timeout_s:.0f}s"
    except OSError as exc:
        return False, 127, _truncate_redacted(str(exc))


def _int_value(raw: Any) -> int:
    return raw if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0 else 0


def extract_tokens(usage: Mapping[str, Any] | None) -> int:
    """Extrae tokens consumidos de respuestas SDK (``last_turn_usage``) o CLI planas."""
    if not isinstance(usage, Mapping):
        return 0
    nested = usage.get("last_turn_usage")
    source: Mapping[str, Any] = nested if isinstance(nested, Mapping) else usage
    total = _int_value(source.get("total_tokens"))
    if total > 0:
        return total
    in_tok = _int_value(source.get("input_tokens")) or _int_value(source.get("prompt_tokens"))
    out_tok = _int_value(source.get("output_tokens")) or _int_value(source.get("completion_tokens"))
    return in_tok + out_tok


def token_budget_status(graph: TaskGraph) -> dict[str, Any]:
    """Resumen del presupuesto de tokens estimado y consumido del grafo."""
    estimated = sum(n.estimated_tokens for n in graph.nodes)
    used = sum(n.tokens_used for n in graph.nodes)
    budget = graph.token_budget
    est_exceeded = budget is not None and estimated > budget
    used_exceeded = budget is not None and used > budget
    return {
        "budget": budget,
        "estimated": estimated,
        "used": used,
        "remaining": None if budget is None else max(0, budget - used),
        "estimated_exceeded": est_exceeded,
        "used_exceeded": used_exceeded,
        "within_budget": not (est_exceeded or used_exceeded),
    }


def check_token_budget(graph: TaskGraph) -> dict[str, Any]:
    """Valida ``token_budget`` si está definido; inocuo para grafos heredados."""
    info = token_budget_status(graph)
    if not info["within_budget"]:
        raise TokenBudgetExceededError(
            f"Presupuesto de tokens excedido (estimated={info['estimated']}, "
            f"used={info['used']}, budget={info['budget']}).",
            tokens_used=info["used"],
        )
    return info


def run_node_with_runner(
    node: TaskNode,
    run_dir: Path,
    runner_mode: str = ar.MODE_CLI,
    *,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    sdk: Any = None,
    token_budget: int | None = None,
    tokens_used: int = 0,
) -> ar.RunnerResult:
    """Ejecuta un nodo mediante ``agent_runner.select_runner`` acotando ``token_budget``."""
    if token_budget is not None:
        projected = tokens_used + node.estimated_tokens
        if tokens_used > token_budget or projected > token_budget:
            raise TokenBudgetExceededError(
                f"Presupuesto de tokens agotado antes de '{node.id}' ({projected}/{token_budget}).",
                tokens_used=tokens_used,
            )
    opts = ar.RunnerOptions(repo_root=run_dir, timeout_s=timeout_s, sdk=sdk)
    selected = ar.select_runner(runner_mode, opts)
    prompt = f"Ejecuta nodo '{node.id}' (feature={node.feature_id or node.id})."
    res = selected.run_turn(prompt)
    spent = extract_tokens(res.usage)
    if token_budget is not None and (tokens_used + spent) > token_budget:
        raise TokenBudgetExceededError(
            f"Presupuesto de tokens excedido tras '{node.id}' ({tokens_used + spent}/{token_budget}).",
            tokens_used=spent,
        )
    return res


def _safe_route(task_text: str, root: Path) -> dict[str, Any] | None:
    try:
        return skill_router.route_task(task_text, repo_root=root).to_dict()
    except Exception:  # noqa: BLE001 - routing fail-open en grafo
        return None


def _record_node_result(
    path: Path,
    graph: TaskGraph,
    node_id: str,
    status: str,
    evidence: str,
    tokens_used: int | None = None,
) -> str:
    stamp = _utc_iso()
    new_nodes = []
    for node in graph.nodes:
        if node.id != node_id:
            new_nodes.append(node)
            continue
        used_val = node.tokens_used if tokens_used is None else tokens_used
        new_nodes.append(replace(node, status=status, evidence=evidence, verified_at=stamp, tokens_used=used_val))
    save(path, replace(graph, nodes=tuple(new_nodes)))
    return stamp


def _run_verify_runner(
    path: Path,
    graph: TaskGraph,
    target: TaskNode,
    run_dir: Path,
    runner: str,
    timeout_s: float,
    sdk: Any,
) -> tuple[tuple[int, str, str] | None, int | None]:
    used_other = sum(n.tokens_used for n in graph.nodes if n.id != target.id)
    try:
        res = run_node_with_runner(
            target, run_dir, runner_mode=runner, timeout_s=timeout_s, sdk=sdk,
            token_budget=graph.token_budget, tokens_used=used_other,
        )
    except TokenBudgetExceededError as exc:
        if exc.tokens_used <= 0:
            raise
        ev = _truncate_redacted(str(exc))
        stamp = _record_node_result(path, graph, target.id, STATUS_FAILED, ev, tokens_used=exc.tokens_used)
        return (1, ev, stamp), exc.tokens_used
    spent = extract_tokens(res.usage)
    if res.returncode != 0 and res.backend == ar.BACKEND_AGY_SDK:
        ev = _truncate_redacted(res.error or res.output or f"runner exit={res.returncode}")
        stamp = _record_node_result(path, graph, target.id, STATUS_FAILED, ev, tokens_used=spent or None)
        return (res.returncode, ev, stamp), spent or None
    return None, (spent if spent > 0 else None)


def verify_node(path: Path, node_id: str, root: Path,
                timeout_s: float = DEFAULT_TIMEOUT_S, use_git: bool = False,
                runner: str = ar.MODE_CLI, sdk: Any = None) -> NodeVerifyResult:
    graph = load(path)
    if graph is None:
        raise TaskGraphError(f"No existe '{path}'.")
    topological_order(graph)
    check_token_budget(graph)
    by_id = graph.by_id()
    target = by_id.get(node_id)
    if target is None:
        raise TaskGraphError(f"Nodo inexistente: '{node_id}'.")
    incomplete = [dep for dep in target.depends_on if by_id[dep].status != STATUS_DONE]
    if incomplete:
        raise TaskGraphError(f"Dependencias incompletas para '{node_id}': {', '.join(incomplete)}.")
    if not target.verify_cmd:
        raise TaskGraphError(f"El nodo '{node_id}' no declara verify_cmd.")
    rejected = hook_safety.deny_reason(" ".join(target.verify_cmd))
    if rejected:
        raise TaskGraphError(f"Comando de verificación bloqueado: {rejected}")

    wt_map = resolve_worktree_map(graph, root, use_git=use_git)
    run_dir = wt_map.get(node_id, root.resolve())
    if not run_dir.is_dir():
        run_dir = root.resolve()
    routing = _safe_route(f"{target.id} {target.feature_id}", root)

    recorded_tokens: int | None = None
    if runner != ar.MODE_CLI:
        early, recorded_tokens = _run_verify_runner(path, graph, target, run_dir, runner, timeout_s, sdk)
        if early is not None:
            rc_err, ev_err, stamp_err = early
            return NodeVerifyResult(node_id, False, rc_err, ev_err, stamp_err, routing)

    passed, rc, evidence = _run_cmd(target.verify_cmd, run_dir, timeout_s)
    new_status = STATUS_DONE if passed else STATUS_FAILED
    stamp = _record_node_result(path, graph, node_id, new_status, evidence, tokens_used=recorded_tokens)
    return NodeVerifyResult(node_id, passed, rc, evidence, stamp, routing)


def fan_in_summary(graph: TaskGraph) -> dict[str, Any]:
    order = topological_order(graph)
    by_id = graph.by_id()
    counts = {status: 0 for status in VALID_STATUSES}
    blocked: list[str] = []
    for node in graph.nodes:
        counts[node.status] += 1
        if node.status == STATUS_PENDING and any(by_id[dep].status == STATUS_FAILED for dep in node.depends_on):
            blocked.append(node.id)
    total = len(graph.nodes)
    summary: dict[str, Any] = {
        "total": total,
        **counts,
        "all_done": counts[STATUS_DONE] == total,
        "ready": [node.id for node in ready_nodes(graph)],
        "blocked": sorted(blocked),
        "order": list(order),
        K_TOKEN_BUDGET: token_budget_status(graph),
    }
    if graph.pattern:
        summary[K_PATTERN] = graph.pattern
    return summary


def _emit(payload: Any, as_json: bool, text: str) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(text)


def _require_graph(root: Path, graph_arg: str | None) -> tuple[Path, TaskGraph]:
    path = resolve_path(root, Path(graph_arg) if graph_arg else None)
    loaded = load(path)
    if loaded is None:
        raise TaskGraphError(f"No existe '{path}'.")
    return path, loaded


def _dispatch_plan(args: argparse.Namespace) -> tuple[int, Any, str]:
    root = Path(args.repo)
    try:
        raw = wp.build_pattern_graph(
            args.pattern,
            feature_id=args.feature,
            count=args.count,
            max_iters=args.max_iters,
            token_budget=args.token_budget,
        )
    except ValueError as exc:
        raise TaskGraphError(str(exc)) from exc
    source = wp.build_workflow_source(raw[K_PATTERN], feature_id=args.feature)
    wf_issues = wp.validate_pattern_workflow(raw[K_PATTERN], raw, source=source)
    if wf_issues:
        raise TaskGraphError("; ".join(wf_issues))
    out_path = ""
    if args.out:
        dest = resolve_path(root, Path(args.out))
        dest.parent.mkdir(parents=True, exist_ok=True)
        with file_lock(dest.with_suffix(LOCK_SUFFIX)):
            write_atomic(dest, json.dumps(raw, ensure_ascii=False, indent=2) + "\n")
        out_path = str(dest)
    payload: dict[str, Any] = {
        K_PATTERN: raw[K_PATTERN],
        K_TOKEN_BUDGET: raw[K_TOKEN_BUDGET],
        K_NODES: raw[K_NODES],
        "workflow_issues": wf_issues,
        "output_path": out_path,
    }
    return 0, payload, f"[task-graph] plan {raw[K_PATTERN]} ({len(raw[K_NODES])} nodos, budget={raw[K_TOKEN_BUDGET]})"


def _dispatch(args: argparse.Namespace) -> tuple[int, Any, str]:
    cmd = args.subcommand
    if cmd == "plan":
        return _dispatch_plan(args)
    root = Path(args.repo)
    path, loaded = _require_graph(root, args.graph)
    if cmd == "validate":
        order = topological_order(loaded)
        budget = check_token_budget(loaded)
        payload: dict[str, Any] = {"valid": True, K_NODES: len(order), "order": list(order), K_TOKEN_BUDGET: budget}
        if loaded.pattern:
            payload[K_PATTERN] = loaded.pattern
        return 0, payload, f"[task-graph] OK ({len(order)} nodos)"
    if cmd == "order":
        order = topological_order(loaded)
        return 0, {"order": list(order)}, " -> ".join(order)
    if cmd == "ready":
        nodes = ready_nodes(loaded)
        wt = resolve_worktree_map(loaded, root)
        items = [{K_ID: n.id, K_AGENT: n.agent, K_WORKTREE: str(wt[n.id])} for n in nodes]
        return 0, {"ready": items}, ", ".join(n.id for n in nodes) or "(sin nodos listos)"
    if cmd == "verify":
        res = verify_node(path, args.id, root, runner=getattr(args, "runner", ar.MODE_CLI))
        return (0 if res.passed else 1), res.to_dict(), f"[task-graph] {res.node_id}: {'DONE' if res.passed else 'FAILED'}"
    summary = fan_in_summary(loaded)
    return 0, summary, f"[task-graph] done={summary[STATUS_DONE]}/{summary['total']} ready={len(summary['ready'])}"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gestor declarativo de DAG de tareas (RF-13).")
    sub = parser.add_subparsers(dest="subcommand", required=True)
    for name in ("validate", "order", "ready", "status"):
        p = sub.add_parser(name)
        p.add_argument(ARG_REPO, default=".")
        p.add_argument(ARG_GRAPH, default=None)
        p.add_argument(ARG_JSON, action="store_true")
    p_verify = sub.add_parser("verify")
    p_verify.add_argument(ARG_REPO, default=".")
    p_verify.add_argument(ARG_GRAPH, default=None)
    p_verify.add_argument("--id", required=True)
    p_verify.add_argument("--runner", choices=ar.VALID_MODES, default=ar.MODE_CLI)
    p_verify.add_argument(ARG_JSON, action="store_true")
    p_plan = sub.add_parser("plan")
    p_plan.add_argument(ARG_REPO, default=".")
    p_plan.add_argument("--pattern", required=True)
    p_plan.add_argument("--feature", default="")
    p_plan.add_argument("--count", type=int, default=3)
    p_plan.add_argument("--max-iters", type=int, default=3)
    p_plan.add_argument("--token-budget", type=int, default=None)
    p_plan.add_argument("--out", default=None)
    p_plan.add_argument(ARG_JSON, action="store_true")

    args = parser.parse_args(argv)
    try:
        code, payload, msg = _dispatch(args)
    except TaskGraphError as exc:
        _emit({"valid": False, "error": str(exc)}, args.json, f"[task-graph] ERROR: {exc}")
        return 1
    _emit(payload, args.json, msg)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
