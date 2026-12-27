#!/usr/bin/env python3
"""Publica estados de commit (`pending`, `success`, `failure`) de AECB75/aecb en GitHub.

Usa exclusivamente `GITHUB_STATUS_TOKEN` (token acotado a commit statuses). No imprime ni registra
valores de configuración ni secretos. Solo stdlib.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Mapping

DEFAULT_API_BASE = "https://api.github.com"
DEFAULT_CONTEXT = "woodpecker/pr"
VALID_STATES = frozenset({"pending", "success", "failure", "error"})
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def redact_token(text: str, token: str) -> str:
    return text.replace(token, "[REDACTED]") if token else text


def post_commit_status(
    repo_slug: str,
    sha: str,
    state: str,
    token: str,
    *,
    context: str = DEFAULT_CONTEXT,
    description: str = "",
    api_base: str = DEFAULT_API_BASE,
) -> dict:
    if not _SLUG_RE.match(repo_slug):
        raise ValueError(f"Repositorio inválido: {repo_slug}")
    if not _SHA_RE.match(sha):
        raise ValueError(f"SHA inválido: {sha}")
    if state not in VALID_STATES:
        raise ValueError(f"Estado inválido: {state}")
    if not token.strip():
        raise ValueError("Falta GITHUB_STATUS_TOKEN.")
    payload = {
        "state": state,
        "context": context or DEFAULT_CONTEXT,
        "description": (description or f"Woodpecker aecb CI: {state}")[:140],
    }
    url = f"{api_base.rstrip('/')}/repos/{repo_slug}/statuses/{sha}"
    req = urllib.request.Request(
        url,
        method="POST",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token.strip()}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "aecb-woodpecker-status",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read() or b"{}")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise RuntimeError(redact_token(f"POST {url}: {exc}", token)) from exc


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    source = os.environ if env is None else env
    parser = argparse.ArgumentParser(description="Publica estado de commit de fractal en GitHub.")
    parser.add_argument("--state", required=True, choices=sorted(VALID_STATES))
    parser.add_argument("--repo", default=source.get("CI_REPO", "AECB75/aecb"))
    parser.add_argument("--sha", default=source.get("CI_PR_HEAD_SHA") or source.get("CI_COMMIT_SHA", ""))
    parser.add_argument("--context", default=source.get("CI_STATUS_CONTEXT", DEFAULT_CONTEXT))
    parser.add_argument("--description", default="")
    parser.add_argument("--api-base", default=source.get("GITHUB_API_URL", DEFAULT_API_BASE))
    args = parser.parse_args(argv)
    token = source.get("GITHUB_STATUS_TOKEN", "").strip()
    if not token:
        print("[AVISO] Falta GITHUB_STATUS_TOKEN: se omite la publicación del estado.", file=sys.stderr)
        return 0
    try:
        post_commit_status(
            args.repo,
            args.sha,
            args.state,
            token,
            context=args.context,
            description=args.description,
            api_base=args.api_base,
        )
    except (ValueError, RuntimeError) as exc:
        print(f"[ERROR] {redact_token(str(exc), token)}", file=sys.stderr)
        return 1
    print(f"[OK] Estado '{args.state}' ({args.context}) publicado en {args.repo}@{args.sha[:7]}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
