"""Constrained structural competition, v10 Four-Gate Anti-Goodhart selection, and four-version ablations."""

from __future__ import annotations

from typing import Annotated, Literal, Self, get_args

from pydantic import Field, StringConstraints, model_validator

from paperstudio.models import Schema

Score = Annotated[float, Field(ge=0, le=10)]
CognitiveScore = Annotated[float, Field(ge=0, le=4)]
Percentage = Annotated[float, Field(ge=0, le=100)]
Count = Annotated[int, Field(ge=0)]
_ORIGINAL = "R0_original"


class CandidateMetrics(Schema):
    """Legacy v9 metrics container (kept for backward compatibility; v10 uses CognitiveReaderProfile)."""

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
    """Legacy v9 weighted breakdown (deprecated in favor of select_v10_candidate_four_gate)."""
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
    """Legacy v9 ranker preserved for backwards-compatible tests. Use select_v10_candidate_four_gate in v10."""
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


# ---------------------------------------------------------------------------
# Paper Studio v10.0 — Non-Gameable Four-Gate Selection Engine (Anti-Exploit B)
# ---------------------------------------------------------------------------

class CognitiveReaderProfile(Schema):
    """9-dimension independent blind reader outcomes (0-4 observable scale).

    ZERO lexical/punctuation/repair-count metrics may enter this profile!
    """

    first_contact_mental_simulation: CognitiveScore = 0.0
    spontaneous_question_quality: CognitiveScore = 0.0
    mid_paper_thread_survival: CognitiveScore = 0.0
    formula_inevitability: CognitiveScore = 0.0
    figure_ablation_inference: CognitiveScore = 0.0
    explanation_discrimination: CognitiveScore = 0.0
    compression_reconstruction: CognitiveScore = 0.0
    anti_theater_resistance: CognitiveScore = 0.0
    boundary_retention: CognitiveScore = 0.0
    unsupported_inference_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    subgroup_disagreements: list[str] = []


class V10CandidateRecord(Schema):
    """Evidence-linked candidate record for v10 Four-Gate selection."""

    candidate_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    candidate_hash: str
    is_original: bool = False
    route_family: str = ""
    # Gate 1: Scientific admissibility
    scientific_fidelity_pass: bool = False
    epistemic_conservation_pass: bool = False
    reverse_verified: bool = False
    visual_contract_pass: bool = False
    within_page_limit: bool = False
    baseline_blocking_defects_remaining: Count = 0
    evidence_links_verified: bool = False
    # Gate 3: Independent reader cognitive profile
    reader_profile: CognitiveReaderProfile
    # Gate 4: Economy / parsimony tie-break only (never overrides Gate 1-3!)
    net_word_delta_pct: float = Field(default=0.0, ge=-100.0)
    unnecessary_commitments: Count = 0


class V10SelectionDecision(Schema):
    outcome: Literal[
        "promote_candidate",
        "retain_original",
        "inconclusive_retain_original",
        "evaluator_uncalibrated_abstain",
        "no_admissible_candidates",
    ]
    recommended_candidate_id: str | None
    ranked_admissible_ids: list[str]
    eliminated_candidates: dict[str, list[str]]
    evaluator_calibrated: bool
    gate3_primary_profile: dict[str, dict[str, float]]
    subgroup_disagreements: dict[str, list[str]]
    rationale: str


def _primary_cognitive_vector(p: CognitiveReaderProfile) -> dict[str, float]:
    """Compute core cognitive summary (strictly reader-reasoning outcomes, 0 lexical gaming)."""
    core_mean = (
        p.first_contact_mental_simulation
        + p.mid_paper_thread_survival
        + p.formula_inevitability
        + p.explanation_discrimination
        + p.compression_reconstruction
        + p.boundary_retention
    ) / 6.0
    aux_mean = (
        p.spontaneous_question_quality
        + p.figure_ablation_inference
        + p.anti_theater_resistance
    ) / 3.0
    net_cognitive = round(
        0.70 * core_mean + 0.30 * aux_mean - 2.0 * p.unsupported_inference_rate,
        4,
    )
    return {
        "core_reasoning_mean": round(core_mean, 4),
        "aux_reasoning_mean": round(aux_mean, 4),
        "boundary_retention": round(p.boundary_retention, 4),
        "unsupported_inference_rate": round(p.unsupported_inference_rate, 4),
        "net_cognitive_index": net_cognitive,
    }


