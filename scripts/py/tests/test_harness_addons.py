#!/usr/bin/env python3
"""Pruebas de la sección ``addons`` de harnesses.json (llm, RF-15, CA-16)."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_SCRIPTS_DIR = _REPO_ROOT / "scripts" / "py"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import harness_registry as reg  # noqa: E402


def test_real_registry_declares_llm_addon_and_no_local_capability() -> None:
    registry = reg.load(_REPO_ROOT)
    assert not any(c.startswith("local") for c in registry.capabilities)
    addon = registry.addons["aecb-llm"]
    assert addon.plugin_id == "aecb-llm" and set(addon.manifests) == set(registry.harnesses)
    assert reg.check_addon(_REPO_ROOT, registry, addon) == []


def _copy(tmp_path: Path) -> Path:
    root = tmp_path / "r"
    root.mkdir()
    shutil.copy2(_REPO_ROOT / "harnesses.json", root / "harnesses.json")
    shutil.copytree(_REPO_ROOT / "aecb-llm", root / "aecb-llm",
                    ignore=shutil.ignore_patterns("__pycache__", "tests"))
    return root


def _problems(root: Path) -> list:
    registry = reg.load(root)
    return reg.check_addon(root, registry, registry.addons["aecb-llm"])


def test_addon_detects_version_name_and_registration_drift(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    assert _problems(root) == []
    manifest = root / "aecb-llm" / "plugin.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    manifest.write_text(json.dumps({**data, "version": "9.9.9", "name": "otro"}), encoding="utf-8")
    (root / "aecb-llm" / ".mcp.json").write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
    (root / "aecb-llm" / "hooks.json").write_text("{}", encoding="utf-8")
    problems = " ".join(_problems(root))
    assert "versiones distintas" in problems and "name='otro'" in problems
    assert "no registra 'aecb-llm'" in problems and "no declara hooks" in problems


def test_addon_missing_folder_manifest_or_script(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    (root / "aecb-llm" / "scripts" / "py" / "aecb_llm_mcp.py").unlink()
    (root / "aecb-llm" / ".claude-plugin" / "plugin.json").unlink()
    problems = " ".join(_problems(root))
    assert "falta el servidor MCP" in problems and "falta o es inválido" in problems
    data = json.loads((root / "harnesses.json").read_text(encoding="utf-8"))
    del data["addons"]["aecb-llm"]["manifests"]["agy"]
    (root / "harnesses.json").write_text(json.dumps(data), encoding="utf-8")
    assert any("paridad" in p for p in _problems(root))
    shutil.rmtree(root / "aecb-llm")
    assert _problems(root) == ["[addon aecb-llm] falta la carpeta 'aecb-llm/'."]


def test_real_registry_declares_factory_addon() -> None:
    registry = reg.load(_REPO_ROOT)
    addon = registry.addons["aecb-factory"]
    assert addon.plugin_id == "aecb-factory"
    assert set(addon.manifests) == set(registry.harnesses)
    assert reg.check_addon(_REPO_ROOT, registry, addon) == []
