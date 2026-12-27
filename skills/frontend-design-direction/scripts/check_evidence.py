#!/usr/bin/env python3
"""Evidence record validator for frontend-design-direction.

Pure Python stdlib replacement for check-evidence.js.
Checks the evidence record contract, not visual quality or truthfulness.
"""

from __future__ import annotations

import json
import os
from pathlib import Path, PureWindowsPath
import re
import sys
from typing import Any
from collections.abc import Sequence

ENCODING = "utf-8"
CONTENT_STATES: tuple[str, ...] = ("loading", "empty", "error", "partial", "success", "permission")
_WS_RE = re.compile(r"\s+")
_MSG_ESCAPE = "Evidence artifacts must stay inside the report directory"


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and len(value.strip()) > 0


def _viewport_key(value: str) -> str:
    return _WS_RE.sub("", value.strip().lower())


def _is_obj(value: Any) -> bool:
    return isinstance(value, dict)


def _check_item(name: str, item: Any, allow_na: bool = False) -> list[str]:
    if _is_obj(item) and item.get("status") == "pass" and _is_text(item.get("evidence")):
        return []
    if allow_na and _is_obj(item) and item.get("status") == "not-applicable" and _is_text(item.get("reason")):
        return []
    extra = " or a not-applicable reason" if allow_na else ""
    return [f"{name} needs a passing observation{extra}"]


def check_evidence(report: Any) -> list[str]:
    """Validate a parsed JSON evidence report and return a list of errors."""
    if not _is_obj(report):
        return ["report must be an object"]
    renders = report.get("renderedEvidence") if isinstance(report.get("renderedEvidence"), list) else []
    targets = report.get("targetViewports") if isinstance(report.get("targetViewports"), list) else []
    target_keys = list(dict.fromkeys(_viewport_key(t) for t in targets if _is_text(t)))
    errors: list[str] = []
    if not _is_text(report.get("contract")):
        errors.append("contract is required")
    if not (targets and all(_is_text(t) for t in targets)):
        errors.append("targetViewports must contain nonempty viewport strings")
    for viewport in target_keys:
        found = any(
            _is_obj(item) and _is_text(item.get("viewport")) and _viewport_key(item["viewport"]) == viewport
            for item in renders
        )
        if not found:
            errors.append(f"renderedEvidence is missing target viewport {viewport}")
    errors.extend(_check_item("accessibility", report.get("accessibility")))
    errors.extend(_check_item("responsive", report.get("responsive")))
    states = report.get("contentStates") if _is_obj(report.get("contentStates")) else {}
    for state in CONTENT_STATES:
        errors.extend(_check_item(f"contentStates.{state}", states.get(state), allow_na=True))
    if not renders:
        errors.append("renderedEvidence is required")
    for idx, item in enumerate(renders):
        valid = (
            _is_obj(item)
            and _is_text(item.get("viewport"))
            and _is_text(item.get("artifact"))
            and _is_text(item.get("observation"))
        )
        if not valid:
            errors.append(f"renderedEvidence[{idx}] needs viewport, artifact and observation")
    return errors


def _validate_artifact(root: Path, artifact_rel: str) -> None:
    if (
        os.path.isabs(artifact_rel)
        or PureWindowsPath(artifact_rel).is_absolute()
        or ":" in artifact_rel
        or ".." in re.split(r"[\\/]", artifact_rel)
    ):
        raise ValueError(_MSG_ESCAPE)
    artifact = root / artifact_rel
    if artifact.is_symlink():
        raise ValueError(_MSG_ESCAPE)
    resolved = artifact.resolve(strict=True)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(_MSG_ESCAPE) from exc
    info = artifact.lstat()
    if not artifact.is_file() or info.st_size == 0:
        raise ValueError("Evidence artifact must be a nonempty local file")


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        if len(args) != 1:
            raise ValueError("Usage: python3 check_evidence.py <local-report.json>")
        report_path = Path(args[0]).resolve()
        source = report_path.read_text(encoding=ENCODING)
        try:
            report = json.loads(source)
        except json.JSONDecodeError as exc:
            raise ValueError("Report must contain valid JSON") from exc
        errors = check_evidence(report)
        if errors:
            raise ValueError("\n".join(errors))
        root = report_path.parent.resolve(strict=True)
        for item in report["renderedEvidence"]:
            _validate_artifact(root, item["artifact"])
        print("Evidence record complete; visual correctness still requires rendered inspection.")
        return 0
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"{exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
