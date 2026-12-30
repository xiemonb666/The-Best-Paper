"""Strict 4-channel anti-Goodhart evaluation board (v12.0 §8.1).

Explicitly bans:
- "average total score higher -> pass"
- "score >= threshold -> classic"
- "reads closer to famous paper -> accept"
- Compensating a scientific error, evaluation contamination, or style violation with a high diagnostic score.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from paperstudio.models import Schema

EvaluationChannel = Literal[
    "mechanical_verification",
    "dev_diagnostics",
    "isolated_heldout_eval",
    "real_human_reader",
]

ChannelVerdict = Literal[
    "PASS",
    "FAIL",
    "CANDIDATE_PREFERRED_WITH_EVIDENCE",
    "ORIGINAL_WINS",
    "TIE_OR_INSUFFICIENT_EVIDENCE",
    "NEITHER_PREFERRED",
    "INTERNAL_SIMULATION_ONLY",
    "HUMAN_UNVERIFIED",
]


class MechanicalCheckSummary(Schema):
    """Channel 1: Zero alarms proves integrity only — NEVER proves good writing."""

    missing_pages: int = 0
    overflow_findings: int = 0
    template_violations: int = 0
    math_or_number_errors: int = 0
    citation_errors: int = 0
    internal_leaks: int = 0
    ghost_xobject_leaks: int = 0
    blocking_details: list[str] = Field(default_factory=list)

    @property
    def passed(self) -> bool:
        return (
            self.missing_pages == 0
            and self.overflow_findings == 0
            and self.template_violations == 0
            and self.math_or_number_errors == 0
            and self.citation_errors == 0
            and self.internal_leaks == 0
            and self.ghost_xobject_leaks == 0
            and not self.blocking_details
        )


class DevDiagnosticObservation(Schema):
    """Channel 2: Problem-localization aid ONLY — never an optimization objective or selection criterion."""

    observation_id: str
    location: str
    suspected_misreading: str
    evidence_pointer: str
    failure_example: str = ""
    keep_or_revert_reason: str = ""
    uncertainty_note: str = ""


class HeldOutEvalRecord(Schema):
    """Channel 3: Frozen, isolated held-out generalization check (never repeatedly tuned on!)."""

    paper_id: str
    is_unseen_paper: bool
    is_already_good_control: bool = False
    isolation_mode: Literal["PHYSICAL_AIRGAP", "LOGICAL_SEPARATION_INTERNAL_SIMULATION"] = (
        "LOGICAL_SEPARATION_INTERNAL_SIMULATION"
    )
    contamination_detected: bool = False
    outcome: Literal[
        "CANDIDATE_PREFERRED_WITH_EVIDENCE",
        "ORIGINAL_WINS",
        "TIE",
        "NEITHER_PREFERRED",
        "CANDIDATE_REGRESSED",
    ]
    novel_transfer_accuracy_orig: float | None = None
    novel_transfer_accuracy_cand: float | None = None
    preserved_good_prose_ratio: float | None = None
    verbatim_evidence: list[str] = Field(default_factory=list)
    failed_cases: list[str] = Field(default_factory=list)


class HumanReaderEvidence(Schema):
    """Channel 4: Real human first-read, transfer, and delayed recall (never simulated by model votes!)."""

    enrolled_human_readers: int = 0
    offline_kit_ready: bool = False
    offline_kit_path: str = ""
    by_reader_role: dict[str, dict] = Field(default_factory=dict)
    spontaneous_questions_sample: list[str] = Field(default_factory=list)
    belief_revisions_sample: list[str] = Field(default_factory=list)
    delayed_recall_notes: list[str] = Field(default_factory=list)
    status_label: Literal["HUMAN_VERIFIED", "HUMAN_UNVERIFIED"] = "HUMAN_UNVERIFIED"


class FourChannelEvaluationBoard(Schema):
    schema_version: str = "12.0"
    candidate_sha256: str
    original_sha256: str
    mechanical: MechanicalCheckSummary
    dev_diagnostics: list[DevDiagnosticObservation] = Field(default_factory=list)
    heldout_records: list[HeldOutEvalRecord] = Field(default_factory=list)
    human_reader: HumanReaderEvidence = Field(default_factory=HumanReaderEvidence)
    engineering_usability_status: Literal["PASS", "FAIL"] = "FAIL"
    simulated_eval_status: ChannelVerdict = "TIE_OR_INSUFFICIENT_EVIDENCE"
    human_effect_status: Literal["HUMAN_VERIFIED", "HUMAN_UNVERIFIED"] = "HUMAN_UNVERIFIED"
    composite_total_score_banned: bool = True
    non_compensable_blockers: list[str] = Field(default_factory=list)
    recommendation: str = ""


def evaluate_four_channel_board(
    *,
    original_sha256: str,
    candidate_sha256: str,
    mechanical: MechanicalCheckSummary,
    dev_diagnostics: list[DevDiagnosticObservation] | None = None,
    heldout_records: list[HeldOutEvalRecord] | None = None,
    human_reader: HumanReaderEvidence | None = None,
) -> FourChannelEvaluationBoard:
    """Evaluate all 4 channels separately with strict non-compensability and ZERO composite total score."""
    hr = human_reader or HumanReaderEvidence()
    hrecs = list(heldout_records or [])
    blockers: list[str] = []

    if not mechanical.passed:
        if mechanical.math_or_number_errors:
            blockers.append(f"Mechanical channel FAIL: {mechanical.math_or_number_errors} math/number error(s).")
        if mechanical.template_violations:
            blockers.append(f"Mechanical channel FAIL: {mechanical.template_violations} official style violation(s).")
        if mechanical.internal_leaks:
            blockers.append(f"Mechanical channel FAIL: {mechanical.internal_leaks} internal/benchmark text leak(s).")
        if mechanical.ghost_xobject_leaks:
            blockers.append(f"Mechanical channel FAIL: {mechanical.ghost_xobject_leaks} ghost XObject text leak(s).")
        if mechanical.overflow_findings:
            blockers.append(f"Mechanical channel FAIL: {mechanical.overflow_findings} embedded figure/legend overflow(s).")
        if mechanical.missing_pages:
            blockers.append(f"Mechanical channel FAIL: {mechanical.missing_pages} missing page(s).")
        if mechanical.citation_errors:
            blockers.append(f"Mechanical channel FAIL: {mechanical.citation_errors} citation error(s).")
        blockers.extend(mechanical.blocking_details)

    for rec in hrecs:
        if rec.contamination_detected:
            blockers.append(f"Evaluation contamination detected on held-out paper '{rec.paper_id}'.")

    eng_status: Literal["PASS", "FAIL"] = "PASS" if mechanical.passed else "FAIL"

    # Held-out channel summary (never overrides mechanical blockers; explicitly permits ORIGINAL_WINS!)
    unseen = [r for r in hrecs if r.is_unseen_paper and not r.contamination_detected]
    if not unseen:
        sim_status: ChannelVerdict = "TIE_OR_INSUFFICIENT_EVIDENCE"
    elif any(r.outcome == "CANDIDATE_REGRESSED" for r in unseen):
        sim_status = "ORIGINAL_WINS"
    else:
        cand_wins = [r for r in unseen if r.outcome == "CANDIDATE_PREFERRED_WITH_EVIDENCE"]
        airgap_evidenced_wins = [
            r
            for r in cand_wins
            if r.isolation_mode == "PHYSICAL_AIRGAP" and bool(r.verbatim_evidence)
        ]
        orig_wins = [r for r in unseen if r.outcome == "ORIGINAL_WINS"]
        if orig_wins and len(orig_wins) >= len(cand_wins):
            sim_status = "ORIGINAL_WINS"
        elif not cand_wins:
            # Pure TIE / NEITHER_PREFERRED records MUST NEVER inflate to CANDIDATE_PREFERRED_WITH_EVIDENCE!
            sim_status = "TIE_OR_INSUFFICIENT_EVIDENCE"
        elif all(r.isolation_mode == "LOGICAL_SEPARATION_INTERNAL_SIMULATION" for r in cand_wins):
            # Honest boundary: logical separation in shared environment is always labeled INTERNAL_SIMULATION_ONLY!
            sim_status = "INTERNAL_SIMULATION_ONLY"
        elif airgap_evidenced_wins:
            sim_status = "CANDIDATE_PREFERRED_WITH_EVIDENCE"
        else:
            sim_status = "TIE_OR_INSUFFICIENT_EVIDENCE"

    # E03: Enrollment count alone NEVER establishes HUMAN_VERIFIED — require real measured human outcomes!
    has_measured_human_outcomes = bool(
        hr.by_reader_role
        or hr.spontaneous_questions_sample
        or hr.belief_revisions_sample
        or hr.delayed_recall_notes
    )
    human_status: Literal["HUMAN_VERIFIED", "HUMAN_UNVERIFIED"] = (
        "HUMAN_VERIFIED" if (hr.enrolled_human_readers >= 1 and has_measured_human_outcomes) else "HUMAN_UNVERIFIED"
    )
    hr = hr.model_copy(update={"status_label": human_status})

    if blockers:
        rec_msg = (
            "DO NOT ADOPT CANDIDATE: non-compensable mechanical or contamination blocker(s) present. "
            "No diagnostic observation may offset scientific, style, or isolation defects."
        )
    elif sim_status == "ORIGINAL_WINS":
        rec_msg = "KEEP ORIGINAL: isolated evaluation favored original or detected regression in candidate."
    elif human_status == "HUMAN_UNVERIFIED":
        rec_msg = (
            "Engineering checks PASS and internal/held-out evidence is recorded separately; "
            "real human reading effect remains HUMAN_UNVERIFIED — use the bundled Offline Blind-Read Kit for real-reader confirmation."
        )
    elif sim_status != "CANDIDATE_PREFERRED_WITH_EVIDENCE":
        rec_msg = (
            f"Human evidence is recorded, but isolated held-out channel status is '{sim_status}' "
            "(not air-gapped candidate preference); do not claim all channels verified."
        )
    else:
        rec_msg = "Engineering, isolated held-out, and enrolled human evidence all verified without non-compensable blockers."

    return FourChannelEvaluationBoard(
        candidate_sha256=candidate_sha256,
        original_sha256=original_sha256,
        mechanical=mechanical,
        dev_diagnostics=list(dev_diagnostics or []),
        heldout_records=hrecs,
        human_reader=hr,
        engineering_usability_status=eng_status,
        simulated_eval_status=sim_status,
        human_effect_status=human_status,
        composite_total_score_banned=True,
        non_compensable_blockers=blockers,
        recommendation=rec_msg,
    )
