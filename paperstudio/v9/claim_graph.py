"""Proposition-level evidence, narrative debt and proof audits for Paper Studio v9."""

from __future__ import annotations

from graphlib import CycleError, TopologicalSorter
from statistics import mean
from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints

from paperstudio.models import Schema

EpistemicStatus = Literal[
    "definition", "proved_theorem", "empirical_observation", "data_supported_inference",
    "mechanistic_hypothesis", "future_prediction", "open_problem",
]

# Editorial ordering for changes to a single proposition, weakest to strongest.
EPISTEMIC_STRENGTH_RANK: dict[EpistemicStatus, int] = {
    "open_problem": 0,
    "definition": 1,
    "future_prediction": 2,
    "mechanistic_hypothesis": 3,
    "data_supported_inference": 4,
    "empirical_observation": 5,
    "proved_theorem": 6,
}

Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
GenomeScore = Annotated[float, Field(ge=0, le=5)]


class AtomicClaim(Schema):
    claim_id: Identifier
    epistemic_status: EpistemicStatus
    proposition: str
    assumptions: list[str] = []
    quantifiers: list[str] = []
    scope: str = ""
    depends_on: list[Identifier] = []
    competing_explanations: list[str] = []
    distinctive_prediction: str = ""
    evidence_refs: list[str] = []
    limitations: list[str] = []
    source_node_ids: list[str] = []


class DebtPayoffLink(Schema):
    """Paragraph numbers are absolute offsets across the manuscript."""

    debt_id: Identifier
    question_or_tension: str
    opened_at_section: str
    opened_at_para: int = Field(ge=0)
    payoff_at_section: str | None = None
    payoff_at_para: int | None = Field(default=None, ge=0)
    payoff_kind: Literal[
        "worked_example", "toy_proof", "figure_proof", "theorem", "controlled_experiment",
        "explicit_open_problem", "unresolved",
    ]
    evidence_refs: list[str] = []


class ProofObligation(Schema):
    obligation_id: Identifier
    target_claim_id: Identifier
    indispensable_for_main_body: bool
    summary: str
    depends_on_lemmas: list[str] = []
    in_main_body: bool
    appendix_tag: str = ""
    verified_by_author: bool = False


class SemanticGenomeSnapshot(Schema):
    """The six ordinal genome measures distinguish missing ratings from zero."""

    epistemic_hook_type: str
    primitive_topology: str
    core_mental_primitive: str
    intro_move_chain: list[str]
    contrast_mechanism: str
    figure1_semantic_role: str
    prediction_error_strength: GenomeScore | None = None
    primitive_radiation_score: GenomeScore | None = None
    intuition_before_formalism: GenomeScore | None = None
    figure_prose_complementarity: GenomeScore | None = None
    semantic_escalation_discipline: GenomeScore | None = None
    epistemic_honesty_calibration: GenomeScore | None = None


class ClaimGraph(Schema):
    manuscript_id: Identifier
    track: str
    core_research_question: str
    core_mental_primitive: str
    primitive_topology: str
    epistemic_hook_type: str
    intro_move_chain: list[str] = []
    claims: list[AtomicClaim] = []
    debt_payoff_links: list[DebtPayoffLink] = []
    proof_obligations: list[ProofObligation] = []
    genome: SemanticGenomeSnapshot | None = None


class ClaimAuditFinding(Schema):
    code: str
    message: str
    claim_id: str = ""
    debt_id: str = ""
    obligation_id: str = ""


class ClaimGraphAuditReport(Schema):
    passed: bool
    blocking_findings: list[ClaimAuditFinding] = []
    advisory_findings: list[ClaimAuditFinding] = []
    metrics: dict[str, Any] = {}


def _index_claims(
    graph: ClaimGraph, blockers: list[ClaimAuditFinding], label: str,
) -> dict[str, AtomicClaim]:
    index: dict[str, AtomicClaim] = {}
    for claim in graph.claims:
        if claim.claim_id in index:
            blockers.append(ClaimAuditFinding(
                code="duplicate_claim_id", claim_id=claim.claim_id,
                message=f"Ambiguous claim ID in {label}: {claim.claim_id}.",
            ))
        else:
            index[claim.claim_id] = claim
    return index


