#!/usr/bin/env python3
"""
Catálogo y generador de 6 patrones de Dynamic Workflows (workflow_patterns.py, Issue #258).

Patrones: classify-and-act, fan-out-and-synthesize, adversarial-verification,
generate-and-filter, tournament y loop-until-done.
Python 3.12+ stdlib pura. Se espeja en aecb-cc/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

from dataclasses import dataclass
import heapq
from pathlib import Path
import sys
from typing import Any
from collections.abc import Mapping, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
import factory_core_bridge as _fcb  # noqa: E402

_fcb.ensure_core_on_path()

import agent_runner as ar  # noqa: E402

PATTERN_CLASSIFY_AND_ACT, PATTERN_FAN_OUT_AND_SYNTHESIZE = "classify-and-act", "fan-out-and-synthesize"
PATTERN_ADVERSARIAL_VERIFICATION, PATTERN_GENERATE_AND_FILTER = "adversarial-verification", "generate-and-filter"
PATTERN_TOURNAMENT, PATTERN_LOOP_UNTIL_DONE = "tournament", "loop-until-done"
VALID_PATTERNS: tuple[str, ...] = (
    PATTERN_CLASSIFY_AND_ACT, PATTERN_FAN_OUT_AND_SYNTHESIZE, PATTERN_ADVERSARIAL_VERIFICATION,
    PATTERN_GENERATE_AND_FILTER, PATTERN_TOURNAMENT, PATTERN_LOOP_UNTIL_DONE,
)
K_VERSION, K_PATTERN, K_TOKEN_BUDGET, K_NODES = "version", "pattern", "token_budget", "nodes"
K_ID, K_FEATURE_ID, K_DEPENDS, K_AGENT = "id", "feature_id", "depends_on", "agent"
K_WORKTREE, K_VERIFY_CMD, K_STATUS = "worktree", "verify_cmd", "status"
K_EVIDENCE, K_VERIFIED_AT = "evidence", "verified_at"
K_ESTIMATED, K_USED = "estimated_tokens", "tokens_used"
STATUS_PENDING = "pending"
ROLE_PLANNER, ROLE_WORKER, ROLE_REVIEWER, ROLE_SYNTHESIZER = "planner", "worker", "reviewer", "synthesizer"
MAX_LOOP_ITERS, MIN_BRANCHES = 10, 2


@dataclass(frozen=True)
class WorkflowPatternSpec:
    """Especificación declarativa de un patrón reutilizable de Dynamic Workflow."""
    name: str
    summary: str
    default_budget: int
    min_nodes: int
    default_roles: tuple[str, ...]
    when_to_use: str
    max_iterations: int = 1


_PWS = (ROLE_PLANNER, ROLE_WORKER, ROLE_SYNTHESIZER)
_WRS = (ROLE_WORKER, ROLE_REVIEWER, ROLE_SYNTHESIZER)
PATTERN_SPECS: dict[str, WorkflowPatternSpec] = {
    PATTERN_CLASSIFY_AND_ACT: WorkflowPatternSpec(
        PATTERN_CLASSIFY_AND_ACT, "Clasifica y enruta a ramas especializadas antes de consolidar.",
        4000, 3, _PWS, "Tareas heterogéneas que exigen triage antes de actuar."),
    PATTERN_FAN_OUT_AND_SYNTHESIZE: WorkflowPatternSpec(
        PATTERN_FAN_OUT_AND_SYNTHESIZE, "Divide en sub-tareas paralelas y sintetiza un resultado.",
        8000, 3, _PWS, "Auditorías, análisis multi-módulo o refactors particionables."),
    PATTERN_ADVERSARIAL_VERIFICATION: WorkflowPatternSpec(
        PATTERN_ADVERSARIAL_VERIFICATION, "Implementa, audita de forma adversarial y adjudica el gate.",
        6000, 3, _WRS, "Cambios críticos de seguridad, arquitectura o contratos."),
    PATTERN_GENERATE_AND_FILTER: WorkflowPatternSpec(
        PATTERN_GENERATE_AND_FILTER, "Genera candidatos, filtra con gates y selecciona.",
        6000, 3, _WRS, "Alternativas donde tests o linters descartan inválidos."),
    PATTERN_TOURNAMENT: WorkflowPatternSpec(
        PATTERN_TOURNAMENT, "Enfrenta candidatos por parejas hasta coronar un campeón.",
        10000, 3, _WRS, "Decisiones de diseño con rúbrica comparativa clara."),
    PATTERN_LOOP_UNTIL_DONE: WorkflowPatternSpec(
        PATTERN_LOOP_UNTIL_DONE, "Itera generar-verificar en DAG acotado por max_iters.",
        8000, 3, _WRS, "Convergencia a verde con límite de reintentos y tokens.", max_iterations=3),
}


def list_patterns() -> tuple[WorkflowPatternSpec, ...]:
    """Devuelve las 6 especificaciones en orden canónico."""
    return tuple(PATTERN_SPECS[name] for name in VALID_PATTERNS)


def normalize_pattern_name(name: str) -> str:
    """Normaliza alias con espacios o guiones bajos al identificador canónico."""
    cleaned = (name or "").strip().lower().replace(" ", "-").replace("_", "-")
    if cleaned not in PATTERN_SPECS:
        raise ValueError(f"Patrón desconocido '{name}'; válidos: {', '.join(VALID_PATTERNS)}.")
    return cleaned


def _node(node_id: str, feature_id: str, deps: Sequence[str], agent: str, cmd: tuple[str, ...]) -> dict[str, Any]:
    return {
        K_ID: node_id, K_FEATURE_ID: feature_id, K_DEPENDS: list(deps), K_AGENT: agent,
        K_WORKTREE: "", K_VERIFY_CMD: list(cmd), K_STATUS: STATUS_PENDING,
        K_EVIDENCE: "", K_VERIFIED_AT: "", K_ESTIMATED: 0, K_USED: 0,
    }


def _fan_nodes(fid: str, root_id: str, prefix: str, end_id: str, branches: int, cmd: tuple[str, ...]) -> list[dict[str, Any]]:
    workers = [f"{prefix}-{i}" for i in range(1, branches + 1)]
    return [_node(root_id, fid, (), ROLE_PLANNER, cmd)] + [
        _node(wid, fid, (root_id,), ROLE_WORKER, cmd) for wid in workers
    ] + [_node(end_id, fid, workers, ROLE_SYNTHESIZER, cmd)]


def _tournament_nodes(fid: str, branches: int, cmd: tuple[str, ...]) -> list[dict[str, Any]]:
    candidates = [f"candidate-{i}" for i in range(1, branches + 1)]
    nodes = [_node(cid, fid, (), ROLE_WORKER, cmd) for cid in candidates]
    matches: list[str] = []
    for idx in range(0, len(candidates), 2):
        mid = f"match-{idx // 2 + 1}"
        matches.append(mid)
        nodes.append(_node(mid, fid, candidates[idx : idx + 2], ROLE_REVIEWER, cmd))
    nodes.append(_node("champion", fid, matches, ROLE_SYNTHESIZER, cmd))
    return nodes


def _loop_nodes(fid: str, max_iters: int, cmd: tuple[str, ...]) -> list[dict[str, Any]]:
    iters = max(1, min(int(max_iters), MAX_LOOP_ITERS))
    nodes: list[dict[str, Any]] = []
    prev: tuple[str, ...] = ()
    for idx in range(1, iters + 1):
        wid, cid = f"iter-{idx}", f"check-{idx}"
        nodes.extend((_node(wid, fid, prev, ROLE_WORKER, cmd), _node(cid, fid, (wid,), ROLE_REVIEWER, cmd)))
        prev = (cid,)
    nodes.append(_node("done-gate", fid, prev, ROLE_SYNTHESIZER, cmd))
    return nodes


def _build_nodes(pattern: str, fid: str, count: int, max_iters: int, cmd: tuple[str, ...]) -> list[dict[str, Any]]:
    branches = max(MIN_BRANCHES, int(count))
    if pattern == PATTERN_CLASSIFY_AND_ACT:
        return _fan_nodes(fid, "classify", "act", "finalize", branches, cmd)
    if pattern == PATTERN_FAN_OUT_AND_SYNTHESIZE:
        return _fan_nodes(fid, "plan", "worker", "synthesize", branches, cmd)
    if pattern == PATTERN_ADVERSARIAL_VERIFICATION:
        return [
            _node("implement", fid, (), ROLE_WORKER, cmd),
            _node("verify-adversarial", fid, ("implement",), ROLE_REVIEWER, cmd),
            _node("adjudicate", fid, ("verify-adversarial",), ROLE_SYNTHESIZER, cmd),
        ]
    if pattern == PATTERN_GENERATE_AND_FILTER:
        gens = [f"generate-{i}" for i in range(1, branches + 1)]
        return [_node(gid, fid, (), ROLE_WORKER, cmd) for gid in gens] + [
            _node("filter", fid, gens, ROLE_REVIEWER, cmd),
            _node("select", fid, ("filter",), ROLE_SYNTHESIZER, cmd),
        ]
    if pattern == PATTERN_TOURNAMENT:
        return _tournament_nodes(fid, branches, cmd)
    return _loop_nodes(fid, max_iters, cmd)


def _assign_estimates(nodes: list[dict[str, Any]], budget: int) -> None:
    if isinstance(budget, bool) or not isinstance(budget, int) or budget < len(nodes):
        raise ValueError(f"token_budget insuficiente ({budget}) para {len(nodes)} nodos.")
    share = max(1, budget // len(nodes))
    for item in nodes:
        item[K_ESTIMATED] = share


def build_pattern_graph(
    pattern: str, *, feature_id: str = "", count: int = 3, max_iters: int = 3,
    token_budget: int | None = None, verify_cmd: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Construye un diccionario ``task_graph.json`` acíclico para uno de los 6 patrones."""
    canonical = normalize_pattern_name(pattern)
    budget = PATTERN_SPECS[canonical].default_budget if token_budget is None else token_budget
    nodes = _build_nodes(canonical, feature_id.strip(), count, max_iters, tuple(verify_cmd))
    _assign_estimates(nodes, budget)
    return {K_VERSION: 1, K_PATTERN: canonical, K_TOKEN_BUDGET: budget, K_NODES: nodes}


