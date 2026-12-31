"""Paper Studio v15 (§2, §8) — Three-Arm Blind Evaluation Harness & Anti-Goodhart Governance.

Enforces every v15 evaluation invariant:
1. Three-arm comparison on frozen shared facts:
   - `arm_a`: Science-fixed original manuscript (author voice preserved)
   - `arm_b`: Skilled human-style editor with matched budget/resources WITHOUT Paper Studio
   - `arm_c`: Paper Studio v15 candidate (plus optional `arm_best_unrestricted`)
2. Every arm is cryptographically bound to final delivered PDF SHA-256 + budget/retrieval/candidates/human interventions.
3. All 8 quality dimensions are tracked and reported SEPARATELY (9.0+ target across all 8; 9.5+ priority target
   on `human_readability`, `figure_expression`, `core_memorability`, `intellectual_pleasure`) — composite total
   averaging is PERMANENTLY BANNED, and task accuracy (e.g. 19/20) MUST NEVER be converted into a subjective 9.5 score!
4. Primary behavioral endpoint: new-task decision accuracy + correct justification balanced across
   `positive_application`, `broken_condition_near_miss`, and `missing_info_abstain`, plus separate
   `confident_wrong_attributions` and `free_recall_before_closed_items`.
5. Honest provenance tags: `INTERNAL_SIMULATION_ONLY` vs `HUMAN_UNVERIFIED` vs `HUMAN_VERIFIED`;
   Holm-Bonferroni multiplicity tracking; `ORIGINAL_WINS` always legal.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from paperstudio.models import Schema

EightDimensions = (
    "ml_relevance",
    "general_ml_inspiration",
    "page1_pull",
    "whole_paper_coherence",
    "human_readability",
    "figure_expression",
    "core_memorability",
    "intellectual_pleasure",
)

PRIORITY_FOUR_DIMENSIONS = (
    "human_readability",
    "figure_expression",
    "core_memorability",
    "intellectual_pleasure",
)

ArmKey = Literal["arm_a_science_fixed_original", "arm_b_skilled_editor_control", "arm_c_paper_studio_v15", "arm_best_unrestricted"]
EvidenceProvenance = Literal["INTERNAL_SIMULATION_ONLY", "HUMAN_UNVERIFIED", "HUMAN_VERIFIED"]
TaskItemKind = Literal["positive_application", "broken_condition_near_miss", "missing_info_abstain"]


class ArmProvenanceReceipt(Schema):
    arm: ArmKey
    pdf_sha256: str
    source_sha256: str = ""
    token_or_time_budget: str = ""
    retrieval_access: str = ""
    candidate_count: int = Field(default=1, ge=1)
    human_interventions: int = Field(default=0, ge=0)
    uses_paper_studio_v15: bool = False


class BehavioralTaskItemResult(Schema):
    item_id: str
    kind: TaskItemKind
    decision_correct: bool
    justification_correct: bool
    confident_wrong_attribution: bool = False
    abstained_appropriately: bool | None = None
    notes: str = ""


class PerDimensionScore(Schema):
    """Subjective 0-10 score ONLY when explicitly elicited on a pre-registered scale (never converted from accuracy!)."""

    dimension: Literal[
        "ml_relevance",
        "general_ml_inspiration",
        "page1_pull",
        "whole_paper_coherence",
        "human_readability",
        "figure_expression",
        "core_memorability",
        "intellectual_pleasure",
    ]
    score_0_to_10: float | None = Field(default=None, ge=0.0, le=10.0)
    not_applicable: bool = False
    target_threshold: float = 9.0
    derived_from_accuracy_conversion: Literal[False] = False
    evidence_note: str = ""


class ArmEvaluationRecord(Schema):
    arm: ArmKey
    pdf_sha256: str
    reader_stratum: Literal["general_ml", "domain_expert", "theory_reviewer"]
    provenance: EvidenceProvenance
    free_recall_before_closed_items: bool = True
    behavioral_items: list[BehavioralTaskItemResult] = Field(default_factory=list)
    dimension_scores: list[PerDimensionScore] = Field(default_factory=list)
    delayed_recall_48h_measured: bool = False
    delayed_recall_notes: str = ""
    spontaneous_next_question: str = ""
    judgment_changed_step: str = ""

    @model_validator(mode="after")
    def _ban_fake_delayed_recall_and_duplicate_dims(self) -> "ArmEvaluationRecord":
        if self.provenance != "HUMAN_VERIFIED" and self.delayed_recall_48h_measured:
            raise ValueError(
                "48-hour delayed human recall CANNOT be marked measured under non-human or HUMAN_UNVERIFIED provenance."
            )
        dims = [d.dimension for d in self.dimension_scores]
        if len(dims) != len(set(dims)):
            raise ValueError("Duplicate dimension entries inside ArmEvaluationRecord.dimension_scores.")
        return self


class ThreeArmBlindEvaluation(Schema):
    schema_version: str = "15.0"
    paper_id: str
    is_unseen_holdout: bool
    protocol_sha256: str
    arms: list[ArmProvenanceReceipt] = Field(default_factory=list)
    records: list[ArmEvaluationRecord] = Field(default_factory=list)
    composite_total_score_banned: Literal[True] = True
    allow_original_to_win: Literal[True] = True
    multiplicity_correction: Literal["holm_bonferroni", "descriptive_no_p_values"] = "holm_bonferroni"


def summarize_three_arm_evaluation(ev: ThreeArmBlindEvaluation) -> dict[str, Any]:
    """Summarize behavioral accuracy, confident-wrong errors, and separate per-dimension scores with zero averaging."""
    arm_hashes = {a.arm: a.pdf_sha256 for a in ev.arms}
    issues: list[str] = []
    if "arm_a_science_fixed_original" not in arm_hashes:
        issues.append("Missing arm_a_science_fixed_original baseline receipt.")
    if "arm_b_skilled_editor_control" not in arm_hashes:
        issues.append("Missing arm_b_skilled_editor_control (strong editor without Paper Studio).")
    if "arm_c_paper_studio_v15" not in arm_hashes:
        issues.append("Missing arm_c_paper_studio_v15 candidate receipt.")

    by_arm: dict[str, dict[str, Any]] = {}
    for arm_rec in ev.arms:
        recs = [r for r in ev.records if r.arm == arm_rec.arm]
        for r in recs:
            if r.pdf_sha256 != arm_rec.pdf_sha256:
                issues.append(
                    f"Hash mismatch for {arm_rec.arm}: record {r.pdf_sha256[:12]} != receipt {arm_rec.pdf_sha256[:12]}."
                )
        items = [it for r in recs for it in r.behavioral_items]
        by_kind: dict[str, dict[str, int]] = {}
        for kind in ("positive_application", "broken_condition_near_miss", "missing_info_abstain"):
            sub = [it for it in items if it.kind == kind]
            by_kind[kind] = {
                "n": len(sub),
                "both_correct": sum(1 for it in sub if it.decision_correct and it.justification_correct),
                "confident_wrong": sum(1 for it in sub if it.confident_wrong_attribution),
            }
        # Separate per-dimension report (NO composite mean across dimensions!)
        per_dim: dict[str, dict[str, Any]] = {}
        for dim in EightDimensions:
            vals = [
                d.score_0_to_10
                for r in recs
                for d in r.dimension_scores
                if d.dimension == dim and not d.not_applicable and d.score_0_to_10 is not None
            ]
            target = 9.5 if dim in PRIORITY_FOUR_DIMENSIONS else 9.0
            per_dim[dim] = {
                "n": len(vals),
                "mean_on_native_scale": round(sum(vals) / len(vals), 3) if vals else None,
                "min": min(vals) if vals else None,
                "max": max(vals) if vals else None,
                "target": target,
                "meets_target": (all(v >= target for v in vals) if vals else None),
            }
        total_items = len(items)
        both_ok = sum(1 for it in items if it.decision_correct and it.justification_correct)
        conf_wrong = sum(1 for it in items if it.confident_wrong_attribution)
        provs = sorted({r.provenance for r in recs})
        by_arm[arm_rec.arm] = {
            "pdf_sha256": arm_rec.pdf_sha256,
            "provenances": provs or ["HUMAN_UNVERIFIED"],
            "eval_records_n": len(recs),
            "behavioral_items_n": total_items,
            "decision_and_justification_accuracy": round(both_ok / total_items, 4) if total_items else None,
            "confident_wrong_attributions": conf_wrong,
            "by_task_kind": by_kind,
            "per_dimension_separate": per_dim,
            "delayed_recall_48h_status": (
                "HUMAN_VERIFIED" if any(r.delayed_recall_48h_measured for r in recs) else "HUMAN_UNVERIFIED"
            ),
        }

    # Check if C beats A but loses to B (product value unverified per §8!)
    product_value_note = "Insufficient arm records."
    if all(k in by_arm for k in ("arm_a_science_fixed_original", "arm_b_skilled_editor_control", "arm_c_paper_studio_v15")):
        acc_a = by_arm["arm_a_science_fixed_original"]["decision_and_justification_accuracy"]
        acc_b = by_arm["arm_b_skilled_editor_control"]["decision_and_justification_accuracy"]
        acc_c = by_arm["arm_c_paper_studio_v15"]["decision_and_justification_accuracy"]
        cw_a = by_arm["arm_a_science_fixed_original"]["confident_wrong_attributions"]
        cw_b = by_arm["arm_b_skilled_editor_control"]["confident_wrong_attributions"]
        cw_c = by_arm["arm_c_paper_studio_v15"]["confident_wrong_attributions"]
        if acc_a is not None and acc_b is not None and acc_c is not None:
            if acc_c > acc_a and acc_c < acc_b:
                product_value_note = "C beats A (original) but trails B (strong skilled editor): Paper Studio product value remains UNVERIFIED."
            elif acc_c < acc_a or cw_c > cw_a:
                product_value_note = "ORIGINAL_WINS / REGRESSION: Arm C regressed in behavioral accuracy or confident-wrong attributions vs Arm A."
            elif acc_c >= acc_b and cw_c <= cw_b:
                product_value_note = "Arm C matches or exceeds both Arm A and strong editor Arm B on behavioral decision task (check provenance label)."
            else:
                product_value_note = "Mixed behavioral result across accuracy vs confident-wrong rate; inspect per-arm and per-dimension tables."

    return {
        "schema_version": ev.schema_version,
        "paper_id": ev.paper_id,
        "is_unseen_holdout": ev.is_unseen_holdout,
        "protocol_sha256": ev.protocol_sha256,
        "composite_total_score_banned": True,
        "valid_structure": len(issues) == 0,
        "issues": issues,
        "product_value_note": product_value_note,
        "by_arm": by_arm,
    }