def audit_claim_graph(graph: ClaimGraph) -> ClaimGraphAuditReport:
    """Check the dependency DAG, theorem support, proof placement and intro moves."""
    blockers: list[ClaimAuditFinding] = []
    warnings: list[ClaimAuditFinding] = []
    claims = _index_claims(graph, blockers, "graph")
    dependencies: TopologicalSorter[str] = TopologicalSorter()
    for claim in graph.claims:
        cid = claim.claim_id
        dependencies.add(cid, *claim.depends_on)
        for dep in sorted(set(claim.depends_on).difference(claims)):
            blockers.append(ClaimAuditFinding(
                code="dangling_dependency", claim_id=cid,
                message=f"{cid} depends on unknown claim {dep}.",
            ))
        if claim.epistemic_status == "proved_theorem":
            if not any(ref.strip() for ref in claim.evidence_refs):
                blockers.append(ClaimAuditFinding(
                    code="missing_theorem_evidence", claim_id=cid,
                    message="The theorem has no evidence reference.",
                ))
            if not any(item.strip() for item in claim.assumptions):
                warnings.append(ClaimAuditFinding(
                    code="missing_theorem_assumptions", claim_id=cid,
                    message="Confirm that the theorem needs no additional assumptions.",
                ))
    try:
        dependencies.prepare()
    except CycleError as exc:
        cycle = exc.args[1]
        blockers.append(ClaimAuditFinding(
            code="cyclic_dependency", claim_id=cycle[0],
            message="Proof dependency cycle: " + " -> ".join(cycle),
        ))

    latencies: list[int] = []
    for link in graph.debt_payoff_links:
        payoff = link.payoff_at_para
        if link.payoff_kind == "unresolved" or payoff is None:
            if link.payoff_kind != "explicit_open_problem":
                blockers.append(ClaimAuditFinding(
                    code="unresolved_debt", debt_id=link.debt_id,
                    message=f"No payoff for {link.question_or_tension!r}.",
                ))
        elif payoff < link.opened_at_para:
            blockers.append(ClaimAuditFinding(
                code="payoff_before_debt", debt_id=link.debt_id,
                message="Payoff precedes the paragraph opening the question.",
            ))
        else:
            latencies.append(payoff - link.opened_at_para)

    for proof in graph.proof_obligations:
        if proof.target_claim_id not in claims:
            blockers.append(ClaimAuditFinding(
                code="dangling_proof_target", claim_id=proof.target_claim_id,
                obligation_id=proof.obligation_id, message="Unknown target of proof obligation.",
            ))
        if proof.indispensable_for_main_body and not proof.in_main_body:
            blockers.append(ClaimAuditFinding(
                code="missing_main_body_proof", claim_id=proof.target_claim_id,
                obligation_id=proof.obligation_id,
                message=f"Main body requires this proof step: {proof.summary}",
            ))

    moves = set(graph.intro_move_chain)
    if "PRIMITIVE_SWAP" in moves and not moves.intersection({"INTUITION_BRIDGE", "FIRST_PAYOFF"}):
        warnings.append(ClaimAuditFinding(
            code="missing_intro_payoff",
            message="Give the reader intuition or a first payoff for the new primitive.",
        ))
    if graph.epistemic_hook_type == "INCREMENTAL_GAP_FILL":
        warnings.append(ClaimAuditFinding(
            code="incremental_gap_fill", message="Clarify what makes the opening question surprising.",
        ))
    if graph.primitive_topology == "MULTI_MODULE_PIPELINE":
        warnings.append(ClaimAuditFinding(
            code="multi_module_pipeline", message="Identify the primitive connecting the modules.",
        ))

    return ClaimGraphAuditReport(
        passed=not blockers, blocking_findings=blockers, advisory_findings=warnings,
        metrics={
            "claim_count": len(graph.claims),
            "proof_obligation_count": len(graph.proof_obligations),
            "debt_count": len(graph.debt_payoff_links),
            "measured_payoffs": len(latencies),
            "mean_debt_payoff_latency_paras": mean(latencies) if latencies else None,
            "max_debt_payoff_latency_paras": max(latencies, default=None),
        },
    )


def check_epistemic_conservation(baseline: ClaimGraph, revised: ClaimGraph) -> ClaimGraphAuditReport:
    """Require stable claim IDs, non-escalation and retention of stated qualifications."""
    blockers: list[ClaimAuditFinding] = []
    before = _index_claims(baseline, blockers, "baseline")
    after = _index_claims(revised, blockers, "revision")
    for cid, old in before.items():
        new = after.get(cid)
        if new is None:
            if old.epistemic_status in {"proved_theorem", "empirical_observation"}:
                blockers.append(ClaimAuditFinding(
                    code="missing_baseline_claim", claim_id=cid,
                    message=f"Revision omits a baseline {old.epistemic_status}: {old.proposition}",
                ))
            continue
        if EPISTEMIC_STRENGTH_RANK[new.epistemic_status] > EPISTEMIC_STRENGTH_RANK[old.epistemic_status]:
            blockers.append(ClaimAuditFinding(
                code="epistemic_escalation", claim_id=cid,
                message=f"Status strengthened from {old.epistemic_status} to {new.epistemic_status}.",
            ))
        for field in ("assumptions", "limitations"):
            retained = {s.strip() for s in getattr(new, field)}
            dropped = {s.strip() for s in getattr(old, field) if s.strip()} - retained
            if dropped:
                blockers.append(ClaimAuditFinding(
                    code=f"dropped_{field}", claim_id=cid,
                    message=f"Missing {field}: {', '.join(sorted(dropped))}.",
                ))
    return ClaimGraphAuditReport(
        passed=not blockers, blocking_findings=blockers,
        metrics={"baseline_claims": len(before), "revised_claims": len(after),
                 "matched_claims": len(before.keys() & after.keys())},
    )