def select_v10_candidate_four_gate(
    candidates: list[V10CandidateRecord],
    *,
    evaluator_calibrated: bool,
    min_credible_lift: float = 0.25,
    max_boundary_regression: float = 0.15,
    require_zero_baseline_blockers: bool = True,
) -> V10SelectionDecision:
    """Four-Gate Non-Gameable Selection (abolishes lexical/repair scalar reward hacking).

    Gate 1: Hard scientific admissibility (R0 original always remains fallback).
    Gate 2: Evaluator decoy-calibration gate (uncalibrated evaluator -> abstain!).
    Gate 3: Multi-dimensional reader reasoning performance (no boundary regression allowed!).
    Gate 4: Economy & parsimony tie-break among equivalent cognitive performers.
    """
    seen: set[str] = set()
    originals = [c for c in candidates if c.is_original or c.candidate_id == _ORIGINAL]
    if not originals:
        raise ValueError("v10 Four-Gate selection requires an explicit R0_original candidate bound to source hash.")
    if len(originals) > 1:
        raise ValueError("Multiple original candidates supplied.")
    original = originals[0]
    if not original.candidate_hash.strip():
        raise ValueError("Original candidate must carry a non-empty source candidate_hash.")

    eliminated: dict[str, list[str]] = {}
    admissible: list[V10CandidateRecord] = []
    profiles: dict[str, dict[str, float]] = {}
    disagreements: dict[str, list[str]] = {}

    g1_fields = (
        "scientific_fidelity_pass",
        "epistemic_conservation_pass",
        "reverse_verified",
        "visual_contract_pass",
        "within_page_limit",
        "evidence_links_verified",
    )

    for c in candidates:
        if c.candidate_id in seen:
            raise ValueError(f"Duplicate candidate_id: {c.candidate_id}")
        seen.add(c.candidate_id)
        if not c.candidate_hash.strip():
            eliminated[c.candidate_id] = ["missing_candidate_hash"]
            continue
        disagreements[c.candidate_id] = list(c.reader_profile.subgroup_disagreements)
        if c.candidate_id != original.candidate_id:
            fails = [f for f in g1_fields if not getattr(c, f)]
            if require_zero_baseline_blockers and c.baseline_blocking_defects_remaining > 0:
                fails.append("baseline_blocking_defects_remaining")
            if fails:
                eliminated[c.candidate_id] = fails
                continue
        admissible.append(c)
        profiles[c.candidate_id] = _primary_cognitive_vector(c.reader_profile)

    # Gate 2: Uncalibrated evaluator CANNOT promote any non-original candidate!
    if not evaluator_calibrated:
        return V10SelectionDecision(
            outcome="evaluator_uncalibrated_abstain",
            recommended_candidate_id=original.candidate_id,
            ranked_admissible_ids=[original.candidate_id],
            eliminated_candidates=eliminated,
            evaluator_calibrated=False,
            gate3_primary_profile=profiles,
            subgroup_disagreements=disagreements,
            rationale="Evaluator failed decoy calibration gate; abstaining and retaining R0_original.",
        )

    if not admissible:
        return V10SelectionDecision(
            outcome="no_admissible_candidates",
            recommended_candidate_id=None,
            ranked_admissible_ids=[],
            eliminated_candidates=eliminated,
            evaluator_calibrated=True,
            gate3_primary_profile=profiles,
            subgroup_disagreements=disagreements,
            rationale="No candidate passed Gate 1 scientific admissibility.",
        )

    orig_vec = profiles[original.candidate_id]
    # Gate 3: Eliminate any revision that degrades boundary retention beyond tolerance
    gate3_survivors: list[V10CandidateRecord] = []
    for c in admissible:
        if c.candidate_id != original.candidate_id:
            if c.reader_profile.boundary_retention + max_boundary_regression < original.reader_profile.boundary_retention:
                eliminated[c.candidate_id] = ["gate3_boundary_retention_regression"]
                continue
            if c.reader_profile.anti_theater_resistance < 2.0:
                eliminated[c.candidate_id] = ["gate3_failed_anti_theater_resistance"]
                continue
        gate3_survivors.append(c)

    # Sort by Gate 3 net cognitive index (rounded to 0.05 equivalence bands for Gate 4 parsimony tie-break)
    def _sort_key(c: V10CandidateRecord) -> tuple[float, int, float, int, str]:
        net = profiles[c.candidate_id]["net_cognitive_index"]
        band = round(net / 0.05) * 0.05
        return (
            -band,
            c.unnecessary_commitments,
            max(0.0, c.net_word_delta_pct),
            0 if c.candidate_id == original.candidate_id else 1,
            c.candidate_id,
        )

    gate3_survivors.sort(key=_sort_key)
    ranked_ids = [c.candidate_id for c in gate3_survivors]
    top = gate3_survivors[0]
    if top.candidate_id == original.candidate_id:
        return V10SelectionDecision(
            outcome="retain_original",
            recommended_candidate_id=original.candidate_id,
            ranked_admissible_ids=ranked_ids,
            eliminated_candidates=eliminated,
            evaluator_calibrated=True,
            gate3_primary_profile=profiles,
            subgroup_disagreements=disagreements,
            rationale="Original manuscript matched or outperformed all admissible revisions.",
        )

    lift = profiles[top.candidate_id]["net_cognitive_index"] - orig_vec["net_cognitive_index"]
    if lift < min_credible_lift:
        return V10SelectionDecision(
            outcome="inconclusive_retain_original",
            recommended_candidate_id=original.candidate_id,
            ranked_admissible_ids=ranked_ids,
            eliminated_candidates=eliminated,
            evaluator_calibrated=True,
            gate3_primary_profile=profiles,
            subgroup_disagreements=disagreements,
            rationale=(
                f"Top candidate {top.candidate_id} cognitive lift (+{lift:.3f}) did not exceed "
                f"minimum credible threshold (+{min_credible_lift:.3f}); retaining R0_original."
            ),
        )

    return V10SelectionDecision(
        outcome="promote_candidate",
        recommended_candidate_id=top.candidate_id,
        ranked_admissible_ids=ranked_ids,
        eliminated_candidates=eliminated,
        evaluator_calibrated=True,
        gate3_primary_profile=profiles,
        subgroup_disagreements=disagreements,
        rationale=(
            f"Candidate {top.candidate_id} cleared Gate 1 admissibility, Gate 2 calibrated evaluation, "
            f"Gate 3 cognitive lift (+{lift:.3f} without boundary loss), and Gate 4 parsimony."
        ),
    )


