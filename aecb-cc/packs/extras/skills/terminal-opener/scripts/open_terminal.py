#!/usr/bin/env python3
"""Open an executable and its argument array in a visible terminal (shell-free).

Pure Python stdlib replacement for open-terminal.js.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path, PureWindowsPath
import re
import subprocess
import sys
from typing import Any, Callable, Dict, Mapping, Optional, Sequence, Tuple

DEFAULT_TERMINAL = "wezterm"
SYNC_TIMEOUT_S = 10
SUPPORTED_TERMINALS = frozenset({DEFAULT_TERMINAL})
ENCODING = "utf-8"

_TERMINAL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_CONTROL_RE = re.compile(r"[\0\r\n]")
_WS_RE = re.compile(r"\s")
_SHELL_META_RE = re.compile(r"[;&|<>`$]")
_MSG_NOT_INTERPOLATED = "Executable must be one argv entry, not an interpolated shell command string."
_MSG_INSTALL_WEZTERM = "Install WezTerm and ensure wezterm is on PATH, then rerun with --detect."


@dataclass(frozen=True)
class LaunchOptions:
    argv: Tuple[str, ...]
    cwd: str
    detect: bool
    dry_run: bool
    executable: Optional[str]
    help: bool
    json_output: bool
    mode: str
    terminal: str


def usage() -> str:
    return (
        "Open an executable and its argument array in a visible terminal.\n\n"
        "Usage:\n"
        "  python3 skills/terminal-opener/scripts/open_terminal.py [options] -- <executable> [args...]\n"
        "  python3 skills/terminal-opener/scripts/open_terminal.py --detect [--terminal <name>] [--json]\n\n"
        "Options:\n"
        "  --terminal <name>  Terminal adapter (default: AECB_TERMINAL or wezterm).\n"
        "  --cwd <path>       Initial host directory (default: current directory).\n"
        "  --recover          Start a standalone terminal with stock configuration.\n"
        "  --standalone       Alias for --recover.\n"
        "  --detect           Check whether the selected terminal can be launched.\n"
        "  --launch           Explicitly open the terminal (the default only prints a plan).\n"
        "  --dry-run          Explicitly print the launch plan without opening a terminal.\n"
        "  --json             Emit the plan, capability, or launch result as JSON.\n"
        "  --help, -h         Show this help.\n\n"
        "Always pass the executable and arguments as separate entries after --.\n"
        "Shell command strings are not accepted.\n"
    )


def _is_abs_path(value: str) -> bool:
    return os.path.isabs(value) or PureWindowsPath(value).is_absolute()


def validate_terminal_name(value: str) -> None:
    if not _TERMINAL_RE.match(value):
        raise ValueError("Invalid terminal name; use a simple adapter name such as wezterm.")


def validate_cwd(value: str) -> None:
    if "\0" in value:
        raise ValueError("--cwd must not contain a NUL byte.")
    if not _is_abs_path(value):
        raise ValueError("--cwd must be an absolute path.")


def validate_executable(value: str) -> None:
    if not value or _CONTROL_RE.search(value):
        raise ValueError("Executable must be a non-empty argv entry without control bytes.")
    ws_match = _WS_RE.search(value)
    ws_idx = ws_match.start() if ws_match else -1
    sep_indices = [idx for idx in (value.find("/"), value.find("\\")) if idx >= 0]
    first_sep = min(sep_indices) if sep_indices else -1
    is_path = _is_abs_path(value) or (first_sep >= 0 and (ws_idx < 0 or first_sep < ws_idx))
    if ws_idx >= 0 and not is_path:
        raise ValueError(_MSG_NOT_INTERPOLATED)
    if not is_path and _SHELL_META_RE.search(value):
        raise ValueError(_MSG_NOT_INTERPOLATED)


def validate_argv(argv: Sequence[str]) -> None:
    for item in argv:
        if "\0" in item:
            raise ValueError("Arguments must not contain NUL bytes.")


def _read_value(argv: Sequence[str], idx: int, option: str) -> str:
    if idx + 1 >= len(argv) or argv[idx + 1].startswith("--"):
        raise ValueError(f"Missing value for {option}.")
    return argv[idx + 1]


def parse_args(
    argv: Sequence[str], env: Optional[Mapping[str, str]] = None, cwd: Optional[str] = None
) -> LaunchOptions:
    environ = env if env is not None else os.environ
    terminal = environ.get("AECB_TERMINAL") or DEFAULT_TERMINAL
    initial_cwd = cwd or os.getcwd()
    detect = False
    dry_run = True
    dry_run_req = False
    launch_req = False
    show_help = False
    json_out = False
    mode = "normal"
    executable: Optional[str] = None
    extra_argv: Tuple[str, ...] = ()
    idx = 0
    while idx < len(argv):
        arg = argv[idx]
        if arg == "--":
            executable = argv[idx + 1] if idx + 1 < len(argv) else None
            extra_argv = tuple(argv[idx + 2:])
            break
        if arg == "--terminal":
            terminal = _read_value(argv, idx, arg)
            idx += 1
        elif arg == "--cwd":
            initial_cwd = _read_value(argv, idx, arg)
            idx += 1
        elif arg in ("--recover", "--standalone"):
            mode = "recover"
        elif arg == "--detect":
            detect = True
        elif arg == "--launch":
            launch_req = True
            dry_run = False
        elif arg == "--dry-run":
            dry_run_req = True
            dry_run = True
        elif arg == "--json":
            json_out = True
        elif arg in ("--help", "-h"):
            show_help = True
        else:
            raise ValueError(f'Unknown option "{arg}"; put the executable after --.')
        idx += 1
    if launch_req and dry_run_req:
        raise ValueError("--launch and --dry-run are mutually exclusive.")
    validate_terminal_name(terminal)
    validate_cwd(initial_cwd)
    if not show_help and not detect and not executable:
        raise ValueError("An executable is required after --.")
    if executable:
        validate_executable(executable)
    validate_argv(extra_argv)
    return LaunchOptions(
        argv=extra_argv, cwd=initial_cwd, detect=detect, dry_run=dry_run,
        executable=executable, help=show_help, json_output=json_out,
        mode=mode, terminal=terminal,
    )


def build_launch_plan(options: LaunchOptions) -> Dict[str, Any]:
    launch_mode = "recover" if options.mode == "recover" else "mux"
    if options.terminal not in SUPPORTED_TERMINALS:
        return {
            "ok": False, "reason": "unsupported-terminal",
            "action": f'Terminal "{options.terminal}" is not supported. Install WezTerm, then rerun with --terminal wezterm.',
            "terminal": options.terminal, "executable": options.executable,
            "argv": list(options.argv), "cwd": options.cwd, "dryRun": options.dry_run,
            "launchMode": launch_mode, "command": None, "args": None,
            "fallback": None, "probe": None,
        }
    cmd_args = [options.executable, *options.argv] if options.executable else []
    recover = options.mode == "recover"
    args = (
        ["--skip-config", "start", "--always-new-process", "--cwd", options.cwd, "--", *cmd_args]
        if recover
        else ["cli", "spawn", "--new-window", "--cwd", options.cwd, "--", *cmd_args]
    )
    fallback = None if recover else {"command": DEFAULT_TERMINAL, "args": ["start", "--cwd", options.cwd, "--", *cmd_args]}
    return {
        "ok": True, "reason": None, "action": None, "terminal": options.terminal,
        "executable": options.executable, "argv": list(options.argv), "cwd": options.cwd,
        "dryRun": options.dry_run, "launchMode": launch_mode, "command": DEFAULT_TERMINAL,
        "args": args, "fallback": fallback, "probe": {"command": DEFAULT_TERMINAL, "args": ["--version"]},
    }


def _unavailable(terminal: str, reason: str, detail: str) -> Dict[str, Any]:
    return {
        "terminal": terminal, "supported": True, "available": False,
        "reason": reason, "detail": detail, "action": _MSG_INSTALL_WEZTERM,
    }


def _default_run(argv: Sequence[str], cwd: Optional[str] = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(argv), cwd=cwd, capture_output=True, text=True,
        encoding=ENCODING, errors="replace", timeout=SYNC_TIMEOUT_S, check=False,
    )


def _default_popen(argv: Sequence[str], cwd: str) -> None:
    kwargs: Dict[str, Any] = {
        "cwd": cwd, "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(list(argv), **kwargs)  # noqa: S603


RunFn = Callable[[Sequence[str], Optional[str]], subprocess.CompletedProcess[str]]
PopenFn = Callable[[Sequence[str], str], None]


def detect_terminal_capability(plan: Mapping[str, Any], runner: Optional[RunFn] = None) -> Dict[str, Any]:
    if not plan["ok"]:
        return {
            "terminal": plan["terminal"], "supported": False, "available": False,
            "reason": plan["reason"], "detail": None, "action": plan["action"],
        }
    run_fn = runner or _default_run
    probe = plan["probe"]
    try:
        proc = run_fn([probe["command"], *probe["args"]], None)
    except FileNotFoundError as exc:
        return _unavailable(plan["terminal"], "not-installed", str(exc))
    except (subprocess.TimeoutExpired, OSError) as exc:
        return _unavailable(plan["terminal"], "probe-failed", str(exc))
    if proc.returncode != 0:
        return _unavailable(plan["terminal"], "probe-failed", f"Terminal version probe exited with status {proc.returncode}.")
    return {
        "terminal": plan["terminal"], "supported": True, "available": True,
        "reason": None, "detail": None, "action": None, "version": (proc.stdout or "").strip(),
    }


def launch(
    plan: Mapping[str, Any], runner: Optional[RunFn] = None, popen: Optional[PopenFn] = None
) -> Dict[str, Any]:
    run_fn = runner or _default_run
    spawn_fn = popen or _default_popen
    capability = detect_terminal_capability(plan, run_fn)
    if not capability["available"]:
        raise RuntimeError(f"{capability['reason']}: {capability['action']}")
    if plan["launchMode"] == "recover":
        spawn_fn([plan["command"], *plan["args"]], plan["cwd"])
        return {"strategy": "detached-recover", "capability": capability}
    try:
        mux_res = run_fn([plan["command"], *plan["args"]], plan["cwd"])
        if mux_res.returncode == 0:
            return {"strategy": "mux", "capability": capability}
        mux_failure = f"{plan['command']} cli spawn exited with status {mux_res.returncode}: {(mux_res.stderr or '').strip()}"
    except (OSError, subprocess.SubprocessError) as exc:
        mux_failure = str(exc)
    fallback = plan["fallback"]
    spawn_fn([fallback["command"], *fallback["args"]], plan["cwd"])
    return {"strategy": "detached-fallback", "capability": capability, "muxFailure": mux_failure}


def format_launch_result(plan: Mapping[str, Any], result: Mapping[str, Any], json_output: bool) -> str:
    if json_output:
        return f"{json.dumps({**plan, **result}, indent=2)}\n"
    summary = f"Open {plan['executable']} in {plan['terminal']} using {plan['launchMode']} mode.\n"
    if result["strategy"] != "detached-fallback":
        return summary
    return f"{summary}Mux launch failed: {result['muxFailure']}\n"


def _emit_plan(plan: Mapping[str, Any], json_output: bool) -> None:
    if json_output:
        sys.stdout.write(f"{json.dumps(plan, indent=2)}\n")
    elif not plan["ok"]:
        sys.stdout.write(f"{plan['action']}\n")
    else:
        sys.stdout.write(f"Open {plan['executable']} in {plan['terminal']} using {plan['launchMode']} mode.\n")


def _emit_capability(cap: Mapping[str, Any], json_output: bool) -> None:
    if json_output:
        sys.stdout.write(f"{json.dumps(cap, indent=2)}\n")
    elif cap["available"]:
        sys.stdout.write(f"{cap['terminal']} is available ({cap['version']}).\n")
    else:
        sys.stdout.write(f"{cap['terminal']} is unavailable. {cap['action']}\n")


def main(argv: Optional[Sequence[str]] = None) -> int:
    try:
        options = parse_args(list(sys.argv[1:] if argv is None else argv))
        if options.help:
            sys.stdout.write(usage())
            return 0
        plan = build_launch_plan(options)
        if options.detect:
            cap = detect_terminal_capability(plan)
            _emit_capability(cap, options.json_output)
            return 0 if cap["available"] else 1
        if options.dry_run:
            _emit_plan(plan, options.json_output)
            return 0
        result = launch(plan)
        sys.stdout.write(format_launch_result(plan, result, options.json_output))
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
