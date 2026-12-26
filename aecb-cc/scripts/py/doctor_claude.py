#!/usr/bin/env python3
"""
/aecb-doctor: diagnóstico de la instalación de aecb-cc en Claude Code (doctor_claude.py).

Revisa el plugin aecb-cc instalado en Claude Code (marketplace, plugin
habilitado, copia en caché, hooks y comandos), el repo aecb de origen y el
proyecto actual con el catálogo común DOC-01..DOC-21 de doctor_core.py, el
mismo que usa /aecb-doctor en Antigravity (paridad 1:1).

Fuente propia de claude (no es un espejo). doctor_core.py, install_manifest.py
e instinct_manager.py sí son espejos generados por sync_harness.py.

Solo lectura por defecto. Con --fix propone arreglos seguros y los aplica tras
confirmarlos (--yes para no preguntar).

Uso:
  python "${CLAUDE_PLUGIN_ROOT}/scripts/py/doctor_claude.py"
  python "${CLAUDE_PLUGIN_ROOT}/scripts/py/doctor_claude.py" --json
  python "${CLAUDE_PLUGIN_ROOT}/scripts/py/doctor_claude.py" --fix
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Dict, List, Optional, Sequence, Tuple

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import doctor_checks as checks  # noqa: E402
import doctor_core as core  # noqa: E402
from install_manifest import InstallManifest, drift_problems, read_manifest  # noqa: E402

TARGET_NAME = "aecb-cc (Claude Code)"
PLUGIN_NAME = "aecb-cc"
MARKETPLACE_NAME = "aecb"
PLUGIN_KEY = f"{PLUGIN_NAME}@{MARKETPLACE_NAME}"
RUNTIME_BINARY = "claude"
DIR_PLUGIN_META = ".claude-plugin"
DIR_PLUGINS = "plugins"
KEY_VERSION = "version"
KEY_TOOL_INPUT = "tool_input"
DIR_SCRIPTS = "scripts"
DIR_SKILLS = "skills"
DIR_AGENTS = "agents"
DIR_COMMANDS = "commands"
DIR_TEMPLATE = "project-template"
FILE_PLUGIN_JSON = "plugin.json"
FILE_MARKETPLACE_JSON = "marketplace.json"
FILE_RULES = "rules/AGENTS.md"
FILE_HOOKS = "hooks/hooks.json"
FILE_KNOWN_MARKETPLACES = "known_marketplaces.json"
FILE_INSTALLED_PLUGINS = "installed_plugins.json"
FILE_SETTINGS = "settings.json"
DOCTOR_COMMAND = "aecb-doctor.md"
ENV_CLAUDE_CONFIG_DIR = "CLAUDE_CONFIG_DIR"
MIN_PYTHON = (3, 12, 0)
SAFETY_PROBE_DENY = "rm -rf / "
SAFETY_PROBE_ALLOW = "ls"
LEGACY_MARKERS = ("everything-claude-code", "ecc")
PLUGIN_ROOT_REF = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT\}/([A-Za-z0-9_./-]+)")
PROJECT_TEMPLATE_FILES = ("CLAUDE.md", ".claude/rules/aecb-guardrails.md")

MSG_NO_PLUGIN = "No se encontró una copia instalada de claude que revisar."
MSG_NO_REPO = "Sin repo aecb de origen (usa --repo-root o reinstala para crear el manifiesto)."
MSG_UNKNOWN_STATE = "No se pudo leer el estado de plugins de Claude Code"


@dataclass(frozen=True)
class EccContext:
    home: Path
    claude_home: Path
    install_path: Optional[Path]
    repo_root: Optional[Path]
    project_dir: Path
    manifest: Optional[InstallManifest]
    installed_entry: Dict[str, object] = field(default_factory=dict)

    @property
    def installed(self) -> bool:
        return self.install_path is not None and self.install_path.is_dir()

    @property
    def plugins_dir(self) -> Path:
        return self.claude_home / DIR_PLUGINS

    @property
    def repo_plugin(self) -> Optional[Path]:
        return self.repo_root / PLUGIN_NAME if self.repo_root else None


# --------------------------------------------------------------------------- #
# Estado de plugins de Claude Code (formato interno: lectura tolerante)
# --------------------------------------------------------------------------- #
def default_claude_home(home: Path) -> Path:
    env_val = os.environ.get(ENV_CLAUDE_CONFIG_DIR, "").strip()
    return Path(env_val).expanduser() if env_val else home / ".claude"


def plugin_entries(installed_data: Optional[Dict[str, object]]) -> Dict[str, List[Dict[str, object]]]:
    """Normaliza installed_plugins.json (v1: {clave: {...}}, v2: {clave: [{...}]}) a {clave: [entradas]}."""
    plugins = (installed_data or {}).get(DIR_PLUGINS, {})
    normalized: Dict[str, List[Dict[str, object]]] = {}
    if not isinstance(plugins, dict):
        return normalized
    for key, value in plugins.items():
        entries = value if isinstance(value, list) else [value]
        normalized[str(key)] = [e for e in entries if isinstance(e, dict)]
    return normalized


def looks_like_plugin(path: Path) -> bool:
    data = core.load_json_dict(path / DIR_PLUGIN_META / FILE_PLUGIN_JSON) or {}
    return data.get("name") == PLUGIN_NAME


def find_install_path(claude_home: Path, entries: List[Dict[str, object]]) -> Optional[Path]:
    """installPath de installed_plugins.json, después la caché, después la carpeta de este script."""
    for entry in entries:
        raw = str(entry.get("installPath", "")).strip()
        if raw and Path(raw).expanduser().is_dir():
            return Path(raw).expanduser()
    cache = claude_home / DIR_PLUGINS / "cache" / MARKETPLACE_NAME / PLUGIN_NAME
    if cache.is_dir():
        versions = sorted((p for p in cache.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime)
        if versions:
            return versions[-1]
        if looks_like_plugin(cache):
            return cache
    own_root = Path(_SCRIPT_DIR).parent.parent
    return own_root if looks_like_plugin(own_root) else None


def resolve_repo_root(explicit: Optional[Path], manifest: Optional[InstallManifest], project_dir: Path) -> Optional[Path]:
    return checks.resolve_repo_root(explicit, manifest, project_dir, Path(_SCRIPT_DIR))


def build_context(args) -> EccContext:
    home = (args.home or Path.home()).expanduser()
    claude_home = (args.claude_home or default_claude_home(home)).expanduser()
    entries = plugin_entries(core.load_json_dict(claude_home / DIR_PLUGINS / FILE_INSTALLED_PLUGINS)).get(PLUGIN_KEY, [])
    install_path = (args.plugin_dir.expanduser() if args.plugin_dir else find_install_path(claude_home, entries))
    manifest = read_manifest(install_path) if install_path else None
    project_dir = (args.project or Path.cwd()).expanduser()
    repo_root = resolve_repo_root(args.repo_root, manifest, project_dir)
    return EccContext(home, claude_home, install_path, repo_root, project_dir, manifest, entries[0] if entries else {})


def manifest_version(plugin_root: Optional[Path]) -> str:
    if plugin_root is None:
        return ""
    data = core.load_json_dict(plugin_root / DIR_PLUGIN_META / FILE_PLUGIN_JSON) or {}
    return str(data.get(KEY_VERSION, ""))


def _run_all(commands: Sequence[Sequence[str]]) -> None:
    for argv in commands:
        proc = subprocess.run(list(argv), capture_output=True, text=True, timeout=300, check=False)
        if proc.returncode != 0:
            raise OSError((proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()[:300])


def reinstall_fix(ctx: EccContext) -> Optional[core.FixAction]:
    """Refresca el marketplace local y (re)instala claude desde el repo."""
    claude = core.which(RUNTIME_BINARY)
    if claude is None or ctx.repo_plugin is None:
        return None
    known = core.load_json_dict(ctx.plugins_dir / FILE_KNOWN_MARKETPLACES) or {}
    marketplace_cmd = (
        [claude, "plugin", "marketplace", "update", MARKETPLACE_NAME]
        if MARKETPLACE_NAME in known
        else [claude, "plugin", "marketplace", "add", str(ctx.repo_plugin)]
    )
    install_cmd = [claude, "plugin", "install", PLUGIN_KEY]
    shown = f"{' '.join(marketplace_cmd[1:])} && {' '.join(install_cmd[1:])}"
    return core.FixAction(f"Reinstalar claude en Claude Code (claude {shown})", func=lambda: _run_all((marketplace_cmd, install_cmd)))


def sync_fix(ctx: EccContext) -> Optional[core.FixAction]:
    if ctx.repo_root is None:
        return None
    script = ctx.repo_root / DIR_SCRIPTS / "py" / "sync_harness.py"
    return core.FixAction("Regenerar el espejo de claude desde el repo", (sys.executable, str(script), "--repo-root", str(ctx.repo_root)))


# --------------------------------------------------------------------------- #
# DOC-01 .. DOC-04
# --------------------------------------------------------------------------- #
def check_runtime(ctx: EccContext) -> core.CheckResult:
    found = core.which(RUNTIME_BINARY)
    if not found:
        return core.result("DOC-01", core.STATUS_FAIL, "El CLI 'claude' no está en el PATH.")
    code, out, err = core.run_capture([found, "--version"], timeout_s=4.0)
    version = core.parse_version(out or err) if code == 0 else None
    label = ".".join(map(str, version)) if version else "versión desconocida"
    return core.result("DOC-01", core.STATUS_PASS, f"Claude Code {label} ({found})")


def check_plugin_installed(ctx: EccContext) -> core.CheckResult:
    known = core.load_json_dict(ctx.plugins_dir / FILE_KNOWN_MARKETPLACES)
    installed = core.load_json_dict(ctx.plugins_dir / FILE_INSTALLED_PLUGINS)
    if known is None and installed is None:
        if ctx.installed:
            return core.result("DOC-02", core.STATUS_WARN, f"{MSG_UNKNOWN_STATE}; hay una copia en {ctx.install_path}.")
        return core.result("DOC-02", core.STATUS_FAIL, f"{MSG_UNKNOWN_STATE} ni hay copia instalada.", fix=reinstall_fix(ctx))
    problems: List[str] = []
    if MARKETPLACE_NAME not in (known or {}):
        problems.append(f"Marketplace '{MARKETPLACE_NAME}' no registrado.")
    if PLUGIN_KEY not in plugin_entries(installed):
        problems.append(f"Plugin '{PLUGIN_KEY}' no instalado.")
    settings = core.load_json_dict(ctx.claude_home / FILE_SETTINGS) or {}
    enabled = settings.get("enabledPlugins", {})
    if isinstance(enabled, dict) and enabled.get(PLUGIN_KEY) is False:
        problems.append(f"Plugin '{PLUGIN_KEY}' deshabilitado en settings.json (claude plugin enable {PLUGIN_KEY}).")
    if problems:
        return core.result("DOC-02", core.STATUS_FAIL, problems[0], *problems[1:], fix=reinstall_fix(ctx))
    return core.result("DOC-02", core.STATUS_PASS, f"'{PLUGIN_KEY}' instalado y habilitado ({ctx.install_path}).")


def check_manifests(ctx: EccContext) -> core.CheckResult:
    if not ctx.installed:
        return core.result("DOC-03", core.STATUS_SKIP, MSG_NO_PLUGIN)
    meta = ctx.install_path / DIR_PLUGIN_META
    plugin = core.load_json_dict(meta / FILE_PLUGIN_JSON)
    if plugin is None or plugin.get("name") != PLUGIN_NAME:
        return core.result("DOC-03", core.STATUS_FAIL, f"'{FILE_PLUGIN_JSON}' falta, es inválido o no se llama '{PLUGIN_NAME}'.", fix=reinstall_fix(ctx))
    market_file = meta / FILE_MARKETPLACE_JSON
    if not market_file.is_file() and ctx.repo_plugin:
        market_file = ctx.repo_plugin / DIR_PLUGIN_META / FILE_MARKETPLACE_JSON
    market = core.load_json_dict(market_file)
    if market is None:
        return core.result("DOC-03", core.STATUS_WARN, f"No se pudo leer '{FILE_MARKETPLACE_JSON}'.")
    published = {str(p.get("name")): str(p.get(KEY_VERSION, "")) for p in market.get(DIR_PLUGINS, []) if isinstance(p, dict)}
    if PLUGIN_NAME not in published:
        return core.result("DOC-03", core.STATUS_FAIL, f"'{FILE_MARKETPLACE_JSON}' no publica '{PLUGIN_NAME}'.")
    if published[PLUGIN_NAME] and published[PLUGIN_NAME] != plugin.get(KEY_VERSION):
        return core.result("DOC-03", core.STATUS_WARN, f"marketplace.json dice {published[PLUGIN_NAME]} y plugin.json {plugin.get('version')}.")
    return core.result("DOC-03", core.STATUS_PASS, "plugin.json y marketplace.json válidos y coherentes.")


def check_version(ctx: EccContext) -> core.CheckResult:
    if not ctx.installed:
        return core.result("DOC-04", core.STATUS_SKIP, MSG_NO_PLUGIN)
    problems: List[str] = []
    if ctx.manifest is None:
        problems.append(f"Falta {core.MANIFEST_FILE} en la copia instalada (instala con python install.py).")
    elif ctx.install_path is not None:
        problems.extend(drift_problems(ctx.install_path, ctx.manifest, "Reinstala el plugin (python install.py)."))
    current = manifest_version(ctx.install_path)
    repo_version = manifest_version(ctx.repo_plugin)
    if repo_version and current != repo_version:
        problems.append(f"Versión instalada '{current}' distinta de la del repo '{repo_version}'.")
    problems.extend(checks.sibling_version_problems(ctx.repo_root, "claude", repo_version))
    if problems:
        return core.result("DOC-04", core.STATUS_WARN, problems[0], *problems[1:], fix=reinstall_fix(ctx))
    commit = ctx.manifest.commit[:7] if ctx.manifest and ctx.manifest.commit else "?"
    return core.result("DOC-04", core.STATUS_PASS, f"Versión {current}, commit {commit}.")


# --------------------------------------------------------------------------- #
# DOC-05 .. DOC-08
# --------------------------------------------------------------------------- #
def check_rules(ctx: EccContext) -> core.CheckResult:
    if not ctx.installed:
        return core.result("DOC-05", core.STATUS_SKIP, MSG_NO_PLUGIN)
    rules_file = ctx.install_path / FILE_RULES
    problems = core.rules_budget_problems(rules_file)
    if problems:
        return core.result("DOC-05", core.STATUS_FAIL, problems[0], *problems[1:], fix=sync_fix(ctx) or reinstall_fix(ctx))
    repo_rules = ctx.repo_root / FILE_RULES if ctx.repo_root else None
    if repo_rules and repo_rules.is_file() and core.normalized_bytes(repo_rules) != core.normalized_bytes(rules_file):
        return core.result("DOC-05", core.STATUS_WARN, "Las reglas que inyecta SessionStart difieren del repo.", fix=reinstall_fix(ctx))
    size_kb = rules_file.stat().st_size / 1024
    return core.result("DOC-05", core.STATUS_PASS, f"SessionStart inyecta rules/AGENTS.md ({size_kb:.1f} KB) dentro del presupuesto.")


def _count(path: Path, dirs: bool) -> int:
    if not path.is_dir():
        return 0
    return sum(1 for p in path.iterdir() if p.is_dir()) if dirs else sum(1 for p in path.glob("*.md") if p.name != "README.md")


def check_catalog(ctx: EccContext) -> core.CheckResult:
    if not ctx.installed:
        return core.result("DOC-06", core.STATUS_SKIP, MSG_NO_PLUGIN)
    problems = core.frontmatter_problems(ctx.install_path / DIR_SKILLS, ctx.install_path / DIR_AGENTS)
    skills = _count(ctx.install_path / DIR_SKILLS, dirs=True)
    agents = _count(ctx.install_path / DIR_AGENTS, dirs=False)
    if ctx.repo_plugin is not None:
        want_skills = _count(ctx.repo_plugin / DIR_SKILLS, dirs=True)
        want_agents = _count(ctx.repo_plugin / DIR_AGENTS, dirs=False)
        if (skills, agents) != (want_skills, want_agents):
            problems.insert(0, f"El repo tiene {want_skills} skills y {want_agents} agentes.")
    summary = f"{skills} skills y {agents} agentes instalados."
    if problems:
        return core.result("DOC-06", core.STATUS_WARN, summary, *problems[:8], fix=reinstall_fix(ctx))
    return core.result("DOC-06", core.STATUS_PASS, summary)


def check_drift(ctx: EccContext) -> core.CheckResult:
    if not ctx.installed:
        return core.result("DOC-07", core.STATUS_SKIP, MSG_NO_PLUGIN)
    if ctx.repo_plugin is None:
        return core.result("DOC-07", core.STATUS_SKIP, MSG_NO_REPO)
    if ctx.install_path.resolve() == ctx.repo_plugin.resolve():
        return core.result("DOC-07", core.STATUS_PASS, "Claude Code usa directamente claude/ del repo.")
    diff = core.compare_trees(core.list_tree(ctx.repo_plugin), core.list_tree(ctx.install_path))
    if diff.clean:
        return core.result("DOC-07", core.STATUS_PASS, "La copia en caché es idéntica a claude/ del repo.")
    return core.result("DOC-07", core.STATUS_WARN, f"La copia instalada no refleja el repo: {diff.summary()}.", *diff.sample(), fix=reinstall_fix(ctx))


def _command_names(plugin_root: Path) -> List[str]:
    commands_dir = plugin_root / DIR_COMMANDS
    return sorted(p.stem for p in commands_dir.glob("*.md")) if commands_dir.is_dir() else []


def _other_plugin_roots(ctx: EccContext) -> Dict[str, Path]:
    roots: Dict[str, Path] = {}
    installed = plugin_entries(core.load_json_dict(ctx.plugins_dir / FILE_INSTALLED_PLUGINS))
    for key, entries in installed.items():
        if key == PLUGIN_KEY:
            continue
        for entry in entries:
            raw = str(entry.get("installPath", "")).strip()
            if raw and Path(raw).expanduser().is_dir():
                roots[key] = Path(raw).expanduser()
                break
    return roots


def check_entry_points(ctx: EccContext) -> core.CheckResult:
    if not ctx.installed:
        return core.result("DOC-08", core.STATUS_SKIP, MSG_NO_PLUGIN)
    commands_dir = ctx.install_path / DIR_COMMANDS
    problems = [
        f"Comando '/{p.stem}' sin description."
        for p in sorted(commands_dir.glob("*.md")) if not core.frontmatter_value(core.read_text(p), "description")
    ] if commands_dir.is_dir() else ["No hay carpeta commands/."]
    if not (commands_dir / DOCTOR_COMMAND).is_file():
        problems.insert(0, f"Falta el comando /{DOCTOR_COMMAND[:-3]}.")
    own = set(_command_names(ctx.install_path))
    for key, root in _other_plugin_roots(ctx).items():
        clashes = sorted(own & set(_command_names(root)))
        if clashes:
            problems.append(f"Comandos que también define '{key}': {', '.join(clashes[:5])}")
    if problems:
        return core.result("DOC-08", core.STATUS_WARN, f"{len(problems)} avisos en {len(own)} comandos.", *problems[:8], fix=reinstall_fix(ctx))
    return core.result("DOC-08", core.STATUS_PASS, f"{len(own)} comandos slash válidos, sin colisiones.")


# --------------------------------------------------------------------------- #
# DOC-09 .. DOC-11: hooks e intérpretes
# --------------------------------------------------------------------------- #
def check_hook_targets(ctx: EccContext) -> core.CheckResult:
    if not ctx.installed:
        return core.result("DOC-09", core.STATUS_SKIP, MSG_NO_PLUGIN)
    hooks_file = ctx.install_path / FILE_HOOKS
    data = core.load_json_dict(hooks_file)
    if data is None:
        return core.result("DOC-09", core.STATUS_FAIL, f"'{FILE_HOOKS}' falta o no es JSON válido.", fix=reinstall_fix(ctx))
    targets = sorted(set(PLUGIN_ROOT_REF.findall(json.dumps(data))))
    missing = [rel for rel in targets if not (ctx.install_path / rel).is_file()]
    if missing:
        return core.result("DOC-09", core.STATUS_FAIL, f"{len(missing)} hooks apuntan a scripts inexistentes.", *missing, fix=reinstall_fix(ctx))
    return core.result("DOC-09", core.STATUS_PASS, f"{len(targets)} destinos de hooks existen dentro del plugin.")


def hook_python() -> Optional[str]:
    """El Python que usan los hooks: `command -v python || command -v python3`."""
    for name in ("python", "python3"):
        found = core.which(name)
        if found:
            return found
    return None


def check_interpreters(ctx: EccContext) -> core.CheckResult:
    bash = core.posix_shell("bash")  # en Windows, Git Bash; el bash.exe de WSL no vale para los hooks
    first = hook_python()
    notes = [f"bash: {bash or 'no encontrado'}", f"markdownlint {'disponible' if core.which('markdownlint') else 'no instalado (opcional)'}"]
    if not bash:
        return core.result("DOC-10", core.STATUS_FAIL, "Los hooks necesitan bash POSIX (en Windows, Git Bash; el de WSL no vale).", *notes)
    if first and core.is_windows_store_stub(first):
        return core.result("DOC-10", core.STATUS_FAIL, f"'{first}' es el alias de la Microsoft Store, no un Python real.", *notes)
    ok, message = core.required_interpreter(("python", "python3"), MIN_PYTHON, "Python")
    if not ok:
        return core.result("DOC-10", core.STATUS_FAIL, message, *notes)
    return core.result("DOC-10", core.STATUS_PASS, f"{message}; bash: {bash}.", notes[1])


FMT_ARG = "--format"
FMT_CLAUDE = "claude"


def _run_hook(python: str, script: Path, payload: Dict[str, object], cwd: Path, *args: str) -> Tuple[int, str]:
    code, out, err = core.run_capture([python, str(script), *args], json.dumps(payload), timeout_s=1.5, cwd=cwd)
    return code, out or err


def _smoke_problems(python: str, scripts_dir: Path, tmp: Path) -> List[str]:
    """Prueba los hooks: SessionStart en scripts/hooks; safety gate y linter en scripts/py (motor común)."""
    problems: List[str] = []
    code, out = _run_hook(python, scripts_dir / "hooks" / "session_start_rules.py", {"hook_event_name": "SessionStart"}, tmp)
    if code != 0 or "additionalContext" not in out:
        problems.append("session_start_rules.py no devolvió las reglas.")
    safety = scripts_dir / "py" / "hook_safety.py"
    code, out = _run_hook(python, safety, {KEY_TOOL_INPUT: {"command": SAFETY_PROBE_DENY}}, tmp, FMT_ARG, FMT_CLAUDE)
    if code != 0 or '"deny"' not in out:
        problems.append("hook_safety.py no bloqueó el comando de prueba.")
    code, out = _run_hook(python, safety, {KEY_TOOL_INPUT: {"command": SAFETY_PROBE_ALLOW}}, tmp, FMT_ARG, FMT_CLAUDE)
    if code != 0 or '"deny"' in out:
        problems.append("hook_safety.py bloqueó un comando inocuo.")
    probe = tmp / "probe.txt"
    probe.write_text("x\n", encoding=core.ENCODING)
    code, _ = _run_hook(python, scripts_dir / "py" / "hook_post_write.py", {KEY_TOOL_INPUT: {"file_path": str(probe)}}, tmp,
                        FMT_ARG, FMT_CLAUDE)
    if code != 0:
        problems.append("hook_post_write.py terminó con error.")
    return problems


def check_hook_smoke(ctx: EccContext) -> core.CheckResult:
    if not ctx.installed:
        return core.result("DOC-11", core.STATUS_SKIP, MSG_NO_PLUGIN)
    python = hook_python()
    if python is None or core.is_windows_store_stub(python):
        return core.result("DOC-11", core.STATUS_SKIP, "Sin un Python real en el PATH para ejecutar los hooks.")
    with tempfile.TemporaryDirectory(prefix="aecb-doctor-") as tmp:
        problems = _smoke_problems(python, ctx.install_path / DIR_SCRIPTS, Path(tmp))
    if problems:
        return core.result("DOC-11", core.STATUS_FAIL, problems[0], *problems[1:], fix=reinstall_fix(ctx))
    return core.result("DOC-11", core.STATUS_PASS, "SessionStart, safety gate y linter responden como se espera.")


# --------------------------------------------------------------------------- #
# DOC-12 .. DOC-14
# --------------------------------------------------------------------------- #
def data_dir() -> Path:
    """El mismo directorio que usa self_improve.py (instinct_manager.resolve_plugin_data_dir)."""
    from instinct_manager import resolve_plugin_data_dir  # espejo en claude/scripts/py
    return resolve_plugin_data_dir()


def legacy_entries(ctx: EccContext) -> List[str]:
    known = core.load_json_dict(ctx.plugins_dir / FILE_KNOWN_MARKETPLACES) or {}
    installed = plugin_entries(core.load_json_dict(ctx.plugins_dir / FILE_INSTALLED_PLUGINS))
    found = [f"Plugin heredado instalado: {k}" for k in sorted(installed) if k != PLUGIN_KEY and _is_legacy(k)]
    found += [f"Marketplace heredado: {k}" for k in sorted(known) if k != MARKETPLACE_NAME and _is_legacy(k)]
    return found


def _is_legacy(name: str) -> bool:
    lowered = name.lower()
    return not lowered.startswith(f"{PLUGIN_NAME}@") and any(marker in lowered for marker in LEGACY_MARKERS)


def check_data_and_legacy(ctx: EccContext) -> core.CheckResult:
    return checks.check_data_and_legacy(data_dir(), legacy_entries(ctx))


def _has_settings_protection(deny_list: object, target_marker: str) -> bool:
    if not isinstance(deny_list, list):
        return False
    return any("Read" in str(item) and target_marker in str(item) for item in deny_list)


def _auto_mode_missing_defaults(settings_data: Dict[str, object]) -> bool:
    auto_mode = settings_data.get("autoMode")
    if not isinstance(auto_mode, (dict, list)) or not auto_mode:
        return False
    return '"$defaults"' not in json.dumps(auto_mode)


def _project_settings_warnings(project_settings: Path) -> List[str]:
    if not project_settings.is_file():
        return []
    data = core.load_json_dict(project_settings)
    if data is None:
        return [".claude/settings.json no es un JSON válido."]
    warnings: List[str] = []
    perms = data.get("permissions")
    deny = perms.get("deny") if isinstance(perms, dict) else None
    if not _has_settings_protection(deny, ".env"):
        warnings.append(".claude/settings.json: 'permissions.deny' no protege '.env'.")
    if not _has_settings_protection(deny, "secrets/**"):
        warnings.append(".claude/settings.json: 'permissions.deny' no protege 'secrets/**'.")
    if _auto_mode_missing_defaults(data):
        warnings.append("autoMode en .claude/settings.json no incluye '$defaults'.")
    return warnings


_KEY_PLUGIN_REDIRECTS = "pluginRedirects"
_KEY_PREPEND_PLUGINS = "prependPlugins"
ADMIN_RECOMMENDED_KEYS: Tuple[str, ...] = (
    "allowManagedModsOnly",
    "allowManagedHooksOnly",
    "disableSideloadFlags",
    "disableCommandPluginSources",
    _KEY_PLUGIN_REDIRECTS,
    _KEY_PREPEND_PLUGINS,
)
_ADMIN_KEY_TYPES: Dict[str, Tuple[type, str]] = {
    _KEY_PLUGIN_REDIRECTS: (dict, "dict"),
    _KEY_PREPEND_PLUGINS: (list, "list"),
}
_WIN_SANDBOX_RE = re.compile(r"(?:[A-Za-z]:\\|powershell(?:\.exe)?\b)", re.IGNORECASE)


def _claude_config_dir_warnings(environ: Optional[Dict[str, str]] = None) -> List[str]:
    env = os.environ if environ is None else environ
    raw = str(env.get(ENV_CLAUDE_CONFIG_DIR, "")).strip()
    if raw.startswith("~"):
        return [f"{ENV_CLAUDE_CONFIG_DIR}='{raw}' empieza por '~' sin expandir; usa una ruta absoluta."]
    return []


def _iter_string_values(node: object):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for val in node.values():
            yield from _iter_string_values(val)
    elif isinstance(node, list):
        for item in node:
            yield from _iter_string_values(item)


def _windows_sandbox_warnings(data: Dict[str, object], label: str, platform: Optional[str] = None) -> List[str]:
    active_platform = sys.platform if platform is None else platform
    if active_platform == "win32":
        return []
    sandbox_section = data.get("sandbox")
    target = sandbox_section if isinstance(sandbox_section, (dict, list)) else {}
    hits = [s for s in _iter_string_values(target) if _WIN_SANDBOX_RE.search(s)]
    if not hits:
        hits = [s for s in _iter_string_values(data) if re.search(r"[A-Za-z]:\\", s) or "powershell.exe" in s.lower()]
    if hits:
        return [f"{label}: rutas de sandbox de Windows detectadas en {active_platform} ({hits[0][:60]})."]
    return []


def _admin_value_warning(label: str, key: str, val: object) -> Optional[str]:
    expected_type, expected_name = _ADMIN_KEY_TYPES.get(key, (bool, "bool"))
    if not isinstance(val, expected_type):
        return f"settings.json ({label}): '{key}' debería ser {expected_name}."
    if key == _KEY_PLUGIN_REDIRECTS and not all(isinstance(k, str) and isinstance(v, str) for k, v in val.items()):
        return f"settings.json ({label}): '{key}' debe mapear cadenas a cadenas."
    if key == _KEY_PREPEND_PLUGINS and not all(isinstance(i, (str, dict)) for i in val):
        return f"settings.json ({label}): '{key}' debe contener cadenas o diccionarios."
    return None


def _admin_settings_checks(
    project_data: Optional[Dict[str, object]],
    user_data: Optional[Dict[str, object]],
) -> Tuple[List[str], List[str]]:
    """Devuelve (warnings, recommendations) para las 6 claves admin de Claude Code."""
    warnings: List[str] = []
    present: set[str] = set()
    for label, data in (("proyecto", project_data), ("usuario", user_data)):
        if not isinstance(data, dict):
            continue
        for key in ADMIN_RECOMMENDED_KEYS:
            if key not in data:
                continue
            present.add(key)
            warn = _admin_value_warning(label, key, data[key])
            if warn:
                warnings.append(warn)
    missing = [k for k in ADMIN_RECOMMENDED_KEYS if k not in present]
    notes: List[str] = []
    if missing and (project_data is not None or user_data is not None):
        notes.append("Recomendación admin: considera definir " + ", ".join(missing) + " en settings.json.")
    return warnings, notes


def _settings_warnings(
    project_settings: Path,
    claude_settings: Path,
    environ: Optional[Dict[str, str]] = None,
    platform: Optional[str] = None,
) -> Tuple[List[str], List[str]]:
    warnings = _claude_config_dir_warnings(environ)
    warnings.extend(_project_settings_warnings(project_settings))
    project_data = core.load_json_dict(project_settings) if project_settings.is_file() else None
    user_data = core.load_json_dict(claude_settings) if claude_settings.is_file() else None
    if project_data:
        warnings.extend(_windows_sandbox_warnings(project_data, ".claude/settings.json", platform))
    if user_data:
        if _auto_mode_missing_defaults(user_data):
            warnings.append("autoMode en settings.json de Claude no incluye '$defaults'.")
        warnings.extend(_windows_sandbox_warnings(user_data, "settings.json de Claude", platform))
    admin_warns, admin_notes = _admin_settings_checks(project_data, user_data)
    warnings.extend(admin_warns)
    return warnings, admin_notes


def _template_drift(ctx: EccContext, present: Sequence[str], template_root: Path) -> List[str]:
    outdated = [
        rel for rel in present
        if (template_root / rel).is_file()
        and core.normalized_bytes(template_root / rel) != core.normalized_bytes(ctx.project_dir / rel)
    ]
    if not outdated:
        return []
    return ["La plantilla del proyecto difiere de project-template/: " + ", ".join(outdated)]


_DIR_DOT_CLAUDE = ".claude"


def check_project(ctx: EccContext) -> core.CheckResult:
    present = [rel for rel in PROJECT_TEMPLATE_FILES if (ctx.project_dir / rel).is_file()]
    claude_dir = ctx.project_dir / _DIR_DOT_CLAUDE
    rules_dir = claude_dir / "rules"
    project_settings = claude_dir / FILE_SETTINGS
    claude_settings = ctx.claude_home / FILE_SETTINGS
    has_rules = rules_dir.is_dir() and any(rules_dir.rglob("*.md"))
    settings_warnings, admin_notes = _settings_warnings(project_settings, claude_settings)
    has_extras = has_rules or project_settings.is_file() or bool(settings_warnings)
    if not present and not has_extras:
        return core.result("DOC-13", core.STATUS_SKIP, f"{ctx.project_dir} no usa la plantilla de claude.")
    template_root = (ctx.install_path or ctx.repo_plugin or Path()) / DIR_TEMPLATE
    if present and not template_root.is_dir() and not has_extras:
        return core.result("DOC-13", core.STATUS_SKIP, "No se encontró project-template/ para comparar.")
    problems: List[str] = []
    if present and template_root.is_dir():
        problems.extend(_template_drift(ctx, present, template_root))
    if rules_dir.is_dir():
        problems.extend(core.validate_scoped_rules(rules_dir))
    problems.extend(settings_warnings)
    if problems:
        return core.result("DOC-13", core.STATUS_WARN, problems[0], *problems[1:], *admin_notes)
    checked = list(present)
    if has_rules:
        checked.append(".claude/rules/*.md")
    if project_settings.is_file():
        checked.append(".claude/settings.json")
    return core.result("DOC-13", core.STATUS_PASS, f"Plantilla del proyecto al día ({', '.join(checked)}).", *admin_notes)


def _import_repo_module(repo_root: Path, name: str):
    scripts_dir = str(repo_root / DIR_SCRIPTS / "py")
    if scripts_dir not in sys.path:
        sys.path.append(scripts_dir)
    return __import__(name)


def is_aecb_repo(repo_root: Path) -> bool:
    """DOC-14 solo aplica al repo aecb (el que contiene aecb-cc/)."""
    return (repo_root / "aecb-cc").is_dir()


git_hooks_installed = core.git_hooks_installed  # paridad con antigravity; vale en worktrees (#210)


def check_repo(ctx: EccContext) -> core.CheckResult:
    if ctx.repo_root is None:
        return core.result("DOC-14", core.STATUS_SKIP, MSG_NO_REPO)
    if not is_aecb_repo(ctx.repo_root):
        return core.result("DOC-14", core.STATUS_SKIP, f"{ctx.repo_root} no es el repo aecb: la paridad del espejo solo se comprueba allí.")
    report = _import_repo_module(ctx.repo_root, "sync_harness").compare(ctx.repo_root)
    parity = _import_repo_module(ctx.repo_root, "audit_plugin_parity").audit_parity(ctx.repo_root)
    if not report.in_sync:
        detail = f"{len(report.missing)} faltan, {len(report.changed)} distintos, {len(report.extra)} sobrantes"
        return core.result("DOC-14", core.STATUS_WARN, f"Espejo de claude desincronizado ({detail}).", *parity.discrepancies[:5], fix=sync_fix(ctx))
    problems = list(parity.discrepancies)
    problems.extend(core.audit_prompts(ctx.repo_root))
    if not git_hooks_installed(ctx.repo_root):
        problems.append(core.MSG_NO_GIT_HOOKS)
    if problems:
        return core.result("DOC-14", core.STATUS_WARN, problems[0], *problems[1:6])
    return core.result("DOC-14", core.STATUS_PASS, f"Espejo IN_SYNC, paridad PASS y git hooks instalados en {ctx.repo_root}.")


def check_security_policy(ctx) -> core.CheckResult:
    """DOC-18: política de seguridad (.governance/aecb-security.json, solo endurecer), EXCEPTIONS.md y mods."""
    base = checks.check_security_policy(ctx.project_dir)
    if ctx.repo_root is None:
        return base
    try:
        mods_mod = _import_repo_module(ctx.repo_root, "mods_check")
        proj_settings = ctx.project_dir / _DIR_DOT_CLAUDE / FILE_SETTINGS
        warnings, infos = mods_mod.doctor_mods_notes(ctx.claude_home, project_settings=proj_settings)
    except Exception:  # noqa: BLE001 - diagnóstico opcional de mods
        return base
    if not warnings and not infos:
        return base
    extras = (*warnings, *infos)
    if warnings and base.status in (core.STATUS_PASS, core.STATUS_SKIP):
        return core.result("DOC-18", core.STATUS_WARN, warnings[0], *warnings[1:], *infos)
    return core.result(base.check_id, base.status, base.message, *base.evidence, *extras, fix=base.fix)


def _claude_llm_registered(addon: Path) -> str:
    """``yes`` si el addon trae su ``.mcp.json`` con el servidor ``aecb-llm``."""
    mcp = addon / ".mcp.json"
    text = core.read_text(mcp)
    return "yes" if mcp.is_file() and ('"aecb-llm"' in text or '"llm"' in text) else "no"


def check_llm(ctx) -> core.CheckResult:
    """DOC-16: addon llm (endpoint, modelos, registro del servidor MCP y bench). Sin él, SKIP."""
    return core.check_llm(ctx.project_dir, _claude_llm_registered, manifest_version(ctx.install_path), home=ctx.home)


def check_addons(ctx: EccContext) -> core.CheckResult:
    """DOC-20: addons opcionales instalados (aecb-llm, aecb-secdev...)."""
    return core.check_addons(ctx.repo_root, harness_id="claude", home=ctx.home, claude_home=ctx.claude_home)


class ClaudeDoctor(checks.HarnessDoctor):
    """Adaptador de doctor para Claude Code (aecb-cc)."""

    harness_id = "claude"
    target_name = TARGET_NAME
    cli_description = "Diagnóstico de la instalación de claude en Claude Code (/aecb-doctor)."

    def configure_parser(self, parser) -> None:
        parser.add_argument("--claude-home", type=Path, default=None, help="Configuración de Claude Code (por defecto ~/.claude o CLAUDE_CONFIG_DIR).")
        parser.add_argument("--plugin-dir", type=Path, default=None, help="Copia instalada de claude a revisar (por defecto, la de installed_plugins.json).")

    def build_context(self, args) -> EccContext:
        return build_context(args)

    def report_meta(self, ctx: EccContext) -> Tuple[str, str]:
        return (str(ctx.install_path) if ctx.install_path else ""), manifest_version(ctx.install_path)

    def check_runtime(self, ctx: EccContext) -> core.CheckResult:
        return check_runtime(ctx)

    def check_plugin_installed(self, ctx: EccContext) -> core.CheckResult:
        return check_plugin_installed(ctx)

    def check_manifests(self, ctx: EccContext) -> core.CheckResult:
        return check_manifests(ctx)

    def check_version(self, ctx: EccContext) -> core.CheckResult:
        return check_version(ctx)

    def check_rules(self, ctx: EccContext) -> core.CheckResult:
        return check_rules(ctx)

    def check_catalog(self, ctx: EccContext) -> core.CheckResult:
        return check_catalog(ctx)

    def check_drift(self, ctx: EccContext) -> core.CheckResult:
        return check_drift(ctx)

    def check_entry_points(self, ctx: EccContext) -> core.CheckResult:
        return check_entry_points(ctx)

    def check_hook_targets(self, ctx: EccContext) -> core.CheckResult:
        return check_hook_targets(ctx)

    def check_interpreters(self, ctx: EccContext) -> core.CheckResult:
        return check_interpreters(ctx)

    def check_hook_smoke(self, ctx: EccContext) -> core.CheckResult:
        return check_hook_smoke(ctx)

    def check_data_and_legacy(self, ctx: EccContext) -> core.CheckResult:
        return check_data_and_legacy(ctx)

    def check_project(self, ctx: EccContext) -> core.CheckResult:
        return check_project(ctx)

    def check_repo(self, ctx: EccContext) -> core.CheckResult:
        return check_repo(ctx)

    def check_llm(self, ctx: EccContext) -> core.CheckResult:
        return check_llm(ctx)

    def check_security_policy(self, ctx: EccContext) -> core.CheckResult:
        return check_security_policy(ctx)

    def check_addons(self, ctx: EccContext) -> core.CheckResult:
        return check_addons(ctx)


DOCTOR = ClaudeDoctor()
REGISTRY: Dict[str, core.CheckFunc] = DOCTOR.registry()
parse_args = DOCTOR.parse_args
main = DOCTOR.main


if __name__ == "__main__":
    sys.exit(main())
