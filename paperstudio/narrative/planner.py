"""Multi-plan full-paper narrative reconstructor & anti-score-chasing justification guard (v12.0 §5.1, §8)."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field

from paperstudio.models import Schema

_SCORE_ONLY_REASON_RE = re.compile(
    r"^\s*(?:to\s+)?(?:raise|boost|improve|increase|maximize|optimize|match)\s+"
    r"(?:the\s+)?(?:(?:internal|overall|curiosity|classic|benchmark)\s+)*"
    r"(?:score|rating|metric|percentile|iqr|semicolon\s+rate|intro\s+ratio|similarity)\b",
    re.I,
)


class DiscoveryAnchor(Schema):
    """Four-question scientific discovery test before rewriting (§5.1)."""

    reader_default_choice: str
    why_default_is_reasonable: str
    stopping_observation: str
    reader_concrete_guess: str
    key_distinction_resolving_it: str
    pre_reveal_clues_given: list[str] = Field(default_factory=list)
    unseen_problem_reader_can_now_judge: str
    next_day_code_check: str


class EditJustification(Schema):
    edit_id: str
    location: str
    reader_or_source_reason: str
    independent_of_internal_score: bool = True
    what_reader_misunderstood_before: str = ""
    evidence_pointer: str = ""
    counterfactual_keep_without_scorer: bool = True


class FullPaperPlan(Schema):
    plan_id: str
    role: Literal["structural_plan", "original_control", "local_polish_control"]
    central_question: str
    narrative_order: list[str] = Field(default_factory=list)
    key_visual_argument: str
    core_formula_anchor: str
    closing_action: str
    discovery_anchor: DiscoveryAnchor | None = None
    structural_differences_from_original: list[str] = Field(default_factory=list)
    edit_justifications: list[EditJustification] = Field(default_factory=list)
    allow_original_to_win: bool = True


class MultiPlanComparisonPacket(Schema):
    schema_version: str = "12.0"
    paper_id: str
    plans: list[FullPaperPlan] = Field(default_factory=list)
    selected_plan_id: str | None = None
    selection_rationale: str = ""


def reject_score_chasing_edits(justifications: list[EditJustification]) -> tuple[list[EditJustification], list[EditJustification]]:
    """Veto any edit whose justification is purely raising an internal score or mimicking averages (§1, §8, §11)."""
    kept: list[EditJustification] = []
    rejected: list[EditJustification] = []
    for j in justifications:
        reason = j.reader_or_source_reason.strip()
        if (
            not j.independent_of_internal_score
            or not j.counterfactual_keep_without_scorer
            or not reason
            or _SCORE_ONLY_REASON_RE.search(reason)
        ):
            rejected.append(j)
        else:
            kept.append(j)
    return kept, rejected


def audit_plan_packet(packet: MultiPlanComparisonPacket) -> dict:
    """Verify §5.1 requirements: >= 2 genuinely distinct structural plans + original control + zero score-only edits (E14)."""
    structural = [p for p in packet.plans if p.role == "structural_plan"]
    controls = [p for p in packet.plans if p.role == "original_control"]
    issues: list[str] = []

    # E14: Unique plan IDs, valid selected_plan_id, and allow_original_to_win=True on every plan!
    all_ids = [p.plan_id.strip() for p in packet.plans]
    if len(all_ids) != len(set(all_ids)) or any(not pid for pid in all_ids):
        issues.append("Duplicate or empty plan_id values detected in MultiPlanComparisonPacket.")
    if packet.selected_plan_id is not None and packet.selected_plan_id not in set(all_ids):
        issues.append(f"selected_plan_id '{packet.selected_plan_id}' does not match any plan in packet.")
    for p in packet.plans:
        if not p.allow_original_to_win:
            issues.append(f"Plan '{p.plan_id}' sets allow_original_to_win=False — ORIGINAL_WINS must always remain permitted.")

    if len(structural) < 2:
        issues.append(f"Need at least 2 structurally distinct plans (found {len(structural)}).")
    if not controls:
        issues.append("Missing strong original_control baseline (original manuscript must be allowed to win).")

    def _norm_q(text: str) -> str:
        return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()

    # Verify structural plans are genuinely distinct (not just punctuation/whitespace tweaks!)
    if len(structural) >= 2:
        p0, p1 = structural[0], structural[1]
        if _norm_q(p0.central_question) == _norm_q(p1.central_question) and p0.narrative_order == p1.narrative_order:
            issues.append("Structural plans A and B share identical normalized central question and narrative order — classify as local_polish_control instead.")
        for p in structural:
            non_empty_diffs = [d.strip() for d in p.structural_differences_from_original if d and d.strip()]
            if not non_empty_diffs:
                issues.append(f"Plan '{p.plan_id}' lists no non-empty structural differences from original — reclassify as local_polish_control.")

    rejected_edits: list[str] = []
    for p in packet.plans:
        _, bad = reject_score_chasing_edits(p.edit_justifications)
        rejected_edits.extend(f"{p.plan_id}:{e.edit_id}" for e in bad)
    if rejected_edits:
        issues.append(f"Score-chasing / non-counterfactual edit justifications auto-rejected: {rejected_edits}")

    return {
        "passed": not issues,
        "structural_plans_count": len(structural),
        "has_original_control": bool(controls),
        "rejected_score_chasing_edits": rejected_edits,
        "issues": issues,
    }
