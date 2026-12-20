#!/usr/bin/env python3
"""Optional bounded OpenAI Codex critique adapter for council-multi-model.

Pure Python stdlib replacement for review-with-codex.js.
Reads one compact review packet from stdin and prints the labeled Codex critique.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Callable, Dict, Mapping, Optional, Sequence, Tuple

ENCODING = "utf-8"
DEFAULT_TIMEOUT_S = 60
MIN_TIMEOUT_S = 10
MAX_TIMEOUT_S = 120
MAX_PROMPT_BYTES = 64 * 1024
SUPPORTED_CODEX_VERSION = "0.146.0"
HOST_PROVIDERS = frozenset({"anthropic", "openai", "unknown"})
PROBE_TIMEOUT_S = 5
ALLOWED_ENV_KEYS: Tuple[str, ...] = (
    "PATH", "HOME", "USERPROFILE", "CODEX_HOME",
    "TMPDIR", "TMP", "TEMP", "SystemRoot", "ComSpec", "PATHEXT",
)
REQUIRED_TOOLLESS_FEATURES: Tuple[str, ...] = (
    "apps", "auth_elicitation", "browser_use", "browser_use_external",
    "browser_use_full_cdp_access", "computer_use", "code_mode_host", "goals",
    "hooks", "image_generation", "in_app_browser", "multi_agent",
    "plugin_sharing", "plugins", "remote_plugin", "shell_snapshot",
    "shell_tool", "skill_search", "skill_mcp_dependency_install",
    "tool_call_mcp_elicitation", "tool_suggest", "unified_exec",
    "workspace_dependencies",
)

_VERSION_RE = re.compile(r"^codex-cli\s+(\S+)$", re.MULTILINE)
_FEATURE_RE = re.compile(
    r"^(\S+)\s+(stable|under development|experimental|deprecated|removed)\s+(true|false)$"
)
_FLAG_CONSENT = "--consent-to-openai"
_FLAG_HOST = "--host-provider"
_FLAG_TIMEOUT = "--timeout-seconds"
_MSG_NOT_INSTALLED = "Codex CLI is not installed"
_MSG_ABSENT_PREFIX = "external review absent: "


class ReviewError(RuntimeError):
    """Domain error raised when bounded Codex review cannot proceed."""


class UsageError(ValueError):
    """Invalid CLI arguments for review_with_codex."""


@dataclass(frozen=True)
class ReviewOptions:
    consent: bool = False
    host_provider: Optional[str] = None
    timeout_s: int = DEFAULT_TIMEOUT_S
    show_help: bool = False


def usage() -> str:
    return "\n".join((
        "Usage: review_with_codex.py --consent-to-openai --host-provider <anthropic|openai|unknown>",
        "                            [--timeout-seconds <10-120>]",
        "",
        "Reads one compact review packet from stdin and prints the labeled Codex critique.",
    ))


def _parse_timeout(raw: Optional[str]) -> int:
    if raw is None:
        raise UsageError(f"{_FLAG_TIMEOUT} must be an integer from {MIN_TIMEOUT_S} to {MAX_TIMEOUT_S}")
    try:
        seconds = int(raw)
    except ValueError as exc:
        raise UsageError(f"{_FLAG_TIMEOUT} must be an integer from {MIN_TIMEOUT_S} to {MAX_TIMEOUT_S}") from exc
    if seconds < MIN_TIMEOUT_S or seconds > MAX_TIMEOUT_S or str(seconds) != raw.strip():
        raise UsageError(f"{_FLAG_TIMEOUT} must be an integer from {MIN_TIMEOUT_S} to {MAX_TIMEOUT_S}")
    return seconds


def parse_args(argv: Sequence[str]) -> ReviewOptions:
    consent = False
    host_provider: Optional[str] = None
    timeout_s = DEFAULT_TIMEOUT_S
    show_help = False
    idx = 0
    while idx < len(argv):
        arg = argv[idx]
        if arg == _FLAG_CONSENT:
            consent = True
        elif arg == _FLAG_HOST:
            idx += 1
            host_provider = argv[idx] if idx < len(argv) else None
        elif arg == _FLAG_TIMEOUT:
            idx += 1
            timeout_s = _parse_timeout(argv[idx] if idx < len(argv) else None)
        elif arg in ("--help", "-h"):
            show_help = True
        else:
            raise UsageError(f"unknown argument: {arg}")
        idx += 1
    if show_help:
        return ReviewOptions(show_help=True)
    if not consent:
        raise UsageError(f"explicit {_FLAG_CONSENT} is required")
    if host_provider not in HOST_PROVIDERS:
        raise UsageError(f"{_FLAG_HOST} must be anthropic, openai, or unknown")
    return ReviewOptions(consent=consent, host_provider=host_provider, timeout_s=timeout_s)


def provider_label(host_provider: Optional[str]) -> str:
    if host_provider == "anthropic":
        return "cross-provider external critique"
    if host_provider == "openai":
        return "same-provider external critique"
    return "provider relationship unverified"


def build_codex_args(temp_dir: str, output_file: str) -> list[str]:
    args = ["--ask-for-approval", "never"]
    for feature in REQUIRED_TOOLLESS_FEATURES:
        args.extend(("--disable", feature))
    args.extend((
        "exec", "--ephemeral", "--ignore-user-config", "--ignore-rules",
        "--strict-config", "--skip-git-repo-check", "--sandbox", "read-only",
        "--cd", temp_dir, "--color", "never",
        "--config", 'shell_environment_policy.inherit="none"',
        "--config", "skills.include_instructions=false",
        "--config", 'web_search="disabled"',
        "--config", "mcp_servers={}",
        "--output-last-message", output_file, "-",
    ))
    return args


def build_environment(source_env: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    env = source_env if source_env is not None else os.environ
    return {key: env[key] for key in ALLOWED_ENV_KEYS if env.get(key)}


def _default_run(
    argv: Sequence[str], cwd: str, env: Mapping[str, str], timeout_s: int, stdin_text: Optional[str] = None
) -> subprocess.CompletedProcess[str]:
    kwargs: Dict[str, object] = {
        "cwd": cwd, "env": dict(env), "capture_output": True, "text": True,
        "encoding": ENCODING, "errors": "replace", "timeout": timeout_s, "check": False,
    }
    if stdin_text is not None:
        kwargs["input"] = stdin_text
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(list(argv), **kwargs)  # type: ignore[arg-type]


Runner = Callable[[Sequence[str], str, Mapping[str, str], int, Optional[str]], subprocess.CompletedProcess[str]]


def _probe_codex(runner: Runner, args: Sequence[str], env: Mapping[str, str], label: str) -> str:
    try:
        proc = runner(["codex", *args], tempfile.gettempdir(), env, PROBE_TIMEOUT_S, None)
    except FileNotFoundError as exc:
        raise ReviewError(_MSG_NOT_INSTALLED) from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise ReviewError(f"Codex {label} probe failed: {exc}") from exc
    if proc.returncode != 0:
        lines = (proc.stderr or "").strip().splitlines()
        detail = lines[-1] if lines else ""
        suffix = f": {detail}" if detail else ""
        raise ReviewError(f"Codex {label} probe failed{suffix}")
    return (proc.stdout or "").strip()


def verify_toolless_support(
    runner: Optional[Runner] = None, env: Optional[Mapping[str, str]] = None
) -> str:
    run_fn = runner or _default_run
    clean_env = build_environment(env)
    version_text = _probe_codex(run_fn, ("--version",), clean_env, "version")
    match = _VERSION_RE.search(version_text)
    if not match:
        raise ReviewError("Codex version could not be verified for tool-less review")
    version = match.group(1)
    if version != SUPPORTED_CODEX_VERSION:
        raise ReviewError(
            f"unsupported Codex version {version}; tool-less review requires exactly {SUPPORTED_CODEX_VERSION}"
        )
    features_text = _probe_codex(run_fn, ("features", "list"), clean_env, "feature")
    stages: Dict[str, str] = {}
    for line in features_text.splitlines():
        feat_match = _FEATURE_RE.match(line.strip())
        if feat_match:
            stages[feat_match.group(1)] = feat_match.group(2)
    unavailable = [feat for feat in REQUIRED_TOOLLESS_FEATURES if stages.get(feat) != "stable"]
    if unavailable:
        raise ReviewError(
            f"Codex {version} cannot guarantee tool-less review; "
            f"required stable feature toggles unavailable: {', '.join(unavailable)}"
        )
    return version


def _validate_prompt_and_options(prompt: str, options: ReviewOptions) -> None:
    if not prompt.strip():
        raise ReviewError("review packet is empty")
    if len(prompt.encode(ENCODING)) > MAX_PROMPT_BYTES:
        raise ReviewError(f"review packet exceeds {MAX_PROMPT_BYTES} bytes")
    if not options.consent:
        raise ReviewError("OpenAI transfer consent is required")
    if options.timeout_s < MIN_TIMEOUT_S or options.timeout_s > MAX_TIMEOUT_S:
        raise ReviewError(f"timeout is outside the {MIN_TIMEOUT_S}-{MAX_TIMEOUT_S} second safety range")


def run_review(
    prompt: str,
    options: ReviewOptions,
    runner: Optional[Runner] = None,
    env: Optional[Mapping[str, str]] = None,
    verifier: Optional[Callable[..., str]] = None,
) -> str:
    _validate_prompt_and_options(prompt, options)
    run_fn = runner or _default_run
    clean_env = build_environment(env)
    (verifier or verify_toolless_support)(runner=run_fn, env=clean_env)
    temp_dir = tempfile.mkdtemp(prefix="aecb-council-review-")
    output_file = str(Path(temp_dir) / "last-message.txt")
    try:
        try:
            proc = run_fn(
                ["codex", *build_codex_args(temp_dir, output_file)],
                temp_dir, clean_env, options.timeout_s, prompt,
            )
        except subprocess.TimeoutExpired as exc:
            raise ReviewError("Codex review timed out") from exc
        except FileNotFoundError as exc:
            raise ReviewError(_MSG_NOT_INSTALLED) from exc
        except OSError as exc:
            raise ReviewError(f"Codex invocation failed: {exc}") from exc
        if proc.returncode != 0:
            lines = (proc.stderr or "").strip().splitlines()
            detail = lines[-1] if lines else ""
            suffix = f": {detail}" if detail else ""
            raise ReviewError(f"Codex review failed{suffix}")
        try:
            text = Path(output_file).read_text(encoding=ENCODING).strip()
        except OSError as exc:
            raise ReviewError(f"Codex returned no final response: {exc}") from exc
        if not text:
            raise ReviewError("Codex returned an empty final response")
        return f"{provider_label(options.host_provider)}\n{text}"
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _read_bounded_stdin(stream: object) -> str:
    chunks: list[bytes] = []
    total = 0
    buf = getattr(stream, "buffer", None)
    if buf is not None:
        while True:
            chunk = buf.read(8192)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_PROMPT_BYTES:
                raise ReviewError(f"review packet exceeds {MAX_PROMPT_BYTES} bytes")
            chunks.append(chunk)
        return b"".join(chunks).decode(ENCODING, errors="replace")
    text = stream.read(MAX_PROMPT_BYTES + 1)  # type: ignore[attr-defined]
    if len(text.encode(ENCODING)) > MAX_PROMPT_BYTES:
        raise ReviewError(f"review packet exceeds {MAX_PROMPT_BYTES} bytes")
    return text


def main(argv: Optional[Sequence[str]] = None) -> int:
    try:
        options = parse_args(list(sys.argv[1:] if argv is None else argv))
    except UsageError as exc:
        sys.stderr.write(f"{exc}\n{usage()}\n")
        return 2
    if options.show_help:
        sys.stdout.write(f"{usage()}\n")
        return 0
    try:
        prompt = _read_bounded_stdin(sys.stdin)
        sys.stdout.write(f"{run_review(prompt, options)}\n")
        return 0
    except ReviewError as exc:
        sys.stderr.write(f"{_MSG_ABSENT_PREFIX}{exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
