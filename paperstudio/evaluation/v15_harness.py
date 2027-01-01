"""Paper Studio v17 three-arm blind evaluation and provenance checks.

Enforces every v16 evaluation invariant (backwards-compatible with v15 schemas):
1. Three-arm comparison on frozen shared facts:
   - `arm_a_science_fixed_original`: Science-fixed original manuscript (author voice preserved)
   - `arm_b_skilled_editor_control`: Strong editor with matched budget/resources WITHOUT Paper Studio
   - One Paper Studio candidate (v15, v16 or v17), plus optional `arm_best_unrestricted`
2. Every arm is cryptographically bound to final delivered PDF SHA-256 + budget/retrieval/candidates/human interventions.
3. STRICT PROVENANCE & STRATUM ISOLATION:
   - Never pools across different `provenance` labels (`SYNTHETIC`, `INTERNAL_SIMULATION_ONLY`, `HUMAN_UNVERIFIED`, `HUMAN_VERIFIED`).
   - Never pools across `reader_stratum` (`general_ml`, `domain_expert`, `theory_reviewer`) or `phase` (`immediate`, `followup`).
   - Only an independently approved bundle can carry `HUMAN_VERIFIED` records.
4. COMPOSITE JOINT KEY & EXPOSURE GUARD:
   - One observation per reader, paper and phase, with the same arm across phases.
   - Single-paper evaluations are explicitly tagged `SINGLE_PAPER_ONLY_NOT_GENERALIZABLE`.
5. All 8 quality dimensions are tracked and reported SEPARATELY — composite total averaging is PERMANENTLY BANNED,
   and task accuracy MUST NEVER be converted into a subjective 9.5 score!
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Mapping, Sequence, Set
from typing import Any, Literal

from pydantic import Field, PrivateAttr, ValidationInfo, model_validator

from paperstudio.evaluation.channels import has_non_human_evidence_marker
from paperstudio.models import Schema

from .v17_stats import (
    _reader_key,
    balanced_3x6 as balanced_3x6,
    build_balanced_3x6_schedule as build_balanced_3x6_schedule,
    holm_adjust as holm_adjust,
    manski_bounds as manski_bounds,
    trial_d_ipw as trial_d_ipw,
    welch_test as welch_test,
)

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

ArmKey = Literal[
    "arm_a_science_fixed_original",
    "arm_b_skilled_editor_control",
    "arm_c_paper_studio_v15",
    "arm_c_paper_studio_v16",
    "arm_c_paper_studio_v17",
    "arm_best_unrestricted",
]
EvidenceProvenance = Literal[
    "SYNTHETIC",
    "INTERNAL_SIMULATION_ONLY",
    "HUMAN_UNVERIFIED",
    "HUMAN_VERIFIED",
]
TaskItemKind = Literal["positive_application", "broken_condition_near_miss", "missing_info_abstain"]
EvalPhase = Literal["immediate", "followup"]

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_NONHUMAN_ID = re.compile(
    r"(?<![a-z])(?:synthetic|simulated|simulation|llm|mock|fake|bot|self[-_ ]?seal(?:ed)?)(?![a-z])",
    re.IGNORECASE,
)
_APPROVED_BUNDLE = object()


def _canonical_payload(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")


def _evaluation_hash(ev: ThreeArmBlindEvaluation) -> str:
    return hashlib.sha256(_canonical_payload(ev.model_dump(mode="json"))).hexdigest()


class ArmProvenanceReceipt(Schema):
    arm: ArmKey
    pdf_sha256: str
    source_sha256: str = ""
    token_or_time_budget: str = ""
    retrieval_access: str = ""
    candidate_count: int = Field(default=1, ge=1)
    human_interventions: int = Field(default=0, ge=0)
    uses_paper_studio_v15: bool = False
    uses_paper_studio_v16: bool = False
    uses_paper_studio_v17: bool = False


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
    reader_id: str = ""
    wave: str = "default"
    phase: EvalPhase = "immediate"
    human_verification_custodian_sha256: str = ""
    human_verification_audit_id: str = ""
    free_recall_before_closed_items: bool = True
    behavioral_items: list[BehavioralTaskItemResult] = Field(default_factory=list)
    dimension_scores: list[PerDimensionScore] = Field(default_factory=list)
    delayed_recall_48h_measured: bool = False
    delayed_recall_notes: str = ""
    spontaneous_next_question: str = ""
    judgment_changed_step: str = ""

    @model_validator(mode="after")
    def _enforce_epistemic_guards(self, info: ValidationInfo) -> "ArmEvaluationRecord":
        if self.provenance == "HUMAN_VERIFIED":
            seal = self.human_verification_custodian_sha256.strip().lower()
            audit_id = self.human_verification_audit_id.strip()
            if info.context is not _APPROVED_BUNDLE or not (
                _HEX64_RE.fullmatch(seal) and len(set(seal)) > 1 and audit_id
            ):
                raise ValueError(
                    "Self-declared HUMAN_VERIFIED is forbidden. An independently approved bundle, "
                    "custodian SHA-256 and audit ID are required."
                )
            if has_non_human_evidence_marker(self.model_dump()) or any(
                _NONHUMAN_ID.search(unicodedata.normalize("NFKC", value))
                for value in (self.reader_id, self.wave, audit_id)
            ):
                raise ValueError("Synthetic evidence cannot be marked HUMAN_VERIFIED.")
        if self.provenance != "HUMAN_VERIFIED" and self.delayed_recall_48h_measured:
            raise ValueError(
                "48-hour delayed human recall CANNOT be marked measured under non-human or HUMAN_UNVERIFIED provenance."
            )
        if self.phase == "followup" and self.provenance != "HUMAN_VERIFIED":
            raise ValueError(
                "Follow-up phase observations are prohibited for non-HUMAN_VERIFIED provenance."
            )
        self.reader_id = unicodedata.normalize("NFKC", self.reader_id).strip()
        _reader_key(self.reader_id)
        dims = [d.dimension for d in self.dimension_scores]
        if len(dims) != len(set(dims)):
            raise ValueError("Duplicate dimension entries inside ArmEvaluationRecord.dimension_scores.")
        return self


class ThreeArmBlindEvaluation(Schema):
    schema_version: str = "17.0"
    paper_id: str
    is_unseen_holdout: bool
    protocol_sha256: str
    paper_pool_size: int = Field(default=1, ge=1)
    arms: list[ArmProvenanceReceipt] = Field(default_factory=list)
    records: list[ArmEvaluationRecord] = Field(default_factory=list)
    composite_total_score_banned: Literal[True] = True
    allow_original_to_win: Literal[True] = True
    multiplicity_correction: Literal["holm_bonferroni", "descriptive_no_p_values"] = "holm_bonferroni"
    _approved_hash: str | None = PrivateAttr(default=None)

    @classmethod
    def from_custodian(
        cls, payload: dict[str, Any], *, trusted_bundle_sha256: Set[str],
    ) -> "ThreeArmBlindEvaluation":
        """Load an externally audited JSON object, including its paper, protocol and all records.

        The caller must obtain the allowlist independently from a trusted custodian.
        Never derive it from the submitted data. Each digest covers the exact input
        object as UTF-8 JSON with sorted keys, no whitespace and unescaped Unicode.
        The digest checks integrity only. Human identity is established by the custodian.
        """
        # Parse the same frozen bytes that were checked, even if the caller mutates its input.
        raw = _canonical_payload(payload)
        if not isinstance(trusted_bundle_sha256, Set) or hashlib.sha256(raw).hexdigest() not in trusted_bundle_sha256:
            raise ValueError("Custodian has not approved this evaluation bundle.")
        ev = cls.model_validate_json(raw, context=_APPROVED_BUNDLE)
        ev._approved_hash = _evaluation_hash(ev)
        return ev


def _summarize_record_group(
    recs: list[ArmEvaluationRecord],
    pdf_sha256: str,
) -> dict[str, Any]:
    items = [it for r in recs for it in r.behavioral_items]
    by_kind: dict[str, dict[str, int]] = {}
    for kind in ("positive_application", "broken_condition_near_miss", "missing_info_abstain"):
        sub = [it for it in items if it.kind == kind]
        by_kind[kind] = {
            "n": len(sub),
            "both_correct": sum(1 for it in sub if it.decision_correct and it.justification_correct),
            "confident_wrong": sum(1 for it in sub if it.confident_wrong_attribution),
        }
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
    strata = sorted({r.reader_stratum for r in recs})
    phases = sorted({r.phase for r in recs})
    return {
        "pdf_sha256": pdf_sha256,
        "provenances": provs or ["HUMAN_UNVERIFIED"],
        "strata": strata,
        "phases": phases,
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


def summarize_three_arm_evaluation(ev: ThreeArmBlindEvaluation) -> dict[str, Any]:
    """Summarize behavioral accuracy, confident-wrong errors, and separate per-dimension scores.

    Strictly forbids pooling mixed provenances or cross-stratum/cross-phase observations.
    """
    if any(
        r.provenance == "HUMAN_VERIFIED" or r.delayed_recall_48h_measured or r.phase == "followup"
        for r in ev.records
    ) and ev._approved_hash != _evaluation_hash(ev):
        raise ValueError("Self-declared HUMAN_VERIFIED or changed custodian bundle.")
    arm_hashes = {a.arm: a.pdf_sha256 for a in ev.arms}
    issues: list[str] = []
    if len(arm_hashes) != len(ev.arms):
        issues.append("Duplicate arm receipt.")
    if not ev.paper_id.strip() or not ev.protocol_sha256.strip() or any(not v.strip() for v in arm_hashes.values()):
        issues.append("Blank paper, protocol or arm PDF binding.")
    if "arm_a_science_fixed_original" not in arm_hashes:
        issues.append("Missing arm_a_science_fixed_original baseline receipt.")
    if "arm_b_skilled_editor_control" not in arm_hashes:
        issues.append("Missing arm_b_skilled_editor_control (strong editor without Paper Studio).")
    candidates = [key for key in arm_hashes if key.startswith("arm_c_paper_studio_")]
    arm_c_key = candidates[0] if len(candidates) == 1 else None
    if arm_c_key is None:
        issues.append("Expected exactly one arm_c_paper_studio candidate receipt.")

    # Validate the complete roster before computing any cell statistics.
    all_provenances = sorted({r.provenance for r in ev.records})
    mixed_provenance = len(all_provenances) > 1
    all_strata = sorted({r.reader_stratum for r in ev.records})
    all_phases = sorted({r.phase for r in ev.records})
    seen_joint_keys: set[tuple[str, str]] = set()
    reader_arm_exposure: dict[str, str] = {}
    for r in ev.records:
        if r.arm not in arm_hashes:
            issues.append(f"Record has no matching arm receipt for {r.arm}.")
        elif r.pdf_sha256 != arm_hashes[r.arm]:
            issues.append(
                f"Hash mismatch for {r.arm}: record {r.pdf_sha256[:12]} != receipt {arm_hashes[r.arm][:12]}."
            )
        reader = _reader_key(r.reader_id)
        jkey = (reader, r.phase)
        if jkey in seen_joint_keys:
            issues.append(f"Duplicate reader_id in evaluation phase: {jkey}")
        seen_joint_keys.add(jkey)
        prev_arm = reader_arm_exposure.setdefault(reader, r.arm)
        if prev_arm != r.arm:
            issues.append(
                f"Cross-arm exposure: reader {r.reader_id!r} evaluated multiple arms "
                f"({prev_arm} and {r.arm}) on paper {ev.paper_id!r}."
            )

    # A mixed bundle can still be described per channel. Duplicate readers and
    # unbound records would contaminate even those within-channel estimates.
    invalid_records = bool(issues)
    if mixed_provenance:
        issues.append(
            f"Mixed provenance records cannot be pooled ({', '.join(all_provenances)}); "
            "report each provenance channel separately."
        )

    by_provenance_stratum_phase: dict[str, dict[str, Any]] = {}
    for prov in ([] if invalid_records else all_provenances):
        for stratum in all_strata:
            for phase in all_phases:
                cell_recs = [
                    r for r in ev.records
                    if r.provenance == prov and r.reader_stratum == stratum and r.phase == phase
                ]
                if not cell_recs:
                    continue
                cell_key = f"{prov}::{stratum}::{phase}"
                cell_arms: dict[str, Any] = {}
                for arm_rec in ev.arms:
                    arecs = [r for r in cell_recs if r.arm == arm_rec.arm]
                    if arecs:
                        cell_arms[arm_rec.arm] = _summarize_record_group(arecs, arm_rec.pdf_sha256)
                by_provenance_stratum_phase[cell_key] = {
                    "provenance": prov,
                    "reader_stratum": stratum,
                    "phase": phase,
                    "arms": cell_arms,
                }

    if invalid_records:
        pooling_reason = "INVALID_STRUCTURE"
    elif mixed_provenance:
        pooling_reason = "MIXED_PROVENANCE"
    elif len(all_phases) > 1 or len(all_strata) > 1:
        pooling_reason = "MULTI_PHASE_OR_MULTI_STRATUM_USE_STRATIFIED_TABLE"
    else:
        pooling_reason = None
    by_arm: dict[str, dict[str, Any]] = {}
    for arm_rec in ev.arms:
        recs = [r for r in ev.records if r.arm == arm_rec.arm]
        if pooling_reason:
            by_arm[arm_rec.arm] = {
                "pdf_sha256": arm_rec.pdf_sha256,
                "provenances": sorted({r.provenance for r in recs}) or ["HUMAN_UNVERIFIED"],
                "strata": sorted({r.reader_stratum for r in recs}),
                "phases": sorted({r.phase for r in recs}),
                "eval_records_n": len(recs),
                "behavioral_items_n": sum(len(r.behavioral_items) for r in recs),
                "decision_and_justification_accuracy": None,
                "pooling_blocked": True,
                "pooling_blocked_reason": pooling_reason,
                "confident_wrong_attributions": None,
                "by_task_kind": {},
                "per_dimension_separate": {},
                "delayed_recall_48h_status": (
                    "HUMAN_VERIFIED" if any(r.delayed_recall_48h_measured for r in recs) else "HUMAN_UNVERIFIED"
                ),
            }
        else:
            by_arm[arm_rec.arm] = _summarize_record_group(recs, arm_rec.pdf_sha256)

    product_value_note = "Insufficient arm records."
    if issues:
        product_value_note = "BLOCKED: invalid evaluation structure. Inspect the issues before comparing arms."
    elif pooling_reason:
        product_value_note = (
            "Multiple strata or phases present; cross-stratum/cross-phase pooling is disabled. "
            "Inspect by_provenance_stratum_phase separately."
        )
    elif ev.records and all_provenances != ["HUMAN_VERIFIED"]:
        product_value_note = "Descriptive data only. Human product superiority remains UNVERIFIED."
    elif arm_c_key and all(k in by_arm for k in ("arm_a_science_fixed_original", "arm_b_skilled_editor_control", arm_c_key)):
        acc_a = by_arm["arm_a_science_fixed_original"]["decision_and_justification_accuracy"]
        acc_b = by_arm["arm_b_skilled_editor_control"]["decision_and_justification_accuracy"]
        acc_c = by_arm[arm_c_key]["decision_and_justification_accuracy"]
        cw_a = by_arm["arm_a_science_fixed_original"]["confident_wrong_attributions"]
        cw_b = by_arm["arm_b_skilled_editor_control"]["confident_wrong_attributions"]
        cw_c = by_arm[arm_c_key]["confident_wrong_attributions"]
        if acc_a is not None and acc_b is not None and acc_c is not None:
            if acc_c > acc_a and acc_c < acc_b:
                product_value_note = "C beats A (original) but trails B (strong skilled editor): Paper Studio product value remains UNVERIFIED."
            elif acc_c < acc_a or (cw_a is not None and cw_c is not None and cw_c > cw_a):
                product_value_note = "ORIGINAL_WINS / REGRESSION: Arm C regressed in behavioral accuracy or confident-wrong attributions vs Arm A."
            elif acc_c >= acc_b and (cw_b is None or (cw_c is not None and cw_c <= cw_b)):
                product_value_note = "Arm C matches or exceeds both Arm A and strong editor Arm B on behavioral decision task (check provenance label)."
            else:
                product_value_note = "Mixed behavioral result across accuracy vs confident-wrong rate; inspect per-arm and per-dimension tables."

    generalizability_status = (
        "SINGLE_PAPER_ONLY_NOT_GENERALIZABLE"
        if ev.paper_pool_size < 2
        else "MULTI_PAPER_DESCRIPTIVE_CHECK_PROVENANCE"
    )
    return {
        "schema_version": ev.schema_version,
        "paper_id": ev.paper_id,
        "paper_pool_size": ev.paper_pool_size,
        "generalizability_status": generalizability_status,
        "is_unseen_holdout": ev.is_unseen_holdout,
        "protocol_sha256": ev.protocol_sha256,
        "composite_total_score_banned": True,
        "provenance_pooling_banned": True,
        "stratum_pooling_banned": True,
        "mixed_provenance_detected": mixed_provenance,
        "valid_structure": len(issues) == 0,
        "issues": issues,
        "product_value_note": product_value_note,
        "by_arm": by_arm,
        "by_provenance_stratum_phase": by_provenance_stratum_phase,
    }


def analyze_balanced_3x6(
    ev: ThreeArmBlindEvaluation,
    assignments: Mapping[str, Sequence[str]],
    *,
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Estimate reader-level decision-and-justification accuracy on a frozen A/B/C roster.

    Supply one paper, wave, stratum, phase and provenance. Each respondent must
    answer the same pre-specified set of distinct items. An absent reader or empty
    response contributes a missing outcome to the roster. Partial item batteries
    require an explicit scoring policy and are rejected here. No cross-paper or
    cross-outcome inference is performed.
    """
    summary = summarize_three_arm_evaluation(ev)
    if not summary["valid_structure"]:
        raise ValueError("Invalid evaluation structure. " + " ".join(summary["issues"]))
    if ev.multiplicity_correction != "holm_bonferroni":
        raise ValueError("This protocol allows descriptive results only.")
    cells = {(r.provenance, r.reader_stratum, r.phase, r.wave) for r in ev.records}
    if len(cells) > 1:
        raise ValueError("Balanced inference requires a single provenance, stratum, phase and wave.")
    if set(assignments) != {"A", "B", "C"} or any(
        isinstance(group, str) or len(group) != 6 for group in assignments.values()
    ):
        raise ValueError("Expected six assigned readers for each arm A, B and C.")
    outcomes: dict[str, dict[str, float | None]] = {
        arm: {_reader_key(reader): None for reader in readers}
        for arm, readers in assignments.items()
    }
    if len({reader for group in outcomes.values() for reader in group}) != 18:
        raise ValueError("Duplicate reader_id in assignment roster.")
    battery: dict[str, str] | None = None
    for r in ev.records:
        arm = r.arm.split("_")[1].upper()
        reader = _reader_key(r.reader_id)
        if arm not in outcomes or reader not in outcomes[arm]:
            raise ValueError("Observed reader or arm differs from the frozen assignment.")
        if not r.behavioral_items:
            continue
        tasks = {item.item_id.strip(): item.kind for item in r.behavioral_items}
        if "" in tasks or len(tasks) != len(r.behavioral_items) or (battery is not None and tasks != battery):
            raise ValueError("Expected the same distinct, non-blank item IDs and task kinds for every reader.")
        battery = tasks
        correct = sum(item.decision_correct and item.justification_correct for item in r.behavioral_items)
        outcomes[arm][reader] = correct / len(tasks)
    return {
        "paper_id": ev.paper_id,
        "protocol_sha256": ev.protocol_sha256,
        "provenance": ev.records[0].provenance if ev.records else None,
        "items_per_respondent": len(battery) if battery else 0,
        **balanced_3x6(outcomes, alpha=alpha),
    }
