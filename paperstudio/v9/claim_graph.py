"""Proposition-level evidence, narrative debt, reader-facing dependencies and conservation audits (v10.0)."""

from __future__ import annotations

import re
from graphlib import CycleError, TopologicalSorter
from statistics import mean
from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints

from paperstudio.models import Schema

EpistemicStatus = Literal[
    "definition", "proved_theorem", "empirical_observation", "data_supported_inference",
    "mechanistic_hypothesis", "future_prediction", "open_problem",
]

ConclusionProvenance = Literal[
    "PROVED_BY_DETERMINISTIC_CHECK",
    "SUPPORTED_BY_SOURCE",
    "SUPPORTED_BY_INDEPENDENT_REVIEW",
    "AUTHOR_CONFIRMED",
    "CONTRADICTED",
    "UNRESOLVED",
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

_ANTONYM_PAIRS: tuple[tuple[str, str], ...] = (
    ("improve", "worsen"),
    ("improved", "worsened"),
    ("improves", "worsens"),
    ("increase", "decrease"),
    ("increased", "decreased"),
    ("increases", "decreases"),
    ("higher", "lower"),
    ("greater", "smaller"),
    ("larger", "smaller"),
    ("faster", "slower"),
    ("outperform", "underperform"),
    ("outperforms", "underperforms"),
    ("outperformed", "underperformed"),
    ("converge", "diverge"),
    ("converges", "diverges"),
    ("converged", "diverged"),
    ("stable", "unstable"),
    ("positive", "negative"),
    ("holds", "fails"),
    ("sufficient", "insufficient"),
    ("succeeds", "fails"),
    ("superior", "inferior"),
    ("reduces", "increases"),
    ("beats", "loses"),
)
_NEGATION_RE = re.compile(r"\b(?:not|no|never|cannot|can't|fails?\s+to|without|neither|nor|none)\b", re.I)
_NARROW_SCOPE_RE = re.compile(
    r"\b(?:some|certain|selected|subset|limited|specific|small|bounded|finite|restricted|empirical|single|few|observed)\b",
    re.I,
)
_BROAD_SCOPE_RE = re.compile(
    r"\b(?:all|every|any|universal|universally|always|general|generally|arbitrary|unconditional|global|everywhere)\b",
    re.I,
)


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
    # v10 reader-facing dependency fields (backward compatible defaults)
    question_answered: str = ""
    enables_inference: str = ""
    provenance: ConclusionProvenance = "UNRESOLVED"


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


def _proposition_polarity_reversed(old_text: str, new_text: str) -> str | None:
    """Detect direct polarity or directional reversal between baseline and revised proposition."""
    old_norm = re.sub(r"\s+", " ", old_text.lower()).strip()
    new_norm = re.sub(r"\s+", " ", new_text.lower()).strip()
    if old_norm == new_norm:
        return None
    old_tokens = set(re.findall(r"[a-z]+", old_norm))
    new_tokens = set(re.findall(r"[a-z]+", new_norm))
    for pos, neg in _ANTONYM_PAIRS:
        if pos in old_tokens and neg in new_tokens and neg not in old_tokens:
            return f"antonym flip ({pos!r} -> {neg!r})"
        if neg in old_tokens and pos in new_tokens and pos not in old_tokens:
            return f"antonym flip ({neg!r} -> {pos!r})"
    old_neg = len(_NEGATION_RE.findall(old_norm)) % 2
    new_neg = len(_NEGATION_RE.findall(new_norm)) % 2
    if old_neg != new_neg:
        return "negation polarity flip"
    return None


def _scope_broadened(old_scope: str, new_scope: str) -> str | None:
    """Detect scope loss or narrowing-to-universal broadening (e.g., 'some' -> 'all')."""
    o = old_scope.strip()
    n = new_scope.strip()
    if o == n:
        return None
    if o and not n:
        return f"baseline scope {o!r} was dropped"
    if _NARROW_SCOPE_RE.search(o) and _BROAD_SCOPE_RE.search(n) and not _NARROW_SCOPE_RE.search(n):
        return f"scope broadened from {o!r} to {n!r}"
    return None


def _quantifiers_broadened(old_quants: list[str], new_quants: list[str]) -> str | None:
    old_clean = [q.strip() for q in old_quants if q.strip()]
    new_clean = [q.strip() for q in new_quants if q.strip()]
    if old_clean == new_clean:
        return None
    if old_clean and not new_clean:
        return f"baseline quantifiers dropped: {old_clean}"
    old_joined = " ".join(old_clean)
    new_joined = " ".join(new_clean)
    if _NARROW_SCOPE_RE.search(old_joined) and _BROAD_SCOPE_RE.search(new_joined):
        return f"quantifier broadened ({old_clean} -> {new_clean})"
    return None


def audit_claim_graph(
    graph: ClaimGraph,
    *,
    require_claims: bool = False,
    valid_evidence_ids: set[str] | None = None,
    require_theorem_proof_obligations: bool = False,
) -> ClaimGraphAuditReport:
    """Check completeness, dependency DAG, theorem support, proof placement and intro moves."""
    blockers: list[ClaimAuditFinding] = []
    warnings: list[ClaimAuditFinding] = []

    # Anti-Exploit D1: Reject completely empty graphs or missing scientific frame!
    if not graph.core_research_question.strip() or not graph.core_mental_primitive.strip():
        blockers.append(ClaimAuditFinding(
            code="missing_core_scientific_frame",
            message="ClaimGraph must declare a non-empty core_research_question and core_mental_primitive.",
        ))
    if (
        not graph.claims
        and not graph.debt_payoff_links
        and not graph.proof_obligations
        and not graph.intro_move_chain
    ):
        blockers.append(ClaimAuditFinding(
            code="empty_claim_graph",
            message="Empty ClaimGraph cannot certify a manuscript.",
        ))
    elif require_claims and not graph.claims:
        blockers.append(ClaimAuditFinding(
            code="no_claims_extracted",
            message="ClaimGraph contains zero extracted claims while require_claims=True.",
        ))

    claims = _index_claims(graph, blockers, "graph")
    proof_targets = {p.target_claim_id for p in graph.proof_obligations}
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
            non_empty_refs = [ref.strip() for ref in claim.evidence_refs if ref.strip()]
            if not non_empty_refs:
                blockers.append(ClaimAuditFinding(
                    code="missing_theorem_evidence", claim_id=cid,
                    message="The theorem has no evidence reference.",
                ))
            elif valid_evidence_ids is not None:
                unresolved = [r for r in non_empty_refs if r not in valid_evidence_ids]
                if unresolved:
                    blockers.append(ClaimAuditFinding(
                        code="unresolved_theorem_evidence", claim_id=cid,
                        message=f"Theorem evidence_refs not found in manuscript registry: {', '.join(unresolved)}.",
                    ))
            if require_theorem_proof_obligations and cid not in proof_targets:
                blockers.append(ClaimAuditFinding(
                    code="missing_theorem_proof_obligation", claim_id=cid,
                    message="Proved theorem requires at least one registered ProofObligation.",
                ))
            if not any(item.strip() for item in claim.assumptions):
                warnings.append(ClaimAuditFinding(
                    code="missing_theorem_assumptions", claim_id=cid,
                    message="Confirm that the theorem needs no additional assumptions.",
                ))
        elif valid_evidence_ids is not None:
            unresolved = [r.strip() for r in claim.evidence_refs if r.strip() and r.strip() not in valid_evidence_ids]
            if unresolved:
                blockers.append(ClaimAuditFinding(
                    code="unresolved_evidence_ref", claim_id=cid,
                    message=f"Claim evidence_refs not found in registry: {', '.join(unresolved)}.",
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

    # Ordered intro chain audit (advisory — honors corpus diversity of 98 distinct move sequences!)
    chain = [m.strip() for m in graph.intro_move_chain if m.strip()]
    moves = set(chain)
    if "PRIMITIVE_SWAP" in moves:
        swap_idx = chain.index("PRIMITIVE_SWAP")
        after_swap = set(chain[swap_idx + 1 :])
        if not moves.intersection({"INTUITION_BRIDGE", "FIRST_PAYOFF"}):
            warnings.append(ClaimAuditFinding(
                code="missing_intro_payoff",
                message="Give the reader intuition or a first payoff for the new primitive.",
            ))
        elif not after_swap.intersection({"INTUITION_BRIDGE", "FIRST_PAYOFF"}):
            warnings.append(ClaimAuditFinding(
                code="intro_payoff_before_swap",
                message="INTUITION_BRIDGE or FIRST_PAYOFF appears before PRIMITIVE_SWAP in intro_move_chain.",
            ))
    if graph.epistemic_hook_type == "INCREMENTAL_GAP_FILL":
        warnings.append(ClaimAuditFinding(
            code="incremental_gap_fill",
            message="Controlled incremental discovery route: ensure the isolated axis and baseline are explicit without inventing artificial drama.",
        ))
    if graph.primitive_topology == "MULTI_MODULE_PIPELINE":
        warnings.append(ClaimAuditFinding(
            code="multi_module_pipeline",
            message="Identify the organizing principle or interface connecting the modules.",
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
    """Require bidirectional proposition, polarity, quantifier, scope, status and evidence conservation."""
    blockers: list[ClaimAuditFinding] = []
    warnings: list[ClaimAuditFinding] = []
    before = _index_claims(baseline, blockers, "baseline")
    after = _index_claims(revised, blockers, "revision")

    if not before and not after:
        blockers.append(ClaimAuditFinding(
            code="empty_conservation_comparison",
            message="Cannot certify epistemic conservation on two empty claim graphs.",
        ))

    for cid, old in before.items():
        new = after.get(cid)
        if new is None:
            if old.epistemic_status in {"proved_theorem", "empirical_observation"}:
                blockers.append(ClaimAuditFinding(
                    code="missing_baseline_claim", claim_id=cid,
                    message=f"Revision omits a baseline {old.epistemic_status}: {old.proposition}",
                ))
            elif old.epistemic_status in {"data_supported_inference", "mechanistic_hypothesis"}:
                warnings.append(ClaimAuditFinding(
                    code="omitted_secondary_claim", claim_id=cid,
                    message=f"Revision omitted baseline {old.epistemic_status} ({cid}); verify explicit disposition.",
                ))
            continue

        # 1. Status escalation (cannot silently turn hypothesis/observation into proved_theorem)
        if EPISTEMIC_STRENGTH_RANK[new.epistemic_status] > EPISTEMIC_STRENGTH_RANK[old.epistemic_status]:
            blockers.append(ClaimAuditFinding(
                code="epistemic_escalation", claim_id=cid,
                message=f"Status strengthened from {old.epistemic_status} to {new.epistemic_status}.",
            ))

        # 2. Anti-Exploit D2: Proposition polarity / directional reversal
        polarity_issue = _proposition_polarity_reversed(old.proposition, new.proposition)
        if polarity_issue:
            blockers.append(ClaimAuditFinding(
                code="proposition_polarity_reversal", claim_id=cid,
                message=f"Proposition meaning reversed ({polarity_issue}): {old.proposition!r} -> {new.proposition!r}.",
            ))

        # 3. Anti-Exploit D2: Scope broadening or drop ('some' -> 'all' or dropped scope)
        scope_issue = _scope_broadened(old.scope, new.scope)
        if scope_issue:
            blockers.append(ClaimAuditFinding(
                code="scope_broadening_or_loss", claim_id=cid,
                message=f"Claim scope altered impermissibly: {scope_issue}.",
            ))

        # 4. Anti-Exploit D2: Quantifier broadening or drop
        quant_issue = _quantifiers_broadened(old.quantifiers, new.quantifiers)
        if quant_issue:
            blockers.append(ClaimAuditFinding(
                code="quantifier_broadening_or_loss", claim_id=cid,
                message=f"Claim quantifiers altered impermissibly: {quant_issue}.",
            ))

        # 5. Assumptions and limitations retention
        for field in ("assumptions", "limitations"):
            retained = {s.strip() for s in getattr(new, field)}
            dropped = {s.strip() for s in getattr(old, field) if s.strip()} - retained
            if dropped:
                blockers.append(ClaimAuditFinding(
                    code=f"dropped_{field}", claim_id=cid,
                    message=f"Missing {field}: {', '.join(sorted(dropped))}.",
                ))

    # 6. Anti-Exploit D4: Audit newly added claims in revised graph
    for cid, new in after.items():
        if cid in before:
            continue
        if new.epistemic_status in {"proved_theorem", "empirical_observation"} and not any(
            r.strip() for r in new.evidence_refs
        ):
            blockers.append(ClaimAuditFinding(
                code="unsupported_added_claim", claim_id=cid,
                message=f"Revised graph adds {new.epistemic_status} {cid!r} without evidence_refs.",
            ))

    return ClaimGraphAuditReport(
        passed=not blockers,
        blocking_findings=blockers,
        advisory_findings=warnings,
        metrics={
            "baseline_claims": len(before),
            "revised_claims": len(after),
            "matched_claims": len(before.keys() & after.keys()),
            "added_claims": len(after.keys() - before.keys()),
        },
    )
