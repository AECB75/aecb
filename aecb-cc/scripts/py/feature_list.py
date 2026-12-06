#!/usr/bin/env python3
"""
Manifiesto verificable de funcionalidades (feature_list.py, Bloque A: RF-01, CA-01).

Gestiona `.agents/feature_list.json` con escritura atómica y lock entre procesos:
- Las características nacen con ``passes: false``.
- Solo ``verify`` (ejecutando ``verify_cmd`` sin ``shell=True``) transiciona ``passes`` a ``true``.
- ``detect_tampering`` detecta manipulaciones directas para ``hook_manifest_guard.py``.

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import json
from pathlib import Path
import shlex
import subprocess
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_config  # noqa: E402
import aecb_private  # noqa: E402
from file_lock import file_lock, write_atomic  # noqa: E402
import hook_safety  # noqa: E402
from instinct_manager import redact_secrets  # noqa: E402

ENCODING = "utf-8"
SCHEMA_VERSION = 1
DEFAULT_REL = Path(".agents") / "feature_list.json"
CONFIG_KEY_PATH = "session.feature_list_path"
MAX_EVIDENCE_CHARS = 400
DEFAULT_TIMEOUT_S = 60.0

K_SCHEMA = "schema_version"
K_EPIC = "epic_id"
K_CREATED = "created_at"
K_UPDATED = "updated_at"
K_FEATURES = "features"
K_ID = "id"
K_DESC = "description"
K_CRITERIA = "acceptance_criteria"
K_CMD = "verify_cmd"
K_PASSES = "passes"
K_VERIFIED = "verified_at"
K_EVIDENCE = "evidence"

ERR_PREFIX = "feature_list.json inválido"
ARG_REPO = "--repo"


class FeatureListError(ValueError):
    """Error de esquema, validación o seguridad en feature_list.json."""


@dataclass(frozen=True)
class FeatureItem:
    id: str
    description: str
    acceptance_criteria: Tuple[str, ...]
    verify_cmd: Tuple[str, ...]
    passes: bool = False
    verified_at: str = ""
    evidence: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            K_ID: self.id,
            K_DESC: self.description,
            K_CRITERIA: list(self.acceptance_criteria),
            K_CMD: list(self.verify_cmd),
            K_PASSES: self.passes,
            K_VERIFIED: self.verified_at,
            K_EVIDENCE: self.evidence,
        }


@dataclass(frozen=True)
class FeatureList:
    schema_version: int
    epic_id: str
    created_at: str
    updated_at: str
    features: Tuple[FeatureItem, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            K_SCHEMA: self.schema_version,
            K_EPIC: self.epic_id,
            K_CREATED: self.created_at,
            K_UPDATED: self.updated_at,
            K_FEATURES: [item.to_dict() for item in self.features],
        }


@dataclass(frozen=True)
class VerifyResult:
    feature_id: str
    passed: bool
    returncode: int
    evidence: str
    verified_at: str


def utc_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_path(root: Path, override: Optional[Path] = None,
                 environ: Optional[Mapping[str, str]] = None) -> Path:
    repo_root = root.resolve()
    if override is not None:
        candidate = override if override.is_absolute() else (repo_root / override)
    else:
        raw = aecb_config.load(repo_root, environ).get(CONFIG_KEY_PATH)
        rel = Path(str(raw).strip()) if isinstance(raw, str) and raw.strip() else DEFAULT_REL
        candidate = rel if rel.is_absolute() else (repo_root / rel)
    resolved = candidate.resolve()
    if not aecb_private.within(resolved, repo_root):
        raise FeatureListError(f"Ruta fuera del repositorio no permitida: {candidate}")
    return resolved


def parse_command(raw: Union[str, Sequence[str]]) -> Tuple[str, ...]:
    if isinstance(raw, str):
        parts = tuple(shlex.split(raw, posix=(sys.platform != "win32")))
    elif isinstance(raw, Sequence):
        parts = tuple(str(x).strip() for x in raw if str(x).strip())
    else:
        parts = ()
    if not parts:
        raise FeatureListError("verify_cmd no puede estar vacío.")
    return parts


def redact_evidence(text: str, max_chars: int = MAX_EVIDENCE_CHARS) -> str:
    cleaned, _ = redact_secrets((text or "").strip())
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max(0, max_chars - 3)].rstrip() + "..."


def _parse_item(raw: Any) -> FeatureItem:
    if not isinstance(raw, dict):
        raise FeatureListError(f"{ERR_PREFIX}: cada feature debe ser un objeto JSON.")
    fid = str(raw.get(K_ID) or "").strip()
    desc = str(raw.get(K_DESC) or "").strip()
    if not fid or not desc:
        raise FeatureListError(f"{ERR_PREFIX}: 'id' y 'description' son obligatorios.")
    raw_criteria = raw.get(K_CRITERIA, [])
    if not isinstance(raw_criteria, list):
        raise FeatureListError(f"{ERR_PREFIX}: '{K_CRITERIA}' debe ser lista.")
    cmd = parse_command(raw.get(K_CMD, []))
    passes = raw.get(K_PASSES, False)
    if not isinstance(passes, bool):
        raise FeatureListError(f"{ERR_PREFIX}: '{K_PASSES}' debe ser booleano.")
    return FeatureItem(
        id=fid,
        description=desc,
        acceptance_criteria=tuple(str(c) for c in raw_criteria),
        verify_cmd=cmd,
        passes=passes,
        verified_at=str(raw.get(K_VERIFIED) or ""),
        evidence=str(raw.get(K_EVIDENCE) or ""),
    )


def load(path: Path) -> Optional[FeatureList]:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding=ENCODING))
    except (OSError, ValueError) as exc:
        raise FeatureListError(f"{ERR_PREFIX}: {exc}") from exc
    if not isinstance(data, dict) or data.get(K_SCHEMA) != SCHEMA_VERSION:
        raise FeatureListError(f"{ERR_PREFIX}: schema_version inválido.")
    raw_features = data.get(K_FEATURES)
    if not isinstance(raw_features, list):
        raise FeatureListError(f"{ERR_PREFIX}: '{K_FEATURES}' debe ser lista.")
    items = tuple(_parse_item(entry) for entry in raw_features)
    ids = [item.id for item in items]
    if len(ids) != len(set(ids)):
        raise FeatureListError(f"{ERR_PREFIX}: ids duplicados.")
    stamp = utc_iso()
    return FeatureList(
        schema_version=SCHEMA_VERSION,
        epic_id=str(data.get(K_EPIC) or "").strip() or "default",
        created_at=str(data.get(K_CREATED) or stamp),
        updated_at=str(data.get(K_UPDATED) or stamp),
        features=items,
    )


def save(path: Path, data: FeatureList) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(".lock")
    payload = json.dumps(data.to_dict(), indent=2, ensure_ascii=False) + "\n"
    with file_lock(lock_path):
        write_atomic(path, payload)
    return path


def init_list(path: Path, epic_id: str, force: bool = False) -> FeatureList:
    if path.exists() and not force:
        raise FeatureListError(f"Ya existe '{path}' (usa --force para reiniciar).")
    stamp = utc_iso()
    data = FeatureList(SCHEMA_VERSION, epic_id.strip() or "default", stamp, stamp, ())
    save(path, data)
    return data


def add_feature(path: Path, feature_id: str, description: str,
                criteria: Sequence[str], verify_cmd: Union[str, Sequence[str]]) -> FeatureList:
    current = load(path)
    if current is None:
        raise FeatureListError(f"No existe '{path}'; inicializa primero con 'init'.")
    fid = feature_id.strip()
    if any(item.id == fid for item in current.features):
        raise FeatureListError(f"Feature duplicada: '{fid}'.")
    item = FeatureItem(
        id=fid,
        description=description.strip(),
        acceptance_criteria=tuple(str(c) for c in criteria),
        verify_cmd=parse_command(verify_cmd),
    )
    updated = replace(current, updated_at=utc_iso(), features=current.features + (item,))
    save(path, updated)
    return updated


def _run_verify(cmd: Tuple[str, ...], root: Path, timeout_s: float) -> Tuple[bool, int, str]:
    joined = " ".join(cmd)
    rejected = hook_safety.deny_reason(joined)
    if rejected:
        raise FeatureListError(f"Comando de verificación bloqueado: {rejected}")
    try:
        proc = subprocess.run(
            list(cmd), cwd=str(root), capture_output=True, text=True,
            encoding=ENCODING, errors="replace", timeout=timeout_s, check=False,
        )
        raw = "\n".join(part for part in (proc.stdout, proc.stderr) if part).strip()
        return proc.returncode == 0, proc.returncode, redact_evidence(raw or f"exit={proc.returncode}")
    except subprocess.TimeoutExpired:
        return False, 124, redact_evidence(f"Timeout tras {timeout_s:.0f}s")
    except OSError as exc:
        return False, 127, redact_evidence(str(exc))


def verify_feature(path: Path, feature_id: str, root: Path,
                   timeout_s: float = DEFAULT_TIMEOUT_S) -> VerifyResult:
    current = load(path)
    if current is None:
        raise FeatureListError(f"No existe '{path}'.")
    idx = next((i for i, f in enumerate(current.features) if f.id == feature_id), -1)
    if idx < 0:
        raise FeatureListError(f"Feature no encontrada: '{feature_id}'.")
    target = current.features[idx]
    passed, code, evidence = _run_verify(target.verify_cmd, root.resolve(), timeout_s)
    stamp = utc_iso()
    updated_item = replace(target, passes=passed, verified_at=stamp, evidence=evidence)
    new_items = list(current.features)
    new_items[idx] = updated_item
    save(path, replace(current, updated_at=stamp, features=tuple(new_items)))
    return VerifyResult(feature_id, passed, code, evidence, stamp)


def verify_all(path: Path, root: Path, only_failing: bool = True,
               timeout_s: float = DEFAULT_TIMEOUT_S) -> List[VerifyResult]:
    current = load(path)
    if current is None:
        raise FeatureListError(f"No existe '{path}'.")
    results: List[VerifyResult] = []
    for item in current.features:
        if only_failing and item.passes:
            continue
        results.append(verify_feature(path, item.id, root, timeout_s=timeout_s))
    return results


def pending_features(data: FeatureList) -> Tuple[FeatureItem, ...]:
    return tuple(item for item in data.features if not item.passes)


def summary_dict(data: FeatureList) -> Dict[str, Any]:
    pending = pending_features(data)
    total = len(data.features)
    return {
        K_EPIC: data.epic_id,
        "total": total,
        "passing": total - len(pending),
        "pending": len(pending),
        "pending_ids": [item.id for item in pending],
    }


def _parse_features_map(text: str) -> Optional[Dict[str, Dict[str, Any]]]:
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get(K_FEATURES), list):
        return None
    mapped: Dict[str, Dict[str, Any]] = {}
    for entry in data[K_FEATURES]:
        if not isinstance(entry, dict) or not isinstance(entry.get(K_ID), str) or not entry[K_ID].strip():
            return None
        fid = entry[K_ID].strip()
        if fid in mapped:
            return None
        mapped[fid] = entry
    return mapped


def _check_existing_item(fid: str, old_item: Dict[str, Any], new_map: Dict[str, Dict[str, Any]]) -> List[str]:
    if fid not in new_map:
        return [f"feature '{fid}' eliminada"]
    new_item = new_map[fid]
    issues: List[str] = []
    if (
        str(old_item.get(K_DESC) or "") != str(new_item.get(K_DESC) or "")
        or list(old_item.get(K_CRITERIA) or []) != list(new_item.get(K_CRITERIA) or [])
        or list(old_item.get(K_CMD) or []) != list(new_item.get(K_CMD) or [])
    ):
        issues.append(f"definición o verify_cmd modificados en '{fid}'")
    if not bool(old_item.get(K_PASSES, False)) and bool(new_item.get(K_PASSES, False)):
        issues.append(f"passes=true directo en '{fid}' (usa feature_list.py verify)")
    return issues


def detect_tampering(old_text: str, new_text: str) -> List[str]:
    new_map = _parse_features_map(new_text)
    if new_map is None:
        return [f"{ERR_PREFIX} o edición directa no permitida"]
    if not old_text.strip():
        return [f"feature nueva '{fid}' con passes=true sin verify"
                for fid, item in new_map.items() if bool(item.get(K_PASSES, False))]
    old_map = _parse_features_map(old_text)
    if old_map is None:
        return []
    violations: List[str] = []
    for fid, old_item in old_map.items():
        violations.extend(_check_existing_item(fid, old_item, new_map))
    for fid, new_item in new_map.items():
        if fid not in old_map and bool(new_item.get(K_PASSES, False)):
            violations.append(f"feature nueva '{fid}' con passes=true sin verify")
    return violations


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Manifiesto verificable feature_list.json.")
    sub = parser.add_subparsers(dest="action", required=True)

    p_init = sub.add_parser("init")
    p_init.add_argument(ARG_REPO, type=Path, default=Path("."))
    p_init.add_argument("--epic", required=True)
    p_init.add_argument("--force", action="store_true")

    p_add = sub.add_parser("add")
    p_add.add_argument(ARG_REPO, type=Path, default=Path("."))
    p_add.add_argument("--id", required=True)
    p_add.add_argument("--desc", required=True)
    p_add.add_argument("--criteria", action="append", default=[])
    p_add.add_argument("--cmd", required=True)

    p_status = sub.add_parser("status")
    p_status.add_argument(ARG_REPO, type=Path, default=Path("."))
    p_status.add_argument("--json", action="store_true")

    p_verify = sub.add_parser("verify")
    p_verify.add_argument(ARG_REPO, type=Path, default=Path("."))
    p_verify.add_argument("--id", default="")
    p_verify.add_argument("--all", action="store_true")
    p_verify.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_S)

    p_check = sub.add_parser("check")
    p_check.add_argument(ARG_REPO, type=Path, default=Path("."))
    return parser.parse_args(argv)


def _handle_verify(args: argparse.Namespace, path: Path, root: Path) -> int:
    if args.id:
        res = verify_feature(path, args.id, root, timeout_s=args.timeout)
        print(f"[{'PASS' if res.passed else 'FAIL'}] {res.feature_id}: {res.evidence}")
        return 0 if res.passed else 1
    results = verify_all(path, root, only_failing=not args.all, timeout_s=args.timeout)
    for res in results:
        print(f"[{'PASS' if res.passed else 'FAIL'}] {res.feature_id}: {res.evidence}")
    return 0 if all(r.passed for r in results) else 1


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    root = args.repo.resolve()
    try:
        path = resolve_path(root)
        if args.action == "init":
            init_list(path, args.epic, force=args.force)
            print(f"[OK] feature_list inicializado en {path}")
            return 0
        if args.action == "add":
            add_feature(path, args.id, args.desc, args.criteria, args.cmd)
            print(f"[OK] feature '{args.id}' añadida en {path}")
            return 0
        if args.action == "verify":
            return _handle_verify(args, path, root)
        loaded = load(path)
        if loaded is None:
            print(f"[feature-list] No existe {path}.")
            return 1 if args.action == "check" else 0
        summary = summary_dict(loaded)
        if args.action == "status" and getattr(args, "json", False):
            print(json.dumps(summary, ensure_ascii=False))
            return 0
        print(f"[feature-list] {summary[K_EPIC]}: {summary['passing']}/{summary['total']} passing")
        return 0 if summary["pending"] == 0 else (1 if args.action == "check" else 0)
    except FeatureListError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