def build_workflow_source(pattern: str, feature_id: str = "") -> str:
    """Genera un esqueleto ``@workflows.define`` válido según ``agent_runner.validate_workflow_source``."""
    canonical = normalize_pattern_name(pattern)
    fn_name = f"wf_{canonical.replace('-', '_')}"
    label = feature_id.strip() or canonical
    return (
        f'"""Dynamic Workflow: {canonical} ({label})."""\n\n'
        f"@workflows.define\ndef {fn_name}():\n"
        f'    steps = ("{canonical}", "{label}")\n'
        "    return {'pattern': steps[0], 'feature': steps[1]}\n"
    )


def _entry_id(entry: Any) -> str:
    return str(entry.get(K_ID) or "").strip() if isinstance(entry, Mapping) else ""

def _collect_edges(nodes: Sequence[Mapping[str, Any]], id_set: set[str]) -> tuple[dict[str, int], dict[str, list[str]], list[str]]:
    in_deg, children, issues = {nid: 0 for nid in id_set}, {nid: [] for nid in id_set}, []
    for entry in nodes:
        nid = _entry_id(entry)
        if nid not in id_set:
            continue
        for dep in dict.fromkeys(entry.get(K_DEPENDS) or ()):
            if dep == nid or dep not in id_set:
                issues.append(f"Dependencia inválida '{dep}' en nodo '{nid}'.")
            else:
                in_deg[nid] += 1
                children[dep].append(nid)
    return in_deg, children, issues

