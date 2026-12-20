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
from datetime import datetime, timezone
import heapq
import json
from pathlib import Path
import subprocess
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_private  # noqa: E402
import agent_runner as ar  # noqa: E402
import agent_worktree_base as awb  # noqa: E402
from file_lock import file_lock, write_atomic  # noqa: E402
import hook_safety  # noqa: E402
from instinct_manager import redact_secrets  # noqa: E402
import skill_router  # noqa: E402

ENCODING = "utf-8"
LOCK_SUFFIX = ".lock"
DEFAULT_REL_PATH = Path(".agents") / "task_graph.json"
DEFAULT_TIMEOUT_S = 60.0
EVIDENCE_MAX_CHARS = 400
ARG_REPO = "--repo"
ARG_GRAPH = "--graph"

STATUS_PENDING = "pending"
STATUS_RUNNING = "running"
STATUS_DONE = "done"
STATUS_FAILED = "failed"
VALID_STATUSES = (STATUS_PENDING, STATUS_RUNNING, STATUS_DONE, STATUS_FAILED)

K_VERSION = "version"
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


class TaskGraphError(ValueError):
    """Error de esquema, ruta, ciclo o validación en task_graph.json."""


@dataclass(frozen=True)
class TaskNode:
    id: str
    feature_id: str = ""
    depends_on: Tuple[str, ...] = ()
    agent: str = ""
    worktree: str = ""
    verify_cmd: Tuple[str, ...] = ()
    status: str = STATUS_PENDING
    evidence: str = ""
    verified_at: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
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


@dataclass(frozen=True)
class TaskGraph:
    version: int = 1
    nodes: Tuple[TaskNode, ...] = ()

    def by_id(self) -> Dict[str, TaskNode]:
        return {node.id: node for node in self.nodes}

    def to_dict(self) -> Dict[str, Any]:
        return {
            K_VERSION: self.version,
            K_NODES: [node.to_dict() for node in self.nodes],
        }


@dataclass(frozen=True)
class NodeVerifyResult:
    node_id: str
    passed: bool
    returncode: int
    evidence: str
    verified_at: str
    routing: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _utc_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def _truncate_redacted(text: str, max_chars: int = EVIDENCE_MAX_CHARS) -> str:
    cleaned, _ = redact_secrets(text.strip())
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max(0, max_chars - 3)].rstrip() + "..."


def resolve_path(root: Path, override: Optional[Path] = None) -> Path:
    repo_root = root.resolve()
    raw = override if override is not None else DEFAULT_REL_PATH
    candidate = (raw if raw.is_absolute() else (repo_root / raw)).resolve()
    if not aecb_private.within(candidate, repo_root):
        raise TaskGraphError(f"Ruta de task_graph fuera del repositorio: '{candidate}'.")
    return candidate


def _str_tuple(raw: Any, field_name: str, node_id: str) -> Tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise TaskGraphError(f"'{field_name}' debe ser lista en nodo '{node_id}'.")
    items: List[str] = []
    for item in raw:
        text = str(item).strip() if isinstance(item, str) else ""
        if not text:
            raise TaskGraphError(f"Elemento inválido en '{field_name}' del nodo '{node_id}'.")
        items.append(text)
    return tuple(items)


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
    )


def load(path: Path) -> Optional[TaskGraph]:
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
    return TaskGraph(version=raw_ver, nodes=nodes)


def save(path: Path, graph: TaskGraph) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(graph.to_dict(), ensure_ascii=False, indent=2) + "\n"
    with file_lock(path.with_suffix(LOCK_SUFFIX)):
        write_atomic(path, payload)
    return path


def _build_dependencies(graph: TaskGraph) -> Tuple[Dict[str, int], Dict[str, List[str]]]:
    by_id = graph.by_id()
    in_degree: Dict[str, int] = {node.id: 0 for node in graph.nodes}
    children: Dict[str, List[str]] = {node.id: [] for node in graph.nodes}
    for node in graph.nodes:
        for dep in dict.fromkeys(node.depends_on):
            if dep == node.id:
                raise TaskGraphError(f"Autodependencia detectada en nodo '{node.id}'.")
            if dep not in by_id:
                raise TaskGraphError(f"Dependencia inexistente '{dep}' en nodo '{node.id}'.")
            in_degree[node.id] += 1
            children[dep].append(node.id)
    return in_degree, children


def topological_order(graph: TaskGraph) -> Tuple[str, ...]:
    in_degree, children = _build_dependencies(graph)
    heap: List[str] = [nid for nid, deg in in_degree.items() if deg == 0]
    heapq.heapify(heap)
    order: List[str] = []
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


def ready_nodes(graph: TaskGraph) -> Tuple[TaskNode, ...]:
    order = topological_order(graph)
    by_id = graph.by_id()
    ready: List[TaskNode] = []
    for nid in order:
        node = by_id[nid]
        if node.status != STATUS_PENDING:
            continue
        if all(by_id[dep].status == STATUS_DONE for dep in node.depends_on):
            ready.append(node)
    return tuple(ready)


def resolve_worktree_map(graph: TaskGraph, root: Path, use_git: bool = False) -> Dict[str, Path]:
    repo_root = root.resolve()
    layout = awb.find_layout(repo_root, use_git=use_git)
    resolved: Dict[str, Path] = {}
    for node in graph.nodes:
        if node.worktree:
            raw = Path(node.worktree)
            resolved[node.id] = (raw if raw.is_absolute() else (repo_root / raw)).resolve()
        elif layout is not None and node.agent in layout.worktrees:
            resolved[node.id] = layout.worktrees[node.agent].resolve()
        else:
            resolved[node.id] = repo_root
    return resolved


