#!/usr/bin/env python3
"""
Registro de harnesses de aecb (harness_registry.py).

La raíz del repositorio es genérica y no se instala. Cada harness (Antigravity,
Claude Code y los que se añadan) vive en ``aecb-<id>/`` y se declara en
``harnesses.json``: carpeta, manifiesto, hooks, si lleva espejo generado y qué
ficheros o eventos de hook implementan cada capacidad común. Añadir un harness
es añadir una entrada y su carpeta; el núcleo no cambia.

Evidencias de ``implements`` (relativas a la carpeta del harness):
``hook:<Evento>`` (el fichero de hooks declara ese evento) y ``file:<ruta>``.

``addons``: plugins opcionales que no son un harness (p. ej. ``llm``). Cada
uno trae un manifiesto por harness (paridad), la misma versión en todos y, si
expone un servidor MCP, el script y su registro en cada ``mcp_configs``.
Los plugins de harness funcionan sin ellos.

Solo stdlib. Se espeja en claude/scripts/py/ mediante sync_harness.py.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import sys
from typing import Dict, List, Mapping, Optional, Tuple

REGISTRY_FILE = "harnesses.json"
EVIDENCE_HOOK = "hook:"
EVIDENCE_FILE = "file:"
CLAUDE_MARKERS: Tuple[str, ...] = ("CLAUDE_PLUGIN_ROOT", "CLAUDECODE")
HARNESS_CLAUDE = "claude"
HARNESS_AGY = "agy"


def current_harness(environ: Optional[Mapping[str, str]] = None, here: Optional[Path] = None) -> str:
    """Detecta el harness activo (claude vs agy) por variables de entorno y scripts hermanos."""
    env = os.environ if environ is None else environ
    if any(env.get(marker) for marker in CLAUDE_MARKERS):
        return HARNESS_CLAUDE
    base = Path(__file__).resolve().parent if here is None else here
    if (base / "doctor_claude.py").is_file() and not (base / "doctor_agy.py").is_file():
        return HARNESS_CLAUDE
    return HARNESS_AGY


@dataclass(frozen=True)
class Harness:
    """Una implementación aecb-<id>."""
    id: str
    name: str
    dir: str
    plugin_id: str
    manifest: str
    hooks: str
    mirror: bool = False
    pack_prefix: str = ""
    marketplace: str = ""
    install_dir: str = ""
    plugin_root_var: str = ""
    implements: Dict[str, Tuple[str, ...]] = field(default_factory=dict)

    def root(self, repo_root: Path) -> Path:
        return repo_root / self.dir


@dataclass(frozen=True)
class Addon:
    """Plugin opcional con una variante por harness (manifiesto, hooks y registro MCP)."""
    id: str
    dir: str
    plugin_id: str
    manifests: Dict[str, str]
    hooks: Dict[str, str] = field(default_factory=dict)
    mcp_server: str = ""
    server_script: str = ""
    mcp_configs: Dict[str, str] = field(default_factory=dict)
    install_dirs: Dict[str, str] = field(default_factory=dict)

    def root(self, repo_root: Path) -> Path:
        return repo_root / self.dir


@dataclass(frozen=True)
class Registry:
    capabilities: Tuple[str, ...]
    harnesses: Dict[str, Harness]
    asymmetries: Dict[str, Dict[str, str]]
    addons: Dict[str, Addon] = field(default_factory=dict)

    def mirrored(self) -> List[Harness]:
        return [h for h in self.harnesses.values() if h.mirror]

    def get(self, harness_id: str) -> Harness:
        if harness_id not in self.harnesses:
            raise KeyError(f"harness desconocido '{harness_id}' (disponibles: {', '.join(sorted(self.harnesses))})")
        return self.harnesses[harness_id]


def _harness(harness_id: str, data: Dict[str, object]) -> Harness:
    implements = data.get("implements") or {}
    return Harness(
        id=harness_id,
        name=str(data.get("name", harness_id)),
        dir=str(data["dir"]),
        plugin_id=str(data.get("plugin_id", data["dir"])),
        manifest=str(data["manifest"]),
        hooks=str(data["hooks"]),
        mirror=bool(data.get("mirror", False)),
        pack_prefix=str(data.get("pack_prefix", "")),
        marketplace=str(data.get("marketplace", "")),
        install_dir=str(data.get("install_dir", "")),
        plugin_root_var=str(data.get("plugin_root_var", "")),
        implements={str(k): tuple(str(e) for e in v) for k, v in dict(implements).items()},
    )


def _str_map(value: object) -> Dict[str, str]:
    return {str(k): str(v) for k, v in dict(value or {}).items()}  # type: ignore[call-overload]


def _addon(addon_id: str, data: Dict[str, object]) -> Addon:
    return Addon(
        id=addon_id,
        dir=str(data["dir"]),
        plugin_id=str(data.get("plugin_id", data["dir"])),
        manifests=_str_map(data.get("manifests")),
        hooks=_str_map(data.get("hooks")),
        mcp_server=str(data.get("mcp_server", "")),
        server_script=str(data.get("server_script", "")),
        mcp_configs=_str_map(data.get("mcp_configs")),
        install_dirs=_str_map(data.get("install_dirs")),
    )


def load(repo_root: Path) -> Registry:
    """Lee harnesses.json; ValueError si falta o es inválido."""
    path = repo_root / REGISTRY_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"No se pudo leer '{REGISTRY_FILE}': {exc}") from exc
    harnesses = {str(k): _harness(str(k), v) for k, v in dict(data.get("harnesses") or {}).items()}
    if not harnesses:
        raise ValueError(f"'{REGISTRY_FILE}' no declara ningún harness.")
    return Registry(
        capabilities=tuple(str(c) for c in data.get("capabilities") or ()),
        harnesses=harnesses,
        asymmetries={str(k): dict(v) for k, v in dict(data.get("asymmetries") or {}).items()},
        addons={str(k): _addon(str(k), v) for k, v in dict(data.get("addons") or {}).items()},
    )


def hook_events(hooks_file: Path) -> List[str]:
    """Eventos declarados en un fichero de hooks (formato Claude {hooks: {Evento: ...}} o agy {grupo: {Evento: ...}})."""
    try:
        data = json.loads(hooks_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict):
        return []
    if isinstance(data.get("hooks"), dict):
        return sorted(data["hooks"])
    events = set()
    for group in data.values():
        if isinstance(group, dict):
            events.update(group)
    return sorted(events)


def _evidence_ok(repo_root: Path, harness: Harness, evidence: str, events: List[str]) -> bool:
    if evidence.startswith(EVIDENCE_HOOK):
        return evidence[len(EVIDENCE_HOOK):] in events
    if evidence.startswith(EVIDENCE_FILE):
        return (harness.root(repo_root) / evidence[len(EVIDENCE_FILE):]).is_file()
    return False


def _manifest_problems(repo_root: Path, harness: Harness) -> List[str]:
    try:
        manifest = json.loads((harness.root(repo_root) / harness.manifest).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        manifest = None
    if not isinstance(manifest, dict):
        return [f"[{harness.id}] falta o es inválido '{harness.dir}/{harness.manifest}'."]
    if manifest.get("name") != harness.plugin_id:
        return [f"[{harness.id}] '{harness.manifest}' tiene name='{manifest.get('name')}', se esperaba '{harness.plugin_id}'."]
    return []


def _capability_problems(repo_root: Path, registry: Registry, harness: Harness, events: List[str]) -> List[str]:
    problems: List[str] = []
    declared_gaps = registry.asymmetries.get(harness.id, {})
    for capability in registry.capabilities:
        evidences = harness.implements.get(capability, ())
        if not evidences and capability not in declared_gaps:
            problems.append(f"[{harness.id}] no implementa la capacidad '{capability}' ni la declara en 'asymmetries'.")
        missing = [e for e in evidences if not _evidence_ok(repo_root, harness, e, events)]
        if missing:
            problems.append(f"[{harness.id}] capacidad '{capability}' sin evidencia: {', '.join(missing)}.")
    return problems


def check_harness(repo_root: Path, registry: Registry, harness: Harness) -> List[str]:
    """Discrepancias de un harness: carpeta, manifiesto, hooks y capacidades comunes."""
    if not harness.root(repo_root).is_dir():
        return [f"[{harness.id}] falta la carpeta '{harness.dir}/'."]
    problems = _manifest_problems(repo_root, harness)
    events = hook_events(harness.root(repo_root) / harness.hooks)
    if not events:
        problems.append(f"[{harness.id}] '{harness.dir}/{harness.hooks}' no declara hooks.")
    return problems + _capability_problems(repo_root, registry, harness, events)


def _read_json(path: Path) -> Optional[Dict[str, object]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _addon_manifest_problems(repo_root: Path, registry: Registry, addon: Addon) -> List[str]:
    tag = f"[addon {addon.id}]"
    problems: List[str] = []
    versions: Dict[str, str] = {}
    for harness_id in registry.harnesses:
        rel = addon.manifests.get(harness_id)
        if not rel:
            problems.append(f"{tag} falta el manifiesto para el harness '{harness_id}' (paridad).")
            continue
        manifest = _read_json(addon.root(repo_root) / rel)
        if manifest is None:
            problems.append(f"{tag} falta o es inválido '{addon.dir}/{rel}'.")
            continue
        if manifest.get("name") != addon.plugin_id:
            problems.append(f"{tag} '{rel}' tiene name='{manifest.get('name')}', se esperaba '{addon.plugin_id}'.")
        versions[rel] = str(manifest.get("version", ""))
    if len(set(versions.values())) > 1:
        problems.append(f"{tag} versiones distintas entre manifiestos: {versions}.")
    return problems


def _addon_mcp_problems(repo_root: Path, addon: Addon) -> List[str]:
    tag = f"[addon {addon.id}]"
    if not addon.mcp_server:
        return []
    problems: List[str] = []
    if not (addon.root(repo_root) / addon.server_script).is_file():
        problems.append(f"{tag} falta el servidor MCP '{addon.dir}/{addon.server_script}'.")
    for harness_id, rel in addon.mcp_configs.items():
        servers = (_read_json(addon.root(repo_root) / rel) or {}).get("mcpServers")
        entry = servers.get(addon.mcp_server) if isinstance(servers, dict) else None
        if not isinstance(entry, dict) or not any(addon.server_script in str(a) for a in entry.get("args") or []):
            problems.append(f"{tag} '{rel}' ({harness_id}) no registra '{addon.mcp_server}' con {addon.server_script}.")
    for harness_id, rel in addon.hooks.items():
        if not hook_events(addon.root(repo_root) / rel):
            problems.append(f"{tag} '{addon.dir}/{rel}' ({harness_id}) no declara hooks.")
    return problems


def check_addon(repo_root: Path, registry: Registry, addon: Addon) -> List[str]:
    """Discrepancias de un addon: carpeta, un manifiesto por harness, misma versión y registro MCP."""
    if not addon.root(repo_root).is_dir():
        return [f"[addon {addon.id}] falta la carpeta '{addon.dir}/'."]
    return _addon_manifest_problems(repo_root, registry, addon) + _addon_mcp_problems(repo_root, addon)


def check(repo_root: Path, registry: Optional[Registry] = None, only: Optional[str] = None) -> List[str]:
    """Discrepancias de un harness (o de todos los del registro y sus addons)."""
    registry = registry or load(repo_root)
    targets = [registry.get(only)] if only else list(registry.harnesses.values())
    problems: List[str] = []
    for harness in targets:
        problems.extend(check_harness(repo_root, registry, harness))
    if not only:
        for addon in registry.addons.values():
            problems.extend(check_addon(repo_root, registry, addon))
    return problems


def main(argv: Optional[List[str]] = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Valida el registro de harnesses de aecb.")
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parent.parent.parent)
    parser.add_argument("--harness", default=None, help="id del harness (por defecto, todos).")
    parsed = parser.parse_args(argv)
    try:
        problems = check(parsed.repo_root.resolve(), only=parsed.harness)
    except (ValueError, KeyError) as exc:
        print(f"[FAIL] {exc}")
        return 1
    for problem in problems:
        print(f"[FAIL] {problem}")
    if not problems:
        print("[PASS] Registro de harnesses coherente.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
