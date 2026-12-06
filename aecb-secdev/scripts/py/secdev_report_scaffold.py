#!/usr/bin/env python3
"""
Generador y validador de plantillas seguras con filtro anti-PII/secretos (CA-11).

Genera los artefactos normalizados de `aecb-secdev/templates/` en una ruta
segura, enmascarando credenciales o PII antes de guardar y exigiendo contención
previa si un rollback reintroduce una vulnerabilidad conocida.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys
from typing import Dict, List, Mapping, Optional, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import secdev_core_bridge as bridge  # noqa: E402

KIND_ROLLBACK = "rollback"
CMD_SCAFFOLD = "scaffold"
TEMPLATES_DIR = _HERE.parent.parent / "templates"
TEMPLATE_FILES: Dict[str, str] = {
    "scope": "TEMPLATE_SECURITY_REQUIREMENT_AND_SCOPE.md",
    "risk": "TEMPLATE_RISK_AND_PRIVACY_INVENTORY.md",
    KIND_ROLLBACK: "TEMPLATE_FIX_RECORD_AND_ROLLBACK.md",
    "acta": "TEMPLATE_VERIFICATION_REPORT_AND_ACTA.md",
    "custody": "TEMPLATE_EVIDENCE_CUSTODY_MANIFEST.md",
}

_FALLBACK_ROLLBACK = (
    "# Ficha de Corrección y Tarjeta de Rollback Seguro\n\n"
    "- ¿Qué vulnerabilidad corrige?: {{VULN_FIXED}}\n"
    "- ¿Se reintroduce vulnerabilidad conocida al revertir?: {{PRIOR_VULN_REOPENED}}\n"
    "- Contención previa obligatoria (flag/WAF/desactivación flujo): {{CONTAINMENT_MEASURE}}\n"
    "- ¿Requiere rebuild o artefacto nuevo?: {{REBUILD_NEEDED}}\n\n"
    "## Notas\n\n{{NOTES}}\n"
)

_EMPTY_VALUES = frozenset({"", "-", "—", "n/a", "none", "ninguna", "pendiente"})
_PLACEHOLDER_RE = re.compile(r"\{\{[A-Za-z0-9_]+\}\}")
_REINTRODUCE_LINE_RE = re.compile(r"reintroduce\s+vulnerabilidad[^:\n]*:\s*(.*)", re.IGNORECASE)
_REINTRODUCE_RE = re.compile(r"reintroduce\s+vulnerabilidad[^:\n]*:\s*(sí|si|yes|true)\b", re.IGNORECASE)
_CONTAINMENT_RE = re.compile(r"contención\s+previa[^:\n]*:\s*(.*)", re.IGNORECASE)

redact_sensitive = bridge.redact_sensitive


def _load_template(kind: str) -> str:
    if kind not in TEMPLATE_FILES:
        raise ValueError(f"Tipo de plantilla desconocido '{kind}'. Opciones: {', '.join(sorted(TEMPLATE_FILES))}")
    path = TEMPLATES_DIR / TEMPLATE_FILES[kind]
    if path.is_file():
        return path.read_text(encoding=bridge.ENCODING)
    if kind in (KIND_ROLLBACK, "fix"):
        return _FALLBACK_ROLLBACK
    return f"# Artefacto `{kind}`\n\n{{{{NOTES}}}}\n"


def scaffold_template(kind: str, dest_dir: Path, filename: str,
                      replacements: Optional[Mapping[str, str]] = None) -> Path:
    resolved_kind = KIND_ROLLBACK if kind == "fix" else kind
    content = _load_template(resolved_kind)
    for key, raw_val in (replacements or {}).items():
        clean_val, _ = bridge.redact_sensitive(str(raw_val))
        content = content.replace(f"{{{{{key}}}}}", clean_val)
    content, _ = bridge.redact_sensitive(content)
    target = bridge.safe_path(dest_dir, filename)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding=bridge.ENCODING)
    return target


def find_pending_placeholders(text: str) -> List[str]:
    """Devuelve los placeholders ``{{...}}`` pendientes de rellenar en ``text``."""
    return sorted(set(_PLACEHOLDER_RE.findall(text or "")))


def validate_rollback_markdown(text: str) -> List[str]:
    """Comprueba que un rollback de vulnerabilidad declara contención previa real sin placeholders pendientes."""
    issues: List[str] = []
    raw = text or ""
    reopens_line = _REINTRODUCE_LINE_RE.search(raw)
    if reopens_line is not None and _PLACEHOLDER_RE.search(reopens_line.group(1)):
        issues.append("Respuesta de reintroducción de vulnerabilidad sin rellenar (placeholder pendiente).")
    reopens = bool(_REINTRODUCE_RE.search(raw))
    match = _CONTAINMENT_RE.search(raw)
    containment = (match.group(1).strip() if match else "")
    if match is None:
        issues.append("Falta la respuesta obligatoria de contención previa al rollback.")
    elif _PLACEHOLDER_RE.search(containment):
        issues.append("Medida de contención previa sin rellenar (placeholder pendiente).")
    elif reopens and containment.lower() in _EMPTY_VALUES:
        issues.append("Rollback reintroduce vulnerabilidad conocida sin medida de contención previa.")
    return issues


def main(argv: Optional[Sequence[str]] = None) -> int:
    bridge.configure_stdout()
    parser = argparse.ArgumentParser(description="Generador/validador de plantillas y rollback (aecb-secdev).")
    sub = parser.add_subparsers(dest="cmd", required=True)
    s_gen = sub.add_parser(CMD_SCAFFOLD)
    s_gen.add_argument("--kind", required=True, choices=tuple(TEMPLATE_FILES))
    s_gen.add_argument("--dest", type=Path, required=True)
    s_gen.add_argument("--out", required=True)
    s_rb = sub.add_parser("check-rollback")
    s_rb.add_argument("--text-file", type=Path, required=True)
    args = parser.parse_args(argv)
    start_path = args.dest if args.cmd == CMD_SCAFFOLD else args.text_file.parent
    bridge.emit_degraded_notice(start=start_path)
    if args.cmd == CMD_SCAFFOLD:
        written = scaffold_template(args.kind, args.dest, args.out)
        print(f"[secdev-scaffold] Generada plantilla sanitizada: {written}")
        return 0
    if not args.text_file.is_file():
        print(f"[secdev-scaffold] FAIL: no existe {args.text_file}")
        return 1
    issues = validate_rollback_markdown(args.text_file.read_text(encoding=bridge.ENCODING, errors="replace"))
    for err in issues:
        print(f"[secdev-scaffold] FAIL: {err}")
    if not issues:
        print("[secdev-scaffold] PASS: tarjeta de rollback seguro válida.")
    return 1 if issues else 0


if __name__ == "__main__":
    sys.exit(main())
