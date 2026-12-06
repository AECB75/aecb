#!/usr/bin/env python3
"""
Higiene complementaria de supply-chain, runners CI y custodia SHA-256 (CA-09).

Complementa `supply_chain_audit.py` sin repetir lockfiles ni Actions SHA:
revisa Dependency Confusion (`.npmrc`, `--extra-index-url`), riesgos en runners
(`self-hosted`, `--privileged`, `pull_request_target`) y manifiestos de custodia SHA-256.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Dict, List, Optional, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import secdev_core_bridge as bridge  # noqa: E402

SEV_HIGH = "HIGH"
SEV_MEDIUM = "MEDIUM"
MANIFEST_DEFAULT_NAME = "CUSTODY_SHA256.json"


@dataclass(frozen=True)
class SupplyFinding:
    rule_id: str
    severity: str
    path: str
    message: str


def _check_npmrc(rel: str, text: str) -> List[SupplyFinding]:
    found: List[SupplyFinding] = []
    lines = text.splitlines()
    has_scoped = any(re.match(r"^\s*@[a-z0-9._-]+:registry\s*=", ln, re.IGNORECASE) for ln in lines)
    has_ignore_scripts = any(re.match(r"^\s*ignore-scripts\s*=\s*true\b", ln, re.IGNORECASE) for ln in lines)
    if not has_scoped and any("registry" in ln.lower() for ln in lines):
        found.append(SupplyFinding("SUP-NPM-SCOPE", SEV_MEDIUM, rel, "Falta alcance '@scope:registry=' en .npmrc (Dependency Confusion)."))
    if not has_ignore_scripts:
        found.append(SupplyFinding("SUP-NPM-SCRIPTS", SEV_MEDIUM, rel, "Falta 'ignore-scripts=true' en .npmrc."))
    return found


def _check_pip(rel: str, text: str) -> List[SupplyFinding]:
    found: List[SupplyFinding] = []
    for line in text.splitlines():
        if "--extra-index-url" in line or re.search(r"^\s*extra-index-url\s*=", line, re.IGNORECASE):
            if "verified-private-scope" not in line.lower():
                found.append(SupplyFinding("SUP-PIP-EXTRA-INDEX", SEV_HIGH, rel,
                                           "Uso de extra-index-url sin verificación de ámbito privado."))
    return found


def _check_workflow(rel: str, text: str) -> List[SupplyFinding]:
    found: List[SupplyFinding] = []
    if re.search(r"runs-on:\s*.*self-hosted", text, re.IGNORECASE) and "ephemeral" not in text.lower():
        found.append(SupplyFinding("SUP-RUNNER-SELF-HOSTED", SEV_HIGH, rel, "Runner self-hosted sin marca de aislamiento ephemeral."))
    if re.search(r"--privileged\b|privileged:\s*true", text, re.IGNORECASE):
        found.append(SupplyFinding("SUP-RUNNER-PRIVILEGED", SEV_HIGH, rel, "Ejecución privilegiada (--privileged) en pipeline."))
    if re.search(r"(?m)^\s*on:\s*pull_request_target\b|pull_request_target\s*:", text) and "environment:" not in text:
        found.append(SupplyFinding("SUP-PR-TARGET", SEV_HIGH, rel, "pull_request_target sin guardrails de environment/permisos."))
    return found


def scan_supply_hygiene(root: Path) -> List[SupplyFinding]:
    resolved = root.resolve()
    findings: List[SupplyFinding] = []
    for path in bridge.iter_repo_files(resolved):
        rel = path.relative_to(resolved).as_posix()
        name = path.name.lower()
        text = path.read_text(encoding=bridge.ENCODING, errors="replace")
        if name == ".npmrc":
            findings.extend(_check_npmrc(rel, text))
        elif re.match(r"requirements.*\.txt$", name) or name in ("pip.conf", "pip.ini"):
            findings.extend(_check_pip(rel, text))
        elif rel.startswith(".github/workflows/") and name.endswith((".yml", ".yaml")):
            findings.extend(_check_workflow(rel, text))
    return findings


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def generate_manifest(evidences_root: Path, out_file: Path) -> Dict[str, str]:
    base = evidences_root.resolve()
    out_resolved = out_file.resolve()
    entries: Dict[str, str] = {}
    for file_path in sorted(p for p in base.rglob("*") if p.is_file() and not p.is_symlink()):
        if file_path.resolve() == out_resolved:
            continue
        rel = file_path.relative_to(base).as_posix()
        entries[rel] = _sha256_file(file_path)
    out_resolved.parent.mkdir(parents=True, exist_ok=True)
    out_resolved.write_text(json.dumps({"algorithm": "sha256", "files": entries}, indent=2) + "\n",
                            encoding=bridge.ENCODING)
    return entries


def verify_manifest(evidences_root: Path, manifest_file: Path) -> List[str]:
    base = evidences_root.resolve()
    try:
        data = json.loads(manifest_file.read_text(encoding=bridge.ENCODING))
        files = data.get("files") if isinstance(data, dict) else None
    except (OSError, ValueError):
        return [f"Manifiesto inválido o ilegible: {manifest_file}"]
    if not isinstance(files, dict):
        return [f"Manifiesto sin diccionario 'files': {manifest_file}"]
    problems: List[str] = []
    for rel, expected_hash in sorted(files.items()):
        try:
            target = bridge.safe_path(base, str(rel))
        except ValueError as exc:
            problems.append(str(exc))
            continue
        if not target.is_file():
            problems.append(f"Evidencia ausente: {rel}")
        elif _sha256_file(target) != str(expected_hash):
            problems.append(f"Integridad SHA-256 alterada: {rel}")
    return problems


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Higiene supply-chain y custodia SHA-256 (aecb-secdev).")
    sub = parser.add_subparsers(dest="cmd", required=True)
    s_scan = sub.add_parser("scan")
    s_scan.add_argument("--root", type=Path, default=Path.cwd())
    s_scan.add_argument("--json", action="store_true")
    s_gen = sub.add_parser("generate-manifest")
    s_gen.add_argument("--root", type=Path, required=True)
    s_gen.add_argument("--out", type=Path, default=None)
    s_ver = sub.add_parser("verify-manifest")
    s_ver.add_argument("--root", type=Path, required=True)
    s_ver.add_argument("--manifest", type=Path, required=True)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    bridge.configure_stdout()
    args = _build_parser().parse_args(argv)
    bridge.emit_degraded_notice(start=args.root)
    if args.cmd == "scan":
        findings = scan_supply_hygiene(args.root)
        if args.json:
            print(json.dumps({"count": len(findings), "findings": [asdict(f) for f in findings]},
                             indent=2, ensure_ascii=False))
        elif not findings:
            print("[secdev-supply] PASS: sin hallazgos complementarios.")
        else:
            for item in findings:
                print(f"[secdev-supply] {item.severity} {item.rule_id} {item.path}: {item.message}")
        return 1 if findings else 0
    if args.cmd == "generate-manifest":
        out = args.out or (args.root / MANIFEST_DEFAULT_NAME)
        entries = generate_manifest(args.root, out)
        print(f"[secdev-supply] Manifiesto SHA-256 generado con {len(entries)} evidencia(s): {out}")
        return 0
    problems = verify_manifest(args.root, args.manifest)
    for err in problems:
        print(f"[secdev-supply] FAIL: {err}")
    if not problems:
        print("[secdev-supply] PASS: custodia SHA-256 íntegra.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
