#!/usr/bin/env python3
"""
Gobernanza de seguridad del repo (security_governance.py).

- ``EXCEPTIONS.md``: excepciones a controles o CVE. Una entrada no vale si está
  caducada, no tiene ``compensating_control`` o ``owner == approver`` (con
  ``require_separation_of_duties``, activo por defecto).
- ``VERIFICATION_MATRIX.md`` (puerta ``release-gate``): el candidato es el
  triplete ``git_commit``, ``artifact`` y ``policy_sha256``. Si ``git_commit`` no
  es el ``HEAD`` actual o ``policy_sha256`` no es el SHA-256 de
  ``.governance/aecb-security.json`` (``none`` si no existe), las evidencias
  están obsoletas y todos los controles pasan a ``Pendiente``. Estados:
  ``Cumple``, ``Incumple``, ``Pendiente`` y ``No aplicable`` (con
  justificación). Un control obligatorio ``Cumple`` necesita prueba positiva y
  negativa. Decisión sin promedios: un obligatorio ``Incumple`` o ``Pendiente``
  => ``BLOQUEAR``; solo opcionales abiertos => ``APROBAR CON CONDICIONES``;
  si no, ``APROBAR``.
- ``doctor_findings``: el check DOC-18 de los dos doctores (política cargada con
  la regla "solo endurecer" de security_policy.py más las excepciones).

Uso::

    python security_governance.py check [--repo <raíz>]
    python security_governance.py release-gate [--repo <raíz>] [--json]

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import unicodedata
from typing import Callable, Dict, List, Mapping, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import security_policy as sp  # noqa: E402

ENCODING = "utf-8"
COL_CONTROL = "control_or_cve"
COL_COMPENSATING = "compensating_control"
EXCEPTION_COLUMNS: Tuple[str, ...] = (
    "id", COL_CONTROL, "justification", "risk", COL_COMPENSATING,
    "owner", "approver", "review_date", "expiry_date", "remediation_plan",
)
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CVE_OR_SCA_RE = re.compile(r"^(?:CVE-\d{4}-\d{4,}|SC-SCA\b)", re.IGNORECASE)
_VEX_EVIDENCE_RE = re.compile(r"\b(?:vex:|not_affected|unreachable|reachability:|no_alcanzable|vex\s*=)", re.IGNORECASE)


@dataclass(frozen=True)
class ExceptionEntry:
    """Una fila de EXCEPTIONS.md."""
    values: Tuple[Tuple[str, str], ...]
    line: int

    def get(self, key: str) -> str:
        return dict(self.values).get(key, "")


def _cells(line: str) -> List[str]:
    return [c.strip().strip("`").strip() for c in line.strip().strip("|").split("|")]


def parse_exceptions(text: str) -> Tuple[List[ExceptionEntry], List[str]]:
    """Lee la primera tabla con columna ``id`` y ``control_or_cve``."""
    entries: List[ExceptionEntry] = []
    header: List[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.lstrip().startswith("|"):
            if header and entries:
                break
            continue
        cells = _cells(line)
        if not header:
            lowered = [c.lower() for c in cells]
            if "id" in lowered and COL_CONTROL in lowered:
                header = lowered
            continue
        if all(set(c) <= set("-: ") for c in cells):
            continue
        entries.append(ExceptionEntry(tuple(zip(header, cells)), number))
    if not header:
        return [], []
    missing = [c for c in EXCEPTION_COLUMNS if c not in header]
    return entries, ([f"faltan columnas: {', '.join(missing)}"] if missing else [])


def _parse_date(raw: str) -> Optional[dt.date]:
    if not _DATE_RE.match(raw):
        return None
    try:
        return dt.date.fromisoformat(raw)
    except ValueError:
        return None


def entry_problems(entry: ExceptionEntry, today: dt.date, policy: sp.SecurityPolicy) -> List[str]:
    ref = f"{entry.get('id') or '?'} (línea {entry.line})"
    problems = []
    expiry = _parse_date(entry.get("expiry_date"))
    if expiry is None:
        problems.append(f"{ref}: expiry_date ausente o no es AAAA-MM-DD")
    elif expiry < today:
        problems.append(f"{ref}: caducada el {expiry.isoformat()}")
    if not entry.get(COL_COMPENSATING) or entry.get(COL_COMPENSATING) in ("-", "—"):
        problems.append(f"{ref}: sin control compensatorio")
    owner, approver = entry.get("owner").lower(), entry.get("approver").lower()
    if policy.require_separation_of_duties and owner and owner == approver:
        problems.append(f"{ref}: owner y approver son la misma persona")
    control = entry.get(COL_CONTROL)
    if not control:
        problems.append(f"{ref}: sin control_or_cve")
    elif policy.require_vex_or_reachability_for_waiver and _CVE_OR_SCA_RE.match(control):
        vex_col = entry.get("vex_or_reachability")
        combined = f"{vex_col} {entry.get('justification')} {entry.get(COL_COMPENSATING)}"
        if (not vex_col or vex_col in ("-", "—")) and not _VEX_EVIDENCE_RE.search(combined):
            problems.append(f"{ref}: falta evidencia VEX o análisis de alcanzabilidad para {control}")
    return problems


def exceptions_report(root: Path, policy: sp.SecurityPolicy,
                      today: Optional[dt.date] = None) -> Tuple[List[ExceptionEntry], List[str], frozenset]:
    """(entradas, problemas, controles exceptuados con una excepción válida)."""
    path = root / policy.exceptions_file
    if not path.is_file():
        return [], [], frozenset()
    entries, problems = parse_exceptions(path.read_text(encoding=ENCODING, errors="replace"))
    day = today or dt.date.today()
    waived = set()
    for entry in entries:
        found = entry_problems(entry, day, policy)
        problems.extend(found)
        if not found:
            waived.add(entry.get(COL_CONTROL))
    return entries, problems, frozenset(waived)


# --------------------------------------------------------------------------- doctor (DOC-18)


def doctor_findings(start: Optional[Path] = None,
                    environ: Optional[Mapping[str, str]] = None) -> Tuple[str, str, List[str]]:
    """(estado, mensaje, evidencias) para DOC-18."""
    root_dir = sp._git_root(start or Path.cwd())
    loaded = sp.load_policy(root_dir, environ)
    if not loaded.declared:
        return sp.STATUS_SKIP, "Sin política de seguridad declarada (modo warn por defecto).", []
    policy = loaded.policy
    _entries, problems, _waived = exceptions_report(root_dir, policy)
    evidence = [f"error: {e}" for e in loaded.errors]
    evidence += [f"ignorado (solo endurecer): {i}" for i in loaded.ignored]
    evidence += [f"excepción: {p}" for p in problems]
    summary = f"modo {policy.mode}, fail-closed {'sí' if policy.fail_closed else 'no'}"
    if loaded.errors or (problems and policy.enforcing):
        return sp.STATUS_FAIL, f"Política de seguridad con errores ({summary}).", evidence
    if evidence:
        return sp.STATUS_WARN, f"Política de seguridad con avisos ({summary}).", evidence
    return sp.STATUS_PASS, f"Política de seguridad válida ({summary}).", evidence


# --------------------------------------------------------------------------- release-gate

STATE_OK = "Cumple"
STATE_FAIL = "Incumple"
STATE_PENDING = "Pendiente"
STATE_NA = "No aplicable"
STATES: Tuple[str, ...] = (STATE_OK, STATE_FAIL, STATE_PENDING, STATE_NA)
DECISION_APPROVE = "APROBAR"
DECISION_CONDITIONS = "APROBAR CON CONDICIONES"
DECISION_BLOCK = "BLOQUEAR"
NO_POLICY = "none"
COL_MANDATORY = "obligatorio"
_YES = ("sí", "si", "yes", "true", "x", COL_MANDATORY)
_EMPTY = ("", "-", "—", "n/a")


@dataclass(frozen=True)
class Control:
    """Un control de la matriz ya evaluado."""
    control_id: str
    name: str
    mandatory: bool
    state: str
    reason: str = ""


@dataclass(frozen=True)
class GateResult:
    decision: str
    stale: Tuple[str, ...]
    controls: Tuple[Control, ...]
    problems: Tuple[str, ...]


def _tables(text: str) -> List[List[Dict[str, str]]]:
    """Todas las tablas Markdown como listas de filas {cabecera: celda}."""
    tables: List[List[Dict[str, str]]] = []
    header: List[str] = []
    rows: List[Dict[str, str]] = []
    for line in text.splitlines() + [""]:
        if not line.lstrip().startswith("|"):
            if header:
                tables.append(rows)
            header, rows = [], []
            continue
        cells = _cells(line)
        if not header:
            header = [_plain(c) for c in cells]
        elif not all(set(c) <= set("-: ") for c in cells):
            rows.append(dict(zip(header, cells)))
    return tables


def _plain(text: str) -> str:
    """Cabecera sin tildes y en minúsculas (``Justificación`` -> ``justificacion``)."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).replace(" ", "_")


