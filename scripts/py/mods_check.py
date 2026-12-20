#!/usr/bin/env python3
"""Gobernanza estática, validación y verificación de mods TypeScript (RF-10).

Solo stdlib. Se espeja en aecb-cc/scripts/py/ mediante sync_harness.py.
Si no están instalados ``node``/``tsc`` o ``claude`` (>= v2.1.287), informa
SKIP limpio (exit 0) en lugar de fallar.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

UTF8 = "utf-8"
SEV_HIGH = "HIGH"
SEV_MEDIUM = "MEDIUM"
MODS_PACK_REL = Path("aecb-cc") / "packs" / "mods"
MIN_CLAUDE_VERSION: Tuple[int, int, int] = (2, 1, 287)
SEC_DEFAULT_PLUGIN = "cc-plugin-sec-default"
KEY_ALLOW_MANAGED_MODS = "allowManagedModsOnly"
KEY_ALLOW_MANAGED_HOOKS = "allowManagedHooksOnly"
KEY_DISABLE_SIDELOAD = "disableSideloadFlags"
KEY_DISABLE_CMD_PLUGIN_SRCS = "disableCommandPluginSources"
KEY_PLUGIN_REDIRECTS = "pluginRedirects"
KEY_PREPEND_PLUGINS = "prependPlugins"
KEY_ALLOW_MANAGED_PERM_RULES = "allowManagedPermissionRulesOnly"
KEY_MANAGED_MCP_SERVERS = "managedMcpServers"
DECLARATIVE_SECURITY_KEYS: Tuple[str, ...] = (
    KEY_ALLOW_MANAGED_PERM_RULES,
    KEY_MANAGED_MCP_SERVERS,
)
TYPE_BOOL = "bool"
TYPE_DICT = "dict"
TYPE_LIST = "list"
ADMIN_POLICY_SCHEMA: Tuple[Tuple[str, str], ...] = (
    (KEY_ALLOW_MANAGED_MODS, TYPE_BOOL),
    (KEY_ALLOW_MANAGED_HOOKS, TYPE_BOOL),
    (KEY_DISABLE_SIDELOAD, TYPE_BOOL),
    (KEY_DISABLE_CMD_PLUGIN_SRCS, TYPE_BOOL),
    (KEY_PLUGIN_REDIRECTS, TYPE_DICT),
    (KEY_PREPEND_PLUGINS, TYPE_LIST),
)
ADMIN_POLICY_KEYS: Tuple[str, ...] = tuple(k for k, _ in ADMIN_POLICY_SCHEMA)
_FILE_SETTINGS = "settings.json"
_K_FINDINGS = "findings"
_K_PLUGINS = "plugins"
_K_MISSING = "missing_keys"
_K_WARNINGS = "warnings"
_K_INFOS = "infos"

_SKIP_DIRS = frozenset({".git", "node_modules", ".pytest_cache", "__pycache__", ".venv"})
_BLOCKING_EVENTS = frozenset({"tool.call", "tool.check", "prompt.submit"})

_VERSION_RE = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")
_ON_CALL_RE = re.compile(r"\bon\s*\(\s*([^,\n)]+)", re.MULTILINE)
_DYNAMIC_IMPORT_RE = re.compile(r"\bimport\s*\(")
_SHADOW_ON_RE = re.compile(r"\b(?:const|let|var|function)\s+on\b")
_SECRET_ENV_RE = re.compile(
    r"\bprocess\.env(?:\.\w+|\[\s*['\"][^'\"]+['\"]\s*\])",
    re.IGNORECASE,
)
_SECRET_NAME_RE = re.compile(r"(?:TOKEN|SECRET|API_?KEY|PASSWORD|PASSWD|CREDENTIAL|AUTH)", re.IGNORECASE)
_NODE_EFFECT_IMPORT_RE = re.compile(
    r"\bfrom\s+['\"](?:node:)?(?:fs|fs/promises|child_process|net|http|https|dgram)['\"]"
    r"|\brequire\s*\(\s*['\"](?:node:)?(?:fs|fs/promises|child_process|net|http|https|dgram)['\"]\s*\)"
)
_STRING_LIT_RE = re.compile(r"""^(['"])([^'"]+)\1$""")
_DENY_RE = re.compile(r"\bdeny\s*:")


@dataclass(frozen=True)
class ModFinding:
    check: str
    severity: str
    path: str
    message: str


def _has_fail_closed_catch(snippet: str) -> bool:
    return ".catch(" in snippet and bool(_DENY_RE.search(snippet))


def _check_on_calls(text: str, rel: str) -> List[ModFinding]:
    findings: List[ModFinding] = []
    for match in _ON_CALL_RE.finditer(text):
        raw_arg = match.group(1).strip()
        lit = _STRING_LIT_RE.match(raw_arg)
        if not lit:
            findings.append(ModFinding(
                "mod_dynamic_event", SEV_HIGH, rel,
                f"Evento en on(...) no es literal de cadena: {raw_arg[:60]}.",
            ))
            continue
        event_name = lit.group(2)
        if event_name not in _BLOCKING_EVENTS:
            continue
        tail = text[match.start():match.start() + 1800]
        next_on = tail.find("\non(", 4)
        block = tail[:next_on] if next_on > 0 else tail
        if not _has_fail_closed_catch(block):
            findings.append(ModFinding(
                "mod_missing_fail_closed_catch", SEV_HIGH, rel,
                f"Hook bloqueante '{event_name}' sin .catch(...) fail-closed devolviendo {{ deny: ... }}.",
            ))
    return findings


def audit_mod_source(path: Path, rel: str) -> List[ModFinding]:
    """Audita estáticamente un módulo TypeScript/JavaScript de mods."""
    try:
        text = path.read_text(encoding=UTF8, errors="replace")
    except OSError as exc:
        return [ModFinding("mod_unreadable", SEV_HIGH, rel, f"No se pudo leer: {exc}")]

    findings: List[ModFinding] = []
    if _DYNAMIC_IMPORT_RE.search(text):
        findings.append(ModFinding(
            "mod_dynamic_import", SEV_HIGH, rel,
            "Uso prohibido de import() dinámico en un mod.",
        ))
    if _SHADOW_ON_RE.search(text):
        findings.append(ModFinding(
            "mod_shadowed_on", SEV_HIGH, rel,
            "Se sombrea el identificador reservado 'on' en el mod.",
        ))
    if _NODE_EFFECT_IMPORT_RE.search(text):
        findings.append(ModFinding(
            "mod_direct_effect_import", SEV_HIGH, rel,
            "Import directo de módulo de efectos de Node; usar exclusivamente la API '$'.",
        ))
    for match in _SECRET_ENV_RE.finditer(text):
        expr = match.group(0)
        if _SECRET_NAME_RE.search(expr):
            findings.append(ModFinding(
                "mod_secret_env_read", SEV_HIGH, rel,
                f"Lectura de variable de entorno sensible prohibida: {expr}.",
            ))
    findings.extend(_check_on_calls(text, rel))
    return findings


def discover_mod_files(repo_root: Path) -> List[Path]:
    """Localiza todos los hooks/register.{ts,js} dentro del repositorio."""
    root = Path(repo_root).resolve()
    found: List[Path] = []
    for ext in ("ts", "js"):
        for candidate in sorted(root.rglob(f"register.{ext}")):
            if candidate.parent.name != "hooks":
                continue
            if any(part in _SKIP_DIRS for part in candidate.relative_to(root).parts):
                continue
            found.append(candidate)
    return found


def audit_mods(repo_root: Path) -> List[ModFinding]:
    """Audita todos los mods descubiertos en ``repo_root``."""
    root = Path(repo_root).resolve()
    findings: List[ModFinding] = []
    for mod_file in discover_mod_files(root):
        rel = mod_file.relative_to(root).as_posix()
        findings.extend(audit_mod_source(mod_file, rel))
    return findings


def _parse_version(raw: str) -> Optional[Tuple[int, int, int]]:
    match = _VERSION_RE.search(raw or "")
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def _probe_claude_version(claude_bin: str) -> Optional[Tuple[int, int, int]]:
    try:
        proc = subprocess.run(  # noqa: S603
            [claude_bin, "--version"],
            capture_output=True, text=True, timeout=5, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return _parse_version(f"{proc.stdout}\n{proc.stderr}")


def detect_tools() -> Dict[str, Any]:
    """Detecta ``claude`` (>= v2.1.287), ``node`` y ``tsc`` sin fallar."""
    claude_bin = shutil.which("claude")
    claude_ver = _probe_claude_version(claude_bin) if claude_bin else None
    claude_ok = bool(claude_bin and claude_ver and claude_ver >= MIN_CLAUDE_VERSION)
    return {
        "claude": claude_bin,
        "claude_version": ".".join(map(str, claude_ver)) if claude_ver else None,
        "claude_supported": claude_ok,
        "node": shutil.which("node"),
        "tsc": shutil.which("tsc"),
    }


def _run_tool(argv: Sequence[str], cwd: Path) -> Tuple[bool, str]:
    try:
        proc = subprocess.run(  # noqa: S603
            list(argv), cwd=str(cwd), capture_output=True, text=True, timeout=60, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    output = (proc.stdout + proc.stderr).strip()
    return proc.returncode == 0, output


def _read_json(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding=UTF8))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _check_admin_value(label: str, key: str, expected_type: str, val: Any) -> Optional[str]:
    if expected_type == TYPE_BOOL and not isinstance(val, bool):
        return f"{label}: '{key}' debería ser bool."
    if expected_type == TYPE_DICT:
        if not isinstance(val, dict):
            return f"{label}: '{key}' debería ser dict."
        if not all(isinstance(k, str) and isinstance(v, str) for k, v in val.items()):
            return f"{label}: '{key}' debe mapear cadenas a cadenas."
    if expected_type == TYPE_LIST:
        if not isinstance(val, list):
            return f"{label}: '{key}' debería ser list."
        if not all(isinstance(item, (str, dict)) for item in val):
            return f"{label}: '{key}' debe contener cadenas o diccionarios."
    return None


def validate_admin_settings(data: Dict[str, Any], label: str = _FILE_SETTINGS) -> Tuple[List[str], List[str]]:
    """Valida tipos de las 6 claves admin de Claude Code; devuelve (warnings, missing_keys)."""
    warnings: List[str] = []
    missing: List[str] = []
    for key, expected_type in ADMIN_POLICY_SCHEMA:
        if key not in data:
            missing.append(key)
            continue
        warn = _check_admin_value(label, key, expected_type, data[key])
        if warn:
            warnings.append(warn)
    return warnings, missing


def _check_managed_mcp_value(label: str, val: Any) -> Optional[str]:
    if isinstance(val, dict):
        valid_dict = all(isinstance(k, str) and bool(k.strip()) and isinstance(v, dict) for k, v in val.items())
        return None if valid_dict else f"{label}: '{KEY_MANAGED_MCP_SERVERS}' debe mapear nombres no vacíos a dicts."
    if isinstance(val, list):
        valid_list = all((isinstance(item, str) and bool(item.strip())) or isinstance(item, dict) for item in val)
        return None if valid_list else f"{label}: '{KEY_MANAGED_MCP_SERVERS}' debe contener nombres o diccionarios."
    return f"{label}: '{KEY_MANAGED_MCP_SERVERS}' debería ser dict o list."


def validate_declarative_security_settings(
    data: Dict[str, Any],
    label: str = _FILE_SETTINGS,
) -> Tuple[List[str], List[str]]:
    """Valida allowManagedPermissionRulesOnly y managedMcpServers (DOC-18)."""
    warnings: List[str] = []
    missing: List[str] = []
    if KEY_ALLOW_MANAGED_PERM_RULES not in data:
        missing.append(KEY_ALLOW_MANAGED_PERM_RULES)
    elif not isinstance(data[KEY_ALLOW_MANAGED_PERM_RULES], bool):
        warnings.append(f"{label}: '{KEY_ALLOW_MANAGED_PERM_RULES}' debería ser bool.")
    if KEY_MANAGED_MCP_SERVERS not in data:
        missing.append(KEY_MANAGED_MCP_SERVERS)
    else:
        mcp_warn = _check_managed_mcp_value(label, data[KEY_MANAGED_MCP_SERVERS])
        if mcp_warn:
            warnings.append(mcp_warn)
    return warnings, missing


def _audit_settings_file(
    data: Dict[str, Any],
    scope_label: str,
    file_label: str,
) -> Tuple[List[str], List[str]]:
    warnings, missing = validate_admin_settings(data, file_label)
    infos: List[str] = []
    if missing:
        infos.append(f"Recomendación admin ({scope_label}): considera definir " + ", ".join(missing) + ".")
    sec_warns, sec_missing = validate_declarative_security_settings(data, file_label)
    warnings.extend(sec_warns)
    if sec_missing:
        infos.append(f"Recomendación seguridad declarativa ({scope_label}): considera definir " + ", ".join(sec_missing) + ".")
    return warnings, infos


def doctor_mods_notes(
    claude_home: Optional[Path],
    project_settings: Optional[Path] = None,
) -> Tuple[List[str], List[str]]:
    """Comprueba gobernanza admin (6 claves) y seguridad declarativa en settings.json (DOC-18)."""
    if claude_home is None and project_settings is None:
        return [], []
    warnings: List[str] = []
    infos: List[str] = []
    plugins: Dict[str, Any] = {}
    settings: Dict[str, Any] = {}

    if claude_home is not None:
        home_path = Path(claude_home)
        settings_path = home_path / _FILE_SETTINGS
        settings = _read_json(settings_path)
        installed = _read_json(home_path / _K_PLUGINS / "installed_plugins.json")
        raw_plugins = installed.get(_K_PLUGINS)
        plugins = raw_plugins if isinstance(raw_plugins, dict) else {}
        if settings_path.is_file():
            w, info = _audit_settings_file(settings, "usuario", f"usuario/{_FILE_SETTINGS}")
            warnings.extend(w)
            infos.extend(info)

    if project_settings is not None and Path(project_settings).is_file():
        proj_data = _read_json(Path(project_settings))
        w, info = _audit_settings_file(proj_data, "proyecto", f"proyecto/{_FILE_SETTINGS}")
        warnings.extend(w)
        infos.extend(info)

    has_mods_plugin = any("mods" in str(name).lower() for name in plugins)
    has_sec_default = any(SEC_DEFAULT_PLUGIN in str(name).lower() for name in plugins)
    allow_managed = settings.get(KEY_ALLOW_MANAGED_MODS) is True
    if has_mods_plugin and not allow_managed:
        warnings.append(
            f"Mods instalados sin '{KEY_ALLOW_MANAGED_MODS}': considera activar esta política en entornos gestionados."
        )
    if has_mods_plugin and not has_sec_default:
        infos.append(f"Recomendado instalar '{SEC_DEFAULT_PLUGIN}' al habilitar mods TypeScript.")
    return warnings, infos


def run_admin_policy_check(settings_path: Path) -> Dict[str, Any]:
    """Audita un fichero settings.json contra las 6 claves admin y controles declarativos."""
    target = Path(settings_path)
    if not target.is_file():
        return {
            "status": "SKIP",
            "reason": f"Fichero de configuración no encontrado ({target}).",
            _K_WARNINGS: [],
            _K_INFOS: [],
            _K_MISSING: list(ADMIN_POLICY_KEYS),
        }
    data = _read_json(target)
    warnings, missing = validate_admin_settings(data, target.name)
    sec_warnings, sec_missing = validate_declarative_security_settings(data, target.name)
    warnings.extend(sec_warnings)
    infos = [f"Recomendación admin: considera definir {', '.join(missing)}."] if missing else []
    if sec_missing:
        infos.append(f"Recomendación seguridad declarativa: considera definir {', '.join(sec_missing)}.")
    status = "FAIL" if warnings else "OK"
    reason = f"{len(warnings)} error(es) de tipo en claves admin." if warnings else "Claves admin válidas."
    return {
        "status": status,
        "reason": reason,
        _K_WARNINGS: warnings,
        _K_INFOS: infos,
        _K_MISSING: missing,
    }


def _claude_plugin_steps(claude_bin: str, target: Path, root: Path) -> List[Dict[str, Any]]:
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import ci_local  # noqa: PLC0415

    steps: List[Dict[str, Any]] = []
    supported, use_strict = ci_local.probe_claude_plugin_validate(claude_bin, root)
    if supported:
        argv = [claude_bin, "plugin", "validate", str(target)]
        step_name = "claude plugin validate --strict" if use_strict else "claude plugin validate"
        if use_strict:
            argv.append("--strict")
        ok, out = _run_tool(argv, root)
        steps.append({"step": step_name, "ok": ok, "output": out[:400]})
    ok, out = _run_tool([claude_bin, "plugin", "test", str(target)], root)
    steps.append({"step": "claude plugin test", "ok": ok, "output": out[:400]})
    return steps


def run_mods_checks(repo_root: Path, pack_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Ejecuta auditoría estática y, si hay herramientas, validación/tests TS."""
    root = Path(repo_root).resolve()
    target = (pack_dir or root / MODS_PACK_REL).resolve()
    findings = audit_mods(root)
    if findings:
        return {
            "status": "FAIL",
            "reason": f"{len(findings)} hallazgo(s) estático(s) de seguridad en mods.",
            _K_FINDINGS: [asdict(f) for f in findings],
            "steps": [],
        }

    tools = detect_tools()
    steps: List[Dict[str, Any]] = []
    if not target.is_dir():
        return {"status": "SKIP", "reason": f"Paquete de mods no encontrado ({target}).", _K_FINDINGS: [], "steps": []}

    if tools["claude_supported"]:
        steps.extend(_claude_plugin_steps(str(tools["claude"]), target, root))
    if tools["tsc"] and (target / "tsconfig.json").is_file():
        ok, out = _run_tool([str(tools["tsc"]), "--noEmit", "-p", str(target / "tsconfig.json")], root)
        steps.append({"step": "tsc --noEmit", "ok": ok, "output": out[:400]})

    if not steps:
        reason = (
            "Herramientas opcionales ausentes (requiere claude >= v2.1.287 y/o tsc); "
            "auditoría estática OK."
        )
        return {"status": "SKIP", "reason": reason, _K_FINDINGS: [], "steps": [], "tools": tools}

    failed = [s for s in steps if not s["ok"]]
    return {
        "status": "FAIL" if failed else "OK",
        "reason": f"Falló: {', '.join(s['step'] for s in failed)}" if failed else "Mods validados.",
        _K_FINDINGS: [],
        "steps": steps,
        "tools": tools,
    }


def _emit_result(result: Dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    print(f"[mods] {result['status']}: {result['reason']}")
    for item in result.get(_K_FINDINGS, ()):
        print(f"- [{item['severity']}] ({item['check']}) {item['path']} - {item['message']}")
    for warn in result.get(_K_WARNINGS, ()):
        print(f"- [WARN] {warn}")
    for info in result.get(_K_INFOS, ()):
        print(f"- [INFO] {info}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Gobernanza admin (6 claves) y auditoría estática de mods.")
    parser.add_argument("--repo", default=".", help="Raíz del repositorio.")
    parser.add_argument("--settings", default="", help="Ruta a settings.json para validar las 6 claves admin.")
    parser.add_argument("--claude-home", default="", help="Directorio ~/.claude para comprobar notas DOC-18.")
    parser.add_argument("--check", action="store_true", help="Devuelve 1 ante fallos.")
    parser.add_argument("--json", action="store_true", help="Emite salida JSON.")
    args = parser.parse_args(argv)

    if args.settings:
        result = run_admin_policy_check(Path(args.settings))
    elif args.claude_home:
        warnings, infos = doctor_mods_notes(Path(args.claude_home))
        result = {
            "status": "FAIL" if warnings else "OK",
            "reason": f"{len(warnings)} aviso(s) admin." if warnings else "Gobernanza admin OK.",
            _K_WARNINGS: warnings,
            _K_INFOS: infos,
        }
    else:
        result = run_mods_checks(Path(args.repo))

    _emit_result(result, args.json)
    return 1 if result["status"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
