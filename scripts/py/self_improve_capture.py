#!/usr/bin/env python3
"""
Modelos, almacenamiento de observaciones y extracción de señales de transcript
para el motor de automejora (self_improve_capture.py).
"""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
import datetime
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import sys
from typing import Any, Dict, Iterator, List, Optional, Tuple

_SCRIPT_DIR: str = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from file_lock import LockTimeout, file_lock, write_atomic
from instinct_manager import (
    DEFAULT_DOMAIN,
    ENV_AGY_PLUGIN_DATA,
    SCOPE_ALL,
    SCOPE_GLOBAL,
    SCOPE_PROJECT,
    VALID_SCOPES,
    Instinct,
    check_prompt_injection,
    list_instincts,
    redact_secrets,
    resolve_plugin_data_dir,
    sanitize_slug,
    save_instinct,
)

logger: logging.Logger = logging.getLogger("self-improve")

TIER_SKILL: str = "skill"
TIER_SCRIPT: str = "script"
TIER_HOOK: str = "hook"
TIER_RULE: str = "rule"
TIER_AGENT: str = "agent"
VALID_TIERS: Tuple[str, ...] = (TIER_SKILL, TIER_SCRIPT, TIER_HOOK, TIER_RULE, TIER_AGENT)

STATUS_PROMOTED: str = "PROMOTED"
STATUS_PENDING_CONFIRMATION: str = "PENDING_CONFIRMATION"
STATUS_GATE_FAILED: str = "GATE_FAILED"
STATUS_NOT_FOUND: str = "NOT_FOUND"

DIR_AGENTS: str = ".agents"
DIR_INSTINCTS: str = "instincts"
OBSERVATIONS_FILENAME: str = "observations.jsonl"
CANDIDATES_FILENAME: str = "discovered_candidates.json"
# Cota de observations.jsonl: al pasar de MAX_OBSERVATIONS_BYTES se reescribe con las
# últimas KEEP_OBSERVATIONS líneas (bajo lock, para no perder líneas de otro proceso).
MAX_OBSERVATIONS_BYTES: int = 512 * 1024
KEEP_OBSERVATIONS: int = 1000
LOCK_SUFFIX: str = ".lock"
LOCK_WAIT_SECONDS: float = 2.0
LOCK_STALE_SECONDS: float = 30.0
PROPOSALS_SUBDIR: str = "proposals"
SKILL_MD_FILENAME: str = "SKILL.md"
DEFAULT_MIN_OCCURRENCES: int = 2
DEFAULT_LIMIT: int = 5

KEY_CANDIDATE_ID: str = "candidate_id"
KEY_TRIGGER: str = "trigger"
KEY_LEARNING: str = "learning"
KEY_DOMAIN: str = "domain"
KEY_SCOPE: str = "scope"
KEY_OCCURRENCES: str = "occurrences"
KEY_CONFIDENCE: str = "confidence"
KEY_SOURCES: str = "sources"
KEY_COMMAND: str = "command"

TRANSCRIPT_TAIL_BYTES: int = 2 * 1024 * 1024
TRANSCRIPT_TEXT_MAX: int = 200
SHELL_TOOL_NAMES: Tuple[str, ...] = ("Bash", "PowerShell", "run_command")


@dataclass(frozen=True)
class PromotionCandidate:
    candidate_id: str
    trigger: str
    learning: str
    domain: str
    scope: str
    occurrences: int
    confidence: float
    recommended_tier: str
    sources: Tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PromotionResult:
    candidate_id: str
    target_tier: str
    promoted: bool
    gate_passed: bool
    smoke_test_passed: bool
    status: str
    target_path: str
    proposal_path: str
    violations: Tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AxisEvaluation:
    name: str
    score: int
    evidence: Tuple[str, ...]
    improvement: str = ""


@dataclass(frozen=True)
class EvaluationReport:
    overall_score: float
    verdict: str
    axes: Tuple[AxisEvaluation, ...]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@contextmanager
def _plugin_data_env(plugin_data_dir: Optional[Path]) -> Iterator[None]:
    prev_env = os.environ.get(ENV_AGY_PLUGIN_DATA)
    if plugin_data_dir is not None:
        os.environ[ENV_AGY_PLUGIN_DATA] = str(plugin_data_dir)
    try:
        yield
    finally:
        if plugin_data_dir is not None:
            if prev_env is None:
                os.environ.pop(ENV_AGY_PLUGIN_DATA, None)
            else:
                os.environ[ENV_AGY_PLUGIN_DATA] = prev_env


