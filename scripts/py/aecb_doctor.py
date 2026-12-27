#!/usr/bin/env python3
"""
/aecb-doctor: un solo doctor para todos los harnesses de aecb (aecb_doctor.py).

Cada harness tiene su implementación (``doctor_<id>.py``: ``doctor_agy.py`` en la
raíz, ``doctor_claude.py`` en claude) sobre el mismo catálogo DOC-* de
doctor_core.py. Este punto de entrada elige cuál ejecutar:

- sin ``--harness``: el harness en el que se ejecuta (Claude Code si hay
  ``CLAUDE_PLUGIN_ROOT``/``CLAUDECODE`` o si solo está ``doctor_claude.py`` al lado;
  si no, Antigravity);
- ``--harness <id>``: ese harness (``agy``, ``claude`` o los que añada harnesses.json);
- ``--harness all``: todos los disponibles; con ``--json`` devuelve ``{harness: informe}``.

El resto de argumentos pasa tal cual al doctor del harness (``--json``, ``--fix``,
``--only``, ``--plugin-dir``…). Código de salida: el peor de los harnesses.

Uso::

    python aecb_doctor.py [--harness agy|claude|all] [argumentos del doctor]

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import doctor_core as core  # noqa: E402
import harness_registry  # noqa: E402

HARNESS_ALL = "all"
EXIT_INTERNAL = 2
_DOCTOR_HELPER_STEMS = frozenset({"doctor_core", "doctor_checks"})
_FALLBACK_ENV_HARNESS: Tuple[Tuple[str, str], ...] = (
    ("CLAUDE_PLUGIN_ROOT", "claude"),
    ("CLAUDECODE", "claude"),
    ("AECB_PLUGIN_ROOT", "agy"),
)


def _repo_root(start: Optional[Path] = None) -> Optional[Path]:
    base = _HERE if start is None else start
    for directory in (base, *base.parents):
        if (directory / harness_registry.REGISTRY_FILE).is_file():
            return directory
    return None


def _load_registry(repo_root: Optional[Path]) -> Optional[harness_registry.Registry]:
    if repo_root is None:
        return None
    try:
        return harness_registry.load(repo_root)
    except ValueError:
        return None


def _local_doctor_ids(base_dir: Path = _HERE) -> Tuple[str, ...]:
    if not base_dir.is_dir():
        return ()
    ids = [
        path.stem.removeprefix("doctor_")
        for path in sorted(base_dir.glob("doctor_*.py"))
        if path.stem not in _DOCTOR_HELPER_STEMS
    ]
    return tuple(ids)


def known_harnesses(repo_root: Optional[Path]) -> Tuple[str, ...]:
    registry = _load_registry(repo_root)
    if registry is not None:
        return tuple(registry.harnesses)
    local = _local_doctor_ids()
    return local if local else ("agy", "claude")


def doctor_path(harness_id: str, repo_root: Optional[Path]) -> Optional[Path]:
    """doctor_<id>.py junto a este script (plugin instalado) o en su carpeta del repo."""
    name = f"doctor_{harness_id}.py"
    candidates: List[Path] = [_HERE / name]
    if repo_root is not None:
        registry = _load_registry(repo_root)
        if registry is not None and harness_id in registry.harnesses:
            candidates.append(registry.get(harness_id).root(repo_root) / "scripts" / "py" / name)
        candidates.append(repo_root / "scripts" / "py" / name)
    return next((path for path in candidates if path.is_file()), None)


def current_harness(environ: Optional[Dict[str, str]] = None, repo_root: Optional[Path] = None) -> str:
    environ = dict(os.environ) if environ is None else environ
    root = _repo_root() if repo_root is None else repo_root
    registry = _load_registry(root)
    if registry is not None:
        for harness in registry.harnesses.values():
            if harness.plugin_root_var and environ.get(harness.plugin_root_var):
                return harness.id
        if environ.get("CLAUDECODE") and "claude" in registry.harnesses:
            return "claude"
    else:
        for env_key, harness_id in _FALLBACK_ENV_HARNESS:
            if environ.get(env_key) and harness_id in known_harnesses(root):
                return harness_id
    local = _local_doctor_ids()
    if len(local) == 1:
        return local[0]
    known = known_harnesses(root)
    return known[0] if known else "agy"


def split_args(argv: Sequence[str]) -> Tuple[Optional[str], List[str]]:
    """Separa --harness <id> (o --harness=<id>) del resto de argumentos."""
    rest: List[str] = []
    harness: Optional[str] = None
    items = list(argv)
    index = 0
    while index < len(items):
        item = items[index]
        if item == "--harness" and index + 1 < len(items):
            harness = items[index + 1]
            index += 2
            continue
        if item.startswith("--harness="):
            harness = item.split("=", 1)[1]
        else:
            rest.append(item)
        index += 1
    return harness, rest


def _extract_repo_root_arg(args: Sequence[str]) -> Optional[Path]:
    items = list(args)
    for idx, item in enumerate(items):
        if item == "--repo-root" and idx + 1 < len(items):
            return Path(items[idx + 1]).expanduser().resolve()
        if item.startswith("--repo-root="):
            return Path(item.split("=", 1)[1]).expanduser().resolve()
    return None


def load_doctor_module(harness_id: str, path: Path) -> Any:
    script_dir = str(path.resolve().parent)
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
    mod_name = f"_aecb_doctor_{harness_id}_{abs(hash(str(path.resolve())))}"
    spec = importlib.util.spec_from_file_location(mod_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"No se pudo cargar '{path}'.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(mod_name, None)
        raise
    return module


def _coerce_exit_code(code: Any) -> int:
    if code is None:
        return 0
    return code if isinstance(code, int) else EXIT_INTERNAL


RunResult = Tuple[int, Optional[object]]


def _error_payload(output: str = "") -> Dict[str, str]:
    return {"status": "ERROR", "output": output}


def _internal_error(msg: str, capture_json: bool) -> RunResult:
    if capture_json:
        return EXIT_INTERNAL, _error_payload(msg)
    print(f"[aecb-doctor] {msg}", file=sys.stderr)
    return EXIT_INTERNAL, None


def _report_json(doctor: Any, args: Sequence[str]) -> RunResult:
    """Informe estructurado de un ``HarnessDoctor`` (con ``--fix`` aplicado si se pidió)."""
    code, report, parsed = doctor.run_report(args)
    if report is None:
        listing = getattr(parsed, "list_checks", False)
        return code, json.loads(core.catalog_json()) if listing else _error_payload()
    if getattr(parsed, "fix", False):
        failures = core.apply_fixes(
            core.collect_fixes(report.results),
            assume_yes=bool(getattr(parsed, "yes", False)),
            out=lambda line: print(line, file=sys.stderr),
        )
        code = core.EXIT_FAILED if failures else code
    return code, report.to_dict()


def _captured_json(main_fn: Any, args: Sequence[str]) -> RunResult:
    """Salida de un ``main()`` sin contrato ``HarnessDoctor``, interpretada como JSON."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = _coerce_exit_code(main_fn(args))
    try:
        return code, json.loads(buf.getvalue())
    except ValueError:
        return code, _error_payload(buf.getvalue())


