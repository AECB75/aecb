#!/usr/bin/env python3
"""Versionado CalVer forward-only (vYYYY.MM.DD.N) para aecb-factory ($0 stdlib)."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import asdict, dataclass
import datetime as dt
import json
from pathlib import Path
import re
import subprocess
import sys

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import factory_core_bridge as bridge  # noqa: E402

_CALVER_RE = re.compile(r"^v(\d{4})\.(\d{2})\.(\d{2})\.(\d+)$")
_CMD_NEXT = "next"
_CMD_VALIDATE = "validate"
CalverKey = tuple[int, int, int, int]


@dataclass(frozen=True)
class CalverCheck:
    ok: bool
    tag: str
    latest: str
    reason: str


def parse_calver(tag: str) -> CalverKey:
    """Valida el formato ``vYYYY.MM.DD.N`` y la fecha de calendario real."""
    match = _CALVER_RE.match((tag or "").strip())
    if not match:
        raise ValueError(f"Formato CalVer inválido: '{tag}' (esperado vYYYY.MM.DD.N).")
    year, month, day, seq = (int(part) for part in match.groups())
    dt.date(year, month, day)  # lanza ValueError si la fecha no existe
    if seq < 1:
        raise ValueError(f"Secuencia CalVer inválida en '{tag}': debe ser >= 1.")
    return (year, month, day, seq)


def _parsed_calver_tags(existing_tags: Sequence[str]) -> list[tuple[CalverKey, str]]:
    parsed: list[tuple[CalverKey, str]] = []
    for raw in existing_tags:
        clean = raw.strip()
        try:
            parsed.append((parse_calver(clean), clean))
        except ValueError:
            continue
    return sorted(parsed, key=lambda item: item[0])


def read_git_tags(repo: Path) -> list[str]:
    """Lee los tags locales de ``repo`` mediante ``git tag -l``."""
    proc = subprocess.run(
        ["git", "-C", str(repo), "tag", "-l"],
        capture_output=True,
        text=True,
        encoding=bridge.ENCODING,
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        return []
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def next_tag(
    existing_tags: Sequence[str],
    *,
    target_date: dt.date | None = None,
    start: int = 1,
) -> str:
    """Calcula el siguiente tag CalVer monotónico sin permitir retrocesos de fecha."""
    if start < 1:
        raise ValueError("El valor --start debe ser >= 1.")
    day = target_date or dt.date.today()
    today_key = (day.year, day.month, day.day)
    parsed = _parsed_calver_tags(existing_tags)
    if parsed:
        latest_key, latest_tag = parsed[-1]
        if latest_key[:3] > today_key:
            raise ValueError(
                f"Fecha objetivo {day.isoformat()} anterior al último tag '{latest_tag}' (forward-only)."
            )
    same_day = [key[3] for key, _ in parsed if key[:3] == today_key]
    seq = max(same_day) + 1 if same_day else start
    return f"v{day.year:04d}.{day.month:02d}.{day.day:02d}.{seq}"


def validate_tag(tag: str, existing_tags: Sequence[str]) -> CalverCheck:
    """Comprueba que ``tag`` sea CalVer válido, no repetido y estrictamente posterior."""
    clean = (tag or "").strip()
    try:
        key = parse_calver(clean)
    except ValueError as exc:
        return CalverCheck(False, clean, "", str(exc))
    parsed = _parsed_calver_tags(existing_tags)
    if not parsed:
        return CalverCheck(True, clean, "", "Primer tag CalVer válido.")
    latest_key, latest_tag = parsed[-1]
    if clean in {raw for _, raw in parsed}:
        return CalverCheck(False, clean, latest_tag, f"Tag duplicado: '{clean}' ya existe.")
    if key <= latest_key:
        return CalverCheck(
            False, clean, latest_tag,
            f"Tag '{clean}' no supera al último '{latest_tag}' (forward-only).",
        )
    return CalverCheck(True, clean, latest_tag, f"Tag '{clean}' válido y posterior a '{latest_tag}'.")


def _load_existing(args: argparse.Namespace) -> list[str]:
    if args.existing is not None:
        return list(args.existing)
    return read_git_tags(args.repo.resolve())


def main(argv: Sequence[str] | None = None) -> int:
    bridge.configure_stdout()
    parser = argparse.ArgumentParser(description="Versionado CalVer forward-only (aecb-factory).")
    parser.add_argument("action", choices=(_CMD_NEXT, _CMD_VALIDATE))
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--date", default=None, help="Fecha YYYY-MM-DD (por defecto hoy).")
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--tag", default="")
    parser.add_argument("--existing", nargs="*", default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    existing = _load_existing(args)
    if args.action == _CMD_NEXT:
        try:
            target_date = dt.date.fromisoformat(args.date) if args.date else None
            tag = next_tag(existing, target_date=target_date, start=args.start)
        except ValueError as exc:
            print(f"[factory-calver] ERROR: {exc}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps({"ok": True, "tag": tag}, indent=2, ensure_ascii=False))
        else:
            print(tag)
        return 0
    check = validate_tag(args.tag, existing)
    if args.json:
        print(json.dumps(asdict(check), indent=2, ensure_ascii=False))
    else:
        status = "OK" if check.ok else "FAIL"
        print(f"[factory-calver] {status}: {check.reason}")
    return 0 if check.ok else 1


if __name__ == "__main__":
    sys.exit(main())
