#!/usr/bin/env python3
"""
Modo de operación del harness (workflow_mode.py, #175).

- ``manual`` (por defecto): guardarraíl de confirmación antes de cada commit, push, PR,
  merge o acción destructiva (``hook_mode_guard.py``), y la fase 4 pregunta antes de publicar.
- ``auto``: commit, push y PR sin preguntar; ``complete_task_pr.py`` fusiona solo si el
  gate de calidad (``ci_local.py`` + ``checks`` del repo) sale en verde (``exit 0``).

Se lee de ``workflow.mode`` con ``aecb_config`` (``AECB_WORKFLOW_MODE``, proyecto, entorno).
El repo consumidor puede no ser de confianza, así que la capa de proyecto solo puede
**endurecer**: ``auto`` vale desde la variable o desde ``env.json``, nunca desde
``.governance/aecb.json``; y un ``manual`` del proyecto manda sobre todo lo demás.
Un valor desconocido cuenta como ``manual``.

Uso:
  python scripts/py/workflow_mode.py            # imprime el modo efectivo
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Mapping, Optional

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_config  # noqa: E402

KEY = "workflow.mode"
ENV_VAR = aecb_config.env_var_name(KEY)
MODE_MANUAL = "manual"
MODE_AUTO = "auto"
MODES = (MODE_MANUAL, MODE_AUTO)
TRUSTED_LAYERS = frozenset({aecb_config.LAYER_VAR, aecb_config.LAYER_ENV})


def resolve(start: Optional[Path] = None, environ: Optional[Mapping[str, str]] = None) -> str:
    """Modo efectivo: ``auto`` solo desde una capa de confianza y sin ``manual`` en el proyecto."""
    try:
        cfg = aecb_config.load(start, environ)
        values = [(str(value).strip().lower(), layer) for value, layer in cfg.values(KEY)]
    except (aecb_config.ConfigError, OSError, ValueError):
        return MODE_MANUAL
    if any(value == MODE_MANUAL for value, layer in values if layer == aecb_config.LAYER_PROJECT):
        return MODE_MANUAL
    trusted = [value for value, layer in values if layer in TRUSTED_LAYERS]
    return MODE_AUTO if trusted and trusted[0] == MODE_AUTO else MODE_MANUAL


def is_auto(start: Optional[Path] = None, environ: Optional[Mapping[str, str]] = None) -> bool:
    return resolve(start, environ) == MODE_AUTO


if __name__ == "__main__":
    print(resolve(Path.cwd()))
