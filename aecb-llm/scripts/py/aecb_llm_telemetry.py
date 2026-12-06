#!/usr/bin/env python3
"""
Telemetría por sesión y *session sink* de llm (aecb_llm_telemetry.py, RF-12).

Cada ``llm_run`` se anota en ``.git/aecb-llm/sessions/<session_id>.json`` con
prompt, respuesta y métricas (``analytics``), redactando lo que viene de
``private_globs``. Los tokens salen de ``usage``; ``analytics`` añade el destino
(``local``/``remote``) y la URL sin ruta ni credenciales. Opcionalmente envía el
JSON al *session sink* por el transporte único (sin seguir redirecciones).
Todo es *fail-open*: un fallo de telemetría nunca rompe la llamada.
"""

from __future__ import annotations

import argparse
import contextlib
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from typing import Any, Dict, Iterator, List, Mapping, Optional, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_config  # noqa: E402
import aecb_llm_env  # noqa: E402
import aecb_llm_http as http  # noqa: E402

ENCODING = "utf-8"
SERVER_NAME = "aecb-llm"
SESSIONS_SUBDIR = "sessions"
DEFAULT_SOURCE = "aecb-llm"
REDACTED_MARKER = "[REDACTED: private_glob]"
SESSION_ENV_VAR = "AECB_LLM_SESSION_ID"
SCHEMA_VERSION = 2
DEFAULT_MAX_SESSIONS = 50
DEFAULT_MAX_PROMPTS = 200
MIN_SINK_TIMEOUT_S = 2.0
MAX_SINK_TIMEOUT_S = 5.0
LOCK_WAIT_S = 5.0
LOCK_STALE_S = 30.0

K_ANALYTICS = "analytics"
K_PROMPTS = "prompts"
K_SESSION_ID = "session_id"
K_UPDATED_AT = "updated_at"
K_DURATION_MS = "duration_ms"
K_PROMPT_TOKENS = "prompt_tokens"
K_COMPLETION_TOKENS = "completion_tokens"
K_TOKENS_PER_S = "tokens_per_s"

_SAFE_ID_RE = re.compile(r"[^a-zA-Z0-9._-]+")


@dataclass(frozen=True)
class SinkConfig:
    enabled: bool = False
    url: str = ""
    token_env: str = ""
    timeout_s: float = 3.0
    source: str = DEFAULT_SOURCE


@dataclass(frozen=True)
class TelemetryConfig:
    redact_private: bool = True
    max_sessions: int = DEFAULT_MAX_SESSIONS
    max_prompts: int = DEFAULT_MAX_PROMPTS
    sink: SinkConfig = SinkConfig()