def _table_with(tables: List[List[Dict[str, str]]], column: str) -> List[Dict[str, str]]:
    return next((rows for rows in tables if rows and column in rows[0]), [])


def policy_sha256(root: Path) -> str:
    path = root / sp.POLICY_FILE
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else NO_POLICY


def git_head(root: Path) -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(root), capture_output=True,  # noqa: S603,S607
                             text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def _stale(candidate: Dict[str, str], head: str, policy_hash: str) -> List[str]:
    stale = []
    commit = candidate.get("git_commit", "").lower()
    if len(commit) < 7 or not head.lower().startswith(commit):
        stale.append(f"git_commit '{commit or '?'}' no es HEAD ({head[:12] or '?'})")
    if candidate.get("policy_sha256", "").lower() != policy_hash:
        stale.append(f"policy_sha256 no coincide con la política actual ({policy_hash[:12]})")
    if candidate.get("artifact", "").strip().lower() in _EMPTY:
        stale.append("artifact vacío")
    return stale


def _evaluate(row: Dict[str, str], stale: bool) -> Control:
    mandatory = row.get(COL_MANDATORY, "").strip().lower() in _YES
    state = next((s for s in STATES if s.lower() == row.get("estado", "").strip().lower()), "")
    name, cid = row.get("control", ""), row.get("id", "")
    if not state:
        return Control(cid, name, mandatory, STATE_PENDING, f"estado '{row.get('estado', '')}' no válido")
    if stale:
        return Control(cid, name, mandatory, STATE_PENDING, "evidencias de otro candidato")
    if state == STATE_NA and row.get("justificacion", "").strip().lower() in _EMPTY:
        return Control(cid, name, mandatory, STATE_PENDING, "No aplicable sin justificación")
    tests = (row.get("prueba_positiva", ""), row.get("prueba_negativa", ""))
    if state == STATE_OK and mandatory and any(x.strip().lower() in _EMPTY for x in tests):
        return Control(cid, name, mandatory, STATE_PENDING, "falta prueba positiva o negativa")
    return Control(cid, name, mandatory, state)


