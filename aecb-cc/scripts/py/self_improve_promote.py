#!/usr/bin/env python3
"""
Descubrimiento de patrones candidatos y promoción controlada con 4 compuertas
para el motor de automejora (self_improve_promote.py).
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
from typing import Any, Dict, List, Optional, Sequence, Tuple

_SCRIPT_DIR: str = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from instinct_manager import (
    DEFAULT_DOMAIN,
    SCOPE_ALL,
    SCOPE_GLOBAL,
    SCOPE_PROJECT,
    Instinct,
    check_prompt_injection,
    list_instincts,
    resolve_plugin_data_dir,
    sanitize_slug,
)
from security_audit import scan_agentshield_hooks, scan_agentshield_skills
from self_improve_capture import (
    DEFAULT_LIMIT,
    DEFAULT_MIN_OCCURRENCES,
    DIR_AGENTS,
    DIR_INSTINCTS,
    KEY_CANDIDATE_ID,
    KEY_COMMAND,
    KEY_CONFIDENCE,
    KEY_DOMAIN,
    KEY_LEARNING,
    KEY_OCCURRENCES,
    KEY_SCOPE,
    KEY_SOURCES,
    KEY_TRIGGER,
    OBSERVATIONS_FILENAME,
    PROPOSALS_SUBDIR,
    SKILL_MD_FILENAME,
    STATUS_GATE_FAILED,
    STATUS_NOT_FOUND,
    STATUS_PENDING_CONFIRMATION,
    STATUS_PROMOTED,
    TIER_HOOK,
    TIER_RULE,
    TIER_SCRIPT,
    TIER_SKILL,
    VALID_TIERS,
    PromotionCandidate,
    PromotionResult,
    _load_observations,
    _parse_observation_file,
    _plugin_data_env,
)
import self_improve_score as cost_perf
from workspace_audit import (
    MAX_RULE_FILE_BYTES,
    MAX_SKILL_DESC,
    audit_rules,
    audit_skills,
)


def _recommend_tier(domain: str, learning: str) -> str:
    lowered = f"{domain} {learning}".lower()
    if "hook" in lowered or "pretooluse" in lowered or "posttooluse" in lowered:
        return TIER_HOOK
    if "script" in lowered or "cli" in lowered or "automat" in lowered:
        return TIER_SCRIPT
    return TIER_SKILL


def _merge_observations_into_buckets(
    observations: Sequence[Dict[str, Any]],
    grouped: Dict[str, Dict[str, Any]],
) -> None:
    for obs in observations:
        cid = sanitize_slug(str(obs.get("id") or "candidate"))
        bucket = grouped.setdefault(
            cid,
            {
                KEY_CANDIDATE_ID: cid,
                KEY_TRIGGER: str(obs.get(KEY_TRIGGER) or DEFAULT_DOMAIN),
                KEY_LEARNING: str(obs.get(KEY_LEARNING) or ""),
                KEY_DOMAIN: str(obs.get(KEY_DOMAIN) or DEFAULT_DOMAIN),
                KEY_SCOPE: str(obs.get(KEY_SCOPE) or SCOPE_PROJECT),
                KEY_OCCURRENCES: 0,
                KEY_CONFIDENCE: 0.75,
                KEY_SOURCES: set(),
            },
        )
        bucket[KEY_OCCURRENCES] += 1
        bucket[KEY_CONFIDENCE] = min(0.98, round(bucket[KEY_CONFIDENCE] + 0.05, 2))
        bucket[KEY_SOURCES].add(OBSERVATIONS_FILENAME)


def _merge_instincts_into_buckets(
    instincts: Sequence[Instinct],
    grouped: Dict[str, Dict[str, Any]],
) -> None:
    for inst in instincts:
        bucket = grouped.setdefault(
            inst.instinct_id,
            {
                KEY_CANDIDATE_ID: inst.instinct_id,
                KEY_TRIGGER: inst.trigger,
                KEY_LEARNING: inst.learning,
                KEY_DOMAIN: inst.domain,
                KEY_SCOPE: inst.scope,
                KEY_OCCURRENCES: 0,
                KEY_CONFIDENCE: inst.confidence,
                KEY_SOURCES: set(),
            },
        )
        bucket[KEY_OCCURRENCES] = max(bucket[KEY_OCCURRENCES], inst.occurrences)
        bucket[KEY_CONFIDENCE] = max(bucket[KEY_CONFIDENCE], inst.confidence)
        bucket[KEY_SOURCES].add(inst.file_path.name)


def discover_candidates(
    repo_root: Path,
    scope: str = SCOPE_ALL,
    min_occurrences: int = DEFAULT_MIN_OCCURRENCES,
    limit: int = DEFAULT_LIMIT,
    tier_filter: Optional[str] = None,
    plugin_data_dir: Optional[Path] = None,
) -> List[PromotionCandidate]:
    """Analiza observaciones e instintos, deduplicando patrones recurrentes (>= min_occurrences)."""
    grouped: Dict[str, Dict[str, Any]] = {}
    _merge_observations_into_buckets(_load_observations(repo_root, scope, plugin_data_dir), grouped)

    with _plugin_data_env(plugin_data_dir):
        instincts = list_instincts(repo_root, scope=scope)
    _merge_instincts_into_buckets(instincts, grouped)

    candidates: List[PromotionCandidate] = []
    terms = cost_perf.consumer_terms(repo_root)
    for item in grouped.values():
        if item[KEY_OCCURRENCES] < min_occurrences:
            continue
        if cost_perf.leaks(f"{item[KEY_CANDIDATE_ID]}\n{item[KEY_TRIGGER]}\n{item[KEY_LEARNING]}", terms):
            continue
        rec_tier = _recommend_tier(item[KEY_DOMAIN], item[KEY_LEARNING])
        if tier_filter and rec_tier != tier_filter:
            continue
        candidates.append(
            PromotionCandidate(
                candidate_id=item[KEY_CANDIDATE_ID],
                trigger=item[KEY_TRIGGER],
                learning=item[KEY_LEARNING],
                domain=item[KEY_DOMAIN],
                scope=item[KEY_SCOPE],
                occurrences=item[KEY_OCCURRENCES],
                confidence=item[KEY_CONFIDENCE],
                recommended_tier=rec_tier,
                sources=tuple(sorted(item[KEY_SOURCES])),
            )
        )

    candidates.sort(key=lambda c: (-c.occurrences, -c.confidence, c.candidate_id))
    return candidates[: max(1, limit)]


def _render_draft_artifact(
    candidate: PromotionCandidate,
    target_tier: str,
    custom_description: Optional[str] = None,
) -> str:
    if custom_description is not None:
        desc = custom_description
    else:
        raw_desc = f"Use when {candidate.trigger}. {candidate.learning}"
        desc = raw_desc[: MAX_SKILL_DESC - 3].rstrip() + "..." if len(raw_desc) > MAX_SKILL_DESC else raw_desc

    if target_tier == TIER_SKILL:
        return (
            f"---\n"
            f"name: {candidate.candidate_id}\n"
            f'description: "{desc}"\n'
            f"---\n\n"
            f"# {candidate.candidate_id}\n\n"
            f"## When to Activate\n\n"
            f"- Trigger: `{candidate.trigger}`\n"
            f"- Domain: `{candidate.domain}`\n\n"
            f"## Guidance\n\n"
            f"{candidate.learning}\n"
        )

    if target_tier == TIER_RULE:
        return (
            f"## Rule: {candidate.candidate_id} ({candidate.domain})\n\n"
            f"- **Trigger**: `{candidate.trigger}`\n"
            f"- **Directive**: {candidate.learning}\n"
        )

    if target_tier == TIER_HOOK:
        return json.dumps(
            {
                f"aecb-{candidate.candidate_id}": {
                    "Stop": [
                        {
                            "matcher": "*",
                            "hooks": [
                                {
                                    "type": KEY_COMMAND,
                                    KEY_COMMAND: "python scripts/py/self_improve.py --capture-stop",
                                    "timeout": 5,
                                }
                            ],
                        }
                    ]
                }
            },
            indent=2,
        )

    return (
        "#!/usr/bin/env python3\n"
        f'"""Auto-synthesized helper for {candidate.candidate_id}."""\n'
        "import sys\n\n"
        "def main() -> int:\n"
        "    return 0\n\n"
        'if __name__ == "__main__":\n'
        "    sys.exit(main())\n"
    )


def _smoke_test_rule_in_stage(repo_root: Path, stage_root: Path, draft_content: str) -> List[str]:
    r_dir = stage_root / "rules"
    r_dir.mkdir(parents=True, exist_ok=True)
    existing_rules_dir = repo_root / "rules"
    if existing_rules_dir.is_dir():
        for existing_rule in existing_rules_dir.glob("*.md"):
            (r_dir / existing_rule.name).write_text(
                existing_rule.read_text(encoding="utf-8", errors="replace"),
                encoding="utf-8",
            )
    target_rule = r_dir / "AGENTS.md"
    prior = target_rule.read_text(encoding="utf-8", errors="replace") if target_rule.is_file() else ""
    target_rule.write_text(prior + "\n" + draft_content, encoding="utf-8")
    _, _, rule_violations = audit_rules(stage_root, include_rules=True)
    if target_rule.stat().st_size > MAX_RULE_FILE_BYTES:
        rule_violations.append(f"Rule exceeds {MAX_RULE_FILE_BYTES} bytes limit")
    return rule_violations


def _validate_gates_and_smoketest(
    repo_root: Path,
    candidate: PromotionCandidate,
    target_tier: str,
    draft_content: str,
) -> Tuple[bool, bool, List[str]]:
    violations: List[str] = list(check_prompt_injection(draft_content))

    if target_tier == TIER_SKILL:
        sec_findings = scan_agentshield_skills(f"skills/{candidate.candidate_id}/SKILL.md", draft_content)
        violations.extend(f.message for f in sec_findings)
    elif target_tier == TIER_HOOK:
        hook_findings = scan_agentshield_hooks("hooks.json", draft_content)
        violations.extend(f.message for f in hook_findings)

    smoke_ok = False
    with tempfile.TemporaryDirectory() as tmp_str:
        stage_root = Path(tmp_str)
        if target_tier == TIER_SKILL:
            s_dir = stage_root / "skills" / candidate.candidate_id
            s_dir.mkdir(parents=True, exist_ok=True)
            (s_dir / SKILL_MD_FILENAME).write_text(draft_content, encoding="utf-8")
            _, _, skill_violations = audit_skills(stage_root / "skills")
            violations.extend(skill_violations)
            smoke_ok = len(skill_violations) == 0
        elif target_tier == TIER_RULE:
            rule_violations = _smoke_test_rule_in_stage(repo_root, stage_root, draft_content)
            violations.extend(rule_violations)
            smoke_ok = len(rule_violations) == 0
        elif target_tier == TIER_HOOK:
            smoke_ok = len(violations) == 0
        else:
            script_file = stage_root / f"{candidate.candidate_id}.py"
            script_file.write_text(draft_content, encoding="utf-8")
            try:
                compile(draft_content, str(script_file), "exec")
                smoke_ok = True
            except SyntaxError as exc:
                violations.append(f"Script syntax error: {exc}")

    gate_passed = len(violations) == 0 and smoke_ok
    return gate_passed, smoke_ok, violations


def _resolve_target_path(repo_root: Path, candidate_id: str, target_tier: str) -> Path:
    if target_tier == TIER_SKILL:
        return repo_root / "skills" / candidate_id / SKILL_MD_FILENAME
    if target_tier == TIER_RULE:
        return repo_root / "rules" / f"{candidate_id}.md"
    if target_tier == TIER_HOOK:
        return repo_root / DIR_AGENTS / DIR_INSTINCTS / PROPOSALS_SUBDIR / f"{candidate_id}.hooks.json"
    return repo_root / "scripts" / "py" / f"{candidate_id.replace('-', '_')}.py"


def promote_candidate(
    repo_root: Path,
    candidate_id: str,
    target_tier: Optional[str] = None,
    confirmed: bool = False,
    custom_description: Optional[str] = None,
    plugin_data_dir: Optional[Path] = None,
) -> PromotionResult:
    """
    Promoción controlada por 4 compuertas (RF-04 / CA-02 / CA-03):
      1. AgentShield & Secret Redaction
      2. Hard Gate de Presupuesto (workspace_audit.py)
      3. Smoke-Test automático
      4. Confirmación explícita del usuario (confirmed=True)
    """
    clean_id = sanitize_slug(candidate_id)
    candidates = discover_candidates(
        repo_root=repo_root,
        scope=SCOPE_ALL,
        min_occurrences=1,
        limit=100,
        plugin_data_dir=plugin_data_dir,
    )
    match = next((c for c in candidates if c.candidate_id == clean_id), None)
    if match is None:
        return PromotionResult(
            candidate_id=clean_id,
            target_tier=target_tier or TIER_SKILL,
            promoted=False,
            gate_passed=False,
            smoke_test_passed=False,
            status=STATUS_NOT_FOUND,
            target_path="",
            proposal_path="",
            violations=(f"Candidate '{clean_id}' not found.",),
        )

    chosen_tier = target_tier if target_tier in VALID_TIERS else match.recommended_tier
    draft = _render_draft_artifact(match, chosen_tier, custom_description=custom_description)

    proposals_dir = repo_root / DIR_AGENTS / DIR_INSTINCTS / PROPOSALS_SUBDIR
    proposals_dir.mkdir(parents=True, exist_ok=True)
    proposal_file = proposals_dir / f"{clean_id}.{chosen_tier}.draft.md"
    proposal_file.write_text(draft, encoding="utf-8")

    gate_passed, smoke_ok, violations = _validate_gates_and_smoketest(repo_root, match, chosen_tier, draft)
    target_path = _resolve_target_path(repo_root, clean_id, chosen_tier)

    if not gate_passed:
        return PromotionResult(
            candidate_id=clean_id,
            target_tier=chosen_tier,
            promoted=False,
            gate_passed=False,
            smoke_test_passed=smoke_ok,
            status=STATUS_GATE_FAILED,
            target_path=str(target_path),
            proposal_path=str(proposal_file),
            violations=tuple(violations),
        )

    if not confirmed:
        return PromotionResult(
            candidate_id=clean_id,
            target_tier=chosen_tier,
            promoted=False,
            gate_passed=True,
            smoke_test_passed=smoke_ok,
            status=STATUS_PENDING_CONFIRMATION,
            target_path=str(target_path),
            proposal_path=str(proposal_file),
            violations=(),
        )

    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(draft, encoding="utf-8")
    return PromotionResult(
        candidate_id=clean_id,
        target_tier=chosen_tier,
        promoted=True,
        gate_passed=True,
        smoke_test_passed=smoke_ok,
        status=STATUS_PROMOTED,
        target_path=str(target_path),
        proposal_path=str(proposal_file),
        violations=(),
    )