def _observations_file(repo_root: Path, scope: str, plugin_data_dir: Optional[Path]) -> Path:
    if scope == SCOPE_GLOBAL:
        base = resolve_plugin_data_dir(plugin_data_dir) / DIR_INSTINCTS
    else:
        base = repo_root / DIR_AGENTS / DIR_INSTINCTS
    base.mkdir(parents=True, exist_ok=True)
    return base / OBSERVATIONS_FILENAME


def _fingerprint_pattern(trigger: str, learning: str) -> str:
    tokens = re.findall(r"[a-z0-9]{3,}", f"{trigger} {learning}".lower())
    core = " ".join(sorted(set(tokens))[:12])
    return hashlib.sha256(core.encode("utf-8")).hexdigest()[:10]


def record_observation(
    repo_root: Path,
    pattern_id: str,
    trigger: str,
    learning: str,
    domain: str = DEFAULT_DOMAIN,
    scope: str = SCOPE_PROJECT,
    plugin_data_dir: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Registra una observación sanitizada en observations.jsonl."""
    combined = f"{trigger}\n{learning}"
    if check_prompt_injection(combined):
        logger.warning("[AGENTSHIELD] Observación rechazada por patrón de inyección: %s", pattern_id)
        return None

    clean_trigger, _ = redact_secrets(trigger.strip())
    clean_learning, _ = redact_secrets(learning.strip())
    clean_id = sanitize_slug(pattern_id)
    norm_scope = scope if scope in (SCOPE_PROJECT, SCOPE_GLOBAL) else SCOPE_PROJECT

    obs_path = _observations_file(repo_root, norm_scope, plugin_data_dir)
    entry: Dict[str, Any] = {
        "id": clean_id,
        "fingerprint": _fingerprint_pattern(clean_trigger, clean_learning),
        KEY_TRIGGER: clean_trigger,
        KEY_LEARNING: clean_learning,
        KEY_DOMAIN: domain,
        KEY_SCOPE: norm_scope,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }

    try:
        append_observation(obs_path, json.dumps(entry, ensure_ascii=False))
    except (OSError, LockTimeout) as exc:
        logger.debug("No se pudo escribir observación en %s: %s", obs_path, exc)
        return None

    return entry


def _lock_for(path: Path) -> Path:
    return path.with_name(path.name + LOCK_SUFFIX)


def append_observation(
    obs_path: Path, line: str, max_bytes: int = MAX_OBSERVATIONS_BYTES, keep: int = KEEP_OBSERVATIONS
) -> None:
    """Añade una línea a ``observations.jsonl`` bajo lock y lo recorta si supera la cota."""
    with file_lock(_lock_for(obs_path), wait_seconds=LOCK_WAIT_SECONDS, stale_seconds=LOCK_STALE_SECONDS):
        with obs_path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
        if obs_path.stat().st_size <= max_bytes:
            return
        lines = [ln for ln in obs_path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
        kept: List[str] = []
        budget = max_bytes // 2  # deja margen para no recortar en cada escritura
        for ln in reversed(lines[-max(1, keep):]):
            budget -= len(ln.encode("utf-8")) + 1
            if budget < 0 and kept:
                break
            kept.append(ln)
        write_atomic(obs_path, "\n".join(reversed(kept)) + "\n")


def _ingest_single_learning(
    item: Dict[str, Any],
    repo_root: Path,
    plugin_data_dir: Optional[Path],
) -> None:
    lid = str(item.get("id") or item.get("pattern_id") or "session-learning")
    trig = str(item.get(KEY_TRIGGER) or "session stop observation")
    text = str(item.get(KEY_LEARNING) or "").strip()
    dom = str(item.get(KEY_DOMAIN) or DEFAULT_DOMAIN)
    scp = str(item.get(KEY_SCOPE) or SCOPE_PROJECT)
    if not text or check_prompt_injection(f"{trig}\n{text}"):
        return
    record_observation(repo_root, lid, trig, text, dom, scp, plugin_data_dir)
    save_instinct(repo_root, lid, trig, text, dom, 0.9, scp)


def _ingest_explicit_learnings(
    learnings: Any,
    repo_root: Path,
    plugin_data_dir: Optional[Path],
) -> None:
    if not isinstance(learnings, list):
        return
    with _plugin_data_env(plugin_data_dir):
        for item in learnings:
            if isinstance(item, dict):
                _ingest_single_learning(item, repo_root, plugin_data_dir)


def _ingest_repeated_items(
    items: Any,
    prefix: str,
    domain: str,
    repo_root: Path,
    plugin_data_dir: Optional[Path],
) -> None:
    if not isinstance(items, list):
        return
    normalized = [str(x).strip() for x in items if isinstance(x, str) and str(x).strip()]
    counts = Counter(normalized)
    for text, count in counts.items():
        if count < DEFAULT_MIN_OCCURRENCES:
            continue
        short_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]
        pat_id = f"{prefix}-{short_hash}"
        for _ in range(count):
            record_observation(
                repo_root=repo_root,
                pattern_id=pat_id,
                trigger=f"Repeated {prefix} ({count}x)",
                learning=f"Recurring pattern detected: {text}",
                domain=domain,
                scope=SCOPE_PROJECT,
                plugin_data_dir=plugin_data_dir,
            )


def _first_line(text: str) -> str:
    stripped = text.strip()
    return stripped.splitlines()[0][:TRANSCRIPT_TEXT_MAX] if stripped else ""


def _tool_result_text(block: Dict[str, Any]) -> str:
    content = block.get("content")
    if isinstance(content, list):
        content = " ".join(str(c.get("text") or "") for c in content if isinstance(c, dict))
    return _first_line(str(content or ""))


def _read_transcript_tail(transcript: Path) -> List[str]:
    with transcript.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        handle.seek(max(0, size - TRANSCRIPT_TAIL_BYTES))
        raw = handle.read().decode("utf-8", errors="replace")
    lines = raw.splitlines()
    return lines[1:] if size > TRANSCRIPT_TAIL_BYTES else lines


def _collect_from_block(block: Dict[str, Any], commands: List[str], errors: List[str]) -> None:
    kind = block.get("type")
    if kind == "tool_use" and block.get("name") in SHELL_TOOL_NAMES:
        tool_input = block.get("input")
        cmd = _first_line(str(tool_input.get(KEY_COMMAND) or "")) if isinstance(tool_input, dict) else ""
        if cmd:
            commands.append(cmd)
    elif kind == "tool_result" and block.get("is_error") is True:
        err = _tool_result_text(block)
        if err:
            errors.append(err)


def extract_transcript_signals(transcript_path: str) -> Tuple[List[str], List[str]]:
    """Extrae comandos de shell y errores de herramientas del transcript JSONL (Claude Code)."""
    commands: List[str] = []
    errors: List[str] = []
    path = Path(transcript_path).expanduser() if transcript_path else None
    if path is None or not path.is_file():
        return commands, errors
    for line in _read_transcript_tail(path):
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        message = record.get("message") if isinstance(record, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict):
                    _collect_from_block(block, commands, errors)
    return commands, errors


def _payload_signals(data: Dict[str, Any]) -> Tuple[Any, Any]:
    commands = data.get("commands")
    errors = data.get("errors")
    if commands is None and errors is None:
        commands, errors = extract_transcript_signals(str(data.get("transcript_path") or ""))
    return commands, errors


def _parse_observation_file(obs_file: Path) -> List[Dict[str, Any]]:
    if not obs_file.is_file():
        return []
    try:
        lines = obs_file.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []

    records: List[Dict[str, Any]] = []
    for line in lines:
        if not line.strip():
            continue
        try:
            parsed = json.loads(line)
            if isinstance(parsed, dict):
                records.append(parsed)
        except json.JSONDecodeError:
            continue
    return records


def _load_observations(repo_root: Path, scope: str, plugin_data_dir: Optional[Path]) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    if scope in (SCOPE_PROJECT, SCOPE_ALL):
        records.extend(_parse_observation_file(repo_root / DIR_AGENTS / DIR_INSTINCTS / OBSERVATIONS_FILENAME))
    if scope in (SCOPE_GLOBAL, SCOPE_ALL):
        records.extend(
            _parse_observation_file(resolve_plugin_data_dir(plugin_data_dir) / DIR_INSTINCTS / OBSERVATIONS_FILENAME)
        )
    return records
