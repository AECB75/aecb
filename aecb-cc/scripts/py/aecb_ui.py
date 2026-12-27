#!/usr/bin/env python3
"""
Interruptores de la UI de aecb (aecb_ui.py): status line, avisos, ccusage y
extensiones recomendadas de VS Code / Antigravity.

Uso::

    python aecb_ui.py status [--harness claude|agy]
    python aecb_ui.py statusline on|off [--scope user|project|local] [--force]
    python aecb_ui.py statusline on|off --harness agy   # CLI de Antigravity (~/.gemini/antigravity-cli)
    python aecb_ui.py repair              # hook SessionStart: ruta nueva tras actualizar el plugin
    python aecb_ui.py notify auto|on|off  # ui.notify en .governance/aecb.json
    python aecb_ui.py ccusage on|off      # ui.ccusage en .governance/aecb.json
    python aecb_ui.py usage [daily|monthly|session|blocks]
    python aecb_ui.py usage [daily|monthly|session] --harness agy   # tokens estimados de Antigravity
    python aecb_ui.py vscode [--apply]    # extensiones recomendadas en .vscode/extensions.json

El plugin no puede fijar ``statusLine`` por sí mismo: este script lo escribe en el
``settings.json`` de Claude Code y solo toca la entrada que es suya.

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_config  # noqa: E402
import aecb_notify  # noqa: E402
import aecb_python  # noqa: E402
import aecb_statusline  # noqa: E402
import harness_registry  # noqa: E402

ENCODING = "utf-8"
PREFIX = "[aecb-ui]"
SCRIPT_NAME = "aecb_statusline.py"
KEY_STATUSLINE = "statusLine"
KEY_COMMAND = "command"
CCUSAGE = "ccusage"
SCOPES = ("user", "project", "local")
HARNESSES = ("claude", "agy")
AGY_AGENT_FLAG = "--agent agy"
REPORT_DAILY = "daily"
REPORT_MONTHLY = "monthly"
REPORT_SESSION = "session"
SETTINGS_JSON = "settings.json"
ARG_HARNESS = "--harness"
USAGE_REPORTS = (REPORT_DAILY, REPORT_MONTHLY, REPORT_SESSION, "blocks")
AGY_REPORTS = (REPORT_DAILY, REPORT_MONTHLY, REPORT_SESSION)
AGY_DATE_FORMATS = {REPORT_DAILY: "%Y-%m-%d", REPORT_MONTHLY: "%Y-%m"}
CCUSAGE_HINT = "ccusage no está en el PATH. Es gratuito (MIT): npm install -g ccusage (o bun/pnpm). aecb no lo descarga."
EXTENSIONS_REL = Path(".vscode") / "extensions.json"

# Extensiones gratuitas, publicadas en el Marketplace de VS Code y en Open VSX (Antigravity).
RECOMMENDED_EXTENSIONS: Tuple[Tuple[str, str], ...] = (
    ("anthropic.claude-code", "Claude Code en el editor (diffs, @-menciones, /ide)"),
    ("gruntfuggly.todo-tree", "panel de TODO/FIXME del código"),
    ("eamodio.gitlens", "estado Git, blame y ramas (las funciones Pro no hacen falta)"),
    ("mhutchie.git-graph", "grafo de ramas y commits"),
    ("davidanson.vscode-markdownlint", "el mismo markdownlint que usan los hooks"),
)


class UiError(RuntimeError):
    """Operación que no se puede hacer sin pisar algo ajeno."""


# --------------------------------------------------------------------------- settings.json de Claude Code

def repo_root(start: Optional[Path] = None) -> Path:
    current = (start or Path.cwd()).resolve()
    for folder in (current, *current.parents):
        if (folder / ".git").exists():
            return folder
    return current


def settings_path(scope: str, start: Optional[Path] = None, environ: Optional[Mapping[str, str]] = None) -> Path:
    env = os.environ if environ is None else environ
    if scope == "user":
        base = env.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
        return Path(base).expanduser() / SETTINGS_JSON
    name = "settings.local.json" if scope == "local" else SETTINGS_JSON
    return repo_root(start) / ".claude" / name


def agy_settings_path(home: Optional[Path] = None) -> Path:
    """settings.json del CLI de Antigravity (allí vive su ``statusLine``)."""
    return (home or Path.home()) / ".gemini" / "antigravity-cli" / SETTINGS_JSON


def _quoted(path: str) -> str:
    return aecb_python.quote_command_token(path)


def statusline_command(script: Optional[Path] = None, harness: str = HARNESSES[0]) -> str:
    target = (script or _HERE / SCRIPT_NAME).resolve().as_posix()
    if harness == HARNESSES[1]:
        # El CLI de Antigravity usa sh -c o cmd /c: el intérprete va con ruta absoluta y sin sintaxis de shell.
        return f"{aecb_python.format_python_command()} {_quoted(target)} {AGY_AGENT_FLAG}"
    return f'P=$(command -v python || command -v python3); "$P" "{target}"'


def _read_json(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding=ENCODING) or "{}")
    if not isinstance(data, dict):
        raise UiError(f"{path} no es un objeto JSON.")
    return data


def _write_json(path: Path, data: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding=ENCODING)


def is_ours(entry: Any) -> bool:
    return isinstance(entry, dict) and SCRIPT_NAME in str(entry.get(KEY_COMMAND, ""))


def statusline_on(path: Path, force: bool = False, script: Optional[Path] = None, harness: str = HARNESSES[0]) -> bool:
    """Escribe la status line de aecb. Devuelve True si cambió algo."""
    data = _read_json(path)
    current = data.get(KEY_STATUSLINE)
    if current and not is_ours(current) and not force:
        raise UiError(f"{path} ya tiene otra statusLine; usa --force para sustituirla.")
    wanted = {"type": KEY_COMMAND, KEY_COMMAND: statusline_command(script, harness), "padding": 0}
    if current == wanted:
        return False
    data[KEY_STATUSLINE] = wanted
    _write_json(path, data)
    return True


def statusline_off(path: Path) -> bool:
    data = _read_json(path)
    current = data.get(KEY_STATUSLINE)
    if current is None:
        return False
    if not is_ours(current):
        raise UiError(f"La statusLine de {path} no es de aecb; no la toco.")
    del data[KEY_STATUSLINE]
    _write_json(path, data)
    return True


def _script_in(command: str) -> Optional[Path]:
    for chunk in command.split('"'):
        if chunk.endswith(SCRIPT_NAME):
            return Path(chunk)
    return None


def repair(paths: Sequence[Path], script: Optional[Path] = None) -> List[Path]:
    """Actualiza la ruta de las status lines de aecb que apuntan a un script que ya no existe."""
    fixed: List[Path] = []
    for path in paths:
        try:
            data = _read_json(path)
        except (OSError, ValueError, UiError):
            continue
        entry = data.get(KEY_STATUSLINE)
        if not is_ours(entry):
            continue
        old = _script_in(str(entry.get(KEY_COMMAND, "")))
        if old is not None and old.is_file():
            continue
        harness = HARNESSES[1] if AGY_AGENT_FLAG in str(entry.get(KEY_COMMAND, "")) else HARNESSES[0]
        entry[KEY_COMMAND] = statusline_command(script, harness)
        _write_json(path, data)
        fixed.append(path)
    return fixed


# --------------------------------------------------------------------------- .governance/aecb.json

def set_project_value(key: str, value: Any, start: Optional[Path] = None) -> Path:
    """Guarda ``key`` (con puntos) en .governance/aecb.json del repo (idempotente)."""
    path = aecb_config.find_project_file(start) or (repo_root(start) / aecb_config.PROJECT_FILE)
    data = _read_json(path)
    node = data
    *parents, leaf = key.split(".")
    for part in parents:
        node = node.setdefault(part, {})
    if node.get(leaf) != value:
        node[leaf] = value
        _write_json(path, data)
    return path


# --------------------------------------------------------------------------- VS Code / Antigravity

def merge_recommendations(path: Path, ids: Sequence[str]) -> Tuple[bool, List[str]]:
    """Añade ``ids`` a ``recommendations`` sin quitar nada. (cambió, añadidas)."""
    data: Dict[str, Any] = {}
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding=ENCODING) or "{}")
        except ValueError as exc:
            raise UiError(f"{path} tiene comentarios o no es JSON; añade a mano el bloque de 'vscode'.") from exc
    recs = data.setdefault("recommendations", [])
    known = {str(r).lower() for r in recs}
    added = [ext for ext in ids if ext.lower() not in known]
    if added:
        recs.extend(added)
        _write_json(path, data)
    return bool(added), added


# --------------------------------------------------------------------------- comandos

def _scope_paths(start: Optional[Path] = None) -> List[Path]:
    return [*(settings_path(scope, start) for scope in SCOPES), agy_settings_path()]


def _harness(args: argparse.Namespace) -> str:
    explicit = getattr(args, "harness", None)
    if explicit in HARNESSES:
        return str(explicit)
    detected = harness_registry.current_harness(here=_HERE)
    return detected if detected in HARNESSES else HARNESSES[1]


def cmd_status(args: argparse.Namespace) -> int:
    ui = aecb_statusline.load_ui()
    cfg = aecb_config.load()
    harness = _harness(args)
    agy = harness == HARNESSES[1]
    print(f"{PREFIX} harness: {harness}")
    if agy:
        cli = "instalada" if is_ours(_safe_entry(agy_settings_path())) else "no instalada"
        print(f"{PREFIX} statusline (CLI de Antigravity): {cli} · en el editor, aecb_statusline.py --plain --agent agy")
    else:
        installed = [scope for scope in SCOPES if is_ours(_safe_entry(settings_path(scope)))]
        print(f"{PREFIX} statusline: {'instalada en ' + ', '.join(installed) if installed else 'no instalada'}"
              f" · ui.statusline={ui.enabled} · segmentos={','.join(ui.segments)}")
    print(f"{PREFIX} contexto: aviso {ui.warn_pct}% · crítico {ui.crit_pct}%")
    print(f"{PREFIX} avisos: ui.notify={aecb_notify.notify_mode(cfg)} · activos aquí="
          f"{aecb_notify.enabled(cfg, os.environ, sys.platform)}")
    if agy:
        print(f"{PREFIX} ccusage: no aplica; tokens estimados con aecb_ui.py usage --harness agy")
    else:
        print(f"{PREFIX} ccusage: ui.ccusage={ui.ccusage} · en PATH={shutil.which(CCUSAGE) is not None}")
    return 0


def _safe_entry(path: Path) -> Any:
    try:
        return _read_json(path).get(KEY_STATUSLINE)
    except (OSError, ValueError, UiError):
        return None


def cmd_statusline(args: argparse.Namespace) -> int:
    harness = _harness(args)
    path = agy_settings_path() if harness == HARNESSES[1] else settings_path(args.scope)
    changed = statusline_on(path, args.force, harness=harness) if args.state == "on" else statusline_off(path)
    verb = "instalada" if args.state == "on" else "quitada"
    print(f"{PREFIX} [{harness}] statusline {verb if changed else 'sin cambios'} en {path}. Se ve en la próxima respuesta.")
    return 0


def cmd_repair(args: argparse.Namespace) -> int:
    for path in repair(_scope_paths()):
        if not args.quiet:
            print(f"{PREFIX} statusline reparada en {path}")
    return 0


def cmd_set(key: str, value: Any) -> int:
    path = set_project_value(key, value)
    print(f"{PREFIX} {key}={json.dumps(value)} en {path}")
    return 0


# --------------------------------------------------------------------------- uso en Antigravity

def _token_monitor() -> Any:
    """session_token_monitor solo existe en aecb (Antigravity); claude no lo espeja."""
    import session_token_monitor  # noqa: WPS433

    return session_token_monitor


def agy_usage_rows(report: str, transcripts: Sequence[Path]) -> List[Tuple[str, int, int]]:
    """(clave, sesiones, tokens estimados) por día, mes o sesión; lo más reciente primero."""
    totals: Dict[str, List[int]] = {}
    for path in transcripts:
        tokens = _token_monitor().analyze_transcript(path).estimated_tokens
        if report == REPORT_SESSION:
            key = path.parents[2].name
        else:
            key = datetime.fromtimestamp(path.stat().st_mtime).strftime(AGY_DATE_FORMATS[report])
        row = totals.setdefault(key, [0, 0])
        row[0] += 1
        row[1] += tokens
    if report == REPORT_SESSION:
        return [(key, n, tok) for key, (n, tok) in totals.items()]
    return [(key, n, tok) for key, (n, tok) in sorted(totals.items(), reverse=True)]


def cmd_usage_agy(report: str, home: Optional[Path] = None) -> int:
    if report not in AGY_REPORTS:
        print(f"{PREFIX} usage {report}: no aplica en Antigravity (usa {', '.join(AGY_REPORTS)}).")
        return 0
    stm = _token_monitor()
    transcripts = stm.find_transcripts(home)
    if not transcripts:
        print(f"{PREFIX} No hay transcripts de Antigravity en ~/.gemini/antigravity/brain/.")
        return 0
    rows = agy_usage_rows(report, transcripts)
    label = "sesión" if report == REPORT_SESSION else ("día" if report == REPORT_DAILY else "mes")
    print(f"  {label:<38} {'sesiones':>8} {'tokens (est.)':>14}")
    for key, sessions, tokens in rows:
        print(f"  {key:<38} {sessions:>8} {tokens:>14,}")
    total = sum(tokens for _key, _n, tokens in rows)
    print(f"{PREFIX} Total: {total:,} tokens estimados ({stm.CHARS_PER_TOKEN} caracteres/token). "
          "Antigravity no da coste en $.")
    return 0


def cmd_usage(args: argparse.Namespace) -> int:
    if _harness(args) == HARNESSES[1]:
        return cmd_usage_agy(args.report)
    exe = shutil.which(CCUSAGE)
    if exe is None:
        print(f"{PREFIX} {CCUSAGE_HINT}")
        return 0
    return subprocess.run([exe, args.report, "--offline"], check=False).returncode  # noqa: S603


def cmd_vscode(args: argparse.Namespace) -> int:
    ids = [ext for ext, _why in RECOMMENDED_EXTENSIONS]
    for ext, why in RECOMMENDED_EXTENSIONS:
        print(f"  {ext:<34} {why}")
    if not args.apply:
        print(f"{PREFIX} Añádelas con --apply (fusiona en {EXTENSIONS_REL}, no borra nada).")
        return 0
    path = repo_root() / EXTENSIONS_REL
    _changed, added = merge_recommendations(path, ids)
    print(f"{PREFIX} {len(added)} añadidas en {path}" if added else f"{PREFIX} {path} ya las recomienda todas.")
    return 0


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="UI de aecb: status line, avisos, ccusage y extensiones.")
    parser.add_argument("--quiet", action="store_true")
    sub = parser.add_subparsers(dest="command")
    p_st = sub.add_parser("status")
    p_st.add_argument(ARG_HARNESS, choices=HARNESSES, default=None)
    p_sl = sub.add_parser("statusline")
    p_sl.add_argument("state", choices=("on", "off"))
    p_sl.add_argument("--scope", choices=SCOPES, default="user")
    p_sl.add_argument("--force", action="store_true")
    p_sl.add_argument(ARG_HARNESS, choices=HARNESSES, default=None)
    sub.add_parser("repair")
    p_nt = sub.add_parser("notify")
    p_nt.add_argument("state", choices=(aecb_notify.NOTIFY_AUTO, aecb_notify.NOTIFY_ON, aecb_notify.NOTIFY_OFF))
    p_cu = sub.add_parser(CCUSAGE)
    p_cu.add_argument("state", choices=("on", "off"))
    p_us = sub.add_parser("usage")
    p_us.add_argument("report", nargs="?", choices=USAGE_REPORTS, default=REPORT_DAILY)
    p_us.add_argument(ARG_HARNESS, choices=HARNESSES, default=None)
    p_vs = sub.add_parser("vscode")
    p_vs.add_argument("--apply", action="store_true")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    handlers = {
        "statusline": cmd_statusline,
        "repair": cmd_repair,
        "notify": lambda a: cmd_set("ui.notify", a.state),
        CCUSAGE: lambda a: cmd_set("ui.ccusage", a.state == "on"),
        "usage": cmd_usage,
        "vscode": cmd_vscode,
    }
    try:
        return handlers.get(args.command or "status", cmd_status)(args)
    except (UiError, OSError, ValueError) as exc:
        if args.command == "repair":
            return 0
        print(f"{PREFIX} {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
