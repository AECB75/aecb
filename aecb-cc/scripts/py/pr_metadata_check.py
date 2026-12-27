#!/usr/bin/env python3
"""
Validador ligero de metadatos de Pull Request (pr_metadata_check.py).

Comprueba en CI local (`ci_local.py`) y GitHub Actions opcionales (`ci-quality-gate.yml`):
1. Título con formato `[type]-[scope]: <resumen>` (rechaza prosa libre).
2. Referencia real `Closes #N` / `Fixes #N` / `Resolves #N` fuera de comentarios HTML
   (rechaza placeholders vacíos como `Closes #` y referencias ocultas en `<!-- ... -->`).

Las PR que abre Dependabot se omiten: el bot no puede poner ese título ni enlazar una issue. El autor sale del evento
de GitHub, no del título ni del cuerpo, así que nadie más puede acogerse a la excepción.

Solo stdlib. Se espeja en `aecb-cc/scripts/py/` mediante `sync_harness.py`.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
from collections.abc import Sequence

ENCODING = "utf-8"
ENV_PR_TITLE = "AECB_PR_TITLE"
ENV_PR_BODY = "AECB_PR_BODY"
ENV_GITHUB_EVENT_PATH = "GITHUB_EVENT_PATH"
DEPENDABOT_LOGIN = "dependabot[bot]"

TYPED_TITLE_RE = re.compile(r"^\[(?P<type>feat|fix|refactor|chore|docs|infra|test)\]-\[(?P<scope>[^\]]+)\]:\s+\S")
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
CLOSING_LINK_RE = re.compile(r"\b(?:closes|fixes|resolves)\s+#(?P<num>\d+)\b", re.IGNORECASE)
BARE_CLOSING_RE = re.compile(r"\b(?:closes|fixes|resolves)\s+#(?![0-9])", re.IGNORECASE)


def strip_html_comments(text: str) -> str:
    """Elimina comentarios HTML (incluidos multilínea) antes de buscar enlaces de cierre."""
    return HTML_COMMENT_RE.sub("", text or "")


def validate_pr_title(title: str) -> list[str]:
    """Valida que el título cumpla `[type]-[scope]: <resumen>`."""
    cleaned = (title or "").strip()
    if not cleaned:
        return ["Título de PR vacío; se requiere el formato `[type]-[scope]: <resumen>`."]
    if not TYPED_TITLE_RE.match(cleaned):
        return [
            f"Título de PR no cumple `[type]-[scope]: <resumen>`: {cleaned!r}."
        ]
    return []


def validate_pr_body(body: str) -> list[str]:
    """Valida que el cuerpo incluya al menos un `Closes #N` real fuera de comentarios HTML."""
    errors: list[str] = []
    visible = strip_html_comments(body or "")
    if BARE_CLOSING_RE.search(visible):
        errors.append("El cuerpo de la PR contiene un placeholder vacío (`Closes #` sin número de issue).")
    if not CLOSING_LINK_RE.search(visible):
        errors.append(
            "El cuerpo de la PR debe incluir al menos una referencia `Closes #N` (o `Fixes`/`Resolves #N`) "
            "fuera de comentarios HTML."
        )
    return errors


def validate_pr_metadata(title: str, body: str) -> list[str]:
    """Devuelve lista de errores de validación (vacía si los metadatos son válidos)."""
    return [*validate_pr_title(title), *validate_pr_body(body)]


def _event_pull_request(event_path: str) -> dict[str, object] | None:
    if not event_path or not Path(event_path).is_file():
        return None
    try:
        payload = json.loads(Path(event_path).read_text(encoding=ENCODING))
    except (OSError, ValueError):
        return None
    pr = payload.get("pull_request") if isinstance(payload, dict) else None
    return pr if isinstance(pr, dict) else None


def is_dependabot_pr(event_path: str) -> bool:
    """Indica si el evento de GitHub es de una PR abierta por Dependabot."""
    user = (_event_pull_request(event_path) or {}).get("user")
    return isinstance(user, dict) and user.get("login") == DEPENDABOT_LOGIN


def _read_github_event(event_path: str) -> tuple[str | None, str | None]:
    pr = _event_pull_request(event_path)
    if pr is None:
        return None, None
    return str(pr.get("title") or ""), str(pr.get("body") or "")


def resolve_pr_context(
    title: str | None,
    body: str | None,
    env: dict[str, str] | None = None,
) -> tuple[str, str] | None:
    """Resuelve (title, body) desde CLI, variables de entorno o GITHUB_EVENT_PATH."""
    if title is not None or body is not None:
        return title or "", body or ""
    source = os.environ if env is None else env
    if ENV_PR_TITLE in source or ENV_PR_BODY in source:
        env_title = source.get(ENV_PR_TITLE, "")
        env_body = source.get(ENV_PR_BODY, "")
        if env_title or env_body:
            return env_title, env_body
    ev_title, ev_body = _read_github_event(source.get(ENV_GITHUB_EVENT_PATH, ""))
    if ev_title is not None or ev_body is not None:
        return ev_title or "", ev_body or ""
    return None


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Valida título y referencias Closes #N de una PR.")
    parser.add_argument("--repo", type=Path, default=None, help="Raíz del repositorio (compatibilidad ci_local).")
    parser.add_argument("--title", default=None, help="Título de la PR.")
    parser.add_argument("--body", default=None, help="Cuerpo de la PR.")
    parser.add_argument("--body-file", type=Path, default=None, help="Fichero con el cuerpo de la PR.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    explicit = args.title is not None or args.body is not None or args.body_file is not None
    if not explicit and is_dependabot_pr(os.environ.get(ENV_GITHUB_EVENT_PATH, "")):
        print("[pr-metadata] SKIP: PR de Dependabot.")
        return 0
    body = args.body
    if args.body_file is not None:
        body = args.body_file.read_text(encoding=ENCODING)
    ctx = resolve_pr_context(args.title, body)
    if ctx is None:
        print("[pr-metadata] SKIP: sin contexto de PR (define AECB_PR_TITLE/AECB_PR_BODY o GITHUB_EVENT_PATH).")
        return 0
    errors = validate_pr_metadata(*ctx)
    if errors:
        for err in errors:
            print(f"[pr-metadata] FAIL: {err}", file=sys.stderr)
        return 1
    print("[pr-metadata] OK: título y enlaces de cierre válidos.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
