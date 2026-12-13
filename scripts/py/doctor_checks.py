#!/usr/bin/env python3
"""
Checks compartidos entre doctor_agy.py y doctor_claude.py (doctor_checks.py).

Agrupa las comprobaciones independientes de harness (DOC-12, DOC-15, DOC-16,
DOC-17, DOC-18, DOC-20, DOC-21) y el bucle común de ``main()`` para evitar
duplicación entre ambos doctores.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import sys
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import doctor_core as core  # noqa: E402

_DEFAULT_ADDONS: Tuple[str, ...] = ("aecb-llm", "aecb-secdev")
_DIR_PLUGINS = "plugins"
_KEY_INSTALL_PATH = "installPath"


def check_data_and_legacy(target: Path, legacy: Sequence[str], check_id: str = "DOC-12") -> core.CheckResult:
    """DOC-12 común: directorio de datos escribible y sin restos heredados."""
    problems: List[str] = []
    fix = None
    if not core.writable_dir(target):
        problems.append(f"El directorio de datos {target} no es escribible.")
    elif not target.exists():
        fix = core.FixAction(f"Crear el directorio de datos {target}", func=lambda: target.mkdir(parents=True, exist_ok=True))
        problems.append(f"El directorio de datos {target} aún no existe.")
    problems.extend(legacy)
    if problems:
        return core.result(check_id, core.STATUS_WARN, problems[0], *problems[1:9], fix=fix)
    instincts = len(list((target / "instincts").glob("*.md")))
    return core.result(check_id, core.STATUS_PASS, f"Datos en {target} ({instincts} instintos globales), sin legado.")


def check_agent_worktrees(project_dir: Path, check_id: str = "DOC-15") -> core.CheckResult:
    """DOC-15: worktree fijo por agente (<repo>-antigravity / <repo>-claude), si el repo lo usa."""
    try:
        import agent_worktree  # noqa: PLC0415 - mismo directorio que el doctor
    except ImportError:
        return core.result(check_id, core.STATUS_SKIP, "agent_worktree.py no está instalado junto al doctor.")
    status, message, evidence = agent_worktree.doctor_findings(project_dir)
    fix = None
    if status == core.STATUS_WARN and "Falta el worktree" in message:
        fix = core.FixAction("Crear los worktrees que faltan (agent_worktree.py init)", agent_worktree.init_argv(project_dir))
    return core.result(check_id, status, message, *evidence, fix=fix)


def check_external_config(project_dir: Path, check_id: str = "DOC-17") -> core.CheckResult:
    """DOC-17: capas de configuración externa (.governance/aecb.json y AECB_ENV_DIR)."""
    try:
        import aecb_config  # noqa: PLC0415 - mismo directorio que el doctor
    except ImportError:
        return core.result(check_id, core.STATUS_SKIP, "aecb_config.py no está instalado junto al doctor.")
    status, message, evidence = aecb_config.doctor_findings(project_dir)
    return core.result(check_id, status, message, *evidence)


def check_security_policy(project_dir: Path, check_id: str = "DOC-18") -> core.CheckResult:
    """DOC-18: política de seguridad (.governance/aecb-security.json, solo endurecer) y EXCEPTIONS.md."""
    try:
        import security_governance  # noqa: PLC0415 - mismo directorio que el doctor
    except ImportError:
        return core.result(check_id, core.STATUS_SKIP, "security_governance.py no está instalado junto al doctor.")
    status, message, evidence = security_governance.doctor_findings(project_dir)
    return core.result(check_id, status, message, *evidence)


def check_security_md(project_dir: Path, check_id: str = "DOC-21") -> core.CheckResult:
    """DOC-21: SECURITY.md generado desde .governance/security-surface.json (presencia, deriva, fugas, caducidad)."""
    try:
        import security_md  # noqa: PLC0415 - mismo directorio que el doctor
    except ImportError:
        return core.result(check_id, core.STATUS_SKIP, "security_md.py no está instalado junto al doctor.")
    status, message, evidence = security_md.doctor_findings(project_dir)
    return core.result(check_id, status, message, *evidence)


def check_llm(project_dir: Optional[Path], registered: Callable[[Path], str], harness_version: str = "",
              check_id: str = "DOC-16", home: Optional[Path] = None) -> core.CheckResult:
    """DOC-16 de los dos doctores: delega en ``aecb_llm.py doctor`` del addon opcional; sin él, SKIP."""
    import aecb_llm_locate as locate  # noqa: PLC0415 - solo al ejecutar DOC-16

    env: Optional[Dict[str, str]] = None
    if home is not None:
        env = dict(os.environ)
        env["HOME"] = str(home)
        env["USERPROFILE"] = str(home)
    remote = locate.remote_url(environ=env)
    addon = locate.find(environ=env)
    if addon is None:
        where = f" Conector remoto registrado: {remote}." if remote else ""
        return core.result(check_id, core.STATUS_SKIP, "El addon opcional llm no está instalado." + where)
    args = ["doctor", "--registered", "yes" if remote else registered(addon)]
    data = locate.run_cli(addon, args + (["--remote-url", remote] if remote else []), cwd=project_dir, environ=env)
    if data is None:
        return core.result(check_id, core.STATUS_WARN, f"llm en {addon} no respondió al diagnóstico.")
    status = str(data.get("status") or "")
    if status not in (core.STATUS_PASS, core.STATUS_WARN, core.STATUS_FAIL, core.STATUS_SKIP):
        status = core.STATUS_WARN
    message = str(data.get("message") or "")
    evidence = [str(e) for e in data.get("evidence") or []] + [f"llm {data.get('version') or '?'}"]
    needed, have = core.parse_version(str(data.get("harness_min") or "")), core.parse_version(harness_version)
    if needed and have and have < needed and status != core.STATUS_FAIL:
        status = core.STATUS_WARN
        message = f"llm necesita los plugins de harness >= {'.'.join(map(str, needed))} (instalado {harness_version})."
    return core.result(check_id, status, message, *evidence)


def _addon_ids(repo_root: Optional[Path]) -> Tuple[str, ...]:
    if repo_root is not None:
        reg = core.load_json_dict(repo_root / "harnesses.json")
        addons = reg.get("addons") if reg else None
        if isinstance(addons, dict) and addons:
            return tuple(str(k) for k in addons)
    return _DEFAULT_ADDONS


def _find_claude_addon(addon_id: str, claude_home: Path) -> Optional[Path]:
    plugins_dir = claude_home / _DIR_PLUGINS
    reg = core.load_json_dict(plugins_dir / "installed_plugins.json") or {}
    plugins = reg.get(_DIR_PLUGINS)
    if isinstance(plugins, dict):
        for key, val in plugins.items():
            if key != addon_id and not str(key).startswith(f"{addon_id}@"):
                continue
            for entry in (val if isinstance(val, list) else [val]):
                raw_path = entry.get(_KEY_INSTALL_PATH) if isinstance(entry, dict) else None
                if raw_path and Path(str(raw_path)).is_dir():
                    return Path(str(raw_path))
    cache = plugins_dir / "cache"
    matches = sorted((p for p in cache.glob(f"*/{addon_id}/*") if p.is_dir()), reverse=True) if cache.is_dir() else []
    return matches[0] if matches else None


def _find_installed_addon(addon_id: str, harness_id: str, home: Optional[Path],
                          claude_home: Optional[Path]) -> Optional[Path]:
    base_home = home or Path.home()
    if harness_id == "claude":
        return _find_claude_addon(addon_id, claude_home or (base_home / ".claude"))
    candidate = base_home / ".gemini" / "config" / _DIR_PLUGINS / addon_id
    return candidate if candidate.is_dir() else None


def _inspect_addon(addon_id: str, path: Path, manifest_rel: str) -> Tuple[str, Optional[str], Tuple[str, ...]]:
    manifest = core.load_json_dict(path / manifest_rel)
    if not manifest:
        return "", f"{addon_id}: falta o es inválido '{manifest_rel}'.", ()
    if manifest.get("name") != addon_id:
        return "", f"{addon_id}: name='{manifest.get('name')}', esperado '{addon_id}'.", ()
    if not any((path / sub).is_dir() for sub in ("skills", "agents", "scripts", "commands")):
        return "", f"{addon_id}: sin carpetas de contenido en {path}", ()
    warnings = []
    if not (path / "README.md").is_file():
        warnings.append(f"{addon_id}: falta README.md")
    if not (path / ".claude-plugin" / "icon.png").is_file():
        warnings.append(f"{addon_id}: falta .claude-plugin/icon.png")
    return f"{addon_id} v{manifest.get('version', '?')} ({path})", None, tuple(warnings)


def check_addons(repo_root: Optional[Path], harness_id: str = "agy", home: Optional[Path] = None,
                 claude_home: Optional[Path] = None, check_id: str = "DOC-20") -> core.CheckResult:
    """DOC-20: addons opcionales instalados (aecb-llm, aecb-secdev...). Sin ellos, SKIP."""
    addon_ids = _addon_ids(repo_root)
    manifest_rel = ".claude-plugin/plugin.json" if harness_id == "claude" else "plugin.json"
    installed = {aid: p for aid in addon_ids
                 if (p := _find_installed_addon(aid, harness_id, home, claude_home)) is not None}
    if not installed:
        return core.result(check_id, core.STATUS_SKIP, f"Sin addons opcionales instalados ({', '.join(addon_ids)}).")
    problems: List[str] = []
    warnings: List[str] = []
    evidence: List[str] = []
    for addon_id, path in sorted(installed.items()):
        ev, err, warns = _inspect_addon(addon_id, path, manifest_rel)
        if ev:
            evidence.append(ev)
        if err:
            problems.append(err)
        warnings.extend(warns)
    all_ev = evidence + problems + warnings
    if problems:
        return core.result(check_id, core.STATUS_FAIL, f"Addons con errores ({len(problems)}): {'; '.join(problems)}", *all_ev)
    if warnings:
        return core.result(check_id, core.STATUS_WARN, f"{len(installed)} addon(s) con avisos de distribución.", *all_ev)
    return core.result(check_id, core.STATUS_PASS, f"{len(installed)} addon(s) opcional(es) coherente(s): {', '.join(sorted(installed))}.", *evidence)


def run_doctor_main(
    args: Optional[Sequence[str]],
    parse_args_fn: Callable[[Optional[Sequence[str]]], Any],
    build_context_fn: Callable[[Any], Any],
    registry: Dict[str, core.CheckFunc],
    target_name: str,
    report_meta_fn: Callable[[Any], Tuple[str, str]],
) -> int:
    """Bucle CLI común para doctor_agy.py y doctor_claude.py."""
    core.configure_stdout()
    parsed = parse_args_fn(args)
    if parsed.list_checks:
        print(core.catalog_json())
        return core.EXIT_OK
    try:
        ctx = build_context_fn(parsed)
        ids = core.select_ids(core.split_ids(parsed.only), core.split_ids(parsed.skip))
        results = core.run_checks(registry, ctx, ids, timeout_s=parsed.timeout)
        plugin_dir, version = report_meta_fn(ctx)
        report = core.Report(target_name, plugin_dir, version, results)
    except Exception as exc:  # error del propio doctor, no de la instalación
        print(f"[aecb-doctor] Error interno: {exc}", file=sys.stderr)
        return core.EXIT_INTERNAL
    return core.finish(report, parsed)


_ERR_UNCLOSED_QUOTES = "comillas sin cerrar en 'paths:'"
_ERR_EMPTY_PATH_ITEM = "elemento vacío en 'paths:'"
_ERR_YAML_MALFORMED = "frontmatter YAML malformado"
_ERR_TAB_INDENT = "indentación con tabulador en frontmatter YAML"


def _strip_yaml_quotes(raw: str) -> Optional[str]:
    val = raw.strip()
    if not val:
        return ""
    if val[0] in ("'", '"'):
        if len(val) < 2 or val[-1] != val[0]:
            return None
        return val[1:-1].strip()
    clean = val.split("#", 1)[0].strip()
    if "'" in clean or '"' in clean:
        return None
    return "" if clean.lower() in ("null", "~") else clean


def _split_yaml_inline_items(inner: str) -> Optional[List[str]]:
    items: List[str] = []
    buf: List[str] = []
    quote: Optional[str] = None
    braces = 0
    for ch in inner:
        if quote:
            if ch == quote:
                quote = None
            buf.append(ch)
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch == "{":
            braces += 1
        elif ch == "}":
            braces -= 1
        elif ch == "," and braces == 0:
            items.append("".join(buf))
            buf.clear()
            continue
        buf.append(ch)
    if quote is not None or braces != 0:
        return None
    items.append("".join(buf))
    return items


def _parse_inline_paths(raw: str) -> Tuple[Optional[List[str]], Optional[str]]:
    trimmed = raw.strip()
    if not trimmed.startswith("["):
        return None, "'paths:' debe ser una lista YAML de globs"
    if not trimmed.endswith("]"):
        return None, "lista inline 'paths:' sin cierre ']'"
    inner = trimmed[1:-1].strip()
    if not inner:
        return [], None
    tokens = _split_yaml_inline_items(inner)
    if tokens is None:
        return None, _ERR_YAML_MALFORMED
    parsed: List[str] = []
    for tok in tokens:
        cleaned = _strip_yaml_quotes(tok)
        if cleaned is None:
            return None, _ERR_UNCLOSED_QUOTES
        if not cleaned:
            return None, _ERR_EMPTY_PATH_ITEM
        parsed.append(cleaned)
    return parsed, None


def _parse_block_paths(lines: Sequence[str], start_idx: int) -> Tuple[Optional[List[str]], Optional[str]]:
    items: List[str] = []
    for raw_line in lines[start_idx + 1:]:
        line = raw_line.rstrip("\r")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith("\t"):
            return None, _ERR_TAB_INDENT
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.strip()
        if indent == 0 and not stripped.startswith("-"):
            break
        if not stripped.startswith("-"):
            return None, f"línea inválida en lista 'paths:': '{stripped[:40]}'"
        after = stripped[1:]
        if after and not after[0].isspace():
            return None, f"falta espacio tras '-' en 'paths:': '{stripped[:40]}'"
        cleaned = _strip_yaml_quotes(after)
        if cleaned is None:
            return None, _ERR_UNCLOSED_QUOTES
        if not cleaned:
            return None, _ERR_EMPTY_PATH_ITEM
        items.append(cleaned)
    return items, None


def _strip_inline_comment(raw: str) -> str:
    quote: Optional[str] = None
    for idx, ch in enumerate(raw):
        if quote:
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
        elif ch == "#" and (idx == 0 or raw[idx - 1].isspace()):
            return raw[:idx].strip()
    return raw.strip()


def _validate_frontmatter_syntax(lines: Sequence[str]) -> Optional[str]:
    for raw_line in lines:
        line = raw_line.rstrip("\r")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith("\t"):
            return _ERR_TAB_INDENT
        if line[0] not in (" ", "-") and ":" not in line:
            return _ERR_YAML_MALFORMED
    return None


def _validate_scoped_rule_file(path: Path, rel: str) -> List[str]:
    text = core.read_text(path)
    if not text.strip():
        return [f"'{rel}': el fichero de regla está vacío."]
    first = text.splitlines()[0].strip()
    if first != "---":
        return []
    match = core.FRONTMATTER_REGEX.match(text)
    if not match:
        return [f"'{rel}': frontmatter YAML sin cierre '---'."]
    lines = match.group(1).splitlines()
    syntax_err = _validate_frontmatter_syntax(lines)
    if syntax_err:
        return [f"'{rel}': {syntax_err}."]
    paths_idx = next((i for i, ln in enumerate(lines) if re.match(r"^paths\s*:", ln)), None)
    if paths_idx is None:
        if any(re.match(r"^\s+paths\s*:", ln) for ln in lines):
            return [f"'{rel}': clave 'paths:' debe ir en el nivel raíz del frontmatter."]
        return []
    after_colon = _strip_inline_comment(lines[paths_idx].split(":", 1)[1])
    items, err = _parse_inline_paths(after_colon) if after_colon else _parse_block_paths(lines, paths_idx)
    if err:
        return [f"'{rel}': {err}."]
    if not items:
        return [f"'{rel}': 'paths:' debe contener una lista no vacía de globs."]
    return []


def validate_scoped_rules(rules_dir: Path) -> List[str]:
    """Valida reglas Markdown en ``rules_dir`` que declaran frontmatter ``paths:``."""
    if not rules_dir.is_dir():
        return []
    problems: List[str] = []
    for rule_file in sorted(rules_dir.rglob("*.md")):
        rel = rule_file.relative_to(rules_dir).as_posix()
        problems.extend(_validate_scoped_rule_file(rule_file, rel))
    return problems

