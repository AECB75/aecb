#!/usr/bin/env python3
"""
Balance coste/rendimiento y portabilidad de los candidatos de automejora (self_improve_score.py, #174).

Heurística determinista, sin red ni modelo, sobre lo que ya guarda ``self_improve.py``:

- **Coste** (tokens por sesión): lo que el artefacto cargaría en cada sesión. Una regla se
  carga entera; una skill o un agente, solo su nombre y descripción; un script o un hook,
  casi nada (solo su mensaje).
- **Rendimiento** (tokens ahorrados): ``occurrences × confianza × (paso repetido + aprendizaje)``.
  Cada repetición observada es un paso que el agente tuvo que redescubrir.
- ``ratio = rendimiento / coste``: ``promote`` desde ``2``, ``review`` desde ``1``, ``skip`` por debajo.

Un candidato con rutas absolutas locales o términos de ``consumer_refs`` no es portable:
se descarta antes de puntuar, porque el plugin es agnóstico (DOC-17).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import consumer_refs  # noqa: E402

CHARS_PER_TOKEN = 4
DESCRIPTION_OVERHEAD_TOKENS = 30
RULE_OVERHEAD_TOKENS = 10
RUNTIME_MESSAGE_TOKENS = 5
SAVED_STEP_TOKENS = 200
PROMOTE_RATIO = 2.0
REVIEW_RATIO = 1.0
VERDICT_PROMOTE = "promote"
VERDICT_REVIEW = "review"
VERDICT_SKIP = "skip"
TIER_RULE = "rule"
EAGER_DESCRIPTION_TIERS = frozenset({"skill", "agent"})
LEAK_LOCAL_PATH = "ruta-local"
LEAK_CONSUMER = "consumer_ref"
_LOCAL_PATH = re.compile(r"\b[A-Za-z]:[\\/]|(?<![\w.~-])/(?:home|Users|root|mnt|srv)/|(?<![\w.])~[\\/]")


@dataclass(frozen=True)
class CostPerf:
    cost_tokens: int
    benefit_tokens: int
    ratio: float
    verdict: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _tokens(text: str) -> int:
    return len(text) // CHARS_PER_TOKEN


def cost_tokens(trigger: str, learning: str, tier: str) -> int:
    """Tokens que el artefacto añade a cada sesión según dónde vive."""
    if tier == TIER_RULE:
        return RULE_OVERHEAD_TOKENS + _tokens(trigger) + _tokens(learning)
    if tier in EAGER_DESCRIPTION_TIERS:
        return DESCRIPTION_OVERHEAD_TOKENS + _tokens(trigger)
    return RUNTIME_MESSAGE_TOKENS


def evaluate(candidate: Any, tier: Optional[str] = None) -> CostPerf:
    """Coste, rendimiento, ratio y veredicto de un ``PromotionCandidate``."""
    chosen = tier or candidate.recommended_tier
    cost = cost_tokens(candidate.trigger, candidate.learning, chosen)
    per_hit = SAVED_STEP_TOKENS + _tokens(candidate.learning)
    benefit = int(candidate.occurrences * float(candidate.confidence) * per_hit)
    ratio = round(benefit / max(1, cost), 2)
    verdict = VERDICT_PROMOTE if ratio >= PROMOTE_RATIO else VERDICT_REVIEW if ratio >= REVIEW_RATIO else VERDICT_SKIP
    return CostPerf(cost, benefit, ratio, verdict)


def leaks(text: str, terms: Sequence[str] = ()) -> List[str]:
    """Motivos por los que ``text`` no es portable: rutas locales y referencias a consumidores."""
    found: List[str] = []
    if _LOCAL_PATH.search(text):
        found.append(LEAK_LOCAL_PATH)
    normal = text.lower().replace("\\", "/")
    found.extend(consumer_refs.generic_hits("", normal))
    if any(term.lower() in normal for term in terms if term):
        found.append(LEAK_CONSUMER)
    return list(dict.fromkeys(found))


def candidate_leaks(candidate: Any, terms: Sequence[str] = ()) -> List[str]:
    return leaks(f"{candidate.candidate_id}\n{candidate.trigger}\n{candidate.learning}", terms)


def consumer_terms(repo_root: Path) -> Tuple[str, ...]:
    """Términos de ``consumer_refs`` de las capas de proyecto y entorno; vacío si no se pueden leer."""
    try:
        return consumer_refs.declared_terms(repo_root)
    except Exception:  # noqa: BLE001 - la configuración rota no debe parar el descubrimiento
        return ()


def rank(candidates: Sequence[Any], terms: Sequence[str] = ()) -> List[Tuple[Any, CostPerf]]:
    """Candidatos portables con su balance, del mejor ratio al peor."""
    scored = [(c, evaluate(c)) for c in candidates if not candidate_leaks(c, terms)]
    return sorted(scored, key=lambda pair: (-pair[1].ratio, pair[0].candidate_id))
