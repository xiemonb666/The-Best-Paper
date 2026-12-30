"""Constrained structural competition and paired four-version ablations."""

from __future__ import annotations

from typing import Annotated, Literal, Self, get_args

from pydantic import Field, StringConstraints, model_validator

from paperstudio.models import Schema

Score = Annotated[float, Field(ge=0, le=10)]
Percentage = Annotated[float, Field(ge=0, le=100)]
Count = Annotated[int, Field(ge=0)]
_ORIGINAL = "R0_original"


class CandidateMetrics(Schema):
    """Reader ratings use the v8 0–10 scale. Flow values use v9 native units."""

    baseline_defects_fixed: Count = 0
    baseline_blocking_defects_remaining: Count = 0
    comprehension: Score = 0
    curiosity_pull: Score = 0
    author_voice: Score = 0
    escalation_ratio: float = Field(default=0, ge=0)
    q1_to_q4_primitive_persistence_pct: Percentage = 0
    net_word_delta_pct: float = Field(default=0, ge=-100)
    high_redundancy_pairs_pct: Percentage = 0


class StructuralCandidate(Schema):
    """Only the reserved original ID bypasses gates. Unverified revisions fail closed."""

    candidate_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    label: str = ""
    metrics: CandidateMetrics
    incremental_fidelity_pass: bool = False
    epistemic_conservation_pass: bool = False
    reverse_verified: bool = False
    visual_boundary_pass: bool = False
    within_page_limit: bool = False


class CandidateRankingDecision(Schema):
    recommended_candidate_id: str | None
    ranked_candidate_ids: list[str]
    eliminated_candidates: dict[str, list[str]]
    scores: dict[str, float]
    score_breakdown: dict[str, dict[str, float]]
    baseline_blockers_remaining: dict[str, int]
    require_zero_baseline_blockers: bool


def _score(metrics: CandidateMetrics) -> dict[str, float]:
    """Allocate 2 points to repairs, 6 to readers and 2 to semantic flow.

    Cap repair and flow credit to avoid rewarding arbitrarily many small fixes
    or an extreme cohesion ratio. Excess growth and repetition cost separately.
    """
    return {
        "baseline_repairs": min(4, metrics.baseline_defects_fixed) * 0.5,
        "comprehension": metrics.comprehension * 0.30,
        "curiosity_pull": metrics.curiosity_pull * 0.18,
        "author_voice": metrics.author_voice * 0.12,
        "escalation": min(1.0, metrics.escalation_ratio / 2.0),
        "primitive_persistence": metrics.q1_to_q4_primitive_persistence_pct / 100,
        "word_growth_penalty": -max(0.0, metrics.net_word_delta_pct - 8.0) * 0.10,
        "redundancy_penalty": -max(0.0, metrics.high_redundancy_pairs_pct - 18.0) * 0.05,
    }


def rank_v9_candidates_constrained(
    candidates: list[StructuralCandidate], *, require_zero_baseline_blockers: bool = False,
) -> CandidateRankingDecision:
    """Rank feasible revisions against R0, which remains a fallback even if unclean."""
    gates = (
        "incremental_fidelity_pass", "epistemic_conservation_pass", "reverse_verified",
        "visual_boundary_pass", "within_page_limit",
    )
    eliminated: dict[str, list[str]] = {}
    scores: dict[str, float] = {}
    breakdown: dict[str, dict[str, float]] = {}
    remaining: dict[str, int] = {}
    for candidate in candidates:
        cid = candidate.candidate_id
        if cid in remaining:
            raise ValueError(f"Duplicate candidate ID: {cid}")
        remaining[cid] = candidate.metrics.baseline_blocking_defects_remaining
        if cid != _ORIGINAL:
            failures = [gate for gate in gates if not getattr(candidate, gate)]
            if require_zero_baseline_blockers and remaining[cid]:
                failures.append("baseline_blocking_defects_remaining")
            if failures:
                eliminated[cid] = failures
                continue
        breakdown[cid] = _score(candidate.metrics)
        scores[cid] = round(sum(breakdown[cid].values()), 6)

    ranking = sorted(scores, key=lambda cid: (-scores[cid], cid != _ORIGINAL, cid))
    return CandidateRankingDecision(
        recommended_candidate_id=ranking[0] if ranking else None,
        ranked_candidate_ids=ranking, eliminated_candidates=eliminated, scores=scores,
        score_breakdown=breakdown, baseline_blockers_remaining=remaining,
        require_zero_baseline_blockers=require_zero_baseline_blockers,
    )


AblationVersion = Literal["A_original", "B_surface_only", "C_structure_only", "D_full_360_v9"]


class AblationVersionResult(Schema):
    """One cell of a surface × structure experiment on a common score scale."""

    version: AblationVersion
    score: float
    comprehension_passes: Count
    comprehension_total: int = Field(gt=0)
    regression_count: Count = 0

    @model_validator(mode="after")
    def _check_passes(self) -> Self:
        if self.comprehension_passes > self.comprehension_total:
            raise ValueError("Comprehension passes exceed total trials")
        return self


class FourVersionAblationReport(Schema):
    surface_lift: float
    structure_lift: float
    synergy_lift: float
    combined_lift: float
    comprehension_pass_rates: dict[AblationVersion, float]
    regression_counts: dict[AblationVersion, int]
    total_regressions: Count


def score_four_version_ablation(
    versions: list[AblationVersionResult],
) -> FourVersionAblationReport:
    """Compute isolated score gains and the interaction. Pass rates are fractions."""
    cells = {result.version: result for result in versions}
    if len(cells) != len(versions) or set(cells) != set(get_args(AblationVersion)):
        raise ValueError(f"Expected exactly one result for each of {get_args(AblationVersion)}")
    baseline = cells["A_original"].score
    surface = cells["B_surface_only"].score - baseline
    structure = cells["C_structure_only"].score - baseline
    combined = cells["D_full_360_v9"].score - baseline
    regressions = {key: cell.regression_count for key, cell in cells.items()}
    return FourVersionAblationReport(
        surface_lift=surface, structure_lift=structure, combined_lift=combined,
        synergy_lift=combined - surface - structure,
        comprehension_pass_rates={
            key: cell.comprehension_passes / cell.comprehension_total for key, cell in cells.items()
        },
        regression_counts=regressions, total_regressions=sum(regressions.values()),
    )
