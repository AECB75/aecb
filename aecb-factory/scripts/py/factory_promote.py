#!/usr/bin/env python3
"""Promoción fast-forward atómica entre ramas para aecb-factory ($0 stdlib).

Promueve exactamente el commit probado exigiendo relación de ancestro directa;
prohíbe force-push o divergencia y puede omitir cambios solo de documentación.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import subprocess
import sys

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import factory_core_bridge as bridge  # noqa: E402

STATUS_UP_TO_DATE = "UP_TO_DATE"
STATUS_READY = "READY"
STATUS_PROMOTED = "PROMOTED"
STATUS_SKIP_DOCS_ONLY = "SKIP_DOCS_ONLY"
STATUS_DIVERGED = "DIVERGED"
STATUS_ERROR = "ERROR"
_DOC_ROOT_NAMES = frozenset({"LICENSE", "LICENSE.MD", "NOTICE", "SECURITY.MD"})
_CMD_CHECK = "check"
_CMD_PROMOTE = "promote"


@dataclass(frozen=True)
class PromoteResult:
    status: str
    ok: bool
    source: str
    target: str
    commit: str
    previous_target: str
    changed_files: tuple[str, ...]
    message: str


def _run_git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding=bridge.ENCODING,
        errors="replace",
        check=False,
    )


def _resolve_ref(repo: Path, ref: str) -> str | None:
    proc = _run_git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}")
    return proc.stdout.strip() if proc.returncode == 0 else None


def is_docs_only(paths: Sequence[str]) -> bool:
    """Devuelve True solo si la lista no está vacía y todos los ficheros son documentación."""
    cleaned = [p.replace("\\", "/").strip() for p in paths if p.strip()]
    if not cleaned:
        return False
    for rel in cleaned:
        low = rel.lower()
        name = rel.rsplit("/", 1)[-1].upper()
        is_doc = (
            low.startswith(("doc/", "docs/"))
            or low.endswith(".md")
            or name in _DOC_ROOT_NAMES
            or name.startswith("CHANGELOG")
        )
        if not is_doc:
            return False
    return True


def _changed_files(repo: Path, old_sha: str, new_sha: str) -> tuple[str, ...]:
    proc = _run_git(repo, "diff", "--name-only", f"{old_sha}..{new_sha}")
    if proc.returncode != 0:
        return ()
    return tuple(line.strip() for line in proc.stdout.splitlines() if line.strip())


def _is_ancestor(repo: Path, ancestor: str, descendant: str) -> bool:
    return _run_git(repo, "merge-base", "--is-ancestor", ancestor, descendant).returncode == 0


def check_promotion(
    repo: Path,
    source: str,
    target: str,
    *,
    commit: str | None = None,
    skip_docs_only: bool = False,
) -> PromoteResult:
    """Evalúa si ``target`` puede avanzar por fast-forward hasta ``commit`` (o ``source``)."""
    source_sha = _resolve_ref(repo, source)
    target_sha = _resolve_ref(repo, target)
    if not source_sha or not target_sha:
        return PromoteResult(
            STATUS_ERROR, False, source, target, "", target_sha or "", (),
            f"Referencia inexistente (source='{source}', target='{target}').",
        )
    candidate_sha = _resolve_ref(repo, commit) if commit else source_sha
    if not candidate_sha:
        return PromoteResult(
            STATUS_ERROR, False, source, target, "", target_sha, (),
            f"Commit no encontrado: '{commit}'.",
        )
    if not _is_ancestor(repo, candidate_sha, source_sha):
        return PromoteResult(
            STATUS_DIVERGED, False, source, target, candidate_sha, target_sha, (),
            f"El commit {candidate_sha[:7]} no pertenece a '{source}'.",
        )
    if candidate_sha == target_sha:
        return PromoteResult(
            STATUS_UP_TO_DATE, True, source, target, candidate_sha, target_sha, (),
            f"'{target}' ya está en {candidate_sha[:7]}.",
        )
    if not _is_ancestor(repo, target_sha, candidate_sha):
        return PromoteResult(
            STATUS_DIVERGED, False, source, target, candidate_sha, target_sha, (),
            f"Rama '{target}' divergida respecto a {candidate_sha[:7]}: fast-forward rechazado.",
        )
    files = _changed_files(repo, target_sha, candidate_sha)
    if skip_docs_only and is_docs_only(files):
        return PromoteResult(
            STATUS_SKIP_DOCS_ONLY, True, source, target, candidate_sha, target_sha, files,
            f"Solo documentación ({len(files)} archivo(s)): se omite la promoción.",
        )
    return PromoteResult(
        STATUS_READY, True, source, target, candidate_sha, target_sha, files,
        f"Listo para fast-forward: '{target}' {target_sha[:7]} -> {candidate_sha[:7]}.",
    )


def apply_promotion(
    repo: Path,
    source: str,
    target: str,
    *,
    commit: str | None = None,
    skip_docs_only: bool = False,
    dry_run: bool = True,
) -> PromoteResult:
    """Ejecuta el avance atómico ``git update-ref`` si el check aprueba y ``dry_run=False``."""
    check = check_promotion(repo, source, target, commit=commit, skip_docs_only=skip_docs_only)
    if not check.ok or check.status != STATUS_READY or dry_run:
        return check
    ref_name = f"refs/heads/{target}"
    proc = _run_git(repo, "update-ref", ref_name, check.commit, check.previous_target)
    if proc.returncode != 0:
        err = bridge.sanitize_text(proc.stderr or proc.stdout)
        return PromoteResult(
            STATUS_ERROR, False, source, target, check.commit, check.previous_target,
            check.changed_files, f"Fallo en update-ref sobre {ref_name}: {err}",
        )
    return PromoteResult(
        STATUS_PROMOTED, True, source, target, check.commit, check.previous_target,
        check.changed_files,
        f"Promovido '{target}' por fast-forward: {check.previous_target[:7]} -> {check.commit[:7]}.",
    )


def main(argv: Sequence[str] | None = None) -> int:
    bridge.configure_stdout()
    parser = argparse.ArgumentParser(description="Promoción fast-forward atómica (aecb-factory).")
    parser.add_argument("action", choices=(_CMD_CHECK, _CMD_PROMOTE))
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--source", default="main")
    parser.add_argument("--target", default="sandbox")
    parser.add_argument("--commit", default=None)
    parser.add_argument("--skip-docs-only", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    dry_run = args.action == _CMD_CHECK or not args.apply
    result = apply_promotion(
        args.repo.resolve(),
        args.source,
        args.target,
        commit=args.commit,
        skip_docs_only=args.skip_docs_only,
        dry_run=dry_run,
    )
    if args.json:
        print(json.dumps(asdict(result), indent=2, ensure_ascii=False))
    else:
        print(f"[factory-promote] {result.status}: {result.message}")
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