def _run_in_process(harness_id: str, path: Path, args: Sequence[str], capture_json: bool) -> RunResult:
    try:
        module = load_doctor_module(harness_id, path)
    except Exception as exc:  # noqa: BLE001 - fallo de carga del adaptador
        return _internal_error(f"Error al cargar {path.name}: {exc}", capture_json)
    doctor = getattr(module, "DOCTOR", None)
    has_contract = all(callable(getattr(doctor, name, None)) for name in ("run_report", "main"))
    main_fn = doctor.main if has_contract else getattr(module, "main", None)
    if not callable(main_fn):
        return _internal_error(f"{path.name} no expone DOCTOR ni main().", capture_json)
    try:
        if not capture_json:
            return _coerce_exit_code(main_fn(args)), None
        return _report_json(doctor, args) if has_contract else _captured_json(main_fn, args)
    except SystemExit as exc:
        return _coerce_exit_code(exc.code), _error_payload() if capture_json else None


def run_all(targets: Sequence[str], repo_root: Optional[Path], args: Sequence[str]) -> int:
    as_json = "--json" in args
    worst = 0
    combined: Dict[str, object] = {}
    for harness_id in targets:
        path = doctor_path(harness_id, repo_root)
        if path is None:
            combined[harness_id] = {"status": "SKIP", "message": f"doctor_{harness_id}.py no está disponible aquí."}
            if not as_json:
                print(f"=== {harness_id}: SKIP (doctor_{harness_id}.py no está disponible aquí) ===")
            continue
        if not as_json:
            print(f"=== /aecb-doctor --harness {harness_id} ===")
        code, payload = _run_in_process(harness_id, path, args, capture_json=as_json)
        worst = max(worst, code)
        if as_json:
            combined[harness_id] = payload
    if as_json:
        print(json.dumps(combined, indent=2, ensure_ascii=False))
    return worst


def main(argv: Optional[Sequence[str]] = None) -> int:
    harness, rest = split_args(sys.argv[1:] if argv is None else argv)
    explicit_root = _extract_repo_root_arg(rest)
    repo_root = explicit_root if (explicit_root is not None and (explicit_root / harness_registry.REGISTRY_FILE).is_file()) else _repo_root()
    known = known_harnesses(repo_root)
    if harness == HARNESS_ALL:
        return run_all(known, repo_root, rest)
    harness = harness or current_harness(repo_root=repo_root)
    if harness not in known:
        print(f"[aecb-doctor] Harness desconocido '{harness}'. Usa uno de: {', '.join(known)} o all.", file=sys.stderr)
        return EXIT_INTERNAL
    path = doctor_path(harness, repo_root)
    if path is None:
        print(f"[aecb-doctor] doctor_{harness}.py no está disponible en esta instalación.", file=sys.stderr)
        return EXIT_INTERNAL
    code, _payload = _run_in_process(harness, path, rest, capture_json=False)
    return code


if __name__ == "__main__":
    sys.exit(main())
