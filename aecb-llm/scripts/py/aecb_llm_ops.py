#!/usr/bin/env python3
"""
CLI, diagnóstico DOC-16 y operaciones de máquina de llm (aecb_llm_ops.py, RF-11).

Uso::

    python aecb_llm.py status [--json]
    python aecb_llm.py auto | off | tool | on      # guarda llm.mode en .governance/aecb.json
    python aecb_llm.py run summarize --path build.log
    python aecb_llm.py only --harness claude|agy
    python aecb_llm.py bench [--models a,b]
    python aecb_llm.py usage [--json]                           # sesiones y métricas de fase
    python aecb_llm.py doctor [--registered yes|no|unknown] [--remote-url <url>]   # DOC-16 en JSON
    python aecb_llm.py register-agy [--config <mcp_config.json>]
    python aecb_llm.py setup --url <url /v1> --tool <m> [--token-env AECB_...]

Sin descargas: si falta un modelo y el destino es local, se sugiere
``ollama pull <modelo>`` como texto.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import sys
from typing import Any
from collections.abc import Callable, Mapping, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_config  # noqa: E402
import aecb_llm as core  # noqa: E402
import aecb_llm_http as http  # noqa: E402
import aecb_llm_policy as policy  # noqa: E402
import aecb_llm_tasks as tasks  # noqa: E402
import aecb_llm_telemetry as telemetry  # noqa: E402

TAG = f"[{core.SERVER_NAME}]"
SERVER_SCRIPT = "aecb_llm_mcp.py"
BENCH_FILE = Path(".governance") / "llm-bench.json"
BENCH_LABELS = {".py": "python", ".md": "markdown", ".json": "json", ".sh": "shell", ".ps1": "powershell"}
BENCH_SAMPLE = 12
SETUP_KEYS = ("url", "token_env", "tool", "code", "only", "fim")
KEY_PATHS = "paths"
KEY_WORKSPACE = "workspace"
STATUS_PASS = "PASS"
STATUS_WARN = "WARN"
STATUS_FAIL = "FAIL"
STATUS_SKIP = "SKIP"
HARNESS_MIN_VERSION = "6.0.0"
MANIFEST = Path(".claude-plugin") / "plugin.json"
PROBE_TIMEOUT_S = 5.0


def _write_json(path: Path, data: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding=core.ENCODING)


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding=core.ENCODING) or "{}")
    return data if isinstance(data, dict) else {}


def repo_root(start: Path | None = None) -> Path:
    current = (start or Path.cwd()).resolve()
    return next((f for f in (current, *current.parents) if (f / ".git").exists()), current)


def set_mode(mode: str, settings: core.Settings, start: Path | None = None) -> Path:
    """Guarda ``llm.mode`` en ``.governance/aecb.json`` (idempotente)."""
    if mode not in core.MODES:
        raise core.LLMError(f"Modo inválido '{mode}'. Usa: {', '.join(core.MODES)}")
    path = settings.project_file or (repo_root(start) / aecb_config.PROJECT_FILE)
    data = _read_json(path)
    section = data.setdefault(core.KEY_ROOT, {})
    if section.get("mode") != mode:
        section["mode"] = mode
        _write_json(path, data)
    return path


def server_entry(python: str) -> dict[str, Any]:
    return {"command": python, "args": [str(_HERE / SERVER_SCRIPT)]}


def register_agy(config_path: Path, python: str) -> bool:
    """Registra ``llm`` en el ``mcp_config.json`` de Antigravity. True si cambió algo."""
    data = _read_json(config_path)
    servers = data.setdefault("mcpServers", {})
    entry = server_entry(python)
    if servers.get(core.SERVER_NAME) == entry:
        return False
    servers[core.SERVER_NAME] = entry
    _write_json(config_path, data)
    return True


def default_agy_config() -> Path:
    return Path.home() / ".gemini" / "antigravity" / "mcp_config.json"


def write_env_settings(env_path: Path, values: Mapping[str, Any]) -> bool:
    """Funde ``values`` en ``llm`` de ``env.json`` sin tocar el resto. True si cambió algo."""
    data = _read_json(env_path)
    section = data.setdefault(core.KEY_ROOT, {})
    wanted = {k: v for k, v in values.items() if v not in (None, "")}
    if all(section.get(k) == v for k, v in wanted.items()):
        return False
    section.update(wanted)
    _write_json(env_path, data)
    return True


def write_env_workspace(env_path: Path, workspace: str) -> bool:
    """Actualiza ``paths.workspace`` en ``env.json`` sin tocar ``llm`` ni otras secciones."""
    cleaned = str(workspace or "").strip()
    if not cleaned:
        return False
    data = _read_json(env_path)
    section = data.setdefault(KEY_PATHS, {})
    if not isinstance(section, dict):
        section = {}
        data[KEY_PATHS] = section
    if section.get(KEY_WORKSPACE) == cleaned:
        return False
    section[KEY_WORKSPACE] = cleaned
    _write_json(env_path, data)
    return True


def missing_models(settings: core.Settings, models: Sequence[str]) -> list[str]:
    wanted = [m for m in (settings.tool_model, settings.code_model, settings.only_model, settings.fim_model) if m]
    return [m for m in dict.fromkeys(wanted) if not core.model_present(m, models)]


def pull_hint(settings: core.Settings, model: str) -> str:
    """Solo con destino local se sugiere ``ollama pull``; en remoto lo gestiona el gateway."""
    if settings.destination == policy.DEST_LOCAL:
        return f"Falta {model}: ollama pull {model}"
    return f"El endpoint no anuncia {model}: pídelo a quien gestiona el gateway."


# --------------------------------------------------------------------------- bench

def _bench_files(root: Path) -> list[tuple[Path, str]]:
    found: list[tuple[Path, str]] = []
    for path in sorted(root.rglob("*")):
        label = BENCH_LABELS.get(path.suffix)
        skip = set(path.relative_to(root).parts) & {".git", "node_modules", "__pycache__"}
        if label and not skip and path.is_file():
            found.append((path, label))
        if len(found) >= BENCH_SAMPLE:
            break
    return found


def bench_model(settings: core.Settings, model: str, root: Path) -> dict[str, Any]:
    """Clasifica ficheros del repo por lenguaje sin ver la extensión: precisión y tokens/s."""
    files = _bench_files(root)
    labels = sorted(set(BENCH_LABELS.values()))
    instruction = tasks.build_instruction(tasks.DEFAULT_TASKS["classify"], {"labels": labels})
    llm = settings.client()
    hits = 0
    speeds: list[float] = []
    for path, label in files:
        text = path.read_text(encoding=core.ENCODING, errors="replace")[:2000]
        result = llm.chat(model, instruction, text, False, settings.timeout_s)
        hits += 1 if label in result.content.lower() else 0
        speeds.append(result.tokens_per_second())
    return {"model": model, "samples": len(files), "accuracy": round(hits / len(files), 2) if files else 0.0,
            "tokens_per_s": round(sum(speeds) / len(speeds), 1) if speeds else 0.0}


def bench_path(settings: core.Settings, root: Path | None = None) -> Path:
    return (settings.project_file.parent.parent if settings.project_file else repo_root(root)) / BENCH_FILE


def save_bench(results: Sequence[Mapping[str, Any]], path: Path) -> None:
    data = _read_json(path)
    data.setdefault("models", {}).update({str(r["model"]): dict(r) for r in results})
    _write_json(path, data)


def measured_models(settings: core.Settings, root: Path | None = None) -> list[str]:
    try:
        return sorted(_read_json(bench_path(settings, root)).get("models", {}))
    except ValueError:
        return []


# --------------------------------------------------------------------------- DOC-16

def addon_version() -> str:
    try:
        data = json.loads((_HERE.parent.parent / MANIFEST).read_text(encoding=core.ENCODING))
    except (OSError, ValueError):
        return ""
    return str(data.get("version") or "") if isinstance(data, dict) else ""


def probe_remote(url: str) -> str:
    """``""`` si el nodo remoto responde (cualquier código HTTP vale: 401 sin token es lo normal)."""
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    try:
        http.request(url, ping, PROBE_TIMEOUT_S)
    except http.HttpError as exc:
        return "" if exc.status else str(exc)
    return ""


def _config_problems(settings: core.Settings, registered: bool | None) -> list[str]:
    problems: list[str] = []
    if http.url_problem(settings.url):
        problems.append(http.url_problem(settings.url))
    if settings.allow_private_remote and settings.destination == policy.DEST_LOCAL:
        problems.append("llm.allow_private_remote no hace falta con destino local.")
    if registered is False:
        problems.append(f"El servidor MCP {core.SERVER_NAME} no está registrado o no apunta a {SERVER_SCRIPT}.")
    if settings.telemetry.sink.enabled and http.url_problem(settings.telemetry.sink.url):
        problems.append("session_sink habilitado con URL no válida.")
    return problems


def doctor_findings(start: Path | None = None, registered: bool | None = None,
                    environ: Mapping[str, str] | None = None) -> tuple[str, str, list[str], list[str]]:
    """(estado, mensaje, evidencias, modelos que faltan) para DOC-16 en los dos doctores."""
    settings = core.load_settings(start, environ)
    status = core.get_status(settings)
    evidence = [f"Modo: {settings.mode} (efectivo: {status.effective})",
                f"Endpoint: {status.url} ({status.destination}, privados: {status.private_allowed})"]
    if settings.mode == core.MODE_OFF:
        return STATUS_SKIP, "Conector LLM apagado (llm.mode=off).", evidence, []
    token_problem = http.token_env_problem(settings.token_env, settings.environ)
    if token_problem:
        return STATUS_FAIL, token_problem, evidence, []
    if not status.reachable:
        if settings.mode == core.MODE_AUTO:
            return STATUS_SKIP, "Sin endpoint LLM: el modo auto se queda en off.", evidence, []
        return STATUS_FAIL, f"Modo {settings.mode} pero el endpoint no responde: {status.reason}", evidence, []
    missing = missing_models(settings, status.models)
    problems = _config_problems(settings, registered)
    if not settings.tool_model:
        problems.insert(0, settings.env_error or "Falta llm.tool (modelo de herramienta).")
    problems.extend(pull_hint(settings, m) for m in missing)
    unmeasured = [m for m in (settings.tool_model,) if m and m not in missing
                  and m not in measured_models(settings, start)]
    if unmeasured:
        problems.append(f"Modelos sin medir: {', '.join(unmeasured)} (aecb_llm.py bench).")
    evidence.append(f"Modelos del endpoint: {', '.join(status.models[:8]) or 'ninguno'}")
    if problems:
        return STATUS_WARN, problems[0], problems[1:] + evidence, missing
    return STATUS_PASS, f"Conector LLM listo ({settings.tool_model}).", evidence, []


# --------------------------------------------------------------------------- CLI

def _cmd_status(args: argparse.Namespace, settings: core.Settings) -> int:
    status = core.get_status(settings)
    if args.json:
        print(json.dumps(asdict(status), ensure_ascii=False, indent=2))
        return 0
    print(f"{TAG} modo={status.mode} efectivo={status.effective} url={status.url} destino={status.destination}")
    print(f"  ficheros privados: {'sí' if status.private_allowed else 'no'}")
    print(f"  modelo de herramienta: {status.tool_model or '(sin configurar)'}"
          f" ({'disponible' if status.tool_model_present else 'no disponible'})")
    if status.reason:
        print(f"  {status.reason}")
    return 0


def _cmd_set(args: argparse.Namespace, settings: core.Settings) -> int:
    print(f"{TAG} llm.mode={args.command} en {set_mode(args.command, settings)}")
    return 0


def _cmd_run(args: argparse.Namespace, settings: core.Settings) -> int:
    payload: dict[str, Any] = {"task": args.task, "params": dict(p.split("=", 1) for p in args.param or [] if "=" in p)}
    if args.model_role:
        payload["model_role"] = args.model_role
    if args.path:
        payload["paths"] = args.path
    elif args.text is not None:
        payload["text"] = args.text
    elif not sys.stdin.isatty():
        payload["text"] = sys.stdin.read()
    result = core.run_task(settings, payload)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if core.K_ERROR in result else 0


def _cmd_bench(args: argparse.Namespace, settings: core.Settings) -> int:
    models = [m for m in (args.models.split(",") if args.models else [settings.tool_model, settings.only_model]) if m]
    if not models:
        print(f"{TAG} Sin modelos que medir (llm.tool / --models).", file=sys.stderr)
        return 1
    results = [bench_model(settings, model, repo_root()) for model in models]
    path = bench_path(settings)
    save_bench(results, path)
    for row in results:
        print(f"{TAG} {row['model']}: precisión {row['accuracy']} · {row['tokens_per_s']} tokens/s")
    print(f"  Guardado en {path}")
    return 0


def _cmd_only(args: argparse.Namespace, settings: core.Settings) -> int:
    import aecb_llm_only as only  # noqa: PLC0415 - solo en este modo

    if args.harness == "agy":
        return only.run_agy(settings)
    return only.run_claude(settings, [a for a in args.extra if a != "--"])


def _cmd_doctor(args: argparse.Namespace, _settings: core.Settings) -> int:
    registered = {"yes": True, "no": False}.get(args.registered)
    status, message, evidence, missing = doctor_findings(None, registered)
    if args.remote_url:
        problem = probe_remote(args.remote_url)
        evidence.append(f"Nodo remoto {http.safe_url(args.remote_url)}: {problem or 'responde'}")
        if problem and status in (STATUS_PASS, STATUS_SKIP):
            status, message = STATUS_WARN, f"El nodo remoto registrado no responde: {problem}"
    print(json.dumps({"status": status, "message": message, "evidence": evidence, "missing": missing,
                      "version": addon_version(), "harness_min": HARNESS_MIN_VERSION}, ensure_ascii=False))
    return 0


def _cmd_usage(args: argparse.Namespace, _settings: core.Settings) -> int:
    import aecb_llm_metrics as metrics  # noqa: PLC0415

    summary = telemetry.sessions_summary()
    phase = metrics.phase_metrics()
    if args.json:
        print(json.dumps({**summary, "phase": phase}, ensure_ascii=False, indent=2))
        return 0
    print(f"{TAG} sesiones .json: {summary['sessions']} ({summary['prompts']} prompts). {summary['dir']}")
    shown = ", ".join(f"{k}={'-' if v is None else v}" for k, v in phase.items())
    print(f"  métricas de fase: {shown}")
    return 0


def _cmd_register(args: argparse.Namespace, _settings: core.Settings) -> int:
    path = args.config or default_agy_config()
    print(f"{TAG} {'registrado' if register_agy(path, args.python) else 'ya estaba registrado'} en {path}")
    return 0


def _cmd_setup(args: argparse.Namespace, _settings: core.Settings) -> int:
    env_path = (
        Path(args.env_dir).expanduser() / aecb_config.ENV_FILE
        if args.env_dir
        else aecb_config.env_file() or aecb_config.default_env_file()
    )
    if env_path is None:
        raise core.LLMError(
            f"No se pudo determinar la ruta de {aecb_config.ENV_FILE.as_posix()}: "
            "define HOME/XDG_CONFIG_HOME/APPDATA o pasa --env-dir."
        )
    changed = write_env_settings(env_path, {k: getattr(args, k) for k in SETUP_KEYS})
    if getattr(args, KEY_WORKSPACE, ""):
        changed = write_env_workspace(env_path, getattr(args, KEY_WORKSPACE)) or changed
    print(f"{TAG} {'actualizado' if changed else 'sin cambios'}: {env_path}")
    settings = core.load_settings(environ={**os.environ, aecb_config.ENV_DIR_VAR: str(env_path.parent.parent)})
    status = core.get_status(settings)
    for model in missing_models(settings, status.models) if status.reachable else []:
        print(f"  {pull_hint(settings, model)}")
    if not args.no_agy:
        config = args.agy_config or default_agy_config()
        print(f"  Antigravity: {'registrado' if register_agy(config, args.python) else 'ya estaba'} en {config}")
    return _cmd_status(argparse.Namespace(json=False), settings)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Conector LLM compatible con OpenAI (llm).")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status").add_argument("--json", action="store_true")
    for mode in (core.MODE_AUTO, core.MODE_OFF, core.MODE_TOOL, "on"):
        sub.add_parser(mode, help="Guarda llm.mode en .governance/aecb.json.")
    run = sub.add_parser("run", help="Ejecuta una tarea (texto por stdin/--text o --path).")
    run.add_argument("task")
    run.add_argument("--path", action="append")
    run.add_argument("--text", default=None)
    run.add_argument("--param", action="append", help="clave=valor")
    run.add_argument("--model-role", choices=(tasks.ROLE_AUTO, tasks.ROLE_TOOL, tasks.ROLE_CODE), default="")
    only = sub.add_parser("only", help="Sesión solo con el modelo del endpoint.")
    only.add_argument("--harness", choices=("claude", "agy"), default="claude")
    only.add_argument("extra", nargs=argparse.REMAINDER)
    sub.add_parser("bench").add_argument("--models", default="")
    sub.add_parser("usage").add_argument("--json", action="store_true")
    doctor = sub.add_parser("doctor", help="DOC-16 en JSON para los doctores de los harness.")
    doctor.add_argument("--registered", choices=("yes", "no", "unknown"), default="unknown")
    doctor.add_argument("--remote-url", default="", help="URL del nodo remoto registrado, para comprobar que responde.")
    reg = sub.add_parser("register-agy")
    reg.add_argument("--config", type=Path, default=None)
    reg.add_argument("--python", default=sys.executable or "python")
    setup = sub.add_parser("setup", help="Guarda endpoint y modelos en env.json estándar (o --env-dir) y registra Antigravity.")
    setup.add_argument("--env-dir", default="", help="Override opcional de la carpeta base para aecb/env.json.")
    setup.add_argument("--workspace", default="", help="Ruta (o rutas separadas por pathsep) para paths.workspace.")
    for key in SETUP_KEYS:
        setup.add_argument(f"--{key.replace('_', '-')}", dest=key, default="")
    setup.add_argument("--no-agy", action="store_true")
    setup.add_argument("--agy-config", type=Path, default=None)
    setup.add_argument("--python", default=sys.executable or "python")
    args = parser.parse_args(argv)
    if args.command == "on":
        args.command = core.MODE_TOOL
    return args


HANDLERS: dict[str, Callable[[argparse.Namespace, core.Settings], int]] = {
    "status": _cmd_status, "run": _cmd_run, "bench": _cmd_bench, "only": _cmd_only,
    "usage": _cmd_usage, "doctor": _cmd_doctor, "register-agy": _cmd_register, "setup": _cmd_setup,
}


def main(argv: Sequence[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding=core.ENCODING)
    args = parse_args(argv)
    try:
        return HANDLERS.get(args.command, _cmd_set)(args, core.load_settings())
    except (core.LLMError, http.HttpError, ValueError, OSError) as exc:
        print(f"{TAG} {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
