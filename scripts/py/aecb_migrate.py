#!/usr/bin/env python3
"""
Migración de instalaciones anteriores a aecb (aecb_migrate.py).

El proyecto se llamaba ``aagy`` (plugin de Antigravity) y ``aagy-ecc`` (plugin de
Claude Code). aecb no lee ningún nombre anterior: lo que quede de una instalación
vieja se migra aquí, una vez, y desaparece. Este módulo es el único fichero del
repositorio que conoce los nombres anteriores (el guardián de paridad lo permite
solo aquí y en su test).

Flujo: detectar → plan → mostrar el plan → pedir confirmación → aplicar → informe.

- Sin confirmación no se toca nada. Sin terminal interactiva (y sin ``--yes``)
  solo se muestra el plan y se sale con código 3.
- ``--dry-run`` solo muestra el plan. Idempotente: una segunda pasada no encuentra nada.
- Antes de editar un perfil de shell se deja una copia ``.bak`` a su lado.
- Las variables de entorno de máquina (Windows, piden administrador) no se tocan:
  se listan con el comando exacto.

Uso::

    python aecb_migrate.py [--repo <repo consumidor>] [--dry-run] [--yes] [--json] [--restore]

El paso ``llm`` (``aecb_migrate_llm.py``) pasa la configuración del modelo local de
los harness al addon ``llm`` y deja copia para ``--restore``.

Lo usan install.ps1 / install.sh, ``aecb-sync --repo`` y el check DOC-19 del doctor.
Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Callable, Dict, List, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_migrate_llm  # noqa: E402

ENCODING = "utf-8"
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NOT_CONFIRMED = 3

# Nombres anteriores (solo aquí).
OLD = "aagy"
OLD_UPPER = "AAGY"
OLD_ECC = "aagy-ecc"
OLD_ENV_PREFIX = "AAGY_"
NEW_ENV_PREFIX = "AECB_"
OLD_MCP = "aagy-local"
OLD_MARKETPLACE = OLD_ECC
OLD_MANIFEST = ".aagy-install.json"
KEY_MCP = "mcpServers"
KEY_PLUGINS = "plugins"
KEY_ENABLED = "enabledPlugins"
WIN_ENV_KEY = "Environment"

# Reglas de texto para ficheros de configuración pequeños (de más específica a más general).
TEXT_RULES: Tuple[Tuple["re.Pattern[str]", str], ...] = (
    (re.compile(r"Anything Antigravity"), "Anything Everything Can Believe"),
    (re.compile(r"(\.gemini[/\\]+config[/\\]+plugins[/\\]+)aagy\b(?!-)"), r"\1aecb-agy"),
    (re.compile(r"aagy-ecc@aagy-ecc"), "aecb-cc@aecb"),
    (re.compile(r"aagy_ecc_doctor"), "doctor_claude"),
    (re.compile(r"aagy-ecc-doctor"), "aecb-doctor"),
    (re.compile(r"\baagy_doctor\.py"), "aecb_doctor.py"),
    (re.compile(r"sync_aagy_ecc"), "sync_harness"),
    (re.compile(r"aagy_ecc"), "aecb_claude"),
    (re.compile(r"AAGY_ECC"), "AECB_CLAUDE"),
    (re.compile(r"aagy-ecc"), "aecb-cc"),
    (re.compile(r"aagy"), "aecb"),
    (re.compile(r"AAGY"), "AECB"),
    (re.compile(r"Aagy"), "Aecb"),
)
_ENV_LINE = re.compile(r"\bAAGY_(?=[A-Z0-9_]+)")

REPO_RENAMES: Tuple[Tuple[str, str], ...] = (
    (".governance/aagy.json", ".governance/aecb.json"),
    (".governance/aagy-profiles.json", ".governance/aecb-profiles.json"),
    (".agents/.aagy-profiles.lock.json", ".agents/.aecb-profiles.lock.json"),
    (f".agents/{OLD_MANIFEST}", ".agents/.aecb-install.json"),
    (OLD_MANIFEST, ".aecb-install.json"),
    (".aagy-backlog", ".aecb-backlog"),
    (".aagy", ".aecb"),
)
REPO_TEXT_FILES: Tuple[str, ...] = (
    ".governance/aecb.json", ".governance/aecb-profiles.json", ".agents/.gitignore", ".gitignore",
    "CLAUDE.md", "AGENTS.md", ".claude/settings.json", ".mcp.json",
)
SHELL_PROFILES: Tuple[str, ...] = (
    ".bashrc", ".bash_profile", ".profile", ".zshrc", ".zprofile", ".config/fish/config.fish",
    "Documents/PowerShell/Microsoft.PowerShell_profile.ps1",
    "Documents/PowerShell/profile.ps1",
    "Documents/WindowsPowerShell/Microsoft.PowerShell_profile.ps1",
)


@dataclass
class Step:
    """Una acción del plan: qué se ha encontrado y cómo se arregla."""
    id: str
    title: str
    detail: str
    apply: Optional[Callable[[], str]] = None  # None = solo manual (se informa)

    def to_dict(self) -> Dict[str, object]:
        return {"id": self.id, "title": self.title, "detail": self.detail, "manual": self.apply is None}


@dataclass
class Env:
    """Entorno de la migración (inyectable en los tests)."""
    home: Path
    repo: Optional[Path] = None
    environ: Dict[str, str] = field(default_factory=lambda: dict(os.environ))
    claude_cli: Optional[str] = None
    is_windows: bool = os.name == "nt"
    run: Callable[[Sequence[str]], int] = lambda argv: subprocess.run(list(argv), check=False).returncode


# --------------------------------------------------------------------------- utilidades


def _read_json(path: Path) -> Optional[Dict[str, object]]:
    try:
        data = json.loads(path.read_text(encoding=ENCODING))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_json(path: Path, data: Dict[str, object]) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding=ENCODING)


def rename_text(text: str) -> str:
    for pattern, repl in TEXT_RULES:
        text = pattern.sub(repl, text)
    return text


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def merge_move(src: Path, dst: Path) -> List[str]:
    """Mueve src a dst; si dst ya existe, fusiona sin pisar. Devuelve lo que no se movió por conflicto."""
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        return []
    conflicts: List[str] = []
    for item in sorted(src.rglob("*")):
        if not item.is_file():
            continue
        target = dst / item.relative_to(src)
        if target.exists():
            if _sha256(target) != _sha256(item):
                conflicts.append(item.relative_to(src).as_posix())
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(item), str(target))
    if not conflicts:
        shutil.rmtree(src)
    return conflicts


def _git_tracked(repo: Path, rel: str) -> bool:
    try:
        out = subprocess.run(["git", "-C", str(repo), "ls-files", "--", rel], capture_output=True, text=True, check=False)
    except OSError:
        return False
    return bool(out.stdout.strip())


def _git_common_dir(repo: Path) -> Optional[Path]:
    try:
        out = subprocess.run(["git", "-C", str(repo), "rev-parse", "--git-common-dir"],
                             capture_output=True, text=True, check=False)
    except OSError:
        return None
    if out.returncode != 0 or not out.stdout.strip():
        return None
    common = Path(out.stdout.strip())
    return common if common.is_absolute() else (repo / common).resolve()


# --------------------------------------------------------------------------- detección: máquina


def _hand_edited(old_dir: Path) -> List[str]:
    """Ficheros de la carpeta vieja que no son del plugin o se editaron a mano (según su manifiesto)."""
    manifest = _read_json(old_dir / OLD_MANIFEST) or {}
    recorded = manifest.get("files") if isinstance(manifest.get("files"), dict) else {}
    edited: List[str] = []
    for item in sorted(old_dir.rglob("*")):
        rel = item.relative_to(old_dir).as_posix()
        if not item.is_file() or rel == OLD_MANIFEST or "__pycache__" in rel:
            continue
        if rel.startswith(".data/") or recorded.get(rel) != _sha256(item):
            edited.append(rel)
    return edited


_OLD_AGY_DIR = "antigravity"


def _agy_plugin_steps(env: Env) -> List[Step]:
    plugins = env.home / ".gemini" / "config" / KEY_PLUGINS
    new_dir = plugins / "aecb-agy"
    steps: List[Step] = []
    for old_name in (OLD, _OLD_AGY_DIR):
        old_dir = plugins / old_name
        if not old_dir.is_dir():
            continue
        keep = _hand_edited(old_dir)

        def apply(old_dir: Path = old_dir, keep: List[str] = keep, old_name: str = old_name) -> str:
            if not new_dir.exists() and old_name == _OLD_AGY_DIR:
                backup = aecb_migrate_llm.Backup.new(env.home)
                shutil.move(str(old_dir), str(new_dir))
                backup.moved(old_dir, new_dir)
                return f"{old_dir} movida a {new_dir} (reversible con --restore)."
            new_dir.mkdir(parents=True, exist_ok=True)
            for rel in keep:
                target = new_dir / rel
                if not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(old_dir / rel, target)
            shutil.rmtree(old_dir)
            return f"{old_dir} retirada; {len(keep)} ficheros propios conservados en {new_dir}."

        detail = f"{old_dir} → {new_dir}."
        if keep:
            detail += f" Se conservan {len(keep)} ficheros propios o editados (p. ej. {', '.join(keep[:3])})."
        steps.append(Step("M-2", f"Plugin anterior de Antigravity ({old_name})", detail, apply))
    return steps


def _agy_mcp_steps(env: Env) -> List[Step]:
    config = env.home / ".gemini" / "antigravity" / "mcp_config.json"
    data = _read_json(config)
    servers = data.get(KEY_MCP) if data else None
    if not isinstance(servers, dict) or OLD_MCP not in servers:
        return []

    def apply() -> str:
        fresh = _read_json(config) or {}
        fresh.get(KEY_MCP, {}).pop(OLD_MCP, None)
        _write_json(config, fresh)
        return f"'{OLD_MCP}' dado de baja en {config}; el instalador de aecb-llm registra 'aecb-llm'."

    return [Step("M-3", "Servidor MCP anterior (Antigravity)", f"{config}: se quita '{OLD_MCP}'.", apply)]


def _claude_json_mcp_steps(env: Env) -> List[Step]:
    config = env.home / ".claude.json"
    data = _read_json(config)
    servers = data.get(KEY_MCP) if data else None
    if not isinstance(servers, dict) or OLD_MCP not in servers:
        return []

    def apply() -> str:
        fresh = _read_json(config) or {}
        fresh.get(KEY_MCP, {}).pop(OLD_MCP, None)
        _write_json(config, fresh)
        return f"'{OLD_MCP}' dado de baja en {config}."

    return [Step("M-3", "Servidor MCP anterior (Claude Code)", f"{config}: se quita '{OLD_MCP}'.", apply)]


def _claude_old_plugins(env: Env) -> Tuple[List[str], List[str]]:
    plugins_dir = env.home / ".claude" / KEY_PLUGINS
    installed = _read_json(plugins_dir / "installed_plugins.json") or {}
    entries = installed.get(KEY_PLUGINS) if isinstance(installed.get(KEY_PLUGINS), dict) else installed
    keys = sorted(
        k for k in entries
        if isinstance(k, str) and (
            k.startswith(OLD_ECC)
            or k in ("claude@aecb", "llm@llm")
            or k.startswith("claude-")
        )
    )
    markets = _read_json(plugins_dir / "known_marketplaces.json") or {}
    old_markets = [m for m in (OLD_MARKETPLACE, "llm") if m in markets]
    return keys, old_markets


def _claude_plugin_steps(env: Env) -> List[Step]:
    keys, old_markets = _claude_old_plugins(env)
    if not keys and not old_markets:
        return []
    commands = [["plugin", "uninstall", key] for key in keys]
    for mkt in old_markets:
        commands.append(["plugin", "marketplace", "remove", mkt])
    shown = "; ".join("claude " + " ".join(c) for c in commands)
    if not env.claude_cli:
        return [Step("M-1", "Plugins anteriores de Claude Code", f"Sin 'claude' en el PATH. Ejecuta: {shown}")]
    cli = env.claude_cli

    def apply() -> str:
        failed = [" ".join(c) for c in commands if env.run([cli, *c]) != 0]
        if failed:
            raise RuntimeError(f"falló: {'; '.join(failed)}")
        return f"{len(keys)} plugins y {len(old_markets)} marketplaces anteriores retirados de Claude Code."

    return [Step("M-1", "Plugins anteriores de Claude Code", shown, apply)]


def _claude_settings_steps(env: Env) -> List[Step]:
    path = env.home / ".claude" / "settings.json"
    data = _read_json(path)
    if not data:
        return []
    env_block = data.get("env") if isinstance(data.get("env"), dict) else {}
    enabled = data.get(KEY_ENABLED) if isinstance(data.get(KEY_ENABLED), dict) else {}
    old_env = [k for k in env_block if k.startswith(OLD_ENV_PREFIX)]
    old_enabled = [k for k in enabled if k.startswith(OLD_ECC)]
    if not old_env and not old_enabled:
        return []

    def apply() -> str:
        fresh = _read_json(path) or {}
        block = fresh.get("env", {})
        for key in old_env:
            block.setdefault(NEW_ENV_PREFIX + key[len(OLD_ENV_PREFIX):], block[key])
            block.pop(key, None)
        for key in old_enabled:
            fresh.get(KEY_ENABLED, {}).pop(key, None)
        _write_json(path, fresh)
        return f"{path}: {len(old_env)} variables renombradas y {len(old_enabled)} plugins anteriores quitados."

    detail = f"{path}: variables {', '.join(old_env) or '-'}; plugins {', '.join(old_enabled) or '-'}."
    return [Step("M-6", "Ajustes de Claude Code", detail, apply)]


def _memory_steps(env: Env) -> List[Step]:
    old_dir, new_dir = env.home / ".aagy", env.home / ".aecb"
    if not old_dir.is_dir():
        return []

    def apply() -> str:
        conflicts = merge_move(old_dir, new_dir)
        if conflicts:
            return f"{old_dir} fusionada en {new_dir}; {len(conflicts)} ficheros distintos se quedan en {old_dir}: revísalos."
        return f"{old_dir} → {new_dir}."

    return [Step("M-4", "Memoria y estado del usuario", f"{old_dir} → {new_dir} (fusión sin pisar).", apply)]


def _profile_steps(env: Env) -> List[Step]:
    steps: List[Step] = []
    for rel in SHELL_PROFILES:
        path = env.home / rel
        try:
            text = path.read_text(encoding=ENCODING)
        except (OSError, UnicodeDecodeError):
            continue
        hits = len(_ENV_LINE.findall(text))
        if not hits:
            continue

        def apply(path: Path = path) -> str:
            original = path.read_text(encoding=ENCODING)
            shutil.copy2(path, path.with_name(path.name + ".bak"))
            path.write_text(_ENV_LINE.sub(NEW_ENV_PREFIX, original), encoding=ENCODING)
            return f"{path}: variables renombradas (copia en {path.name}.bak)."

        steps.append(Step("M-6", "Perfil de shell", f"{path}: {hits} referencias {OLD_ENV_PREFIX}* → {NEW_ENV_PREFIX}*.", apply))
    return steps


def _windows_user_env(prefix: str = OLD_ENV_PREFIX) -> Dict[str, str]:
    import winreg  # noqa: PLC0415 (solo Windows)
    found: Dict[str, str] = {}
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WIN_ENV_KEY) as key:
        index = 0
        while True:
            try:
                name, value, _kind = winreg.EnumValue(key, index)
            except OSError:
                break
            if name.upper().startswith(prefix):
                found[name] = str(value)
            index += 1
    return found


def _windows_set_user_env(old: Dict[str, str]) -> None:
    _windows_apply({NEW_ENV_PREFIX + name[len(OLD_ENV_PREFIX):]: value for name, value in old.items()}, old)


def _windows_apply(to_set: Dict[str, str], to_delete: Dict[str, str]) -> None:
    """Fija ``to_set`` y borra ``to_delete`` en las variables de usuario (avisa a las ventanas abiertas)."""
    import ctypes  # noqa: PLC0415
    import winreg  # noqa: PLC0415
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WIN_ENV_KEY, 0, winreg.KEY_SET_VALUE) as key:
        for name, value in to_set.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_EXPAND_SZ, value)
        for name in to_delete:
            if name not in to_set:
                winreg.DeleteValue(key, name)
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, WIN_ENV_KEY, 0x0002, 5000, None)


def _windows_env_steps(env: Env) -> List[Step]:
    if not env.is_windows:
        return []
    try:
        old = _windows_user_env()
    except OSError:
        return []
    if not old:
        return []

    def apply() -> str:
        _windows_set_user_env(old)
        return f"{len(old)} variables de usuario renombradas a {NEW_ENV_PREFIX}*. Abre una terminal nueva."

    return [Step("M-6", "Variables de usuario de Windows", ", ".join(sorted(old)) + f" → {NEW_ENV_PREFIX}*", apply)]


def _process_env_steps(env: Env, covered: bool) -> List[Step]:
    """Variables vivas en esta sesión que ningún paso anterior cubre (de máquina o de otro origen)."""
    live = sorted(k for k in env.environ if k.startswith(OLD_ENV_PREFIX))
    if not live or covered:
        return []
    detail = (f"{', '.join(live)} siguen definidas en esta sesión y no están en tus perfiles ni en tus variables de "
              f"usuario. Si son de máquina, renómbralas como administrador a {NEW_ENV_PREFIX}* "
              "(Windows: Configuración avanzada del sistema > Variables de entorno).")
    return [Step("M-6", "Variables de entorno fuera de tu perfil", detail)]


def _env_dir_steps(env: Env) -> List[Step]:
    base = env.environ.get("AECB_ENV_DIR") or env.environ.get("AAGY_ENV_DIR")
    if not base:
        return []
    root = Path(base).expanduser()
    old_dir, new_dir = root / OLD, root / "aecb"
    if not old_dir.is_dir():
        return []

    def apply() -> str:
        if _git_tracked(root, OLD) and not new_dir.exists():
            subprocess.run(["git", "-C", str(root), "mv", OLD, "aecb"], check=True)
            return f"{old_dir} → {new_dir} con git mv (sin commit: revísalo y haz commit)."
        conflicts = merge_move(old_dir, new_dir)
        return f"{old_dir} → {new_dir}" + (f"; {len(conflicts)} ficheros distintos sin mover." if conflicts else ".")

    return [Step("M-7", "Configuración externa de la máquina", f"{old_dir} → {new_dir}.", apply)]


# --------------------------------------------------------------------------- detección: repo consumidor


def _repo_rename_steps(repo: Path) -> List[Step]:
    steps: List[Step] = []
    for old_rel, new_rel in REPO_RENAMES:
        old_path = repo / old_rel
        if not old_path.exists():
            continue

        def apply(old_rel: str = old_rel, new_rel: str = new_rel) -> str:
            src, dst = repo / old_rel, repo / new_rel
            if _git_tracked(repo, old_rel) and not dst.exists():
                subprocess.run(["git", "-C", str(repo), "mv", old_rel, new_rel], check=True)
                return f"{old_rel} → {new_rel} (git mv)."
            if src.is_dir():
                conflicts = merge_move(src, dst)
                return f"{old_rel} → {new_rel}" + (f"; {len(conflicts)} ficheros distintos sin mover." if conflicts else ".")
            if dst.exists():
                src.unlink()
                return f"{old_rel} retirado ({new_rel} ya existía)."
            src.rename(dst)
            return f"{old_rel} → {new_rel}."

        steps.append(Step("M-5", "Estado del repo", f"{old_rel} → {new_rel}", apply))
    return steps


def _repo_backlog_steps(repo: Path) -> List[Step]:
    common = _git_common_dir(repo)
    if common is None:
        return []
    old_dir, new_dir = common / "aagy-backlog", common / "aecb-backlog"
    if not old_dir.is_dir():
        return []

    def apply() -> str:
        conflicts = merge_move(old_dir, new_dir)
        return f"{old_dir} → {new_dir}" + (f"; {len(conflicts)} ficheros distintos sin mover." if conflicts else ".")

    return [Step("M-5", "Backlog compartido del repo", f"{old_dir} → {new_dir}", apply)]


def _repo_text_steps(repo: Path, pending_renames: Sequence[Tuple[str, str]]) -> List[Step]:
    """Ficheros de configuración del repo que nombran a aagy (después de los renames de M-5)."""
    renamed = {new: old for old, new in pending_renames}
    steps: List[Step] = []
    for rel in REPO_TEXT_FILES:
        current = repo / renamed.get(rel, rel) if not (repo / rel).exists() else repo / rel
        try:
            text = current.read_text(encoding=ENCODING)
        except (OSError, UnicodeDecodeError):
            continue
        if rename_text(text) == text:
            continue

        def apply(rel: str = rel) -> str:
            path = repo / rel
            path.write_text(rename_text(path.read_text(encoding=ENCODING)), encoding=ENCODING)
            return f"{rel}: nombres actualizados a aecb."

        steps.append(Step("M-5", "Configuración del repo", f"{rel}: nombres anteriores → aecb.", apply))
    return steps


# --------------------------------------------------------------------------- paso llm (aecb_migrate_llm.py)


def _llm_context(env: Env) -> "aecb_migrate_llm.Context":
    return aecb_migrate_llm.Context(env.home, env.repo, env.environ, Step)


def _llm_steps(env: Env) -> List[Step]:
    """Del modelo local de los harness al addon llm (RF-09)."""
    ctx = _llm_context(env)
    common = _git_common_dir(env.repo) if env.repo is not None else None
    steps: List[Step] = []
    steps += aecb_migrate_llm.config_steps(ctx) + aecb_migrate_llm.profile_steps(ctx, SHELL_PROFILES)
    if env.is_windows:
        steps += aecb_migrate_llm.windows_env_steps(ctx, lambda: _windows_user_env("AECB_"), _windows_apply)
    steps += aecb_migrate_llm.claude_settings_steps(ctx) + aecb_migrate_llm.mcp_steps(ctx)
    steps += aecb_migrate_llm.plugin_dir_steps(ctx, merge_move) + aecb_migrate_llm.state_steps(ctx, common, merge_move)
    if steps:
        import aecb_llm_locate  # noqa: PLC0415 - solo si hay algo que migrar

        steps = aecb_migrate_llm.install_step(ctx, True, aecb_llm_locate.find(env.environ) is not None) + steps
    return steps


# --------------------------------------------------------------------------- plan


def plan(env: Env) -> List[Step]:
    """Todo lo que hay que migrar, en orden. Lista vacía = nada que hacer."""
    steps: List[Step] = []
    steps += _claude_plugin_steps(env)
    steps += _agy_plugin_steps(env)
    steps += _agy_mcp_steps(env) + _claude_json_mcp_steps(env)
    steps += _memory_steps(env)
    profile_steps = _profile_steps(env)
    windows_steps = _windows_env_steps(env)
    steps += profile_steps + windows_steps + _claude_settings_steps(env)
    steps += _process_env_steps(env, covered=bool(profile_steps or windows_steps))
    steps += _env_dir_steps(env)
    if env.repo is not None:
        renames = [(o, n) for o, n in REPO_RENAMES if (env.repo / o).exists()]
        steps += _repo_rename_steps(env.repo) + _repo_backlog_steps(env.repo) + _repo_text_steps(env.repo, renames)
    steps += _llm_steps(env)
    return steps


def render_plan(steps: Sequence[Step]) -> str:
    if not steps:
        return "[aecb-migrate] Nada que migrar: no quedan restos de la instalación anterior."
    lines = [f"[aecb-migrate] Se encontró una instalación anterior. Plan ({len(steps)} pasos):"]
    for step in steps:
        tag = "manual" if step.apply is None else "auto"
        lines.append(f"  {step.id} [{tag}] {step.title}: {step.detail}")
    return "\n".join(lines)


def apply_plan(steps: Sequence[Step]) -> Tuple[List[str], List[str]]:
    """Aplica los pasos automáticos. Devuelve (hechos, errores)."""
    done: List[str] = []
    errors: List[str] = []
    for step in steps:
        if step.apply is None:
            continue
        try:
            done.append(f"{step.id} {step.apply()}")
        except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
            errors.append(f"{step.id} {step.title}: {exc}")
    return done, errors


def confirm(prompt: str = "¿Aplicar la migración? [s/N] ") -> bool:
    try:
        answer = input(prompt)
    except EOFError:
        return False
    return answer.strip().lower() in {"s", "si", "sí", "y", "yes"}


def summary(steps: Sequence[Step]) -> List[str]:
    """Líneas cortas para el doctor (DOC-19)."""
    return [f"{s.title}: {s.detail}" for s in steps]


def default_env(repo: Optional[Path] = None, home: Optional[Path] = None) -> Env:
    return Env(home=home or Path.home(), repo=repo, claude_cli=shutil.which("claude"))


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Migra una instalación anterior a aecb, avisando y pidiendo confirmación antes.")
    parser.add_argument("--repo", type=Path, default=None, help="Repo consumidor cuyo estado también se migra.")
    parser.add_argument("--dry-run", action="store_true", help="Solo muestra el plan.")
    parser.add_argument("--yes", action="store_true", help="Consentimiento explícito sin preguntar (ejecución no interactiva).")
    parser.add_argument("--json", action="store_true", help="Plan en JSON (no aplica nada).")
    parser.add_argument("--restore", action="store_true", help="Deshace la última migración del conector (paso llm).")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None, env: Optional[Env] = None,
         ask: Callable[[], bool] = confirm, interactive: Optional[bool] = None) -> int:
    args = parse_args(argv)
    env = env or default_env(args.repo.resolve() if args.repo else None)
    if args.restore:
        done = aecb_migrate_llm.restore(env.home, _windows_apply if env.is_windows else None)
        for line in done:
            print(f"[OK] {line}")
        print("[aecb-migrate] " + ("Migración del conector deshecha." if done else "No hay migración del conector que deshacer."))
        return EXIT_OK
    steps = plan(env)
    if args.json:
        print(json.dumps([s.to_dict() for s in steps], indent=2, ensure_ascii=False))
        return EXIT_OK
    print(render_plan(steps))
    if not steps or args.dry_run:
        return EXIT_OK
    if not any(s.apply for s in steps):
        return EXIT_NOT_CONFIRMED
    if not args.yes:
        tty = sys.stdin.isatty() if interactive is None else interactive
        if not tty:
            print("[aecb-migrate] Sin terminal interactiva: no se ha tocado nada. Repite con --yes para aplicar este plan.")
            return EXIT_NOT_CONFIRMED
        if not ask():
            print("[aecb-migrate] Cancelado: no se ha tocado nada.")
            return EXIT_NOT_CONFIRMED
    done, errors = apply_plan(steps)
    for line in done:
        print(f"[OK] {line}")
    for line in errors:
        print(f"[ERROR] {line}")
    manual = [s for s in steps if s.apply is None]
    for step in manual:
        print(f"[MANUAL] {step.title}: {step.detail}")
    return EXIT_ERROR if errors else (EXIT_NOT_CONFIRMED if manual else EXIT_OK)


if __name__ == "__main__":
    sys.exit(main())
