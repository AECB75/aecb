#!/usr/bin/env python3
"""
Tool: Sync GitHub Labels
Descripción: Alinea los labels de uno o varios repos con `.github/labels.json` (fuente única).
Renombra los alias (conserva el label en issues y PRs), crea los que faltan, corrige color y
descripción y, solo con --prune, borra los que no están en el manifiesto.

Uso:
  python sync_labels.py --repo AECB75/home-lab            # plan (no cambia nada)
  python sync_labels.py --repo AECB75/home-lab --check    # exit 1 si hay deriva
  python sync_labels.py --repo AECB75/home-lab --apply [--prune]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from collections.abc import Callable, Sequence
from urllib.parse import quote

_HERE = Path(__file__).resolve()
_DIR_GITHUB = ".github"
_FILE_LABELS = "labels.json"
DEFAULT_MANIFEST = next(
    (p / _DIR_GITHUB / _FILE_LABELS for p in (_HERE.parents[3], _HERE.parents[2]) if (p / _DIR_GITHUB / _FILE_LABELS).is_file()),
    _HERE.parents[3] / _DIR_GITHUB / _FILE_LABELS,
)
ENCODING = "utf-8"

GhRunner = Callable[[Sequence[str]], str]


@dataclass(frozen=True)
class LabelSpec:
    name: str
    color: str
    description: str = ""
    aliases: tuple = field(default_factory=tuple)


@dataclass(frozen=True)
class Action:
    kind: str  # rename | update | create | delete
    target: str  # nombre actual en el repo (o nuevo en create)
    spec: LabelSpec | None = None

    def describe(self) -> str:
        if self.kind == "rename" and self.spec:
            return f"rename  {self.target!r} -> {self.spec.name!r}"
        return f"{self.kind:<7} {self.target!r}"


def _spec(raw: dict[str, object], default_color: str = "") -> LabelSpec:
    return LabelSpec(
        name=str(raw["name"]),
        color=str(raw.get("color") or default_color).upper(),
        description=str(raw.get("description") or ""),
        aliases=tuple(str(a) for a in raw.get("aliases") or ()),
    )


def load_specs(manifest: dict[str, object], repo: str) -> list[LabelSpec]:
    repos = manifest.get("repos") or {}
    key = next((k for k in repos if k.lower() == repo.lower()), None)
    if key is None:
        raise SystemExit(f"[FAIL] {repo} no está en el manifiesto ({', '.join(repos)}).")
    entry = repos[key]
    area_color = str(manifest.get("area_color") or "C5DEF5")
    specs = [_spec(r) for r in manifest.get("common") or []]
    specs += [_spec(r, area_color) for r in entry.get("areas") or []]
    specs += [_spec(r) for r in entry.get("extra") or []]
    return specs


def _plan_one(spec: LabelSpec, by_lower: dict[str, dict[str, str]], consumed: set) -> Action | None:
    existing = by_lower.get(spec.name.lower())
    if existing is None:
        alias = next((a for a in spec.aliases if a.lower() in by_lower and a.lower() not in consumed), None)
        if not alias:
            return Action("create", spec.name, spec)
        consumed.add(alias.lower())
        return Action("rename", str(by_lower[alias.lower()]["name"]), spec)
    consumed.add(spec.name.lower())
    same = str(existing.get("color", "")).upper() == spec.color and (existing.get("description") or "") == spec.description
    return None if same else Action("update", str(existing["name"]), spec)


def plan(specs: Sequence[LabelSpec], current: Sequence[dict[str, str]], prune: bool) -> list[Action]:
    by_lower = {str(c["name"]).lower(): c for c in current}
    consumed: set = set()
    actions = [a for a in (_plan_one(spec, by_lower, consumed) for spec in specs) if a]
    if prune:
        desired = {s.name.lower() for s in specs}
        for low, item in by_lower.items():
            if low not in consumed and low not in desired:
                actions.append(Action("delete", str(item["name"])))
    return actions


def default_gh(args: Sequence[str]) -> str:
    proc = subprocess.run(["gh", *args], capture_output=True, text=True, encoding=ENCODING, check=False)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout).strip())
    return proc.stdout


def fetch_labels(repo: str, gh: GhRunner) -> list[dict[str, str]]:
    labels: list[dict[str, str]] = []
    page = 1
    while True:
        raw = gh(["api", f"repos/{repo}/labels?per_page=100&page={page}"])
        batch = json.loads(raw or "[]")
        labels.extend(batch)
        if len(batch) < 100:
            return labels
        page += 1


def apply(repo: str, actions: Sequence[Action], gh: GhRunner) -> None:
    for act in actions:
        path = f"repos/{repo}/labels/{quote(act.target, safe='')}"
        if act.kind == "delete":
            gh(["api", "-X", "DELETE", path])
            continue
        spec = act.spec
        assert spec is not None
        fields = ["-f", f"color={spec.color}", "-f", f"description={spec.description}"]
        if act.kind == "create":
            gh(["api", "-X", "POST", f"repos/{repo}/labels", "-f", f"name={spec.name}", *fields])
        elif act.kind == "rename":
            gh(["api", "-X", "PATCH", path, "-f", f"new_name={spec.name}", *fields])
        else:
            gh(["api", "-X", "PATCH", path, *fields])


def main(argv: Sequence[str] | None = None, gh: GhRunner = default_gh) -> int:
    parser = argparse.ArgumentParser(description="Sincroniza labels de GitHub con .github/labels.json")
    parser.add_argument("--repo", action="append", required=True, help="owner/name; repetible")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--apply", action="store_true", help="aplica renombres, altas y cambios")
    parser.add_argument("--prune", action="store_true", help="borra los labels fuera del manifiesto")
    parser.add_argument("--check", action="store_true", help="exit 1 si hay deriva (no cambia nada)")
    args = parser.parse_args(argv)

    manifest = json.loads(args.manifest.read_text(encoding=ENCODING))
    drift = False
    for repo in args.repo:
        actions = plan(load_specs(manifest, repo), fetch_labels(repo, gh), args.prune or args.check)
        drift = drift or bool(actions)
        print(f"== {repo}: {len(actions)} cambio(s)")
        for act in actions:
            print(f"   {act.describe()}")
        if args.apply and not args.check and actions:
            apply(repo, actions, gh)
            print(f"[PASS] {repo} sincronizado.")
    return 1 if args.check and drift else 0


if __name__ == "__main__":
    sys.exit(main())
