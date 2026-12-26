#!/usr/bin/env python3
"""
Auditoría de cadena de suministro (supply_chain_audit.py).

Revisa un repo según su política (security_policy.py, regla "solo endurecer"):

- Lockfiles por stack (Node, Python, Go) y requisitos sin versión fija.
- Registros de paquetes (``.npmrc``, ``pip.conf``, ``requirements*.txt``): sin
  ``http://`` y dentro de ``allowed_registries``.
- Workflows de GitHub Actions: ``uses:`` fijado por SHA de 40 caracteres,
  ``permissions: write-all`` e inyección ``${{ github.event.* }}`` en ``run:``.
- Imágenes de contenedor sin etiqueta o con ``:latest``.
- Servidores MCP lanzados con ``npx``/``uvx`` sin versión fijada.
- ``EXCEPTIONS.md``: caducadas, sin control compensatorio o sin separación de
  funciones. Una excepción válida rebaja el hallazgo de su control.
- Herramientas SCA gratuitas (``pip-audit``, ``npm audit``, ``govulncheck``,
  ``trivy``): se ejecutan las obligatorias de la política, o todas las
  detectadas con ``--sca``. Cada una con timeout; sin red o con timeout el
  resultado es ``DEGRADED`` (ni PASS ni FAIL).

Salida: 0 sin bloqueos, 1 si hay bloqueos en modo ``enforce`` (o falta una
herramienta obligatoria con ``fail_closed_on_missing``), 75 si solo hay
resultados degradados.

Uso::

    python supply_chain_audit.py [--repo <raíz>] [--sca] [--json]

Solo stdlib. Se espeja en aecb-cc/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Callable, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import security_governance as sg  # noqa: E402
import security_policy as sp  # noqa: E402

ENCODING = "utf-8"
EXIT_OK = 0
EXIT_FAIL = 1
EXIT_DEGRADED = 75

SEV_HIGH = "HIGH"
SEV_MEDIUM = "MEDIUM"

STATUS_FAIL = "FAIL"
STATUS_WARN = "WARN"
STATUS_DEGRADED = "DEGRADED"
STATUS_WAIVED = "WAIVED"

C_LOCKFILE = "SC-LOCKFILE"
C_UNPINNED = "SC-UNPINNED-DEP"
C_REGISTRY = "SC-REGISTRY"
C_ACTIONS_PIN = "SC-ACTIONS-PIN"
C_ACTIONS_PERMS = "SC-ACTIONS-PERMS"
C_ACTIONS_INJECTION = "SC-ACTIONS-INJECTION"
C_IMAGE = "SC-IMAGE-TAG"
C_MCP_PIN = "SC-MCP-PIN"
C_TOOL_MISSING = "SC-TOOL-MISSING"
C_SCA = "SC-SCA"
C_EXCEPTIONS = "SC-EXCEPTIONS"

EXCLUDED_DIRS = frozenset({
    ".git", "node_modules", ".venv", "venv", "vendor", "dist", "build", "target",
    "__pycache__", ".pytest_cache", ".angular", ".claude", ".gemini", "packs",
})
PACKAGE_JSON = "package.json"
PYPROJECT = "pyproject.toml"
STACK_MARKERS: Dict[str, Tuple[str, ...]] = {
    "node": (PACKAGE_JSON,),
    "python": (PYPROJECT, "requirements.txt", "setup.py"),
    "go": ("go.mod",),
    "java": ("pom.xml", "build.gradle", "build.gradle.kts"),
}
NODE_LOCKS = ("package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "yarn.lock", "bun.lockb")
PY_LOCKS = ("uv.lock", "poetry.lock", "Pipfile.lock", "pdm.lock", "requirements.txt")

_SHA40 = re.compile(r"@[0-9a-f]{40}\b")
_USES = re.compile(r"^\s*-?\s*uses:\s*['\"]?([^'\"\s#]+)")
_WRITE_ALL = re.compile(r"^\s*permissions:\s*write-all\s*$")
_EVENT_EXPR = re.compile(r"\$\{\{\s*github\.(event\.|head_ref)")
_RUN = re.compile(r"^(\s*)-?\s*run:\s*(.*)$")
_FROM = re.compile(r"^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)(?:\s+AS\s+(\S+))?", re.IGNORECASE)
_IMAGE = re.compile(r"^\s*image:\s*['\"]?([^'\"\s#]+)")
_URL = re.compile(r"(?:index-url|extra-index-url|registry|trusted-host)\s*[=\s]\s*['\"]?(\S+?)['\"]?\s*$", re.I)
_REQ_LINE = re.compile(r"^\s*([A-Za-z0-9_.\-\[\]]+)\s*(.*)$")
_NET_ERROR = re.compile(r"(network|connection|resolve|timed? ?out|ENOTFOUND|EAI_AGAIN|offline|unreachable)", re.I)

SCA_TOOLS: Dict[str, Tuple[str, Tuple[str, ...]]] = {
    "pip-audit": ("python", ("pip-audit", "--progress-spinner", "off")),
    "npm": ("node", ("npm", "audit", "--audit-level=high")),
    "govulncheck": ("go", ("govulncheck", "./...")),
    "trivy": ("any", ("trivy", "fs", "--exit-code", "1", "--severity", "HIGH,CRITICAL", "--quiet", ".")),
}


@dataclass(frozen=True)
class Finding:
    control: str
    severity: str
    path: str
    message: str
    status: str = STATUS_WARN


@dataclass(frozen=True)
class ToolRun:
    code: int
    output: str
    timed_out: bool = False


ToolRunner = Callable[[Sequence[str], Path, int], ToolRun]
Which = Callable[[str], Optional[str]]


def _run_tool(argv: Sequence[str], cwd: Path, timeout_s: int) -> ToolRun:
    try:
        proc = subprocess.run(list(argv), cwd=str(cwd), capture_output=True, text=True,  # noqa: S603
                              encoding=ENCODING, errors="replace", timeout=timeout_s, check=False)
    except subprocess.TimeoutExpired:
        return ToolRun(124, "", timed_out=True)
    except OSError as exc:
        return ToolRun(127, str(exc))
    return ToolRun(proc.returncode, (proc.stdout or "") + (proc.stderr or ""))


# --------------------------------------------------------------------------- recorrido


def iter_files(root: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDED_DIRS)
        for name in sorted(filenames):
            yield Path(dirpath) / name


def _rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding=ENCODING, errors="replace")
    except OSError:
        return ""


def detect_stacks(root: Path) -> Tuple[str, ...]:
    return tuple(s for s, markers in STACK_MARKERS.items() if any((root / m).is_file() for m in markers))


# --------------------------------------------------------------------------- comprobaciones


def check_lockfiles(root: Path, stacks: Sequence[str]) -> List[Finding]:
    found: List[Finding] = []
    pkg = root / PACKAGE_JSON
    if "node" in stacks and _has_node_deps(pkg) and not any((root / n).is_file() for n in NODE_LOCKS):
        found.append(Finding(C_LOCKFILE, SEV_HIGH, PACKAGE_JSON, "dependencias sin lockfile (package-lock.json, pnpm-lock.yaml...)"))
    if (root / "go.mod").is_file() and "require" in _read(root / "go.mod") and not (root / "go.sum").is_file():
        found.append(Finding(C_LOCKFILE, SEV_HIGH, "go.mod", "falta go.sum"))
    if (root / PYPROJECT).is_file() and _has_py_deps(root / PYPROJECT) \
            and not any((root / n).is_file() for n in PY_LOCKS):
        found.append(Finding(C_LOCKFILE, SEV_MEDIUM, PYPROJECT, "dependencias sin lockfile (uv.lock, poetry.lock...)"))
    return found


def _has_node_deps(pkg: Path) -> bool:
    try:
        data = json.loads(_read(pkg) or "{}")
    except ValueError:
        return False
    return isinstance(data, dict) and any(data.get(k) for k in ("dependencies", "devDependencies", "optionalDependencies"))


def _has_py_deps(pyproject: Path) -> bool:
    return bool(re.search(r"^\s*dependencies\s*=\s*\[\s*['\"]", _read(pyproject), re.MULTILINE))


def check_requirements(root: Path, path: Path, allowed: Sequence[str]) -> List[Finding]:
    found: List[Finding] = []
    rel = _rel(root, path)
    for number, line in enumerate(_read(path).splitlines(), start=1):
        text = line.split(" #", 1)[0].strip()
        if not text or text.startswith("#"):
            continue
        if text.startswith("-"):
            found.extend(_registry_findings(rel, number, text, allowed))
            continue
        match = _REQ_LINE.match(text)
        if match and "==" not in match.group(2) and "@" not in match.group(2) and "://" not in text:
            found.append(Finding(C_UNPINNED, SEV_MEDIUM, f"{rel}:{number}", f"'{match.group(1)}' sin versión fijada (==)"))
    return found


def _registry_findings(rel: str, number: int, line: str, allowed: Sequence[str]) -> List[Finding]:
    match = _URL.search(line)
    if not match:
        return []
    raw_url = match.group(1)
    url = raw_url.rstrip("/")
    if raw_url.lower().startswith("http://"):
        return [Finding(C_REGISTRY, SEV_HIGH, f"{rel}:{number}", f"registro sin TLS: {url}")]
    if raw_url.lower().startswith("https://") and not sp.is_allowed_registry(raw_url, allowed):
        return [Finding(C_REGISTRY, SEV_MEDIUM, f"{rel}:{number}", f"registro fuera de allowed_registries: {url}")]
    return []


def check_registry_file(root: Path, path: Path, allowed: Sequence[str]) -> List[Finding]:
    return registry_text_findings(_rel(root, path), _read(path), allowed)


def registry_text_findings(rel: str, text: str, allowed: Sequence[str]) -> List[Finding]:
    found: List[Finding] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if line.strip().startswith(("#", ";")):
            continue
        found.extend(_registry_findings(rel, number, line, allowed))
    return found


def check_workflow(root: Path, path: Path) -> List[Finding]:
    return workflow_findings(_rel(root, path), _read(path))


def workflow_findings(rel: str, text: str) -> List[Finding]:
    """Actions sin SHA, write-all e inyección en run: sobre el texto de un workflow."""
    found: List[Finding] = []
    run_indent: Optional[int] = None
    for number, line in enumerate(text.splitlines(), start=1):
        where = f"{rel}:{number}"
        indent = len(line) - len(line.lstrip())
        if run_indent is not None and line.strip() and indent <= run_indent:
            run_indent = None
        uses = _USES.match(line)
        if uses and not uses.group(1).startswith(("./", "docker://")) and not _SHA40.search(uses.group(1)):
            found.append(Finding(C_ACTIONS_PIN, SEV_HIGH, where, f"'{uses.group(1)}' sin SHA de 40 caracteres"))
        if _WRITE_ALL.match(line):
            found.append(Finding(C_ACTIONS_PERMS, SEV_HIGH, where, "permissions: write-all"))
        run = _RUN.match(line)
        if run:
            run_indent = len(run.group(1))
        if (run or run_indent is not None) and _EVENT_EXPR.search(line):
            found.append(Finding(C_ACTIONS_INJECTION, SEV_HIGH, where,
                                 "${{ github.event.* }} directo en run: (pásalo por env:)"))
    return found


def _image_finding(where: str, image: str) -> Optional[Finding]:
    if image.lower() == "scratch" or "$" in image or "@sha256:" in image:
        return None
    name = image.rsplit("/", 1)[-1]
    if ":" not in name:
        return Finding(C_IMAGE, SEV_MEDIUM, where, f"imagen '{image}' sin etiqueta")
    if name.endswith(":latest"):
        return Finding(C_IMAGE, SEV_HIGH, where, f"imagen '{image}' con :latest")
    return None


def check_container(root: Path, path: Path) -> List[Finding]:
    return container_findings(_rel(root, path), _read(path), path.name.lower().startswith(("dockerfile", "containerfile")))


def container_findings(rel: str, text: str, is_dockerfile: bool) -> List[Finding]:
    """Imágenes sin etiqueta o con :latest en un Dockerfile o un compose."""
    found: List[Finding] = []
    stages: set = set()
    for number, line in enumerate(text.splitlines(), start=1):
        match = _FROM.match(line) if is_dockerfile else _IMAGE.match(line)
        if not match:
            continue
        image = match.group(1)
        if is_dockerfile and match.group(2):
            stages.add(match.group(2).lower())
        if image.lower() in stages:
            continue
        finding = _image_finding(f"{rel}:{number}", image)
        if finding:
            found.append(finding)
    return found


def check_mcp(root: Path, path: Path) -> List[Finding]:
    return mcp_findings(_rel(root, path), _read(path))


def mcp_findings(rel: str, text: str) -> List[Finding]:
    """Servidores MCP lanzados con npx/uvx sin versión fijada."""
    try:
        data = json.loads(text or "{}")
    except ValueError:
        return []
    servers = data.get("mcpServers") or data.get("servers") if isinstance(data, dict) else None
    if not isinstance(servers, dict):
        return []
    found: List[Finding] = []
    for name, spec in sorted(servers.items()):
        if not isinstance(spec, dict) or spec.get("command") not in ("npx", "uvx", "bunx", "pnpx"):
            continue
        pkgs = [a for a in spec.get("args", []) if isinstance(a, str) and not a.startswith("-")]
        if pkgs and not re.search(r".@\d", pkgs[0]) and "==" not in pkgs[0]:
            found.append(Finding(C_MCP_PIN, SEV_MEDIUM, rel,
                                 f"servidor MCP '{name}' lanza '{pkgs[0]}' sin versión fijada"))
    return found


def scan_files(root: Path, policy: sp.SecurityPolicy) -> List[Finding]:
    found: List[Finding] = []
    allowed = policy.allowed_registries
    for path in iter_files(root):
        name = path.name.lower()
        rel = _rel(root, path)
        if re.match(r"requirements.*\.txt$", name):
            found.extend(check_requirements(root, path, allowed))
        elif name in (".npmrc", "pip.conf", "pip.ini", ".yarnrc", ".yarnrc.yml"):
            found.extend(check_registry_file(root, path, allowed))
        elif rel.startswith(".github/workflows/") and name.endswith((".yml", ".yaml")):
            found.extend(check_workflow(root, path))
        elif name.startswith(("dockerfile", "containerfile")) or re.match(r"(docker-)?compose.*\.ya?ml$", name):
            found.extend(check_container(root, path))
        elif name in (".mcp.json", "mcp.json", "mcp_config.json"):
            found.extend(check_mcp(root, path))
    return found


# --------------------------------------------------------------------------- herramientas SCA


def tools_to_run(policy: sp.SecurityPolicy, stacks: Sequence[str], sca: bool) -> Tuple[List[str], List[str]]:
    """(obligatorias, opcionales) para los stacks presentes."""
    required = list(policy.tools_for(stacks))
    optional = []
    if sca:
        optional = [t for t, (stack, _argv) in SCA_TOOLS.items()
                    if (stack in stacks or stack == "any") and t not in required]
    return required, optional


def run_sca(root: Path, policy: sp.SecurityPolicy, stacks: Sequence[str], sca: bool,
            runner: ToolRunner = _run_tool, which: Which = shutil.which) -> List[Finding]:
    required, optional = tools_to_run(policy, stacks, sca)
    found: List[Finding] = []
    for tool in required + optional:
        if not which(tool):
            if tool in required:
                status = STATUS_FAIL if policy.fail_closed else STATUS_WARN
                found.append(Finding(C_TOOL_MISSING, SEV_HIGH, tool,
                                     f"herramienta obligatoria '{tool}' no instalada (control Pendiente)", status))
            continue
        if tool not in SCA_TOOLS:
            continue
        found.extend(_sca_result(tool, runner(SCA_TOOLS[tool][1], root, policy.tool_timeout_s)))
    return found


def _sca_result(tool: str, run: ToolRun) -> List[Finding]:
    if run.timed_out:
        return [Finding(C_SCA, SEV_HIGH, tool, "timeout: resultado degradado", STATUS_DEGRADED)]
    if run.code == 0:
        return []
    if _NET_ERROR.search(run.output) and not re.search(r"vulnerab", run.output, re.I):
        return [Finding(C_SCA, SEV_HIGH, tool, "sin red o base de datos inaccesible: resultado degradado", STATUS_DEGRADED)]
    tail = " ".join(run.output.strip().splitlines()[-2:])[:200]
    return [Finding(C_SCA, SEV_HIGH, tool, f"vulnerabilidades por encima del umbral: {tail}")]


# --------------------------------------------------------------------------- decisión


def classify(findings: Iterable[Finding], policy: sp.SecurityPolicy, waived: frozenset) -> List[Finding]:
    out = []
    for f in findings:
        if f.status in (STATUS_DEGRADED, STATUS_FAIL):
            out.append(f)
        elif f.control in waived and f.control != C_EXCEPTIONS:
            out.append(Finding(f.control, f.severity, f.path, f.message, STATUS_WAIVED))
        elif f.severity == SEV_HIGH and policy.enforcing:
            out.append(Finding(f.control, f.severity, f.path, f.message, STATUS_FAIL))
        else:
            out.append(f)
    return out


def audit(root: Path, sca: bool = False, environ=None, runner: ToolRunner = _run_tool,
          which: Which = shutil.which) -> Tuple[sp.LoadedPolicy, List[Finding]]:
    loaded = sp.load_policy(root, environ)
    policy = loaded.policy
    if policy.mode == sp.MODE_OFF:
        return loaded, []
    stacks = detect_stacks(root)
    findings = check_lockfiles(root, stacks) + scan_files(root, policy)
    findings += run_sca(root, policy, stacks, sca, runner, which)
    _entries, problems, waived = sg.exceptions_report(root, policy)
    findings += [Finding(C_EXCEPTIONS, SEV_HIGH, policy.exceptions_file, p) for p in problems]
    findings += [Finding("SC-POLICY", SEV_HIGH, sp.POLICY_FILE.as_posix(), e) for e in loaded.errors]
    return loaded, classify(findings, policy, waived)


def exit_code(findings: Sequence[Finding]) -> int:
    statuses = {f.status for f in findings}
    if STATUS_FAIL in statuses:
        return EXIT_FAIL
    if STATUS_DEGRADED in statuses:
        return EXIT_DEGRADED
    return EXIT_OK


def main(argv: Optional[Sequence[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding=ENCODING)
    parser = argparse.ArgumentParser(description="Auditoría de cadena de suministro.")
    parser.add_argument("--repo", type=Path, default=None)
    parser.add_argument("--sca", action="store_true", help="Ejecuta también las herramientas SCA opcionales detectadas.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = sp._git_root(args.repo or Path.cwd())  # noqa: SLF001 - helper compartido
    loaded, findings = audit(root, args.sca)
    code = exit_code(findings)
    if args.json:
        print(json.dumps({"mode": loaded.policy.mode, "exit": code, "ignored": loaded.ignored,
                          "findings": [asdict(f) for f in findings]}, indent=2, ensure_ascii=False))
        return code
    if loaded.policy.mode == sp.MODE_OFF:
        print("[supply-chain] Política en modo off: auditoría omitida.")
        return EXIT_OK
    for f in findings:
        print(f"[supply-chain] {f.status:<8} {f.control} {f.path}: {f.message}")
    for item in loaded.ignored:
        print(f"[supply-chain] AVISO política del repo ignorada (solo endurecer): {item}")
    verdict = {EXIT_OK: "sin bloqueos", EXIT_FAIL: "BLOQUEADO", EXIT_DEGRADED: "DEGRADADO (sin red o timeout)"}[code]
    print(f"[supply-chain] modo {loaded.policy.mode}: {len(findings)} hallazgo(s), {verdict}.")
    return code


if __name__ == "__main__":
    sys.exit(main())
