#!/usr/bin/env python3
"""
CI local de aecb (ci_local.py): la única fuente de las comprobaciones de calidad.

Presupuesto 0 $: las comprobaciones se ejecutan en el equipo, en el hook
``pre-push`` (scripts/py/hooks/pre-push), no en GitHub Actions. Las Actions son
opcionales, están apagadas por defecto y solo existen como plantillas en
``templates/github-actions/``; la plantilla de calidad solo llama a este script,
así que no puede divergir de lo local (audit_plugin_parity.py lo comprueba).

Pasos por defecto (cada uno se salta si su herramienta o su script no existen):
markdownlint, pytest, workspace_audit, sonar_audit, security_audit, cadena de
suministro, SAST delegado (sast_adapters.py), esqueleto de plantillas, espejo de claude y paridad de plugins.
Los scripts de seguridad se buscan primero en el repo y si no en el plugin, así
que el gate también corre en un repo consumidor.

Política (security_policy.py): en modo ``enforce`` con ``fail_closed_on_missing``,
un paso cuya herramienta figura en ``required_tools`` y no está instalada da
``FAIL`` en vez de ``SKIP``. Un paso que sale con 75 queda ``DEGRADED`` (sin red
o timeout): no es un ``OK`` ni bloquea. Un repo consumidor puede
declarar los suyos en ``ci.steps`` de ``.governance/aecb.json`` (lista de comandos).

Uso::

    python ci_local.py run [--fast] [--only pytest,sonar]
    python ci_local.py list
    python ci_local.py actions status|on|off

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_config  # noqa: E402
import security_policy  # noqa: E402

ENCODING = "utf-8"
TEMPLATES_REL = Path("templates") / "github-actions"
WORKFLOWS_REL = Path(".github") / "workflows"
TEMPLATE_MARKER = "# aecb-template:"
PY = sys.executable or "python"
STATUS_OK = "OK"
STATUS_FAIL = "FAIL"
STATUS_SKIP = "SKIP"
STATUS_DEGRADED = "DEGRADED"
EXIT_DEGRADED = 75
EXIT_SKIP = 77
_DIR_SCRIPTS = "scripts"
_DIR_FACTORY = "aecb-factory"
_SKIP_LINE_RE = re.compile(r"^\[[^\]]+\]\s+SKIP(?:\b|:)")


@dataclass(frozen=True)
class Step:
    name: str
    argv: tuple[str, ...]
    fast: bool = True
    needs: tuple[str, ...] = ()


def repo_root(start: Path | None = None) -> Path:
    current = (start or Path.cwd()).resolve()
    for folder in (current, *current.parents):
        if (folder / ".git").exists():
            return folder
    return current


def _script(root: Path, name: str) -> str:
    return str(root / _DIR_SCRIPTS / "py" / name)


def _plugin_script(root: Path, name: str) -> str:
    """Resuelve el script en el repo, aecb-factory/scripts/py/ o en el plugin."""
    local = root / _DIR_SCRIPTS / "py" / name
    if local.is_file():
        return str(local)
    factory_local = root / _DIR_FACTORY / _DIR_SCRIPTS / "py" / name
    if factory_local.is_file():
        return str(factory_local)
    sibling = _HERE.parent.parent / _DIR_FACTORY / _DIR_SCRIPTS / "py" / name
    if sibling.is_file():
        return str(sibling)
    return str(_HERE / name)


MD_LINT = "markdownlint"
MD_CONFIG = ".markdownlint.json"
MD_TARGETS = ("**/*.md",)
FLAG_CHECK = "--check"
SAST_TOOLS = frozenset({"semgrep", "bandit", "gosec", "gitleaks", "trivy"})


def _markdownlint(root: Path) -> tuple[str, ...]:
    script = _plugin_script(root, "markdown_lint.py")
    if not Path(script).is_file():
        return ()
    return (PY, script, FLAG_CHECK, "--config", MD_CONFIG, "--root", str(root), *MD_TARGETS)


def _configured_cmd(root: Path, key: str) -> tuple[str, ...]:
    raw = aecb_config.get(key, None, root)
    if isinstance(raw, list):
        cmd = tuple(str(x).strip() for x in raw if str(x).strip())
    elif isinstance(raw, str) and raw.strip():
        cmd = tuple(shlex.split(raw.strip(), posix=(sys.platform != "win32")))
    else:
        return ()
    if not cmd:
        return ()
    import hook_safety  # noqa: PLC0415

    if hook_safety.deny_reason(" ".join(cmd)):
        return (PY, "-c", "import sys; print('comando bloqueado por seguridad'); sys.exit(1)")
    return cmd


CMD_PLUGIN_VALIDATE = "plugin-validate"
CMD_PLUGIN_EVAL = "plugin-eval"
DEFAULT_PLUGIN_EVAL_THRESHOLD = 0.8
_UNSUPPORTED_SUBCMD_MARKERS = ("unknown command", "unknown option", "unrecognized", "invalid command", "no such command")
PLUGIN_VALIDATE_TARGETS: tuple[tuple[str, str, str], ...] = (
    ("agy", "aecb-agy", "plugin.json"),
    ("claude", "aecb-cc", ".claude-plugin/plugin.json"),
)


def _plugin_validate_targets(root: Path) -> list[tuple[str, str, Path]]:
    found: list[tuple[str, str, Path]] = []
    for cli, subdir, manifest in PLUGIN_VALIDATE_TARGETS:
        binary = shutil.which(cli)
        plugin_dir = root / subdir
        if binary and (plugin_dir / manifest).is_file():
            found.append((cli, binary, plugin_dir))
    return found


def _plugin_validate_cmd(root: Path) -> tuple[str, ...]:
    if not _plugin_validate_targets(root):
        return ()
    return (PY, _plugin_script(root, "ci_local.py"), "--repo", str(root), CMD_PLUGIN_VALIDATE)


def _plugin_eval_threshold(root: Path, override: float | None = None) -> float:
    raw = override if override is not None else aecb_config.get("ci.plugin_eval_threshold", DEFAULT_PLUGIN_EVAL_THRESHOLD, root)
    try:
        return float(raw)
    except (TypeError, ValueError):
        return DEFAULT_PLUGIN_EVAL_THRESHOLD


def _plugin_eval_target(root: Path) -> tuple[str, Path] | None:
    binary = shutil.which("claude")
    plugin_dir = root / "aecb-cc"
    if binary and (plugin_dir / ".claude-plugin/plugin.json").is_file():
        return binary, plugin_dir
    return None


def _supports_claude_plugin_eval(binary: str, root: Path) -> bool:
    try:
        proc = subprocess.run(  # noqa: S603 - sonda local CLI
            [binary, "plugin", "eval", "--help"],
            cwd=str(root), capture_output=True, text=True,
            encoding=ENCODING, errors="replace", timeout=5, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    combined = f"{proc.stdout}\n{proc.stderr}".lower()
    if proc.returncode != 0 or any(marker in combined for marker in _UNSUPPORTED_SUBCMD_MARKERS):
        return False
    return "threshold" in combined or "eval" in combined


def _plugin_eval_cmd(root: Path) -> tuple[str, ...]:
    if _plugin_eval_target(root) is None:
        return ()
    return (PY, _plugin_script(root, "ci_local.py"), "--repo", str(root), CMD_PLUGIN_EVAL)


def run_plugin_eval(root: Path, threshold: float | None = None) -> int:
    target = _plugin_eval_target(root)
    if target is None:
        print("[plugin-eval] SKIP: claude no está instalado en PATH (o falta manifiesto aecb-cc).")
        return 0
    binary, plugin_dir = target
    if not _supports_claude_plugin_eval(binary, root):
        print("[plugin-eval] SKIP: claude no soporta el subcomando 'plugin eval'.")
        return 0
    limit = _plugin_eval_threshold(root, threshold)
    try:
        proc = subprocess.run(  # noqa: S603 - CLI local de eval de plugins
            [binary, "plugin", "eval", str(plugin_dir), "--threshold", str(limit)],
            cwd=str(root), capture_output=True, text=True,
            encoding=ENCODING, errors="replace", timeout=60, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[plugin-eval] SKIP: no se pudo ejecutar claude plugin eval ({exc}).")
        return 0
    if proc.stdout:
        sys.stdout.write(proc.stdout)
    if proc.stderr:
        sys.stderr.write(proc.stderr)
    if proc.returncode != 0:
        print(f"[plugin-eval] FAIL: claude plugin eval --threshold {limit} (exit {proc.returncode}).")
        return 1
    return 0


_SUBCMD_VALIDATE = "validate"
_STRICT_FLAG_RE = re.compile(r"(?:^|[\s\[,])--strict(?:$|[\s\],=])")


def probe_claude_plugin_validate(binary: str, root: Path) -> tuple[bool, bool]:
    """Devuelve ``(soporta_validate, soporta_strict)`` sondeando ``claude plugin validate --help``."""
    try:
        proc = subprocess.run(  # noqa: S603 - sonda local CLI
            [binary, "plugin", _SUBCMD_VALIDATE, "--help"],
            cwd=str(root), capture_output=True, text=True,
            encoding=ENCODING, errors="replace", timeout=5, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False, False
    combined = f"{proc.stdout}\n{proc.stderr}".lower()
    if proc.returncode != 0 or any(marker in combined for marker in _UNSUPPORTED_SUBCMD_MARKERS):
        return False, False
    if _SUBCMD_VALIDATE not in combined and "--strict" not in combined:
        return False, False
    return True, bool(_STRICT_FLAG_RE.search(combined))


def _validate_single_target(cli: str, binary: str, plugin_dir: Path, root: Path) -> int:
    cmd = [binary, "plugin", _SUBCMD_VALIDATE, str(plugin_dir)]
    label = f"{cli} plugin validate {plugin_dir.name}"
    if cli == "claude":
        supported, use_strict = probe_claude_plugin_validate(binary, root)
        if not supported:
            print("[plugin-validate] SKIP: claude no soporta el subcomando 'plugin validate'.")
            return 0
        if use_strict:
            cmd.append("--strict")
            label = f"{cli} plugin validate --strict {plugin_dir.name}"
    try:
        proc = subprocess.run(  # noqa: S603 - CLI local de validación
            cmd,
            cwd=str(root), capture_output=True, text=True,
            encoding=ENCODING, errors="replace", timeout=30, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[plugin-validate] SKIP: no se pudo ejecutar {label} ({exc}).")
        return 0
    if proc.stdout:
        sys.stdout.write(proc.stdout)
    if proc.stderr:
        sys.stderr.write(proc.stderr)
    if proc.returncode != 0:
        print(f"[plugin-validate] FAIL: {label} (exit {proc.returncode}).")
        return 1
    return 0


def run_plugin_validate(root: Path) -> int:
    targets = _plugin_validate_targets(root)
    if not targets:
        print("[plugin-validate] SKIP: agy y claude no están instalados en PATH.")
        return 0
    failed = sum(_validate_single_target(cli, binary, plugin_dir, root) for cli, binary, plugin_dir in targets)
    return 1 if failed else 0


def default_steps(root: Path) -> list[Step]:
    tests = [d for d in ("scripts/py/tests", "aecb-llm/scripts/py/tests", "aecb-secdev/scripts/py/tests",
                         "aecb-factory/scripts/py/tests", "skills/skill-comply/tests") if (root / d).is_dir()]
    steps = [
        Step(MD_LINT, _markdownlint(root), needs=(MD_CONFIG,)),
        Step("pytest", (PY, "-m", "pytest", "-q", "-rs", *tests), fast=False, needs=tuple(tests[:1])),
        Step("workspace_audit", (PY, _script(root, "workspace_audit.py"), "--skip-sonar", "--skip-security"),
             needs=("scripts/py/workspace_audit.py",)),
        Step("sonar", (PY, _plugin_script(root, "sonar_audit.py")), needs=(_plugin_script(root, "sonar_audit.py"),)),
        Step("security", (PY, _plugin_script(root, "security_audit.py"), "--root", str(root)),
             needs=(_plugin_script(root, "security_audit.py"),)),
        Step("supply_chain", (PY, _plugin_script(root, "supply_chain_audit.py"), "--repo", str(root)),
             needs=(_plugin_script(root, "supply_chain_audit.py"),)),
        Step("sast", (PY, _plugin_script(root, "sast_adapters.py"), "--repo", str(root)),
             needs=(_plugin_script(root, "sast_adapters.py"),)),
        Step("security_governance", (PY, _plugin_script(root, "security_governance.py"), "check", "--repo", str(root)),
             needs=(_plugin_script(root, "security_governance.py"),)),
        Step("security_md", (PY, _plugin_script(root, "security_md.py"), "check", "--repo", str(root)),
             needs=(_plugin_script(root, "security_md.py"),)),
        Step("arch", (PY, _plugin_script(root, "arch_fitness.py"), "--repo", str(root)),
             needs=(_plugin_script(root, "arch_fitness.py"),)),
        Step("e2e", _configured_cmd(root, "ci.e2e_cmd"), fast=False),
        Step("mutation", (PY, _plugin_script(root, "mutation_gate.py"), "--repo", str(root)), fast=False,
             needs=(_plugin_script(root, "mutation_gate.py"),)),
        Step("templates", (PY, _script(root, "doc_templates.py"), "check"), needs=("scripts/py/doc_templates.py",)),
        Step("gh_sync", (PY, _plugin_script(root, "backlog.py"), "--repo", str(root), "gh-sync", FLAG_CHECK),
             needs=(_plugin_script(root, "backlog.py"),)),
        Step("pr_metadata", (PY, _plugin_script(root, "pr_metadata_check.py"), "--repo", str(root)),
             needs=(_plugin_script(root, "pr_metadata_check.py"),)),
        Step("harness_audit", (PY, _script(root, "harness_audit.py"), "--repo", str(root), FLAG_CHECK),
             needs=("scripts/py/harness_audit.py",)),
        Step("map_docs", (PY, _plugin_script(root, "map_docs.py"), "--repo-root", str(root), "--check-docs-map"),
             needs=(_plugin_script(root, "map_docs.py"),)),
        Step("language_purity", (PY, _plugin_script(root, "language_purity.py"), "--repo", str(root)),
             needs=(_plugin_script(root, "language_purity.py"),)),
        Step("plugin_validate", _plugin_validate_cmd(root)),
        Step("plugin_eval", _plugin_eval_cmd(root)),
        Step("mirror", (PY, _script(root, "sync_harness.py"), FLAG_CHECK), needs=("scripts/py/sync_harness.py",)),
        Step("parity", (PY, _script(root, "audit_plugin_parity.py")), needs=("scripts/py/audit_plugin_parity.py",)),
    ]
    return steps


def configured_steps(root: Path) -> list[Step]:
    """``ci.steps`` del proyecto (lista de comandos) o los pasos por defecto."""
    raw = aecb_config.get("ci.steps", None, root)
    if not isinstance(raw, list) or not raw:
        return default_steps(root)
    return [Step(f"step-{i + 1}", tuple(shlex.split(str(cmd)))) for i, cmd in enumerate(raw)]


def _skip_reason(step: Step, root: Path) -> str:
    if not step.argv:
        return "herramienta no instalada"
    missing = [n for n in step.needs if not (root / n).exists()]
    if missing:
        return f"falta {missing[0]}"
    if step.name == "pytest" and subprocess.call([PY, "-c", "import pytest"], stdout=subprocess.DEVNULL,  # noqa: S603
                                                 stderr=subprocess.DEVNULL) != 0:
        return "pytest no instalado"
    return ""


Runner = Callable[[Sequence[str], Path], int]


def _is_skip_output(output: str) -> bool:
    lines = [line.strip() for line in (output or "").splitlines() if line.strip()]
    return bool(lines) and all(_SKIP_LINE_RE.match(line) for line in lines)


def _default_runner(argv: Sequence[str], cwd: Path) -> int:
    env = {**os.environ, "PYTHONIOENCODING": ENCODING}
    proc = subprocess.run(  # noqa: S603 - comandos del propio repo
        list(argv), cwd=str(cwd), capture_output=True, text=True,
        encoding=ENCODING, errors="replace", env=env, check=False,
    )
    if proc.stdout:
        sys.stdout.write(proc.stdout)
    if proc.stderr:
        sys.stderr.write(proc.stderr)
    if proc.returncode == 0 and _is_skip_output(proc.stdout):
        return EXIT_SKIP
    return proc.returncode


def _required_tools(root: Path) -> frozenset:
    """Herramientas cuya ausencia es FAIL (enforce + fail_closed_on_missing)."""
    try:
        policy = security_policy.load_policy(root).policy
    except (OSError, ValueError):
        return frozenset()
    return frozenset(policy.all_required_tools()) if policy.fail_closed else frozenset()


def _is_step_required(step: Step, required: frozenset) -> bool:
    tool = step.argv[0] if step.argv else step.name
    if step.name in required or Path(str(tool)).name in required:
        return True
    return step.name == "sast" and bool(required & SAST_TOOLS)


def _missing_status(step: Step, reason: str, required: frozenset) -> str:
    if _is_step_required(step, required):
        return f"{STATUS_FAIL} ({reason}; obligatoria por la política)"
    return f"{STATUS_SKIP} ({reason})"


def _status(code: int, step: Step | None = None, required: frozenset = frozenset()) -> str:
    if code == 0:
        return STATUS_OK
    if code == EXIT_SKIP:
        if step is not None and _is_step_required(step, required):
            return f"{STATUS_FAIL} (herramienta no instalada; obligatoria por la política)"
        return STATUS_SKIP
    return STATUS_DEGRADED if code == EXIT_DEGRADED else STATUS_FAIL


def run_steps(steps: Sequence[Step], root: Path, fast: bool = False, only: Sequence[str] = (),
              runner: Runner = _default_runner,
              required: frozenset | None = None,
              include_e2e: bool = False) -> list[tuple[str, str, float]]:
    results: list[tuple[str, str, float]] = []
    needed = _required_tools(root) if required is None else required
    for step in steps:
        skip_fast = fast and not step.fast and not (include_e2e and step.name == "e2e")
        if (only and step.name not in only) or skip_fast:
            continue
        reason = _skip_reason(step, root)
        if reason:
            results.append((step.name, _missing_status(step, reason, needed), 0.0))
            continue
        started = time.monotonic()
        code = runner(step.argv, root)
        results.append((step.name, _status(code, step, needed), time.monotonic() - started))
    return results


# --------------------------------------------------------------------------- Actions opcionales

def templates_dir(root: Path) -> Path:
    local = root / TEMPLATES_REL
    return local if local.is_dir() else _HERE.parent.parent / TEMPLATES_REL


def template_files(root: Path) -> list[Path]:
    folder = templates_dir(root)
    return sorted(folder.glob("*.yml")) if folder.is_dir() else []


def active_templates(root: Path) -> list[Path]:
    folder = root / WORKFLOWS_REL
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.glob("*.yml") if TEMPLATE_MARKER in p.read_text(encoding=ENCODING, errors="replace"))


def actions_on(root: Path) -> list[Path]:
    target = root / WORKFLOWS_REL
    target.mkdir(parents=True, exist_ok=True)
    copied = []
    for template in template_files(root):
        dest = target / template.name
        if dest.exists() and TEMPLATE_MARKER not in dest.read_text(encoding=ENCODING, errors="replace"):
            continue  # nunca pisar un workflow propio del repo
        dest.write_text(template.read_text(encoding=ENCODING), encoding=ENCODING)
        copied.append(dest)
    return copied


def actions_off(root: Path) -> list[Path]:
    removed = active_templates(root)
    for path in removed:
        path.unlink()
    return removed


def _cmd_run(args: argparse.Namespace, root: Path) -> int:
    only = tuple(x for x in (args.only or "").split(",") if x)
    results = run_steps(configured_steps(root), root, args.fast, only, include_e2e=getattr(args, "e2e", False))
    failed = [name for name, status, _ in results if status.startswith(STATUS_FAIL)]
    for name, status, seconds in results:
        print(f"[ci-local] {status:<8} {name}" + (f" ({seconds:.1f} s)" if seconds else ""))
    print(f"[ci-local] {'FALLA: ' + ', '.join(failed) if failed else 'Todo en verde.'}")
    return 1 if failed else 0


def _cmd_list(_args: argparse.Namespace, root: Path) -> int:
    for step in configured_steps(root):
        print(f"{step.name}: {' '.join(step.argv) or '(sin herramienta)'}")
    return 0


def _cmd_actions(args: argparse.Namespace, root: Path) -> int:
    if args.state == "on":
        changed = actions_on(root)
        print(f"[ci-local] Actions activadas: {', '.join(p.name for p in changed) or 'ninguna'}. "
              "En un repo privado gastan minutos de pago.")
    elif args.state == "off":
        changed = actions_off(root)
        print(f"[ci-local] Actions quitadas: {', '.join(p.name for p in changed) or 'ninguna'}.")
    else:
        active = active_templates(root)
        print(f"[ci-local] Actions {'activas: ' + ', '.join(p.name for p in active) if active else 'apagadas'}.")
    return 0


def _cmd_plugin_validate(_args: argparse.Namespace, root: Path) -> int:
    return run_plugin_validate(root)


def _cmd_plugin_eval(args: argparse.Namespace, root: Path) -> int:
    return run_plugin_eval(root, threshold=args.threshold)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="CI local de aecb (pre-push).")
    parser.add_argument("--repo", type=Path, default=None)
    sub = parser.add_subparsers(dest="command", required=True)
    p_run = sub.add_parser("run", help="Ejecuta las comprobaciones.")
    p_run.add_argument("--fast", action="store_true", help="Sin la suite de tests.")
    p_run.add_argument("--e2e", action="store_true", help="Incluye la compuerta E2E aunque se use --fast.")
    p_run.add_argument("--only", default="", help="Pasos separados por comas.")
    sub.add_parser("list", help="Muestra los pasos.")
    sub.add_parser(CMD_PLUGIN_VALIDATE, help="Valida plugins con agy/claude si están en PATH.")
    p_eval = sub.add_parser(CMD_PLUGIN_EVAL, help="Ejecuta claude plugin eval --threshold si está disponible.")
    p_eval.add_argument("--threshold", type=float, default=None, help="Umbral mínimo de evaluación.")
    p_act = sub.add_parser("actions", help="Plantillas opcionales de GitHub Actions.")
    p_act.add_argument("state", choices=("status", "on", "off"), nargs="?", default="status")
    return parser.parse_args(argv)


def _record_ci_skip(root: Path) -> None:
    try:
        import security_events  # noqa: PLC0415
    except ImportError as exc:
        print(f"[ci-local] no se pudo cargar security_events: {exc}", file=sys.stderr)
        return
    security_events.emit(
        "ci_bypass", "ci-local", "AECB_CI_SKIP=1", "warned",
        start=root, resource_type="ci-gate", resource_id="ci-local",
    )


def main(argv: Sequence[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding=ENCODING)
    args = parse_args(argv)
    root = repo_root(args.repo)
    if os.environ.get("AECB_CI_SKIP") == "1" and args.command == "run":
        _record_ci_skip(root)
        print("[ci-local] AECB_CI_SKIP=1: comprobaciones omitidas.")
        return 0
    handler = {
        "run": _cmd_run,
        "list": _cmd_list,
        CMD_PLUGIN_VALIDATE: _cmd_plugin_validate,
        CMD_PLUGIN_EVAL: _cmd_plugin_eval,
        "actions": _cmd_actions,
    }[args.command]
    return handler(args, root)


if __name__ == "__main__":
    sys.exit(main())