def _check_acyclic(nodes: Sequence[Mapping[str, Any]]) -> list[str]:
    issues: list[str] = []
    id_set: set[str] = set()
    for entry in nodes:
        nid = _entry_id(entry)
        if not nid or nid in id_set:
            issues.append(f"ID de nodo vacío o duplicado: '{nid}'.")
        else:
            id_set.add(nid)
    in_deg, children, dep_issues = _collect_edges(nodes, id_set)
    issues.extend(dep_issues)
    heap = [nid for nid, deg in in_deg.items() if deg == 0]
    heapq.heapify(heap)
    visited = 0
    while heap:
        cur = heapq.heappop(heap)
        visited += 1
        for child in children[cur]:
            in_deg[child] -= 1
            if in_deg[child] == 0:
                heapq.heappush(heap, child)
    if visited != len(id_set):
        issues.append("Ciclo detectado en el grafo del patrón.")
    return issues

def _check_budget(raw_nodes: Sequence[Any], budget: Any) -> list[str]:
    if budget is None:
        return []
    if isinstance(budget, bool) or not isinstance(budget, int) or budget <= 0:
        return ["token_budget debe ser un entero positivo."]
    est_total = sum(int(n.get(K_ESTIMATED) or 0) for n in raw_nodes if isinstance(n, Mapping))
    used_total = sum(int(n.get(K_USED) or 0) for n in raw_nodes if isinstance(n, Mapping))
    if est_total > budget or used_total > budget:
        return [f"token_budget excedido (estimated={est_total}, used={used_total}, budget={budget})."]
    return []

def validate_pattern_workflow(pattern: str, graph_dict: Mapping[str, Any], source: str | None = None) -> list[str]:
    """Valida patrón, DAG, presupuesto ``token_budget`` y fuente Python opcional."""
    try:
        canonical = normalize_pattern_name(pattern)
    except ValueError as exc:
        return [str(exc)]
    spec, raw_nodes, issues = PATTERN_SPECS[canonical], graph_dict.get(K_NODES), []
    if not isinstance(raw_nodes, list):
        issues.append(f"El patrón '{canonical}' requiere una lista '{K_NODES}'.")
    else:
        if len(raw_nodes) < spec.min_nodes:
            issues.append(f"El patrón '{canonical}' requiere al menos {spec.min_nodes} nodos.")
        issues.extend(_check_acyclic(raw_nodes))
        issues.extend(_check_budget(raw_nodes, graph_dict.get(K_TOKEN_BUDGET)))
    if source is not None:
        issues.extend(ar.validate_workflow_source(source))
    return issues