def evaluate_matrix(text: str, head: str, policy_hash: str) -> GateResult:
    tables = _tables(text)
    candidate_rows = _table_with(tables, "git_commit")
    control_rows = _table_with(tables, "estado")
    problems = []
    if not candidate_rows:
        problems.append("falta la tabla del candidato (git_commit, artifact, policy_sha256)")
    if not control_rows:
        problems.append("falta la tabla de controles")
    stale = _stale(candidate_rows[0], head, policy_hash) if candidate_rows else ["sin candidato"]
    controls = tuple(_evaluate(row, bool(stale)) for row in control_rows)
    open_states = (STATE_FAIL, STATE_PENDING)
    if problems or any(c.mandatory and c.state in open_states for c in controls) \
            or not any(c.mandatory for c in controls):
        decision = DECISION_BLOCK
    elif any(c.state in open_states for c in controls):
        decision = DECISION_CONDITIONS
    else:
        decision = DECISION_APPROVE
    if controls and not any(c.mandatory for c in controls):
        problems.append("ningún control obligatorio declarado")
    return GateResult(decision, tuple(stale), controls, tuple(problems))


def release_gate(root: Path, environ: Optional[Mapping[str, str]] = None,
                 head_of: Callable[[Path], str] = git_head) -> GateResult:
    policy = sp.load_policy(root, environ).policy
    path = root / policy.verification_matrix
    if not path.is_file():
        return GateResult(DECISION_BLOCK, (), (), (f"no existe {policy.verification_matrix}",))
    return evaluate_matrix(path.read_text(encoding=ENCODING, errors="replace"), head_of(root), policy_sha256(root))


def _print_gate(result: GateResult) -> None:
    for item in result.problems + result.stale:
        print(f"  - {item}")
    for c in result.controls:
        flag = "obligatorio" if c.mandatory else "opcional"
        print(f"  [{c.state}] {c.control_id} {c.name} ({flag}){': ' + c.reason if c.reason else ''}")
    print(f"[release-gate] Decisión: {result.decision}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding=ENCODING)
    parser = argparse.ArgumentParser(description="Política y excepciones de seguridad (DOC-18).")
    parser.add_argument("command", choices=("check", "release-gate"))
    parser.add_argument("--repo", type=Path, default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "release-gate":
        result = release_gate(sp._git_root(args.repo or Path.cwd()))  # noqa: SLF001
        if args.json:
            print(json.dumps(asdict(result), indent=2, ensure_ascii=False))
        else:
            _print_gate(result)
        return 1 if result.decision == DECISION_BLOCK else 0
    status, message, evidence = doctor_findings(args.repo or Path.cwd())
    print(f"[security] {status} {message}")
    for line in evidence:
        print(f"  - {line}")
    return 1 if status == sp.STATUS_FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
