#!/usr/bin/env python3
"""
SECURITY.md como código (security_md.py).

Genera y valida el ``SECURITY.md`` de un repo (y la ficha de cada componente)
desde su manifiesto ``.governance/security-surface.json`` y las plantillas
canónicas ``SECURITY.md.tmpl`` y ``SECURITY.component.md.tmpl`` de aecb.

Reglas de ``check``:

- SM-01 Presencia: existe el ``SECURITY.md`` raíz y el de cada componente con ``path``.
- SM-02 Deriva: cada fichero coincide con lo que genera el manifiesto.
- SM-03 Fuga: ni los ficheros ni el manifiesto llevan valores con forma de
  secreto, correos, IPs públicas ni las cadenas prohibidas de la capa de
  confianza (clave ``security.forbidden_strings`` de ``env.json`` o
  ``AECB_SECURITY_FORBIDDEN``, separadas por ``;``). Las cadenas de confianza
  nunca se imprimen.
- SM-04 Caducidad: ``reviewed`` + ``review_days`` no ha pasado (WARN).
- SM-05 Cobertura: cada nombre que capturan las reglas ``coverage`` (p. ej.
  routers de Traefik en ``platform/tofu``) pertenece a algún componente o a
  ``coverage_ignore`` (WARN, o FAIL con ``"level": "fail"``).

Uso::

    python security_md.py write [--repo <raíz>]
    python security_md.py check [--repo <raíz>] [--json]

Sale con 1 si alguna regla da FAIL. Sin manifiesto, WARN y 0.
``doctor_findings`` es el check DOC-21 de los dos doctores.

Solo stdlib. Se espeja en aecb-cc/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import datetime as dt
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

ENCODING = "utf-8"
SCHEMA_VERSION = 1
MANIFEST = Path(".governance") / "security-surface.json"
ROOT_FILE = "SECURITY.md"
ROOT_TEMPLATE = "SECURITY.md.tmpl"
COMPONENT_TEMPLATE = "SECURITY.component.md.tmpl"
FORBIDDEN_VAR = "AECB_SECURITY_FORBIDDEN"
DEFAULT_REVIEW_DAYS = 90

STATUS_PASS = "PASS"
STATUS_WARN = "WARN"
STATUS_FAIL = "FAIL"
STATUS_SKIP = "SKIP"

CHANNEL_PVR = "pvr"
CHANNEL_ISSUE = "issue"
NONE_TEXT = "_Ninguno._"

KEY_SECURITY = "security"
KEY_TEMPLATES = "templates"
KEY_PROJECT = "project"
KEY_REVIEWED = "reviewed"
KEY_CHANNEL = "channel"
KEY_SECRETS = "secrets"

_HERE = Path(__file__).resolve().parent
TEMPLATE_DIRS: Tuple[Path, ...] = (
    _HERE.parent.parent / KEY_TEMPLATES / "lifecycle" / KEY_SECURITY,  # plugin aecb-cc
    _HERE.parent.parent / "doc" / "00-governance" / KEY_TEMPLATES / KEY_SECURITY,  # repo aecb
)
# Repos que copian el script (p. ej. home-lab en scripts/py/aecb/): plantillas en su propio doc/.
REPO_TEMPLATE_DIR = Path("doc") / "00-governance" / KEY_TEMPLATES / KEY_SECURITY

_SECRET_PATTERNS: Tuple[Tuple[str, "re.Pattern[str]"], ...] = (
    ("token de GitHub", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}")),
    ("clave de AWS", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("clave de API sk-", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")),
    ("token de Slack", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("clave privada PEM", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
)
_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)\b")
_ALLOWED_EMAIL_DOMAINS = ("example.com", "example.org", "example.net", "users.noreply.github.com")
_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")


@dataclass(frozen=True)
class Finding:
    rule: str
    level: str
    path: str
    message: str


@dataclass(frozen=True)
class Report:
    status: str
    message: str
    findings: Tuple[Finding, ...] = ()

    def evidence(self) -> List[str]:
        return [f"{f.rule} {f.level} {f.path}: {f.message}" for f in self.findings]


class ManifestError(ValueError):
    """El manifiesto no se puede usar."""


# --------------------------------------------------------------------------- utilidades


def _git_root(start: Path) -> Path:
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=str(start), capture_output=True,
                             text=True, encoding=ENCODING, check=False, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return start.resolve()
    top = out.stdout.strip()
    return Path(top) if out.returncode == 0 and top else start.resolve()


def _cell(value: Any) -> str:
    text = ", ".join(str(v) for v in value) if isinstance(value, (list, tuple)) else str(value or "")
    text = " ".join(text.split()).replace("|", "\\|")
    return text or "—"


def _code_list(values: Iterable[Any]) -> str:
    items = [f"`{v}`" for v in values if str(v).strip()]
    return ", ".join(items) if items else "—"


def _bullets(values: Iterable[Any]) -> str:
    items = [f"- {str(v).strip()}" for v in values if str(v).strip()]
    return "\n".join(items) if items else NONE_TEXT


def _issue_ref(ref: Any) -> str:
    if isinstance(ref, int) or (isinstance(ref, str) and ref.isdigit()):
        return f"#{ref}"
    return str(ref)


def _issues(values: Iterable[Any]) -> str:
    refs = [_issue_ref(v) for v in values]
    return ", ".join(refs) if refs else "—"


def _fill(template: str, values: Mapping[str, str]) -> str:
    text = _PLACEHOLDER.sub(lambda m: values.get(m.group(1), ""), template)
    lines = [line.rstrip() for line in text.splitlines()]
    out: List[str] = []
    for line in lines:  # sin dobles líneas en blanco (MD012) cuando una sección opcional queda vacía
        if not line and out and not out[-1]:
            continue
        out.append(line)
    return "\n".join(out).strip() + "\n"


# --------------------------------------------------------------------------- manifiesto


def load_manifest(root: Path) -> Optional[Dict[str, Any]]:
    path = root / MANIFEST
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding=ENCODING))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise ManifestError(f"{MANIFEST.as_posix()} ilegible o no es JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ManifestError(f"{MANIFEST.as_posix()} debe ser un objeto JSON.")
    if data.get("schema_version") != SCHEMA_VERSION:
        raise ManifestError(f"schema_version {data.get('schema_version')!r} no soportado (se espera {SCHEMA_VERSION}).")
    for key in (KEY_PROJECT, KEY_REVIEWED, KEY_CHANNEL):
        if not data.get(key):
            raise ManifestError(f"falta la clave obligatoria {key!r}.")
    if data[KEY_CHANNEL] not in (CHANNEL_PVR, CHANNEL_ISSUE):
        raise ManifestError(f"{KEY_CHANNEL} debe ser {CHANNEL_PVR!r} o {CHANNEL_ISSUE!r}.")
    _parse_date(data[KEY_REVIEWED])
    ids = [c.get("id") for c in components(data)]
    if any(not i for i in ids) or len(set(ids)) != len(ids):
        raise ManifestError("cada componente necesita un 'id' único.")
    return data


def components(manifest: Mapping[str, Any]) -> List[Dict[str, Any]]:
    raw = manifest.get("components") or []
    return [c for c in raw if isinstance(c, dict)]


def _parse_date(raw: Any) -> dt.date:
    try:
        return dt.date.fromisoformat(str(raw))
    except ValueError as exc:
        raise ManifestError(f"fecha no válida {raw!r} (formato AAAA-MM-DD).") from exc


# --------------------------------------------------------------------------- render


def template_dir(dirs: Sequence[Path] = TEMPLATE_DIRS) -> Optional[Path]:
    for folder in dirs:
        if (folder / ROOT_TEMPLATE).is_file() and (folder / COMPONENT_TEMPLATE).is_file():
            return folder
    return None


def _channel_text(manifest: Mapping[str, Any]) -> str:
    repo = str(manifest.get("repo") or "")
    if manifest[KEY_CHANNEL] == CHANNEL_PVR:
        where = f"[Report a vulnerability](https://github.com/{repo}/security/advisories/new)" if repo \
            else "**Security → Report a vulnerability**"
        return (f"Usa el reporte privado de GitHub: {where}. Solo el mantenedor ve el informe hasta que se "
                "publique el aviso. No abras una issue pública ni un PR con los detalles.")
    return ("El repositorio es privado, así que GitHub no ofrece reporte privado: abre una issue con el label "
            "`security`. Solo los colaboradores la ven. Pon los detalles explotables en un comentario aparte "
            "o en las evidencias sanitizadas de `doc/00-governance/security/evidences/`, nunca en el título.")


def _supported_text(manifest: Mapping[str, Any]) -> str:
    rows = manifest.get("supported") or []
    if isinstance(rows, str):
        return rows
    lines = ["| Versión | Soportada |", "| :--- | :--- |"]
    for row in rows:
        if isinstance(row, dict):
            lines.append(f"| {_cell(row.get('version'))} | {'Sí' if row.get('supported') else 'No'} |")
    return "\n".join(lines) if len(lines) > 2 else NONE_TEXT


def _link(component: Mapping[str, Any]) -> str:
    name = f"`{component['id']}`"
    path = str(component.get("path") or "").strip("/")
    return f"[{name}]({path}/{ROOT_FILE})" if path else name


def _surface_text(manifest: Mapping[str, Any]) -> str:
    comps = components(manifest)
    if not comps:
        return NONE_TEXT
    lines = ["| Componente | Exposición | Autenticación | Datos |", "| :--- | :--- | :--- | :--- |"]
    for comp in comps:
        lines.append(f"| {_link(comp)} | {_cell(comp.get('exposure'))} | {_cell(comp.get('auth'))} "
                     f"| {_cell(comp.get('data'))} |")
    return "\n".join(lines)


def _secrets_text(manifest: Mapping[str, Any]) -> str:
    secrets = manifest.get(KEY_SECRETS) or {}
    parts = [str(secrets.get("store") or "Ningún secreto vive en el repositorio.")]
    rotation = str(secrets.get("rotation") or "").strip()
    if rotation:
        parts.append(rotation)
    rows = [(comp["id"], comp.get(KEY_SECRETS) or []) for comp in components(manifest) if comp.get(KEY_SECRETS)]
    extra = secrets.get("names") or []
    if extra:
        rows.insert(0, (str(manifest[KEY_PROJECT]), extra))
    if rows:
        table = ["| Componente | Variables (solo nombres) |", "| :--- | :--- |"]
        table += [f"| `{cid}` | {_code_list(names)} |" for cid, names in rows]
        parts.append("\n".join(table))
    return "\n\n".join(parts)


def _risks_text(manifest: Mapping[str, Any]) -> str:
    parts: List[str] = []
    exceptions = str(manifest.get("exceptions_file") or "").strip()
    if exceptions:
        parts.append(f"Las excepciones aprobadas, con caducidad y control compensatorio, están en [`{exceptions}`]({exceptions}).")
    risks = manifest.get("risks") or []
    if risks:
        parts.append(_bullets(risks))
    issues = manifest.get("issues") or []
    if issues:
        parts.append(f"Issues de seguridad abiertas: {_issues(issues)}.")
    return "\n\n".join(parts) if parts else NONE_TEXT


def render(manifest: Mapping[str, Any], tmpl_dir: Path) -> Dict[str, str]:
    """{ruta relativa: contenido} del SECURITY.md raíz y de cada componente con ``path``."""
    root_tmpl = (tmpl_dir / ROOT_TEMPLATE).read_text(encoding=ENCODING)
    comp_tmpl = (tmpl_dir / COMPONENT_TEMPLATE).read_text(encoding=ENCODING)
    scope = manifest.get("scope") or {}
    controls = manifest.get("controls") or []
    files = {ROOT_FILE: _fill(root_tmpl, {
        KEY_PROJECT: str(manifest[KEY_PROJECT]),
        KEY_REVIEWED: str(manifest[KEY_REVIEWED]),
        "scope_in": _bullets(scope.get("in") or []),
        "scope_out": _bullets(scope.get("out") or []),
        "supported": _supported_text(manifest),
        KEY_CHANNEL: _channel_text(manifest),
        "surface": _surface_text(manifest),
        KEY_SECRETS: _secrets_text(manifest),
        "risks": _risks_text(manifest),
        "controls": "\n".join(f"- {c}" for c in controls),
    })}
    for comp in components(manifest):
        path = str(comp.get("path") or "").strip("/")
        if not path:
            continue
        depth = len(Path(path).parts)
        files[f"{path}/{ROOT_FILE}"] = _fill(comp_tmpl, {
            KEY_REVIEWED: str(manifest[KEY_REVIEWED]),
            "component": str(comp["id"]),
            "summary": str(comp.get("summary") or ""),
            "root_link": "../" * depth + ROOT_FILE,
            "exposure": _cell(comp.get("exposure")),
            "auth": _cell(comp.get("auth")),
            "data": _cell(comp.get("data")),
            KEY_SECRETS: _code_list(comp.get(KEY_SECRETS) or []),
            "issues": _issues(comp.get("issues") or []),
        })
    return files


# --------------------------------------------------------------------------- fugas (SM-03)


def trusted_forbidden(root: Path, environ: Optional[Mapping[str, str]] = None) -> List[str]:
    """Cadenas prohibidas de la capa de confianza (máquina), nunca del repo."""
    env = os.environ if environ is None else environ
    found = [s.strip() for s in str(env.get(FORBIDDEN_VAR, "")).split(";") if s.strip()]
    try:
        import aecb_config  # noqa: PLC0415 - mismo directorio

        cfg = aecb_config.load(root, environ)
        section = cfg.env.data.get(KEY_SECURITY)
        if isinstance(section, Mapping):
            found += [str(s).strip() for s in section.get("forbidden_strings") or [] if str(s).strip()]
    except Exception:  # noqa: BLE001 - la capa de confianza es opcional
        return found
    return found


def _is_public_ipv4(value: str) -> bool:
    try:
        return ipaddress.ip_address(value).is_global
    except ValueError:
        return False


def _line_leaks(lineno: int, line: str, forbidden: Sequence[str]) -> List[str]:
    problems = [f"línea {lineno}: {label}" for label, pattern in _SECRET_PATTERNS if pattern.search(line)]
    for match in _EMAIL.finditer(line):
        domain = match.group(1).lower()
        if not any(domain == d or domain.endswith("." + d) for d in _ALLOWED_EMAIL_DOMAINS):
            problems.append(f"línea {lineno}: correo {match.group(0)}")
    for match in _IPV4.finditer(line):
        if _is_public_ipv4(match.group(0)):
            problems.append(f"línea {lineno}: IP pública {match.group(0)}")
    lowered = line.lower()
    problems.extend(
        f"línea {lineno}: cadena prohibida de confianza n.º {idx}"
        for idx, value in enumerate(forbidden, 1)
        if value.lower() in lowered
    )
    return problems


def leaks(text: str, forbidden: Sequence[str] = ()) -> List[str]:
    """Descripciones de lo que filtra ``text`` (sin repetir el valor de confianza)."""
    problems: List[str] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        problems.extend(_line_leaks(lineno, line, forbidden))
    return problems


# --------------------------------------------------------------------------- cobertura (SM-05)


def _scan_coverage_matches(root: Path, glob_pattern: str, pattern: "re.Pattern[str]") -> Dict[str, str]:
    seen: Dict[str, str] = {}
    for path in sorted(root.glob(glob_pattern)):
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding=ENCODING)
        except (OSError, UnicodeDecodeError):
            continue
        rel = path.relative_to(root).as_posix()
        for match in pattern.finditer(text):
            name = match.group(1) if pattern.groups else match.group(0)
            seen.setdefault(name, rel)
    return seen


def _coverage_rule_findings(root: Path, rule: Any, declared: set) -> List[Finding]:
    if not isinstance(rule, dict) or not rule.get("glob") or not rule.get("pattern"):
        return [Finding("SM-05", STATUS_FAIL, MANIFEST.as_posix(), "regla de coverage sin glob o pattern.")]
    level = STATUS_FAIL if str(rule.get("level")).lower() == "fail" else STATUS_WARN
    try:
        pattern = re.compile(str(rule["pattern"]))
    except re.error as exc:
        return [Finding("SM-05", STATUS_FAIL, MANIFEST.as_posix(), f"pattern no válido: {exc}")]
    seen = _scan_coverage_matches(root, str(rule["glob"]), pattern)
    return [
        Finding("SM-05", level, seen[name], f"{name!r} no pertenece a ningún componente del manifiesto.")
        for name in sorted(set(seen) - declared)
    ]


def coverage_findings(root: Path, manifest: Mapping[str, Any]) -> List[Finding]:
    declared = {str(r) for comp in components(manifest) for r in comp.get("routers") or []}
    declared |= {str(r) for r in manifest.get("coverage_ignore") or []}
    findings: List[Finding] = []
    for rule in manifest.get("coverage") or []:
        findings.extend(_coverage_rule_findings(root, rule, declared))
    return findings


# --------------------------------------------------------------------------- check


def _normalized(text: str) -> str:
    return text.replace("\r\n", "\n")


def check(root: Path, environ: Optional[Mapping[str, str]] = None, today: Optional[dt.date] = None,
          tmpl_dirs: Sequence[Path] = TEMPLATE_DIRS) -> Report:
    try:
        manifest = load_manifest(root)
    except ManifestError as exc:
        return Report(STATUS_FAIL, f"Manifiesto no válido: {exc}",
                      (Finding("SM-00", STATUS_FAIL, MANIFEST.as_posix(), str(exc)),))
    if manifest is None:
        level = STATUS_WARN
        msg = f"Sin {MANIFEST.as_posix()}: el repo no declara su SECURITY.md."
        return Report(level, msg, (Finding("SM-01", level, MANIFEST.as_posix(), msg),))
    folder = template_dir(tuple(tmpl_dirs) + (root / REPO_TEMPLATE_DIR,))
    if folder is None:
        return Report(STATUS_SKIP, "No se encuentran las plantillas SECURITY*.md.tmpl junto al script.")
    expected = render(manifest, folder)
    forbidden = trusted_forbidden(root, environ)
    findings: List[Finding] = []
    manifest_text = (root / MANIFEST).read_text(encoding=ENCODING)
    findings += [Finding("SM-03", STATUS_FAIL, MANIFEST.as_posix(), p) for p in leaks(manifest_text, forbidden)]
    for rel, content in expected.items():
        path = root / rel
        if not path.is_file():
            findings.append(Finding("SM-01", STATUS_FAIL, rel, "falta: ejecuta security_md.py write."))
            continue
        actual = _normalized(path.read_text(encoding=ENCODING))
        if actual != content:
            findings.append(Finding("SM-02", STATUS_FAIL, rel, "no coincide con el manifiesto: ejecuta security_md.py write."))
        findings += [Finding("SM-03", STATUS_FAIL, rel, p) for p in leaks(actual, forbidden)]
    exceptions = str(manifest.get("exceptions_file") or "").strip()
    if exceptions and not (root / exceptions).is_file():
        findings.append(Finding("SM-01", STATUS_FAIL, exceptions, "exceptions_file no existe."))
    reviewed = _parse_date(manifest[KEY_REVIEWED])
    days = int(manifest.get("review_days") or DEFAULT_REVIEW_DAYS)
    if (today or dt.date.today()) > reviewed + dt.timedelta(days=days):
        findings.append(Finding("SM-04", STATUS_WARN, MANIFEST.as_posix(),
                                f"revisado el {reviewed.isoformat()}, hace más de {days} días."))
    findings += coverage_findings(root, manifest)
    levels = {f.level for f in findings}
    status = STATUS_FAIL if STATUS_FAIL in levels else STATUS_WARN if STATUS_WARN in levels else STATUS_PASS
    summary = f"{len(expected)} fichero(s) SECURITY.md de {manifest[KEY_PROJECT]}"
    message = {STATUS_PASS: f"{summary} al día.", STATUS_WARN: f"{summary} con avisos.",
               STATUS_FAIL: f"{summary} con errores."}[status]
    return Report(status, message, tuple(findings))


def write(root: Path, tmpl_dirs: Sequence[Path] = TEMPLATE_DIRS) -> List[str]:
    manifest = load_manifest(root)
    if manifest is None:
        raise ManifestError(f"falta {MANIFEST.as_posix()}.")
    folder = template_dir(tuple(tmpl_dirs) + (root / REPO_TEMPLATE_DIR,))
    if folder is None:
        raise ManifestError("no se encuentran las plantillas SECURITY*.md.tmpl junto al script.")
    written: List[str] = []
    for rel, content in render(manifest, folder).items():
        path = root / rel
        if path.is_file() and _normalized(path.read_text(encoding=ENCODING)) == content:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding=ENCODING, newline="\n")
        written.append(rel)
    return written


# --------------------------------------------------------------------------- doctor (DOC-21)


def doctor_findings(start: Optional[Path] = None,
                    environ: Optional[Mapping[str, str]] = None) -> Tuple[str, str, List[str]]:
    """(estado, mensaje, evidencias) para DOC-21."""
    report = check(_git_root(start or Path.cwd()), environ)
    return report.status, report.message, report.evidence()[:8]


# --------------------------------------------------------------------------- CLI


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Genera y valida SECURITY.md desde .governance/security-surface.json.")
    parser.add_argument("command", choices=("write", "check"))
    parser.add_argument("--repo", type=Path, default=None, help="Raíz del repo (por defecto, la de git).")
    parser.add_argument("--json", action="store_true", help="Informe en JSON (solo check).")
    args = parser.parse_args(argv)
    root = (args.repo or _git_root(Path.cwd())).resolve()
    if args.command == "write":
        try:
            written = write(root)
        except ManifestError as exc:
            print(f"[security_md] FAIL: {exc}", file=sys.stderr)
            return 1
        print("[security_md] " + (f"escritos: {', '.join(written)}" if written else "sin cambios"))
    report = check(root)
    if args.json and args.command == "check":
        print(json.dumps({"status": report.status, "message": report.message,
                          "findings": [asdict(f) for f in report.findings]}, ensure_ascii=False, indent=2))
    else:
        print(f"[security_md] {report.status}: {report.message}")
        for line in report.evidence():
            print(f"  - {line}")
    return 1 if report.status == STATUS_FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
