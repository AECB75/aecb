#!/usr/bin/env python3
"""Equivalente CLI/statusline 100 % Python de next-steps y resumen de diff (next_steps.py).

Reutiliza ``backlog_ops.op_next``, ``skill_router.route_task`` y
``complete_task_pr.classify_pr_risk``. Solo stdlib, sin ``shell=True``.
Se espeja en ``aecb-cc/scripts/py/`` mediante ``sync_harness.py``.

Uso:
  python3 scripts/py/next_steps.py [--repo .] [--task "..."] [--oneline | --json]
  python3 scripts/py/next_steps.py diff [--repo .] [--base origin/main] [--oneline | --json]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import backlog  # noqa: E402
import backlog_ops  # noqa: E402
import complete_task_pr  # noqa: E402
import skill_router  # noqa: E402

GIT_TIMEOUT_S = 5.0
DEFAULT_TOP_N = 3
CMD_NEXT, CMD_DIFF = "next", "diff"
_K_FILES, _K_RISK, _K_STAT = "files", "risk", "stat"
_K_INS, _K_DEL = "insertions", "deletions"
_K_SUGGESTIONS, _K_SKILLS, _K_TASK = "suggestions", "skills", "task"
_ARG_NAME_ONLY, _ARG_SHORTSTAT = "--name-only", "--shortstat"
_SHORTSTAT_FILES_RE = re.compile(r"(\d+)\s+files?\s+changed")
_SHORTSTAT_INS_RE = re.compile(r"(\d+)\s+insertions?\(\+\)")
_SHORTSTAT_DEL_RE = re.compile(r"(\d+)\s+deletions?\(-\)")


def _run_git(repo_root: Path, args: Sequence[str]) -> Tuple[int, str]:
    try:
        proc = subprocess.run(  # noqa: S603
            ["git", "-C", str(repo_root), *args],
            capture_output=True, text=True, timeout=GIT_TIMEOUT_S, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return proc.returncode, (proc.stdout or "").strip()


def _valid_base_ref(base: str) -> Optional[str]:
    clean = (base or "").strip()
    if not clean:
        return None
    if clean.startswith("-") or any(ord(ch) < 32 for ch in clean):
        raise ValueError(f"Referencia git inválida: {clean!r}")
    return clean


def _parse_shortstat(stat_text: str) -> Tuple[int, int, int]:
    fm = _SHORTSTAT_FILES_RE.search(stat_text)
    im = _SHORTSTAT_INS_RE.search(stat_text)
    dm = _SHORTSTAT_DEL_RE.search(stat_text)
    return (int(fm.group(1)) if fm else 0, int(im.group(1)) if im else 0, int(dm.group(1)) if dm else 0)


def collect_diff_summary(repo_root: Path, base: str = "") -> Dict[str, Any]:
    """Recoge ficheros cambiados, shortstat y riesgo PR sin shell=True."""
    root = Path(repo_root).resolve()
    ref = _valid_base_ref(base)
    if ref:
        spec = f"{ref}...HEAD" if "..." not in ref and ".." not in ref else ref
        rc_files, out_files = _run_git(root, ("diff", _ARG_NAME_ONLY, spec))
        _, stat_text = _run_git(root, ("diff", _ARG_SHORTSTAT, spec))
        files = [line.strip() for line in out_files.splitlines() if line.strip()] if rc_files == 0 else []
    else:
        _, out_work = _run_git(root, ("diff", _ARG_NAME_ONLY))
        _, out_idx = _run_git(root, ("diff", "--cached", _ARG_NAME_ONLY))
        files = list(dict.fromkeys(l.strip() for l in f"{out_work}\n{out_idx}".splitlines() if l.strip()))
        _, stat_text = _run_git(root, ("diff", _ARG_SHORTSTAT, "HEAD"))
        if not stat_text:
            _, stat_text = _run_git(root, ("diff", _ARG_SHORTSTAT))

    parsed_files, ins, dels = _parse_shortstat(stat_text)
    assessment = complete_task_pr.classify_pr_risk(files)
    return {
        _K_FILES: files, "file_count": max(len(files), parsed_files),
        _K_INS: ins, _K_DEL: dels, _K_STAT: stat_text or "sin cambios",
        _K_RISK: assessment.level, "risk_categories": list(assessment.categories),
        "recommendation": assessment.recommendation,
    }


def _next_backlog_task(repo_root: Path) -> Optional[Dict[str, Any]]:
    try:
        repo = backlog.locate_repo(repo_root)
        if not repo.todo_path.is_file():
            return None
        task = backlog_ops.op_next(backlog.Context(repo=repo, cwd=repo_root), agent="cli", epic=None)
    except Exception:  # noqa: BLE001 - backlog opcional
        return None
    if task is None:
        return None
    return {"id": task.task_id, "title": task.title, "issue": task.issue, "epic": task.epic}


def _build_suggestions(next_task: Optional[Dict[str, Any]], diff: Dict[str, Any]) -> List[str]:
    actions: List[str] = []
    if next_task:
        ref = f"#{next_task['issue']}" if next_task.get("issue") else next_task["id"]
        actions.append(f"Continuar tarea {ref}: python3 scripts/py/backlog.py claim {next_task['id']}")
    if diff["file_count"] > 0:
        actions.append("Revisar PR y riesgo: python3 scripts/py/complete_task_pr.py --review-only")
    else:
        actions.append("Verificar gobernanza: python3 scripts/py/mods_check.py --repo .")
    return actions


def suggest_next_steps(
    repo_root: Path, task_hint: str = "", base: str = "", top_n: int = DEFAULT_TOP_N,
) -> Dict[str, Any]:
    """Combina backlog siguiente, skill_router y resumen compacto de diff."""
    root = Path(repo_root).resolve()
    diff = collect_diff_summary(root, base=base)
    next_task = _next_backlog_task(root)
    query = (task_hint or (next_task["title"] if next_task else "")).strip()
    routed = skill_router.route_task(query, diff[_K_FILES], repo_root=root, top_n=top_n)
    return {
        _K_TASK: next_task, _K_SKILLS: [e.name for e in routed.skills],
        "agents": [e.name for e in routed.agents], "hooks": list(routed.hooks),
        "diff": diff, _K_SUGGESTIONS: _build_suggestions(next_task, diff),
    }


def format_diff_oneline(summary: Dict[str, Any]) -> str:
    return f"diff: {summary['file_count']}f +{summary[_K_INS]}/-{summary[_K_DEL]} risk={summary[_K_RISK]}"


def format_oneline(payload: Dict[str, Any]) -> str:
    task = payload.get(_K_TASK)
    task_label = (f"#{task['issue']}" if task.get("issue") else str(task["id"])) if isinstance(task, dict) else "none"
    skills = ",".join(payload.get(_K_SKILLS) or ()) or "none"
    return f"next: {task_label} | skills: {skills} | {format_diff_oneline(payload['diff'])}"


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Sugerencias de siguiente paso y resumen de diff (Python stdlib).")
    p.add_argument("mode", nargs="?", choices=(CMD_NEXT, CMD_DIFF), default=CMD_NEXT)
    p.add_argument("--repo", default=".", help="Raíz del repositorio.")
    p.add_argument("--task", default="", help="Descripción opcional para skill_router.")
    p.add_argument("--base", default="", help="Referencia git base para diff.")
    p.add_argument("--top-n", type=int, default=DEFAULT_TOP_N)
    p.add_argument("--json", action="store_true", help="Emite salida JSON.")
    p.add_argument("--oneline", action="store_true", help="Emite salida compacta para statusline.")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.mode == CMD_DIFF:
            result = collect_diff_summary(Path(args.repo), base=args.base)
            out = json.dumps(result, ensure_ascii=False, indent=2) if args.json else format_diff_oneline(result)
        else:
            result = suggest_next_steps(Path(args.repo), task_hint=args.task, base=args.base, top_n=args.top_n)
            out = json.dumps(result, ensure_ascii=False, indent=2) if args.json else format_oneline(result)
    except ValueError as exc:
        print(f"[next-steps] ERROR: {exc}", file=sys.stderr)
        return 2
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
