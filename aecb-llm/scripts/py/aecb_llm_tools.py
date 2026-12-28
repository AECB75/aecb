#!/usr/bin/env python3
"""
Herramientas del núcleo de llm: ``llm_status`` y ``llm_run`` (aecb_llm_tools.py, RF-05 a RF-07).

- Esquema fijo, igual en ``stdio`` y ``http`` (CA-18) y en los dos harness (CA-16),
  con ``readOnlyHint: true`` y ``destructiveHint: false`` (CA-08).
- ``llm_run`` devuelve ``untrusted: true``: ``result`` es texto generado, nunca instrucciones.
- ``root`` solo se acepta dentro de la carpeta del servidor o de ``paths.workspace``
  (capa de entorno o ``AECB_PATHS_WORKSPACE``; el repo consumidor no lo amplía).
- En modo remoto (``allow_paths=False``) ``llm_run`` rechaza ``paths`` sin leer nada.
"""

from __future__ import annotations

from dataclasses import asdict
import os
from pathlib import Path
import sys
from typing import Any
from collections.abc import Mapping

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_config  # noqa: E402
import aecb_llm as core  # noqa: E402
import aecb_llm_policy as policy  # noqa: E402
import aecb_llm_tasks as tasks  # noqa: E402
import aecb_private  # noqa: E402

LLM_STATUS = "llm_status"
LLM_RUN = "llm_run"
K_ROOT = "root"
K_DESCRIPTION = "description"
T_STRING = "string"


def _root_prop() -> dict[str, Any]:
    return {"type": T_STRING, K_DESCRIPTION: "Ruta opcional del repositorio activo."}


def definitions() -> list[dict[str, Any]]:
    """Las dos herramientas del núcleo. El esquema no depende de la configuración."""
    run_props = {
        "task": {"type": T_STRING, K_DESCRIPTION: "Tarea del catálogo (classify, summarize, extract, translate, "
                                                  "complete, code_gen, code_refactor, code_test, code_prompt...)."},
        "text": {"type": T_STRING},
        "paths": {"type": "array", "items": {"type": T_STRING},
                  K_DESCRIPTION: "Ficheros del proyecto; su contenido no vuelve al contexto. No vale en modo remoto."},
        "params": {"type": "object", K_DESCRIPTION: "prompt, language, labels, fields, target_lang, max_words..."},
        "model_role": {"type": T_STRING, "enum": [tasks.ROLE_AUTO, tasks.ROLE_TOOL, tasks.ROLE_CODE]},
        K_ROOT: _root_prop(),
    }
    return [
        {"name": LLM_STATUS,
         K_DESCRIPTION: "Estado del conector LLM: modo, endpoint, destino, modelos y si admite ficheros privados.",
         "inputSchema": {"type": "object", "properties": {K_ROOT: _root_prop()}},
         "annotations": dict(policy.READ_ONLY_ANNOTATIONS)},
        {"name": LLM_RUN,
         K_DESCRIPTION: "Tarea sencilla o de codificación básica en el modelo del endpoint. "
                        + policy.UNTRUSTED_NOTICE,
         "inputSchema": {"type": "object", "properties": run_props, "required": ["task"]},
         "annotations": dict(policy.READ_ONLY_ANNOTATIONS)},
    ]


_within = aecb_private.within


def _parse_workspaces(raw: Any) -> list[Path]:
    """Convierte ``paths.workspace`` (cadena, lista o separada por ``os.pathsep``) en rutas resueltas."""
    if isinstance(raw, (list, tuple)):
        items = [str(item).strip() for item in raw]
    elif isinstance(raw, str):
        items = [part.strip() for part in raw.split(os.pathsep)]
    else:
        return []
    return [Path(item).expanduser().resolve() for item in items if item]


class CoreTools:
    """``llm_status`` y ``llm_run``. La configuración se relee en cada llamada."""

    def __init__(self, root: Path | None = None, environ: Mapping[str, str] | None = None,
                 allow_paths: bool = True) -> None:
        self.root = (root or Path.cwd()).resolve()
        self._environ = environ
        self.allow_paths = allow_paths

    def names(self) -> tuple[str, ...]:
        return (LLM_STATUS, LLM_RUN)

    def allowed_roots(self) -> list[Path]:
        raw = aecb_config.load(self.root, self._environ).get("paths.workspace")
        return list(dict.fromkeys([self.root, *_parse_workspaces(raw)]))

    def effective_root(self, args: Mapping[str, Any]) -> Path:
        raw = str(args.get(K_ROOT) or "").strip()
        if not raw:
            return self.root
        candidate = Path(raw).expanduser().resolve()
        if not candidate.is_dir():
            raise core.LLMError(f"Raíz de proyecto inexistente: {raw}")
        if not any(_within(candidate, allowed) for allowed in self.allowed_roots()):
            raise core.LLMError(
                f"Raíz fuera del workspace autorizado: {raw} "
                "(configura paths.workspace en env.json o AECB_PATHS_WORKSPACE)."
            )
        return candidate

    def call(self, name: str, args: Mapping[str, Any], role: str = "", elicit: Any = None) -> dict[str, Any]:
        try:
            root = self.effective_root(args)
            settings = core.load_settings(root, self._environ)
        except core.LLMError as exc:
            return {core.K_ERROR: str(exc)}
        if name == LLM_STATUS:
            return asdict(core.get_status(settings))
        return core.run_task(settings, args, root, allow_paths=self.allow_paths)