def _flag(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().lower()
    if text in ("1", "true", "yes", "si"):
        return True
    if text in ("0", "false", "no"):
        return False
    return default


def _positive(value: Any, default: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if number >= 1 else default


def _timeout(value: Any) -> float:
    try:
        return max(MIN_SINK_TIMEOUT_S, min(MAX_SINK_TIMEOUT_S, float(value)))
    except (TypeError, ValueError):
        return 3.0


def load_config(cfg: aecb_config.Config) -> TelemetryConfig:
    raw = cfg.get("llm.session_sink")
    sink = raw if isinstance(raw, Mapping) else {}
    return TelemetryConfig(
        redact_private=_flag(cfg.get("llm.log_redact_private"), True),
        max_sessions=_positive(cfg.get("llm.session_log_max_files"), DEFAULT_MAX_SESSIONS),
        max_prompts=_positive(cfg.get("llm.session_log_max_prompts"), DEFAULT_MAX_PROMPTS),
        sink=SinkConfig(
            enabled=_flag(sink.get("enabled"), False),
            url=str(sink.get("url") or "").strip(),
            token_env=str(sink.get("token_env") or "").strip(),
            timeout_s=_timeout(sink.get("timeout_s")),
            source=str(sink.get("source") or DEFAULT_SOURCE).strip() or DEFAULT_SOURCE,
        ),
    )


def sessions_dir(root: Optional[Path] = None) -> Optional[Path]:
    common = aecb_llm_env.git_common_dir((root or Path.cwd()).resolve())
    return common / SERVER_NAME / SESSIONS_SUBDIR if common else None


def session_id(root: Path, environ: Mapping[str, str]) -> str:
    explicit = (environ.get(SESSION_ENV_VAR) or "").strip()
    if explicit:
        return _SAFE_ID_RE.sub("_", explicit)[:80] or "session"
    slug = _SAFE_ID_RE.sub("_", root.name.lower()).strip("_") or "repo"
    return f"{slug}-{time.strftime('%Y%m%d')}"


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


@contextlib.contextmanager
def _lock(path: Path) -> Iterator[None]:
    """Bloqueo entre procesos con fichero exclusivo; uno viejo (> 30 s) se rompe."""
    deadline = time.monotonic() + LOCK_WAIT_S
    path.parent.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except FileExistsError:
            with contextlib.suppress(OSError):
                if time.time() - path.stat().st_mtime > LOCK_STALE_S:
                    path.unlink()
                    continue
            if time.monotonic() > deadline:
                raise TimeoutError(f"Bloqueo ocupado: {path}") from None
            time.sleep(0.05)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            path.unlink()


def _write_atomic(path: Path, text: str) -> None:
    with tempfile.NamedTemporaryFile("w", encoding=ENCODING, dir=str(path.parent), prefix=f".{path.name}.",
                                     suffix=".tmp", delete=False) as handle:
        handle.write(text)
        temp = Path(handle.name)
    try:
        os.replace(temp, path)
    except OSError:
        temp.unlink(missing_ok=True)
        raise


def _load(path: Path, sid: str, title: str, source: str) -> Dict[str, Any]:
    with contextlib.suppress(OSError, ValueError):
        loaded = json.loads(path.read_text(encoding=ENCODING, errors="replace"))
        if isinstance(loaded, dict) and isinstance(loaded.get(K_PROMPTS), list):
            loaded["schema_version"] = SCHEMA_VERSION
            return loaded
    return {"schema_version": SCHEMA_VERSION, K_SESSION_ID: sid, "title": title, "source": source,
            K_UPDATED_AT: _now(), K_PROMPTS: [], K_ANALYTICS: {}}


def _next_id(prompts: Sequence[Mapping[str, Any]]) -> int:
    try:
        return int(prompts[-1].get("id") or 0) + 1 if prompts else 1
    except (TypeError, ValueError, AttributeError):
        return len(prompts) + 1


def aggregate(prompts: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    ok = total_ms = tokens_in = tokens_out = 0
    speeds: List[float] = []
    for row in prompts:
        item = row.get(K_ANALYTICS) if isinstance(row, Mapping) else None
        if not isinstance(item, Mapping):
            continue
        ok += 1 if item.get("ok") else 0
        total_ms += int(item.get(K_DURATION_MS) or 0)
        tokens_in += int(item.get(K_PROMPT_TOKENS) or 0)
        tokens_out += int(item.get(K_COMPLETION_TOKENS) or 0)
        speed = float(item.get(K_TOKENS_PER_S) or 0.0)
        if speed > 0:
            speeds.append(speed)
    return {"calls": len(prompts), "ok": ok, "errors": len(prompts) - ok, "total_duration_ms": total_ms,
            "total_prompt_tokens": tokens_in, "total_completion_tokens": tokens_out,
            "avg_tokens_per_s": round(sum(speeds) / len(speeds), 1) if speeds else 0.0}


def _rotate(directory: Path, max_files: int) -> None:
    files = sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime)
    for old in files[: max(0, len(files) - max_files)]:
        with contextlib.suppress(OSError):
            old.unlink()


def push_sink(path: Path, sink: SinkConfig, environ: Mapping[str, str]) -> bool:
    """POST del JSON de sesión al sink. Sin redirecciones; cualquier fallo devuelve False."""
    if not sink.enabled or http.url_problem(sink.url) or not path.is_file():
        return False
    try:
        raw = path.read_text(encoding=ENCODING)
        data = json.loads(raw)
        sid = str(data.get(K_SESSION_ID) or path.stem)
        payload = {"sessionId": sid, "title": str(data.get("title") or sid), "source": sink.source, "rawJson": raw}
        http.request(sink.url, payload, sink.timeout_s, token_env=sink.token_env, environ=environ)
    except (OSError, ValueError, http.HttpError):
        return False
    return True


def record(root: Path, config: TelemetryConfig, entry: Dict[str, Any], environ: Mapping[str, str]) -> Optional[Path]:
    directory = sessions_dir(root)
    if directory is None:
        return None
    sid = session_id(root, environ)
    target = directory / f"{sid}.json"
    try:
        with _lock(target.with_name(target.name + ".lock")):
            session = _load(target, sid, f"{SERVER_NAME}: {root.name}", config.sink.source)
            prompts = list(session.get(K_PROMPTS, []))
            prompts.append({"id": _next_id(prompts), "timestamp": _now(), "role": "user", **entry})
            prompts = prompts[-config.max_prompts:]
            session.update({K_PROMPTS: prompts, K_UPDATED_AT: _now(), K_ANALYTICS: aggregate(prompts)})
            _write_atomic(target, json.dumps(session, ensure_ascii=False, indent=2) + "\n")
    except (OSError, TimeoutError):
        return None
    _rotate(directory, config.max_sessions)
    push_sink(target, config.sink, environ)
    return target


def record_run(settings: Any, root: Path, task: str, prompt: str, result: Mapping[str, Any],
               chat: Any, private: bool) -> Optional[Path]:
    """Anota una llamada de ``llm_run``. ``chat`` es el ``ChatResult`` o ``None`` si no hubo llamada."""
    config: TelemetryConfig = settings.telemetry
    redact = private and config.redact_private
    response = str(result.get("result", ""))
    analytics = {
        K_DURATION_MS: int(result.get(K_DURATION_MS) or 0),
        K_PROMPT_TOKENS: getattr(chat, K_PROMPT_TOKENS, None),
        K_COMPLETION_TOKENS: getattr(chat, K_COMPLETION_TOKENS, None),
        K_TOKENS_PER_S: chat.tokens_per_second() if chat is not None else 0.0,
        "truncated": bool(result.get("truncated")),
        "output_truncated": bool(result.get("output_truncated")),
        "ok": "error" not in result,
        "destination": settings.destination,
        "endpoint": http.safe_url(settings.url),
        "chars_in": len(prompt),
        "chars_out": len(response),
        "error": str(result.get("error", "")),
    }
    entry = {"task": task, "model": str(result.get("model", "")),
             "prompt": REDACTED_MARKER if redact else prompt,
             "response": REDACTED_MARKER if redact else response,
             "private_redacted": private, K_ANALYTICS: analytics}
    return record(root, config, entry, settings.environ)


def sessions_summary(root: Optional[Path] = None) -> Dict[str, Any]:
    directory = sessions_dir(root)
    files = sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True) \
        if directory is not None and directory.is_dir() else []
    prompts = 0
    for path in files:
        with contextlib.suppress(OSError, ValueError):
            prompts += len(json.loads(path.read_text(encoding=ENCODING, errors="replace")).get(K_PROMPTS) or [])
    return {SESSIONS_SUBDIR: len(files), K_PROMPTS: prompts, "latest": str(files[0]) if files else "",
            "dir": str(directory or "")}


def flush_latest(root: Optional[Path] = None, environ: Optional[Mapping[str, str]] = None) -> bool:
    """Reenvía la última sesión al sink (hook ``Stop``)."""
    base = (root or Path.cwd()).resolve()
    cfg = aecb_config.load(base, environ)
    latest = sessions_summary(base)["latest"]
    return bool(latest) and push_sink(Path(latest), load_config(cfg).sink, cfg.environ)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Telemetría .json y session sink de llm.")
    parser.add_argument("--flush", action="store_true", help="Reenvía la última sesión al sink si está activo.")
    parser.add_argument("--root", type=Path, default=None)
    parser.add_argument("--quiet", action="store_true", help="Sin errores (fail-open para hooks).")
    args = parser.parse_args(argv)
    try:
        if args.flush:
            flush_latest(args.root)
            return 0
        print(json.dumps(sessions_summary(args.root), ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:  # noqa: BLE001 - fail-open para hooks
        if not args.quiet:
            print(f"[{SERVER_NAME}] {exc}", file=sys.stderr)
        return 0 if args.quiet else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