def _run_cmd(cmd: Sequence[str], cwd: Path, timeout_s: float) -> Tuple[bool, int, str]:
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


def run_node_with_runner(
    node: TaskNode,
    run_dir: Path,
    runner_mode: str = ar.MODE_CLI,
    *,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    sdk: Any = None,
) -> ar.RunnerResult:
    """Ejecuta un nodo de tarea mediante ``agent_runner.select_runner`` (cli|agy-sdk|auto)."""
    opts = ar.RunnerOptions(repo_root=run_dir, timeout_s=timeout_s, sdk=sdk)
    selected = ar.select_runner(runner_mode, opts)
    prompt = f"Ejecuta nodo '{node.id}' (feature={node.feature_id or node.id})."
    return selected.run_turn(prompt)


def _safe_route(task_text: str, root: Path) -> Optional[Dict[str, Any]]:
    try:
        return skill_router.route_task(task_text, repo_root=root).to_dict()
    except Exception:  # noqa: BLE001 - routing fail-open en grafo
        return None


def verify_node(path: Path, node_id: str, root: Path,
                timeout_s: float = DEFAULT_TIMEOUT_S, use_git: bool = False,
                runner: str = ar.MODE_CLI, sdk: Any = None) -> NodeVerifyResult:
    graph = load(path)
    if graph is None:
        raise TaskGraphError(f"No existe '{path}'.")
    topological_order(graph)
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

    if runner != ar.MODE_CLI:
        res = run_node_with_runner(target, run_dir, runner_mode=runner, timeout_s=timeout_s, sdk=sdk)
        if res.returncode != 0 and res.backend == ar.BACKEND_AGY_SDK:
            stamp = _utc_iso()
            ev = _truncate_redacted(res.error or res.output or f"runner exit={res.returncode}")
            new_nodes = tuple(
                replace(n, status=STATUS_FAILED, evidence=ev, verified_at=stamp) if n.id == node_id else n
                for n in graph.nodes
            )
            save(path, replace(graph, nodes=new_nodes))
            return NodeVerifyResult(node_id, False, res.returncode, ev, stamp, routing)

    passed, rc, evidence = _run_cmd(target.verify_cmd, run_dir, timeout_s)
    stamp = _utc_iso()
    new_status = STATUS_DONE if passed else STATUS_FAILED
    new_nodes = tuple(
        replace(n, status=new_status, evidence=evidence, verified_at=stamp) if n.id == node_id else n
        for n in graph.nodes
    )
    save(path, replace(graph, nodes=new_nodes))
    return NodeVerifyResult(node_id, passed, rc, evidence, stamp, routing)


def fan_in_summary(graph: TaskGraph) -> Dict[str, Any]:
    order = topological_order(graph)
    by_id = graph.by_id()
    counts = {status: 0 for status in VALID_STATUSES}
    blocked: List[str] = []
    for node in graph.nodes:
        counts[node.status] += 1
        if node.status == STATUS_PENDING and any(by_id[dep].status == STATUS_FAILED for dep in node.depends_on):
            blocked.append(node.id)
    total = len(graph.nodes)
    return {
        "total": total,
        **counts,
        "all_done": counts[STATUS_DONE] == total,
        "ready": [node.id for node in ready_nodes(graph)],
        "blocked": sorted(blocked),
        "order": list(order),
    }


def _emit(payload: Any, as_json: bool, text: str) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(text)


def _require_graph(root: Path, graph_arg: Optional[str]) -> Tuple[Path, TaskGraph]:
    path = resolve_path(root, Path(graph_arg) if graph_arg else None)
    loaded = load(path)
    if loaded is None:
        raise TaskGraphError(f"No existe '{path}'.")
    return path, loaded


def _dispatch(args: argparse.Namespace) -> Tuple[int, Any, str]:
    root = Path(args.repo)
    path, loaded = _require_graph(root, args.graph)
    cmd = args.subcommand
    if cmd == "validate":
        order = topological_order(loaded)
        return 0, {"valid": True, "nodes": len(order), "order": list(order)}, f"[task-graph] OK ({len(order)} nodos)"
    if cmd == "order":
        order = topological_order(loaded)
        return 0, {"order": list(order)}, " -> ".join(order)
    if cmd == "ready":
        nodes = ready_nodes(loaded)
        wt = resolve_worktree_map(loaded, root)
        items = [{"id": n.id, "agent": n.agent, "worktree": str(wt[n.id])} for n in nodes]
        return 0, {"ready": items}, ", ".join(n.id for n in nodes) or "(sin nodos listos)"
    if cmd == "verify":
        res = verify_node(path, args.id, root, runner=getattr(args, "runner", ar.MODE_CLI))
        return (0 if res.passed else 1), res.to_dict(), f"[task-graph] {res.node_id}: {'DONE' if res.passed else 'FAILED'}"
    summary = fan_in_summary(loaded)
    return 0, summary, f"[task-graph] done={summary[STATUS_DONE]}/{summary['total']} ready={len(summary['ready'])}"


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Gestor declarativo de DAG de tareas (RF-13).")
    sub = parser.add_subparsers(dest="subcommand", required=True)
    for name in ("validate", "order", "ready", "status"):
        p = sub.add_parser(name)
        p.add_argument(ARG_REPO, default=".")
        p.add_argument(ARG_GRAPH, default=None)
        p.add_argument("--json", action="store_true")
    p_verify = sub.add_parser("verify")
    p_verify.add_argument(ARG_REPO, default=".")
    p_verify.add_argument(ARG_GRAPH, default=None)
    p_verify.add_argument("--id", required=True)
    p_verify.add_argument("--runner", choices=ar.VALID_MODES, default=ar.MODE_CLI)
    p_verify.add_argument("--json", action="store_true")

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
