#!/usr/bin/env python3
"""Instalador y validador de plantillas CI/CD de aecb-factory ($0 stdlib)."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import shutil
import sys
from typing import Any

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import factory_core_bridge as bridge  # noqa: E402

TEMPLATES_DIR = _HERE.parent.parent / "templates"
CARDS_FILENAME = "deploy-cards.json"
KEY_TRACKER_PROVIDER = "tracker_provider"
KEY_LINEAR_TEAM = "linear_team_key"
KEY_DESIGN_MD = "design_md"
KEY_PROTECTED_BRANCHES = "protected_branches"
TEMPLATE_MAP: dict[str, tuple[str, str]] = {
    "woodpecker-pr": ("woodpecker-pr.yaml.tmpl", ".woodpecker/pr.yaml"),
    "woodpecker-promote": ("woodpecker-promote.yaml.tmpl", ".woodpecker/promote.yaml"),
    "deploy-cards": ("deploy-cards.example.json", CARDS_FILENAME),
    "llm-audit": ("TEMPLATE_FACTORY_LLM_AUDIT.md", "TEMPLATE_FACTORY_LLM_AUDIT.md"),
    "linear-config": ("factory-linear.example.json", ".governance/factory-linear.example.json"),
}
_CMD_INIT = "init"
_CMD_VALIDATE = "validate"
_DOCKER_SOCK = "/var/run/docker.sock"
_FORCE_PUSH_RE = re.compile(r"\bgit\s+push\b[^\n]*(?:--force(?:-with-lease)?|\s-f\b)")
_DEPLOY_SECRET_RE = re.compile(r"(?i)from_secret\s*:\s*(?:deploy_key|promote_deploy_key|kubeconfig)\b")


@dataclass(frozen=True)
class ScaffoldIssue:
    file: str
    line: int
    rule: str
    detail: str


def init_templates(dest: Path, template: str = "all", *, force: bool = False) -> list[str]:
    """Copia plantillas seleccionadas en ``dest`` preservando ficheros existentes salvo ``--force``."""
    keys = list(TEMPLATE_MAP) if template == "all" else [template]
    written: list[str] = []
    for key in keys:
        src_name, dst_rel = TEMPLATE_MAP[key]
        src = TEMPLATES_DIR / src_name
        dst = bridge.safe_path(dest, dst_rel)
        if dst.exists() and not force:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        written.append(dst_rel)
    return written


def _check_woodpecker_file(path: Path, rel: str) -> list[ScaffoldIssue]:
    issues: list[ScaffoldIssue] = []
    is_pr = path.name.lower() in {"pr.yaml", "pr.yml"}
    lines = path.read_text(encoding=bridge.ENCODING, errors="replace").splitlines()
    for idx, line in enumerate(lines, start=1):
        _masked, hits = bridge.redact_sensitive(line)
        if hits > 0:
            issues.append(ScaffoldIssue(rel, idx, "LITERAL_SECRET", "Usa from_secret: en vez de secretos literales."))
        if _FORCE_PUSH_RE.search(line):
            issues.append(ScaffoldIssue(rel, idx, "FORCE_PUSH", "Prohibido git push --force sobre ramas protegidas."))
        if is_pr and _DOCKER_SOCK in line:
            issues.append(ScaffoldIssue(rel, idx, "DOCKER_SOCK_IN_PR", "Prohibido montar docker.sock en pipeline PR."))
        if is_pr and _DEPLOY_SECRET_RE.search(line):
            issues.append(ScaffoldIssue(rel, idx, "DEPLOY_SECRET_IN_PR", "Prohibido exponer claves de despliegue en PR."))
    return issues


def _read_integration_info(repo: Path) -> dict[str, Any]:
    empty = {KEY_TRACKER_PROVIDER: None, KEY_LINEAR_TEAM: None, KEY_DESIGN_MD: None, KEY_PROTECTED_BRANCHES: None}
    cfg_path = repo / ".governance" / "aecb.json"
    if not cfg_path.is_file():
        return empty
    try:
        data = json.loads(cfg_path.read_text(encoding=bridge.ENCODING))
    except (OSError, ValueError):
        return empty
    if not isinstance(data, dict):
        return empty
    tracker = data.get("tracker") if isinstance(data.get("tracker"), dict) else {}
    linear = tracker.get("linear") if isinstance(tracker.get("linear"), dict) else {}
    design = data.get("design") if isinstance(data.get("design"), dict) else {}
    git_cfg = data.get("git") if isinstance(data.get("git"), dict) else {}
    return {
        KEY_TRACKER_PROVIDER: tracker.get("provider"),
        KEY_LINEAR_TEAM: linear.get("team_key"),
        KEY_DESIGN_MD: design.get(KEY_DESIGN_MD),
        KEY_PROTECTED_BRANCHES: git_cfg.get(KEY_PROTECTED_BRANCHES),
    }


def validate_repo(repo: Path) -> tuple[list[ScaffoldIssue], dict[str, Any]]:
    """Valida pipelines ``.woodpecker/*.yaml|*.yml`` y reporta integración con ``aecb.json``."""
    issues: list[ScaffoldIssue] = []
    wp_dir = repo / ".woodpecker"
    if wp_dir.is_dir():
        for path in sorted(wp_dir.iterdir()):
            if path.is_file() and path.suffix.lower() in {".yaml", ".yml"}:
                rel = path.relative_to(repo).as_posix()
                issues.extend(_check_woodpecker_file(path, rel))
    cards_path = repo / CARDS_FILENAME
    if cards_path.is_file():
        try:
            cards = json.loads(cards_path.read_text(encoding=bridge.ENCODING))
            if not isinstance(cards, dict) or not isinstance(cards.get("cards"), list):
                issues.append(ScaffoldIssue(CARDS_FILENAME, 1, "INVALID_CARDS", "Se esperaba objeto JSON con lista 'cards'."))
        except (OSError, ValueError) as exc:
            issues.append(ScaffoldIssue(CARDS_FILENAME, 1, "INVALID_CARDS", str(exc)))
    return issues, _read_integration_info(repo)


def main(argv: Sequence[str] | None = None) -> int:
    bridge.configure_stdout()
    parser = argparse.ArgumentParser(description="Plantillas y validación CI/CD (aecb-factory).")
    sub = parser.add_subparsers(dest="command", required=True)
    p_init = sub.add_parser(_CMD_INIT)
    p_init.add_argument("--dest", type=Path, required=True)
    p_init.add_argument("--template", choices=("all", *TEMPLATE_MAP), default="all")
    p_init.add_argument("--force", action="store_true")
    p_val = sub.add_parser(_CMD_VALIDATE)
    p_val.add_argument("--repo", type=Path, default=Path.cwd())
    p_val.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.command == _CMD_INIT:
        written = init_templates(args.dest.resolve(), args.template, force=args.force)
        print(f"[factory-scaffold] Copiadas {len(written)} plantilla(s): {', '.join(written) or 'ninguna (preservadas)'}.")
        return 0
    issues, integration = validate_repo(args.repo.resolve())
    if args.json:
        payload = {"ok": len(issues) == 0, "issues": [asdict(i) for i in issues], "integration": integration}
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        status = "PASS" if not issues else "FAIL"
        print(f"[factory-scaffold] {status}: {len(issues)} problema(s).")
        for issue in issues[:20]:
            print(f"  - {issue.file}:{issue.line} [{issue.rule}] {issue.detail}")
    return 0 if not issues else 1


if __name__ == "__main__":
    sys.exit(main())
