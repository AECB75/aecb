#!/usr/bin/env python3
"""Outbox idempotente de operaciones Linear y traducción a llamadas MCP (aecb-factory, $0 stdlib).

Cada operación tiene un ``op_id`` determinista: reintentar un pipeline nunca duplica
comentarios, enlaces ni issues. El outbox se persiste de forma atómica y acotada.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import factory_core_bridge as bridge  # noqa: E402

MCP_SERVER = "linear_linear"
OUTBOX_VERSION = 1
MAX_OPS = 500
MAX_ACKED = 5000
K_TRANSITION = "transition"
K_COMMENT = "comment"
K_LABEL_ADD = "label_add"
K_LABEL_REMOVE = "label_remove"
K_LINK = "link"
K_CREATE_ISSUE = "create_issue"
K_PROJECT_UPDATE = "project_update"
KINDS: tuple[str, ...] = (K_TRANSITION, K_COMMENT, K_LABEL_ADD, K_LABEL_REMOVE, K_LINK, K_CREATE_ISSUE, K_PROJECT_UPDATE)
_UPDATE_ISSUE = "UpdateIssue"
_ISSUE_TYPE = "Issue"
_KEY_PAYLOAD = "payload"
_KEY_ARGUMENTS = "arguments"
_KEY_PRIORITY = "priority"


@dataclass(frozen=True)
class LinearOp:
    """Operación atómica sobre Linear, serializable e idempotente."""

    op_id: str
    kind: str
    identifier: str
    event: str
    payload: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data[_KEY_PAYLOAD] = dict(self.payload)
        return data


def make_op(kind: str, identifier: str, event: str, payload: Mapping[str, Any], salt: str = "") -> LinearOp:
    """Crea una operación con ``op_id`` = sha256(kind|id|evento|payload|salt)[:16]."""
    if kind not in KINDS:
        raise ValueError(f"Tipo de operación Linear inválido: '{kind}'.")
    canonical = json.dumps(
        {"k": kind, "i": identifier, "e": event, "p": payload, "s": salt},
        sort_keys=True, ensure_ascii=False, separators=(",", ":"),
    )
    op_id = hashlib.sha256(canonical.encode(bridge.ENCODING)).hexdigest()[:16]
    return LinearOp(op_id, kind, identifier, event, dict(payload))


def op_from_dict(raw: Mapping[str, Any]) -> LinearOp:
    kind = str(raw.get("kind") or "")
    if kind not in KINDS:
        raise ValueError(f"Operación inválida en outbox: '{kind}'.")
    payload = raw.get(_KEY_PAYLOAD) if isinstance(raw.get(_KEY_PAYLOAD), Mapping) else {}
    return LinearOp(str(raw.get("op_id") or ""), kind, str(raw.get("identifier") or ""), str(raw.get("event") or ""), dict(payload))


def _uuid_ref(identifier: str) -> str:
    return f"$uuid({identifier})"


def _resolve_step(identifier: str) -> dict[str, Any]:
    return {"tool": "RetrieveEntities", _KEY_ARGUMENTS: {"entities": [{"type": _ISSUE_TYPE, "id": identifier}]}}


def _state_arg(payload: Mapping[str, Any]) -> dict[str, str]:
    name = str(payload.get("name") or "").strip()
    return {"name": name} if name else {"type": str(payload.get("type") or "started")}


def _issue_call(op: LinearOp) -> dict[str, Any]:
    issue = {"id": _uuid_ref(op.identifier)}
    payload = op.payload
    if op.kind == K_TRANSITION:
        return {"tool": _UPDATE_ISSUE, _KEY_ARGUMENTS: {"issue": issue, "state": _state_arg(payload)},
                "fallback": {"state": {"type": str(payload.get("type") or "started")}}}
    if op.kind == K_COMMENT:
        return {"tool": "PostComment", _KEY_ARGUMENTS: {"target": {"type": _ISSUE_TYPE, "id": issue["id"]}, "body": payload.get("body", "")}}
    if op.kind in (K_LABEL_ADD, K_LABEL_REMOVE):
        mode = "add" if op.kind == K_LABEL_ADD else "remove"
        return {"tool": _UPDATE_ISSUE, _KEY_ARGUMENTS: {"issue": issue, "labels": [{"type": mode, "labels": [{"name": payload.get("label", "")}]}]}}
    if op.kind == K_LINK:
        return {"tool": _UPDATE_ISSUE, _KEY_ARGUMENTS: {"issue": issue, "links": [{"url": payload.get("url", ""), "title": payload.get("title", "")}]}}
    args: dict[str, Any] = {"title": payload.get("title", ""), "description": payload.get("description", "")}
    if payload.get("team_key"):
        args["team"] = {"key": payload["team_key"]}
    if op.identifier:
        args["parent"] = {"id": _uuid_ref(op.identifier)}
    if payload.get(_KEY_PRIORITY) is not None:
        args[_KEY_PRIORITY] = payload[_KEY_PRIORITY]
    return {"tool": "CreateIssue", _KEY_ARGUMENTS: args}


def to_mcp(op: LinearOp) -> dict[str, Any]:
    """Plan MCP ejecutable por el agente: resolver UUID del issue y llamar a la herramienta oficial."""
    if op.kind == K_PROJECT_UPDATE:
        call = {"tool": "CreateProjectUpdate", _KEY_ARGUMENTS: {
            "projectId": op.payload.get("project_id", ""),
            "body": op.payload.get("body", ""),
            "health": op.payload.get("health", "onTrack"),
        }}
        return {"server": MCP_SERVER, "op_id": op.op_id, "resolve": [], "call": call}
    resolve = [_resolve_step(op.identifier)] if op.identifier else []
    return {"server": MCP_SERVER, "op_id": op.op_id, "resolve": resolve, "call": _issue_call(op)}


def _now() -> str:
    return dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat()


class Outbox:
    """Cola persistente ``{version, ops[], acked{op_id: ts}}`` con escritura atómica."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.ops: list[LinearOp] = []
        self.acked: dict[str, str] = {}

    @classmethod
    def open(cls, repo: Path, rel: str) -> Outbox:
        box = cls(bridge.safe_path(repo, rel))
        box.load()
        return box

    def load(self) -> None:
        if not self.path.is_file():
            return
        data = json.loads(self.path.read_text(encoding=bridge.ENCODING))
        if not isinstance(data, dict):
            raise ValueError(f"Outbox corrupto: {self.path.name} no es un objeto JSON.")
        self.ops = [op_from_dict(item) for item in data.get("ops", []) if isinstance(item, Mapping)]
        acked = data.get("acked")
        self.acked = {str(k): str(v) for k, v in acked.items()} if isinstance(acked, Mapping) else {}

    def save(self) -> None:
        self._prune()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": OUTBOX_VERSION, "ops": [op.to_dict() for op in self.ops], "acked": self.acked}
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding=bridge.ENCODING)
        os.replace(tmp, self.path)

    def _prune(self) -> None:
        """Descarta las operaciones ya confirmadas más antiguas; conserva sus ``op_id`` para deduplicar."""
        overflow = len(self.ops) - MAX_OPS
        if overflow > 0:
            drop: set[str] = set()
            for op in self.ops:
                if len(drop) >= overflow:
                    break
                if op.op_id in self.acked:
                    drop.add(op.op_id)
            self.ops = [op for op in self.ops if op.op_id not in drop]
        if len(self.acked) > MAX_ACKED:
            newest = sorted(self.acked.items(), key=lambda item: item[1])[-MAX_ACKED:]
            self.acked = dict(newest)

    def enqueue(self, ops: Iterable[LinearOp]) -> int:
        known = {op.op_id for op in self.ops} | set(self.acked)
        added = 0
        for op in ops:
            if op.op_id in known:
                continue
            self.ops.append(op)
            known.add(op.op_id)
            added += 1
        return added

    def pending(self) -> list[LinearOp]:
        return [op for op in self.ops if op.op_id not in self.acked]

    def ack(self, op_ids: Sequence[str]) -> int:
        known = {op.op_id for op in self.ops}
        count = 0
        for op_id in op_ids:
            if op_id in known and op_id not in self.acked:
                self.acked[op_id] = _now()
                count += 1
        return count