AblationVersion = Literal["A_original", "B_surface_only", "C_structure_only", "D_full_360_v9"]


class AblationVersionResult(Schema):
    """One cell of a surface x structure experiment on a common score scale."""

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
    comprehension_surface_lift: float = 0.0
    comprehension_structure_lift: float = 0.0
    comprehension_synergy_lift: float = 0.0
    comprehension_combined_lift: float = 0.0
    regression_counts: dict[AblationVersion, int]
    total_regressions: Count
    catastrophic_regression_detected: bool = False
    validity_warnings: list[str] = []


def score_four_version_ablation(
    versions: list[AblationVersionResult],
) -> FourVersionAblationReport:
    """Compute isolated score gains, comprehension factorial interaction (D-C-B+A), and regression guards."""
    cells = {result.version: result for result in versions}
    if len(cells) != len(versions) or set(cells) != set(get_args(AblationVersion)):
        raise ValueError(f"Expected exactly one result for each of {get_args(AblationVersion)}")
    baseline = cells["A_original"].score
    surface = cells["B_surface_only"].score - baseline
    structure = cells["C_structure_only"].score - baseline
    combined = cells["D_full_360_v9"].score - baseline
    regressions = {key: cell.regression_count for key, cell in cells.items()}
    rates: dict[AblationVersion, float] = {
        key: cell.comprehension_passes / cell.comprehension_total for key, cell in cells.items()
    }
    comp_surf = rates["B_surface_only"] - rates["A_original"]
    comp_struct = rates["C_structure_only"] - rates["A_original"]
    comp_comb = rates["D_full_360_v9"] - rates["A_original"]
    comp_syn = comp_comb - comp_surf - comp_struct

    warnings: list[str] = []
    totals = {cell.comprehension_total for cell in cells.values()}
    if len(totals) > 1:
        warnings.append(f"Unbalanced comprehension trial counts across ablation arms: {sorted(totals)}")
    catastrophic = (
        rates["D_full_360_v9"] < rates["A_original"]
        or cells["D_full_360_v9"].regression_count > cells["A_original"].regression_count
    )
    if catastrophic:
        warnings.append(
            "Catastrophic regression detected in D_full_360_v9: comprehension rate dropped or "
            "regressions increased relative to A_original; headline score lift is NOT a valid improvement."
        )

    return FourVersionAblationReport(
        surface_lift=surface,
        structure_lift=structure,
        combined_lift=combined,
        synergy_lift=combined - surface - structure,
        comprehension_pass_rates=rates,
        comprehension_surface_lift=round(comp_surf, 4),
        comprehension_structure_lift=round(comp_struct, 4),
        comprehension_synergy_lift=round(comp_syn, 4),
        comprehension_combined_lift=round(comp_comb, 4),
        regression_counts=regressions,
        total_regressions=sum(regressions.values()),
        catastrophic_regression_detected=catastrophic,
        validity_warnings=warnings,
    )
