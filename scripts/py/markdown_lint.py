#!/usr/bin/env python3
"""Linter y auto-formateador Markdown en Python stdlib pura (markdown_lint.py).

Reemplaza ``lint-markdown.{ps1,sh}`` y ``npx markdownlint-cli`` leyendo
``.markdownlint.json`` con soporte de frontmatter, fenced code y directivas.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import glob
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

ENCODING, CONFIG_NAME, KEY_DEFAULT, MAX_FIX_PASSES = "utf-8", ".markdownlint.json", "default", 3
IGNORED_DIRS = frozenset({"node_modules", ".git", ".venv", "dist", "build", "__pycache__"})
_FENCE_RE = re.compile(r"^(?:>\s?)*[ \t]*(?P<fence>`{3,}|~{3,})(?P<info>.*)$")
_BQ_RE = re.compile(r"^(?:>\s?)+")
_ATX_RE = re.compile(r"^(?P<indent>[ \t]*)(?P<hashes>#{1,6})(?P<rest>.*)$")
_ATX_CLOSED_RE = re.compile(r"^(?P<body>.*?)(?P<gap>[ \t]*)(?P<close>#{1,6})[ \t]*$")
_LIST_RE = re.compile(r"^(?P<indent> *)(?P<marker>[-*+]|\d+[.)])(?P<space>\s+|$)")
_EMPTY_LINK_RE = re.compile(r"(?<!\\)\[[^\]]*\]\(\s*#?\s*\)")
_INLINE_CODE_RE = re.compile(r"`+[^`]*`+")
_COMMENT_RE = re.compile(r"^\s*<!--.*-->\s*$")
_DIRECTIVE_RE = re.compile(r"<!--\s*markdownlint-(?P<op>disable-next-line|disable|enable)(?P<rules>[^>]*)-->")
_RULE_RE = re.compile(r"\bMD\d{3}\b", re.IGNORECASE)
_TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$")
_TABLE_SEP_RE = re.compile(r"^\s*\|(?:\s*:?-{1,}:?\s*\|)+\s*$")
_SLUG_RE = re.compile(r"[^\w\s-]")

R_MD007, R_MD009, R_MD010, R_MD012 = "MD007", "MD009", "MD010", "MD012"
R_MD018, R_MD019, R_MD020, R_MD021 = "MD018", "MD019", "MD020", "MD021"
R_MD022, R_MD023, R_MD024, R_MD025 = "MD022", "MD023", "MD024", "MD025"
R_MD031, R_MD032, R_MD042, R_MD047, R_MD056 = "MD031", "MD032", "MD042", "MD047", "MD056"
MSG_MD022 = "Headings should be surrounded by blank lines"
MSG_MD024 = "Multiple headings with the same content"
MSG_MD031 = "Fenced code blocks should be surrounded by blank lines"
MSG_MD032 = "Lists should be surrounded by blank lines"


@dataclass(frozen=True)
class LintIssue:
    path: Path
    line: int
    rule: str
    message: str

    def format(self, root: Optional[Path] = None) -> str:
        try:
            label = self.path.resolve().relative_to(root.resolve()).as_posix() if root else self.path.as_posix()
        except ValueError:
            label = self.path.as_posix()
        return f"{label}:{self.line} {self.rule} {self.message}"


@dataclass(frozen=True)
class LineState:
    text: str
    in_frontmatter: bool
    in_fence: bool
    is_fence_open: bool
    is_fence_close: bool
    bq_depth: int
    disabled: frozenset[str]


@dataclass(frozen=True)
class ListFrame:
    indent: int
    expected: int
    content_col: int
    ordered: bool


class _ListTracker:
    """Rastrea anidamiento de listas y contexto ordenado para MD007/MD023/MD032."""

    def __init__(self, step: int) -> None:
        self.step, self.stack, self.in_list, self.ordered_ctx = step, [], False, False

    def push_item(self, line: str) -> Tuple[bool, ListFrame]:
        was_in_list, self.in_list = self.in_list, True
        match = _LIST_RE.match(line)
        assert match is not None
        indent, marker = len(match.group("indent")), match.group("marker")
        ordered = marker[0].isdigit()
        content_col = indent + len(marker) + max(len(match.group("space")), 1)
        while self.stack and indent < self.stack[-1].indent:
            self.stack.pop()
        if not self.stack:
            expected = 0
        elif indent == self.stack[-1].indent:
            expected = self.stack[-1].expected
        else:
            expected = self.stack[-1].content_col if self.stack[-1].ordered else self.stack[-1].expected + self.step
        frame = ListFrame(indent, expected, content_col, ordered)
        self.stack.append(frame)
        self.ordered_ctx = ordered or any(f.ordered for f in self.stack[:-1])
        return was_in_list, frame

    def on_other_line(self, st: LineState, text: str) -> bool:
        if self.in_list and text.strip() == "":
            self.in_list = False
            return False
        if not st.in_fence and text.strip() and not text.startswith((" ", "\t")):
            abrupt, self.in_list, self.ordered_ctx = self.in_list, False, False
            self.stack.clear()
            return abrupt
        return False


def find_config(start: Path) -> Optional[Path]:
    base = start.resolve() if start.resolve().is_dir() else start.resolve().parent
    return next((d / CONFIG_NAME for d in (base, *base.parents) if (d / CONFIG_NAME).is_file()), None)


def load_config(config_path: Optional[Path]) -> Dict[str, Any]:
    if config_path is None or not config_path.is_file():
        return {KEY_DEFAULT: True}
    raw = json.loads(config_path.read_text(encoding=ENCODING))
    return raw if isinstance(raw, dict) else {KEY_DEFAULT: True}


def _enabled(cfg: Dict[str, Any], rule: str) -> bool:
    return cfg[rule] is not False if rule in cfg else bool(cfg.get(KEY_DEFAULT, True))


def _opt(cfg: Dict[str, Any], rule: str, key: str, default: Any) -> Any:
    val = cfg.get(rule)
    return val.get(key, default) if isinstance(val, dict) else default


def _active(cfg: Dict[str, Any], disabled: frozenset[str], rule: str) -> bool:
    return _enabled(cfg, rule) and "ALL" not in disabled and rule not in disabled


def _apply_directive(line: str, active: Set[str]) -> Set[str]:
    next_off: Set[str] = set()
    for m in _DIRECTIVE_RE.finditer(line):
        op, rules = m.group("op").lower(), {r.upper() for r in _RULE_RE.findall(m.group("rules"))} or {"ALL"}
        if op == "disable":
            active.update(rules)
        elif op == "enable":
            active.clear() if "ALL" in rules else active.difference_update(rules)
        else:
            next_off.update(rules)
    return next_off


def _scan_lines(lines: Sequence[str]) -> List[LineState]:
    has_fm = bool(lines and lines[0].strip() == "---")
    fm_end = next((i for i in range(1, len(lines)) if lines[i].strip() in ("---", "...")), -1) if has_fm else -1
    states, fence_char, fence_len = [], "", 0
    disabled: Set[str] = set()
    pending: Set[str] = set()
    for idx, line in enumerate(lines):
        off, pending = frozenset(disabled | pending), set()
        if idx <= fm_end:
            states.append(LineState(line, True, False, False, False, 0, off))
            continue
        in_fence, is_open, is_close = fence_len > 0, False, False
        fm = _FENCE_RE.match(line)
        if fm:
            marker = fm.group("fence")
            if not in_fence:
                fence_char, fence_len, is_open, in_fence = marker[0], len(marker), True, True
            elif marker[0] == fence_char and len(marker) >= fence_len and not fm.group("info").strip():
                fence_char, fence_len, is_close, in_fence = "", 0, True, True
        if not in_fence and "markdownlint-" in line:
            pending = _apply_directive(line, disabled)
        bq = _BQ_RE.match(line)
        states.append(LineState(line, False, in_fence, is_open, is_close, bq.group(0).count(">") if bq else 0, off))
    return states


def _meaningful_blank(states: Sequence[LineState], idx: int, step: int) -> bool:
    j = idx + step
    while 0 <= j < len(states) and _COMMENT_RE.match(states[j].text):
        j += step
    return not (0 <= j < len(states)) or states[j].in_frontmatter or states[j].text.strip() == ""


def _is_list_item(st: LineState, text: str) -> bool:
    return not st.in_frontmatter and not st.in_fence and st.bq_depth == 0 and bool(_LIST_RE.match(text))


def _is_atx(st: LineState, text: str) -> bool:
    return not st.in_frontmatter and not st.in_fence and st.bq_depth == 0 and bool(_ATX_RE.match(text)) and len(text) - len(text.lstrip()) < 4


def _check_atx(path: Path, lineno: int, st: LineState, cfg: Dict[str, Any], in_ordered: bool) -> Tuple[List[LintIssue], Optional[Tuple[int, str]]]:
    if not _is_atx(st, st.text):
        return [], None
    m = _ATX_RE.match(st.text)
    assert m is not None
    indent, hashes, rest = m.group("indent"), m.group("hashes"), m.group("rest")
    issues: List[LintIssue] = []
    if indent and not in_ordered and _active(cfg, st.disabled, R_MD023):
        issues.append(LintIssue(path, lineno, R_MD023, "Headings must start at the beginning of the line"))
    if rest and rest[0] not in (" ", "\t"):
        if _active(cfg, st.disabled, R_MD018):
            issues.append(LintIssue(path, lineno, R_MD018, "No space after hash on atx style heading"))
        return issues, (len(hashes), rest.strip())
    if rest.startswith(("  ", "\t")) and rest.strip() and _active(cfg, st.disabled, R_MD019):
        issues.append(LintIssue(path, lineno, R_MD019, "Multiple spaces after hash on atx style heading"))
    content = rest.lstrip(" \t")
    closed = _ATX_CLOSED_RE.match(content) if content and re.search(r"#{1,6}[ \t]*$", content) else None
    text = closed.group("body").strip() if closed and closed.group("body") else content.strip()
    if closed and closed.group("body"):
        gap = closed.group("gap")
        if not gap and _active(cfg, st.disabled, R_MD020):
            issues.append(LintIssue(path, lineno, R_MD020, "No space inside hashes on closed atx style heading"))
        elif len(gap) > 1 and _active(cfg, st.disabled, R_MD021):
            issues.append(LintIssue(path, lineno, R_MD021, "Multiple spaces inside hashes on closed atx style heading"))
    return issues, (len(hashes), text)


def _check_inline(path: Path, lineno: int, st: LineState, cfg: Dict[str, Any]) -> List[LintIssue]:
    issues: List[LintIssue] = []
    if _active(cfg, st.disabled, R_MD009):
        trailing, br = len(st.text) - len(st.text.rstrip(" ")), int(_opt(cfg, R_MD009, "br_spaces", 2))
        if trailing > 0 and (bool(_opt(cfg, R_MD009, "strict", False)) or trailing != br or st.text.strip() == ""):
            issues.append(LintIssue(path, lineno, R_MD009, f"Trailing spaces [Expected: 0 or {br}; Actual: {trailing}]"))
    if "\t" in st.text and not st.in_fence and _active(cfg, st.disabled, R_MD010):
        issues.append(LintIssue(path, lineno, R_MD010, "Hard tabs"))
    if not st.in_frontmatter and not st.in_fence and _active(cfg, st.disabled, R_MD042):
        if _EMPTY_LINK_RE.search(_INLINE_CODE_RE.sub("", st.text)):
            issues.append(LintIssue(path, lineno, R_MD042, "No empty links"))
    return issues


def _dup_bucket(level: int, siblings_only: bool, seen_all: Set[str], stack: List[Set[str]]) -> Set[str]:
    if not siblings_only:
        return seen_all
    del stack[level:]
    while len(stack) < level:
        stack.append(set())
    return stack[-1]


def _check_headings_structure(path: Path, headings: Sequence[Tuple[int, int, str, LineState]], fm_text: str, cfg: Dict[str, Any]) -> List[LintIssue]:
    issues, siblings_only = [], bool(_opt(cfg, R_MD024, "siblings_only", False))
    target_lvl = int(_opt(cfg, R_MD025, "level", 1))
    fm_pat = str(_opt(cfg, R_MD025, "front_matter_title", r"^\s*title\s*[:=]"))
    h1_count = 1 if (fm_text and fm_pat and re.search(fm_pat, fm_text, re.IGNORECASE | re.MULTILINE)) else 0
    seen_all: Set[str] = set()
    sibling_stack: List[Set[str]] = []
    for lineno, level, text, st in headings:
        slug = _SLUG_RE.sub("", text.strip().lower()).replace(" ", "-")
        if _active(cfg, st.disabled, R_MD024):
            bucket = _dup_bucket(level, siblings_only, seen_all, sibling_stack)
            if slug in bucket:
                issues.append(LintIssue(path, lineno, R_MD024, MSG_MD024))
            bucket.add(slug)
        if level == target_lvl and _active(cfg, st.disabled, R_MD025):
            h1_count += 1
            if h1_count > 1:
                issues.append(LintIssue(path, lineno, R_MD025, "Multiple top-level headings in the same document"))
    return issues


def _surrounding(path: Path, states: Sequence[LineState], idx: int, rule: str, msg: str, cfg: Dict[str, Any], direction: int) -> List[LintIssue]:
    if _active(cfg, states[idx].disabled, rule) and not _meaningful_blank(states, idx, direction):
        return [LintIssue(path, idx + 1, rule, msg)]
    return []


def _check_table(path: Path, lineno: int, st: LineState, expected: Optional[int], cfg: Dict[str, Any]) -> Tuple[Optional[int], List[LintIssue]]:
    if st.in_frontmatter or st.in_fence or not _TABLE_ROW_RE.match(st.text):
        return None, []
    cols = len(_INLINE_CODE_RE.sub("", st.text.strip()).replace(r"\|", "").strip("|").split("|"))
    if expected is None:
        return cols, []
    if not _TABLE_SEP_RE.match(st.text) and cols != expected and _active(cfg, st.disabled, R_MD056):
        return expected, [LintIssue(path, lineno, R_MD056, f"Table column count [Expected: {expected}; Actual: {cols}]")]
    return expected, []


def _check_list_step(path: Path, states: Sequence[LineState], idx: int, tracker: _ListTracker, cfg: Dict[str, Any]) -> List[LintIssue]:
    st, lineno = states[idx], idx + 1
    if _is_list_item(st, st.text):
        was_in_list, frame = tracker.push_item(st.text)
        found = [] if was_in_list else _surrounding(path, states, idx, R_MD032, MSG_MD032, cfg, -1)
        if not frame.ordered and frame.indent != frame.expected and _active(cfg, st.disabled, R_MD007):
            found.append(LintIssue(path, lineno, R_MD007, f"Unordered list indentation [Expected: {frame.expected}; Actual: {frame.indent}]"))
        return found
    if tracker.on_other_line(st, st.text) and _active(cfg, st.disabled, R_MD032):
        return [LintIssue(path, idx, R_MD032, MSG_MD032)]
    return []


def _check_fence_blanks(path: Path, states: Sequence[LineState], idx: int, cfg: Dict[str, Any]) -> List[LintIssue]:
    st = states[idx]
    out: List[LintIssue] = []
    if st.is_fence_open:
        out.extend(_surrounding(path, states, idx, R_MD031, MSG_MD031, cfg, -1))
    if st.is_fence_close:
        out.extend(_surrounding(path, states, idx, R_MD031, MSG_MD031, cfg, 1))
    return out


def lint_text(text: str, path: Path, cfg: Dict[str, Any]) -> List[LintIssue]:
    lines = text.splitlines()
    states, issues, headings = _scan_lines(lines), [], []
    blank_run, max_blanks = 0, int(_opt(cfg, R_MD012, "maximum", 1))
    tracker, table_cols = _ListTracker(int(_opt(cfg, R_MD007, "indent", 2))), None
    for idx, st in enumerate(states):
        lineno = idx + 1
        issues.extend(_check_inline(path, lineno, st, cfg))
        blank_run = blank_run + 1 if (not st.in_frontmatter and not st.in_fence and st.text.strip() == "") else 0
        if blank_run > max_blanks and _active(cfg, st.disabled, R_MD012):
            issues.append(LintIssue(path, lineno, R_MD012, f"Multiple consecutive blank lines [Expected: {max_blanks}; Actual: {blank_run}]"))
        issues.extend(_check_fence_blanks(path, states, idx, cfg))
        atx_issues, heading = _check_atx(path, lineno, st, cfg, tracker.ordered_ctx)
        issues.extend(atx_issues)
        if heading is not None:
            headings.append((lineno, heading[0], heading[1], st))
            issues.extend(_surrounding(path, states, idx, R_MD022, MSG_MD022, cfg, -1))
            issues.extend(_surrounding(path, states, idx, R_MD022, MSG_MD022, cfg, 1))
        issues.extend(_check_list_step(path, states, idx, tracker, cfg))
        table_cols, t_issues = _check_table(path, lineno, st, table_cols, cfg)
        issues.extend(t_issues)
    issues.extend(_check_headings_structure(path, headings, "\n".join(s.text for s in states if s.in_frontmatter), cfg))
    if text and not text.endswith("\n") and _enabled(cfg, R_MD047) and (not states or _active(cfg, states[-1].disabled, R_MD047)):
        issues.append(LintIssue(path, len(lines), R_MD047, "Files should end with a single newline character"))
    return issues


def _fix_line(st: LineState, cfg: Dict[str, Any], in_ordered: bool) -> str:
    line = st.text
    if "\t" in line and not st.in_fence and _active(cfg, st.disabled, R_MD010):
        line = line.replace("\t", " " * int(_opt(cfg, R_MD010, "spaces_per_tab", 2)))
    if _active(cfg, st.disabled, R_MD009):
        trailing, br = len(line) - len(line.rstrip(" ")), int(_opt(cfg, R_MD009, "br_spaces", 2))
        if trailing > 0 and (bool(_opt(cfg, R_MD009, "strict", False)) or trailing != br or line.strip() == ""):
            line = line.rstrip(" ")
    if _is_atx(st, line):
        m = _ATX_RE.match(line)
        assert m is not None
        indent, hashes, rest = m.group("indent"), m.group("hashes"), m.group("rest")
        indent = "" if (indent and not in_ordered and _active(cfg, st.disabled, R_MD023)) else indent
        if rest and rest[0] not in (" ", "\t") and _active(cfg, st.disabled, R_MD018):
            rest = " " + rest
        elif rest.startswith(("  ", "\t")) and rest.strip() and _active(cfg, st.disabled, R_MD019):
            rest = " " + rest.lstrip(" \t")
        line = f"{indent}{hashes}{rest}"
    return line


def _needs_blank_before(st: LineState, is_atx: bool, is_item: bool, in_list: bool, cfg: Dict[str, Any]) -> bool:
    return (
        (st.is_fence_open and _active(cfg, st.disabled, R_MD031))
        or (is_atx and _active(cfg, st.disabled, R_MD022))
        or (is_item and not in_list and _active(cfg, st.disabled, R_MD032))
    )


def _needs_blank_after(st: LineState, is_atx: bool, cfg: Dict[str, Any]) -> bool:
    return (st.is_fence_close and _active(cfg, st.disabled, R_MD031)) or (is_atx and _active(cfg, st.disabled, R_MD022))


def _fix_list_step(st: LineState, fixed: str, is_item: bool, tracker: _ListTracker, out: List[str], cfg: Dict[str, Any]) -> str:
    if is_item:
        _, frame = tracker.push_item(fixed)
        if not frame.ordered and frame.indent != frame.expected and _active(cfg, st.disabled, R_MD007):
            return (" " * frame.expected) + fixed.lstrip(" ")
        return fixed
    if tracker.on_other_line(st, fixed) and _active(cfg, st.disabled, R_MD032) and out and out[-1].strip() != "":
        out.append("")
    return fixed


def fix_text(text: str, cfg: Dict[str, Any]) -> str:
    states = _scan_lines(text.splitlines())
    max_blanks, tracker, out, blank_run = int(_opt(cfg, R_MD012, "maximum", 1)), _ListTracker(int(_opt(cfg, R_MD007, "indent", 2))), [], 0
    for idx, st in enumerate(states):
        fixed = _fix_line(st, cfg, tracker.ordered_ctx)
        is_atx, is_item = _is_atx(st, fixed), _is_list_item(st, fixed)
        if _needs_blank_before(st, is_atx, is_item, tracker.in_list, cfg) and out and not _meaningful_blank(states, idx, -1):
            out.append("")
            blank_run = 1
        fixed = _fix_list_step(st, fixed, is_item, tracker, out, cfg)
        blank_run = blank_run + 1 if (not st.in_frontmatter and not st.in_fence and fixed.strip() == "") else 0
        if blank_run > max_blanks and _active(cfg, st.disabled, R_MD012):
            continue
        out.append(fixed)
        if _needs_blank_after(st, is_atx, cfg) and not _meaningful_blank(states, idx, 1):
            out.append("")
            blank_run = 1
    result = "\n".join(out)
    return result + "\n" if result and (_enabled(cfg, R_MD047) or text.endswith("\n")) else result


def _expand_target(raw: str, root: Path) -> List[Path]:
    cand = Path(raw)
    if not cand.is_absolute() and not cand.exists() and (root / raw).exists():
        cand = root / raw
    if cand.is_file():
        return [cand.resolve()] if cand.suffix.lower() == ".md" else []
    if cand.is_dir():
        return [md.resolve() for md in sorted(cand.rglob("*.md")) if not IGNORED_DIRS.intersection(md.relative_to(cand).parts)]
    pattern = raw if Path(raw).is_absolute() else str(root / raw)
    return [Path(h).resolve() for h in sorted(glob.glob(pattern, recursive=True))
            if Path(h).is_file() and Path(h).suffix.lower() == ".md" and not IGNORED_DIRS.intersection(Path(h).parts)]


def collect_targets(targets: Sequence[str], root: Path) -> List[Path]:
    found: Dict[Path, None] = {}
    for raw in (targets or ("**/*.md",)):
        for path in _expand_target(raw, root):
            found[path] = None
    return sorted(found)


def lint_file(path: Path, cfg: Dict[str, Any], fix: bool = False) -> List[LintIssue]:
    text = path.read_text(encoding=ENCODING)
    if fix:
        cur = text
        for _ in range(MAX_FIX_PASSES):
            upd = fix_text(cur, cfg)
            if upd == cur:
                break
            cur = upd
        if cur != text:
            path.write_text(cur, encoding=ENCODING)
        text = cur
    return lint_text(text, path, cfg)


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Linter Markdown en Python stdlib pura.")
    parser.add_argument("--check", "--check-only", "-CheckOnly", action="store_true")
    parser.add_argument("--fix", "-Fix", action="store_true")
    parser.add_argument("--config", "-Config", type=Path, default=None)
    parser.add_argument("--root", "-Root", type=Path, default=None)
    parser.add_argument("--target", "-Target", action="append", default=[])
    parser.add_argument("files", nargs="*")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    targets = [*args.target, *args.files]
    probe = Path(targets[0]).resolve() if targets and Path(targets[0]).exists() else Path.cwd()
    cfg_found = find_config(probe)
    root = args.root.resolve() if args.root is not None else (cfg_found.parent if cfg_found else Path.cwd().resolve())
    cfg_path = args.config.resolve() if args.config else (root / CONFIG_NAME)
    if not cfg_path.is_file():
        print(f"ERROR: Configuración {CONFIG_NAME} no encontrada en {cfg_path}", file=sys.stderr)
        return 1
    cfg, issues = load_config(cfg_path), []
    for path in collect_targets(targets, root):
        issues.extend(lint_file(path, cfg, fix=bool(args.fix and not args.check)))
    for issue in issues:
        print(issue.format(root), file=sys.stderr)
    return 1 if issues else 0


if __name__ == "__main__":
    sys.exit(main())
