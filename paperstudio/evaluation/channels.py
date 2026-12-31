"""Keep the four evaluation axes separate from the four evidence channels.

Explicitly bans:
- "average total score higher -> pass"
- "score >= threshold -> classic"
- "reads closer to famous paper -> accept"
- Compensating a scientific error, evaluation contamination, or style violation with a high diagnostic score.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from paperstudio.models import Schema

NON_HUMAN_EVIDENCE_MARKERS: tuple[str, ...] = (
    "internal_simulation_only",
    "logical_separation_internal_simulation",
    "human_unverified",
    "simulated_only",
    "llm_simulation",
    "model_simulation",
    "simulated_reader",
    "synthetic_reader",
    "llm-only",
    "llm_only",
    "bot_only",
)


_SIM_TRUE_KEYS: frozenset[str] = frozenset({
    "is_simulated",
    "simulated",
    "simulation_only",
    "model_only",
    "llm_only",
    "synthetic",
})
_HUMAN_VERIFIED_KEYS: frozenset[str] = frozenset({
    "human_verified",
    "is_human",
    "real_human",
})


def _is_benign_non_simulated_flag(val: Any) -> bool:
    if val is False or val is None:
        return True
    if type(val) is int and val == 0:
        return True
    if isinstance(val, str):
        return val.strip().casefold() in {"", "false", "0", "no", "n", "off", "none"}
    return False


def _is_strict_human_verified_flag(val: Any) -> bool:
    if val is True:
        return True
    if isinstance(val, str):
        return val.strip().casefold() in {"true", "1", "yes", "y"}
    return False


def has_non_human_evidence_marker(value: Any) -> bool:
    """Recursively detect any simulation, LLM-only, or unverified provenance marker across keys, values, and flags."""
    if isinstance(value, str):
        low = value.casefold()
        return any(marker in low for marker in NON_HUMAN_EVIDENCE_MARKERS)
    if isinstance(value, dict):
        for k, v in value.items():
            k_norm = k.strip().casefold() if isinstance(k, str) else ""
            if k_norm in _SIM_TRUE_KEYS and not _is_benign_non_simulated_flag(v):
                return True
            if k_norm in _HUMAN_VERIFIED_KEYS and not _is_strict_human_verified_flag(v):
                return True
            if has_non_human_evidence_marker(k) or has_non_human_evidence_marker(v):
                return True
        return False
    if isinstance(value, (list, tuple, set)):
        return any(has_non_human_evidence_marker(item) for item in value)
    return False

EvaluationChannel = Literal[
    "mechanical_verification",
    "dev_diagnostics",
    "isolated_heldout_eval",
    "real_human_reader",
]

ComparisonOutcome = Literal[
    "CANDIDATE_PREFERRED_WITH_EVIDENCE",
    "ORIGINAL_WINS",
    "PARTIAL_WIN",
    "UNCERTAIN",
    "NO_NET_GAIN",
]

ChannelVerdict = Literal[
    ComparisonOutcome,
    "PASS",
    "FAIL",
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
    def engineering_passed(self) -> bool:
        return (
            self.missing_pages == 0
            and self.overflow_findings == 0
            and self.template_violations == 0
            and self.internal_leaks == 0
            and self.ghost_xobject_leaks == 0
            and not self.blocking_details
        )

    @property
    def passed(self) -> bool:
        return self.engineering_passed and not self.math_or_number_errors and not self.citation_errors


class ScientificFidelityEvidence(Schema):
    checked_claims: int = Field(default=0, ge=0, strict=True)
    evidence_pointer: str = ""
    violations: list[str] = Field(default_factory=list)


class AestheticPreference(Schema):
    source: Literal["author", "human", "model"]
    outcome: ComparisonOutcome
    evidence_pointer: str = Field(pattern=r"\S")


class EvaluationAxes(Schema):
    """Scope of the evidence. An attractive draft cannot discharge a claim check."""

    engineering_correctness: Literal["PASS", "FAIL"]
    scientific_fidelity: Literal["PASS", "FAIL", "UNVERIFIED"]
    reader_outcomes: ComparisonOutcome | Literal["HUMAN_UNVERIFIED"]
    aesthetic_preference: list[AestheticPreference]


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
        ComparisonOutcome,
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

    enrolled_human_readers: int = Field(default=0, ge=0, strict=True)
    offline_kit_ready: bool = False
    offline_kit_path: str = ""
    by_reader_role: dict[str, dict] = Field(default_factory=dict)
    spontaneous_questions_sample: list[str] = Field(default_factory=list)
    belief_revisions_sample: list[str] = Field(default_factory=list)
    delayed_recall_notes: list[str] = Field(default_factory=list)
    status_label: Literal["HUMAN_VERIFIED", "HUMAN_UNVERIFIED"] = "HUMAN_UNVERIFIED"
    outcome: ComparisonOutcome = "UNCERTAIN"


class FourChannelEvaluationBoard(Schema):
    schema_version: str = "13.0"
    candidate_sha256: str
    original_sha256: str
    mechanical: MechanicalCheckSummary
    scientific: ScientificFidelityEvidence
    axes: EvaluationAxes
    dev_diagnostics: list[DevDiagnosticObservation] = Field(default_factory=list)
    heldout_records: list[HeldOutEvalRecord] = Field(default_factory=list)
    human_reader: HumanReaderEvidence = Field(default_factory=HumanReaderEvidence)
    engineering_usability_status: Literal["PASS", "FAIL"] = "FAIL"
    simulated_eval_status: ChannelVerdict = "TIE_OR_INSUFFICIENT_EVIDENCE"
    human_effect_status: Literal["HUMAN_VERIFIED", "HUMAN_UNVERIFIED"] = "HUMAN_UNVERIFIED"
    composite_total_score_banned: Literal[True] = True
    non_compensable_blockers: list[str] = Field(default_factory=list)
    recommendation: str = ""


def evaluate_four_channel_board(
    *,
    original_sha256: str,
    candidate_sha256: str,
    mechanical: MechanicalCheckSummary,
    scientific: ScientificFidelityEvidence | None = None,
    aesthetic_preferences: list[AestheticPreference] | None = None,
    dev_diagnostics: list[DevDiagnosticObservation] | None = None,
    heldout_records: list[HeldOutEvalRecord] | None = None,
    human_reader: HumanReaderEvidence | None = None,
) -> FourChannelEvaluationBoard:
    """Evaluate all 4 channels separately with strict non-compensability and ZERO composite total score."""
    hr = human_reader or HumanReaderEvidence()
    science = scientific or ScientificFidelityEvidence()
    hrecs = list(heldout_records or [])
    blockers: list[str] = []
    blockers.extend(f"Scientific fidelity FAIL: {issue}" for issue in science.violations)
    if science.violations or mechanical.math_or_number_errors or mechanical.citation_errors:
        fidelity = "FAIL"
    elif science.checked_claims and science.evidence_pointer.strip():
        fidelity = "PASS"
    else:
        fidelity = "UNVERIFIED"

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

    # Retain the v12 usability flag. The v13 axes report engineering separately.
    eng_status: Literal["PASS", "FAIL"] = "PASS" if mechanical.passed and not science.violations else "FAIL"

    # Held-out channel summary (never overrides mechanical blockers; explicitly permits ORIGINAL_WINS!)
    unseen = [r for r in hrecs if r.is_unseen_paper and not r.contamination_detected]
    if not unseen:
        sim_status: ChannelVerdict = "TIE_OR_INSUFFICIENT_EVIDENCE"
    elif any(r.outcome == "CANDIDATE_REGRESSED" for r in unseen):
        sim_status = "ORIGINAL_WINS"
    elif any(r.outcome == "UNCERTAIN" for r in unseen):
        sim_status = "UNCERTAIN"
    elif all(r.outcome == "NO_NET_GAIN" for r in unseen):
        sim_status = "NO_NET_GAIN"
    elif any(r.outcome == "PARTIAL_WIN" for r in unseen):
        sim_status = "PARTIAL_WIN"
    else:
        cand_wins = [r for r in unseen if r.outcome == "CANDIDATE_PREFERRED_WITH_EVIDENCE"]
        airgap_evidenced_wins = [
            r
            for r in cand_wins
            if r.isolation_mode == "PHYSICAL_AIRGAP" and any(s.strip() for s in r.verbatim_evidence)
        ]
        orig_wins = [r for r in unseen if r.outcome == "ORIGINAL_WINS"]
        if orig_wins and not cand_wins:
            sim_status = "ORIGINAL_WINS"
        elif not cand_wins:
            # Pure TIE / NEITHER_PREFERRED records MUST NEVER inflate to CANDIDATE_PREFERRED_WITH_EVIDENCE!
            sim_status = "TIE_OR_INSUFFICIENT_EVIDENCE"
        elif all(r.isolation_mode == "LOGICAL_SEPARATION_INTERNAL_SIMULATION" for r in cand_wins):
            # Honest boundary: logical separation in shared environment is always labeled INTERNAL_SIMULATION_ONLY!
            sim_status = "INTERNAL_SIMULATION_ONLY"
        elif len(airgap_evidenced_wins) == len(unseen):
            sim_status = "CANDIDATE_PREFERRED_WITH_EVIDENCE"
        elif airgap_evidenced_wins:
            sim_status = "PARTIAL_WIN"
        else:
            sim_status = "TIE_OR_INSUFFICIENT_EVIDENCE"

    # E03: Enrollment count or bare transfer_total/completed_retellings counters NEVER establish HUMAN_VERIFIED.
    # First scan the ENTIRE HumanReaderEvidence payload (all role keys + nested values + all 3 note lists +
    # strict boolean/int/string provenance flags) for ANY simulation or non-human marker; if ANY marker or
    # simulated flag appears anywhere, reject the entire evidence block as HUMAN_UNVERIFIED before checking metrics.
    has_non_human_contamination = has_non_human_evidence_marker(
        {
            "by_reader_role": hr.by_reader_role,
            "spontaneous_questions_sample": hr.spontaneous_questions_sample,
            "belief_revisions_sample": hr.belief_revisions_sample,
            "delayed_recall_notes": hr.delayed_recall_notes,
        }
    )
    has_measured_human_outcomes = (not has_non_human_contamination) and (
        any(
            bool(text.strip())
            for text in hr.spontaneous_questions_sample + hr.belief_revisions_sample + hr.delayed_recall_notes
        )
        or any(
            isinstance(stats, dict)
            and type(stats.get("transfer_accuracy")) in (int, float)
            and 0 <= stats["transfer_accuracy"] <= 1
            and (
                "transfer_total" not in stats
                or (type(stats.get("transfer_total")) is int and stats["transfer_total"] >= 1)
            )
            for stats in hr.by_reader_role.values()
        )
    )
    human_status: Literal["HUMAN_VERIFIED", "HUMAN_UNVERIFIED"] = (
        "HUMAN_VERIFIED" if (hr.enrolled_human_readers >= 1 and has_measured_human_outcomes) else "HUMAN_UNVERIFIED"
    )
    hr = hr.model_copy(update={
        "status_label": human_status,
        "outcome": hr.outcome if human_status == "HUMAN_VERIFIED" else "UNCERTAIN",
    })
    axes = EvaluationAxes(
        engineering_correctness="PASS" if mechanical.engineering_passed else "FAIL",
        scientific_fidelity=fidelity,
        reader_outcomes=hr.outcome if human_status == "HUMAN_VERIFIED" else "HUMAN_UNVERIFIED",
        aesthetic_preference=list(aesthetic_preferences or []),
    )

    if blockers:
        rec_msg = (
            "DO NOT ADOPT CANDIDATE: engineering, scientific or contamination blocker(s) present. "
            "No diagnostic observation may offset scientific, style, or isolation defects."
        )
    elif "ORIGINAL_WINS" in (sim_status, axes.reader_outcomes):
        rec_msg = "KEEP ORIGINAL: reader or held-out evidence favored the original or detected regression."
    else:
        rec_msg = (
            f"Engineering {axes.engineering_correctness}. Scientific fidelity {fidelity}. "
            f"Held-out result {sim_status}. Human reader outcome {axes.reader_outcomes}. "
            "Review individual findings before adopting edits. Aesthetic preferences are recorded separately."
        )

    return FourChannelEvaluationBoard(
        candidate_sha256=candidate_sha256,
        original_sha256=original_sha256,
        mechanical=mechanical,
        scientific=science,
        axes=axes,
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
