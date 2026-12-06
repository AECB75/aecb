#!/usr/bin/env python3
"""
Paso ``llm`` de la migración: del modelo local de los harness al addon ``llm``
(aecb_migrate_llm.py, RF-08, RF-09, CA-11, CA-12).

Es, con su test, el único fichero que conoce los nombres anteriores del conector
(``OLD_NAMES``); el guardián de ``audit_plugin_parity.py`` lo comprueba.

Pasos (``aecb_migrate.py`` los añade a su plan, que se enseña y se confirma antes):

- L-1 Configuración: ``local_model`` → ``llm`` en ``env.json`` y ``.governance/aecb.json``
  (``url`` con ``/v1``, sin ``num_ctx``) y el segmento ``local`` → ``llm`` de ``ui.segments``.
- L-2 Perfiles de shell, L-3 variables de usuario de Windows y L-4 ajustes de Claude Code:
  variables ``AECB_LOCAL_*`` y ``AECB_OLLAMA_URL`` → ``AECB_LLM_*``.
- L-5 Registros MCP ``aecb-local`` de Antigravity y Claude Code: se dan de baja
  (el instalador de ``llm`` registra ``llm``).
- L-6 Estado del repo: ``<git>/aecb-local/`` → ``<git>/llm/``.
- L-0 (manual) Instalar el addon si hay configuración antigua y no está instalado.

Cada cambio deja copia en ``~/.aecb/migrate/llm-<fecha>/``; ``--restore`` deshace
la última migración. Es idempotente: una segunda pasada no encuentra nada.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import shutil
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

ENCODING = "utf-8"
OLD_KEY = "local_model"
NEW_KEY = "llm"
OLD_SERVER = "aecb-local"
OLD_V1_SERVER = "llm"
NEW_SERVER = "aecb-llm"
OLD_SEGMENT = "local"
OLD_V1_DIR = "llm"
NEW_PLUGIN_DIR = "aecb-llm"
DROPPED_KEYS = ("num_ctx",)
KEY_MCP = "mcpServers"
BACKUP_ROOT = Path(".aecb") / "migrate"
BACKUP_PREFIX = "llm-"
MANIFEST = "manifest.json"
RESTORED_SUFFIX = ".restored"
WIN_ENV_KEY = "Environment"

# De más específica a más general: la primera que casa gana.
ENV_RENAMES: Tuple[Tuple[str, str], ...] = (
    ("AECB_LOCAL_MODEL_NAME", "AECB_LLM_TOOL"),
    ("AECB_LOCAL_CODE_MODEL", "AECB_LLM_CODE"),
    ("AECB_LOCAL_AGENT_MODEL", "AECB_LLM_ONLY"),
    ("AECB_LOCAL_FIM_MODEL", "AECB_LLM_FIM"),
    ("AECB_LOCAL_MODEL_URL", "AECB_LLM_URL"),
    ("AECB_LOCAL_MODEL", "AECB_LLM_MODE"),
    ("AECB_OLLAMA_URL", "AECB_LLM_URL"),
    ("AECB_LOCAL_", "AECB_LLM_"),
)
DROPPED_ENV = frozenset({"AECB_LOCAL_NUM_CTX"})
OLD_NAMES = re.compile(r"aecb-local|local_model|local_run|local_status|AECB_LOCAL_|AECB_OLLAMA_URL")
_ENV_TOKEN = re.compile(r"\b(?:AECB_LOCAL_[A-Z0-9_]*|AECB_OLLAMA_URL)\b")


def new_env_name(name: str) -> Optional[str]:
    """Nombre nuevo de una variable antigua; ``None`` si no es antigua o desaparece."""
    if name in DROPPED_ENV:
        return None
    for old, new in ENV_RENAMES:
        if name == old or (old.endswith("_") and name.startswith(old)):
            return new if name == old else new + name[len(old):]
    return None


def rename_env_text(text: str) -> str:
    """Renombra las variables antiguas en un perfil de shell; las que desaparecen se comentan."""
    lines = []
    for line in text.splitlines(keepends=True):
        if any(name in line for name in DROPPED_ENV) and not line.lstrip().startswith("#"):
            lines.append("# (llm: ya no se usa) " + line)
            continue
        lines.append(_ENV_TOKEN.sub(lambda m: new_env_name(m.group(0)) or m.group(0), line))
    return "".join(lines)


def migrate_section(old: Dict[str, Any], current: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """``local_model`` → ``llm``: ``url`` con ``/v1``, sin ``num_ctx``; lo que ya hay en ``llm`` gana."""
    merged = {k: v for k, v in old.items() if k not in DROPPED_KEYS}
    url = str(merged.get("url") or "").strip().rstrip("/")
    if url:
        merged["url"] = url if url.endswith("/v1") else url + "/v1"
    merged.update(current or {})
    return merged


def migrate_config(data: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
    """Devuelve (datos migrados, si cambió algo) para ``env.json`` o ``aecb.json``."""
    out = dict(data)
    changed = False
    if isinstance(out.get(OLD_KEY), dict):
        current = out.get(NEW_KEY) if isinstance(out.get(NEW_KEY), dict) else {}
        out[NEW_KEY] = migrate_section(out.pop(OLD_KEY), current)
        changed = True
    ui = out.get("ui")
    segments = ui.get("segments") if isinstance(ui, dict) else None
    if isinstance(segments, list) and OLD_SEGMENT in segments:
        out["ui"] = {**ui, "segments": [NEW_KEY if s == OLD_SEGMENT else s for s in segments]}
        changed = True
    return out, changed


# --------------------------------------------------------------------------- copia y restauración

@dataclass
class Backup:
    """Copias de lo que la migración cambia, para ``--restore``."""
    root: Path
    entries: List[Dict[str, Any]] = field(default_factory=list)

    @classmethod
    def new(cls, home: Path) -> "Backup":
        return cls(home / BACKUP_ROOT / f"{BACKUP_PREFIX}{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}")

    def _save(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / MANIFEST).write_text(json.dumps(self.entries, indent=2, ensure_ascii=False), encoding=ENCODING)

    def file(self, path: Path) -> None:
        copy = self.root / "files" / str(len(self.entries))
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, copy)
        self.entries.append({"kind": "file", "path": str(path), "copy": str(copy)})
        self._save()

    def moved(self, src: Path, dst: Path) -> None:
        self.entries.append({"kind": "move", "src": str(src), "dst": str(dst)})
        self._save()

    def env(self, old: Dict[str, str], renamed: Dict[str, str]) -> None:
        self.entries.append({"kind": "winenv", "old": old, "renamed": renamed})
        self._save()


def latest_backup(home: Path) -> Optional[Path]:
    base = home / BACKUP_ROOT
    found = sorted(p for p in base.glob(f"{BACKUP_PREFIX}*") if p.is_dir() and not p.name.endswith(RESTORED_SUFFIX)) \
        if base.is_dir() else []
    return found[-1] if found else None


def restore(home: Path, set_env: Optional[Callable[[Dict[str, str], Dict[str, str]], None]] = None) -> List[str]:
    """Deshace la última migración ``llm``. Devuelve lo hecho (vacío si no hay copia)."""
    folder = latest_backup(home)
    if folder is None:
        return []
    entries = json.loads((folder / MANIFEST).read_text(encoding=ENCODING))
    done: List[str] = []
    for entry in reversed(entries):
        if entry["kind"] == "file":
            shutil.copy2(entry["copy"], entry["path"])
            done.append(f"{entry['path']} restaurado.")
        elif entry["kind"] == "move" and Path(entry["dst"]).exists() and not Path(entry["src"]).exists():
            shutil.move(entry["dst"], entry["src"])
            done.append(f"{entry['dst']} → {entry['src']}.")
        elif entry["kind"] == "winenv" and set_env is not None:
            set_env(entry["old"], entry["renamed"])
            done.append(f"{len(entry['old'])} variables de usuario restauradas.")
    folder.rename(folder.with_name(folder.name + RESTORED_SUFFIX))
    return done


# --------------------------------------------------------------------------- pasos

def _read_json(path: Path) -> Optional[Dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding=ENCODING))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_json(path: Path, data: Dict[str, Any]) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding=ENCODING)


@dataclass
class Context:
    """Lo que necesitan los pasos: rutas, entorno, copia compartida y el constructor de pasos."""
    home: Path
    repo: Optional[Path]
    environ: Dict[str, str]
    make_step: Callable[..., Any]
    backup: Optional[Backup] = None

    def keep(self) -> Backup:
        if self.backup is None:
            self.backup = Backup.new(self.home)
        return self.backup


def _config_files(ctx: Context) -> List[Path]:
    files: List[Path] = []
    env_dir = (ctx.environ.get("AECB_ENV_DIR") or "").strip()
    if env_dir:
        files.append(Path(env_dir).expanduser() / "aecb" / "env.json")
    if ctx.repo is not None:
        files.append(ctx.repo / ".governance" / "aecb.json")
    return files


def config_steps(ctx: Context) -> List[Any]:
    steps = []
    for path in _config_files(ctx):
        data = _read_json(path)
        if data is None or not migrate_config(data)[1]:
            continue

        def apply(path: Path = path) -> str:
            ctx.keep().file(path)
            _write_json(path, migrate_config(_read_json(path) or {})[0])
            return f"{path}: {OLD_KEY} → {NEW_KEY}."

        steps.append(ctx.make_step("L-1", "Configuración del conector", f"{path}: {OLD_KEY} → {NEW_KEY} "
                                   "(url con /v1, sin num_ctx; segmento local → llm).", apply))
    return steps


def profile_steps(ctx: Context, profiles: Sequence[str]) -> List[Any]:
    steps = []
    for rel in profiles:
        path = ctx.home / rel
        try:
            text = path.read_text(encoding=ENCODING)
        except (OSError, UnicodeDecodeError):
            continue
        if rename_env_text(text) == text:
            continue

        def apply(path: Path = path) -> str:
            ctx.keep().file(path)
            path.write_text(rename_env_text(path.read_text(encoding=ENCODING)), encoding=ENCODING)
            return f"{path}: variables del conector renombradas."

        steps.append(ctx.make_step("L-2", "Perfil de shell", f"{path}: AECB_LOCAL_*/AECB_OLLAMA_URL → AECB_LLM_*.",
                                   apply))
    return steps


def renamed_env(old: Dict[str, str]) -> Dict[str, str]:
    """{nombre nuevo: valor} para las variables antiguas que siguen existiendo."""
    out: Dict[str, str] = {}
    for name, value in old.items():
        new = new_env_name(name)
        if new:
            out.setdefault(new, value)
    return out


def windows_env_steps(ctx: Context, read_env: Callable[[], Dict[str, str]],
                      write_env: Callable[[Dict[str, str], Dict[str, str]], None]) -> List[Any]:
    try:
        old = {k: v for k, v in read_env().items() if OLD_NAMES.search(k)}
    except OSError:
        return []
    if not old:
        return []

    def apply() -> str:
        new = renamed_env(old)
        ctx.keep().env(old, new)
        write_env(new, old)
        return f"{len(old)} variables de usuario del conector renombradas. Abre una terminal nueva."

    return [ctx.make_step("L-3", "Variables de usuario de Windows", ", ".join(sorted(old)) + " → AECB_LLM_*", apply)]


def claude_settings_steps(ctx: Context) -> List[Any]:
    path = ctx.home / ".claude" / "settings.json"
    block = (_read_json(path) or {}).get("env")
    old = [k for k in block if OLD_NAMES.search(k)] if isinstance(block, dict) else []
    if not old:
        return []

    def apply() -> str:
        ctx.keep().file(path)
        fresh = _read_json(path) or {}
        env_block = fresh.get("env", {})
        for key in old:
            value = env_block.pop(key, None)
            new = new_env_name(key)
            if new and value is not None:
                env_block.setdefault(new, value)
        _write_json(path, fresh)
        return f"{path}: {len(old)} variables del conector renombradas."

    return [ctx.make_step("L-4", "Ajustes de Claude Code", f"{path}: {', '.join(old)}.", apply)]


def _migrate_mcp_entry(servers: Dict[str, Any]) -> bool:
    changed = False
    if OLD_SERVER in servers:
        servers.pop(OLD_SERVER, None)
        changed = True
    legacy = servers.pop(OLD_V1_SERVER, None)
    if isinstance(legacy, dict):
        args = legacy.get("args")
        if isinstance(args, list):
            legacy["args"] = [
                str(a).replace(f"/{OLD_V1_DIR}/", f"/{NEW_PLUGIN_DIR}/").replace(f"\\{OLD_V1_DIR}\\", f"\\{NEW_PLUGIN_DIR}\\")
                for a in args
            ]
        servers.setdefault(NEW_SERVER, legacy)
        changed = True
    return changed


def mcp_steps(ctx: Context) -> List[Any]:
    steps = []
    for path, label in ((ctx.home / ".gemini" / "antigravity" / "mcp_config.json", "Antigravity"),
                        (ctx.home / ".claude.json", "Claude Code")):
        servers = (_read_json(path) or {}).get(KEY_MCP)
        if not isinstance(servers, dict) or (OLD_SERVER not in servers and OLD_V1_SERVER not in servers):
            continue

        def apply(path: Path = path) -> str:
            ctx.keep().file(path)
            fresh = _read_json(path) or {}
            mcp_map = fresh.setdefault(KEY_MCP, {})
            _migrate_mcp_entry(mcp_map)
            _write_json(path, fresh)
            return f"Servidor MCP migrado a '{NEW_SERVER}' en {path}."

        steps.append(ctx.make_step("L-5", f"Servidor MCP anterior del conector ({label})",
                                   f"{path}: migra a '{NEW_SERVER}'.", apply))
    return steps


def plugin_dir_steps(ctx: Context, merge: Callable[[Path, Path], List[str]]) -> List[Any]:
    plugins = ctx.home / ".gemini" / "config" / "plugins"
    src, dst = plugins / OLD_V1_DIR, plugins / NEW_PLUGIN_DIR
    if not src.is_dir():
        return []

    def apply() -> str:
        moved_whole = not dst.exists()
        conflicts = merge(src, dst)
        if moved_whole:
            ctx.keep().moved(src, dst)
        return f"{src} → {dst}" + (f"; {len(conflicts)} ficheros distintos sin mover." if conflicts else ".")

    return [ctx.make_step("L-7", f"Carpeta addon {OLD_V1_DIR} → {NEW_PLUGIN_DIR}", f"{src} → {dst}.", apply)]


def state_steps(ctx: Context, common_dir: Optional[Path], merge: Callable[[Path, Path], List[str]]) -> List[Any]:
    if common_dir is None:
        return []
    old_dirs = [common_dir / name for name in (OLD_SERVER, OLD_V1_SERVER) if (common_dir / name).is_dir()]
    if not old_dirs:
        return []
    src, dst = old_dirs[0], common_dir / NEW_SERVER

    def apply() -> str:
        moved_whole = not dst.exists()
        conflicts: List[str] = []
        for candidate in old_dirs:
            conflicts.extend(merge(candidate, dst))
        if moved_whole and len(old_dirs) == 1:
            ctx.keep().moved(src, dst)
        return f"{src} → {dst}" + (f"; {len(conflicts)} ficheros distintos sin mover." if conflicts else ".")

    return [ctx.make_step("L-6", "Estado del conector en el repo", f"{src} → {dst}", apply)]


def install_step(ctx: Context, found_old: bool, addon_found: bool) -> List[Any]:
    if not found_old or addon_found:
        return []
    return [ctx.make_step("L-0", f"Addon {NEW_PLUGIN_DIR}", f"Había configuración anterior del conector y {NEW_PLUGIN_DIR} no está "
                          f"instalado: instálalo con install.ps1 -Target {NEW_PLUGIN_DIR} (o install.sh {NEW_PLUGIN_DIR}).")]
