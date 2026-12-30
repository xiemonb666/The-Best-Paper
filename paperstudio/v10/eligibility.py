"""Paper Studio v10.0 — 12 Scientifically Eligible Exposition Routes & 7-Test Analogy Gate.

Implements the first-principles anti-template framework distilled from 134 classics:
- Separates scientific source of interest, contribution organization, and exposition device.
- Enforces the 6-step Scientific Eligibility Procedure BEFORE drafting any dramatic opening.
- Treats 'Controlled Incremental Discovery' (no dramatic hook warranted) as a first-class route.
- Keeps analogies OFF by default unless all 7 falsifiable structural-isomorphism tests pass.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from paperstudio.models import Schema

RouteKind = Literal[
    "constructive_paradox",
    "executable_adversarial_game",
    "structural_deletion_replacement",
    "physical_bottleneck_inversion",
    "exact_mathematical_reduction",
    "constructive_reparameterization",
    "phenomenon_discovery",
    "mechanism_discrimination",
    "structural_constraint_representation",
    "measurement_and_abstraction",
    "system_capability_demonstration",
    "controlled_incremental_discovery",
]


class RouteDefinition(Schema):
    route_kind: RouteKind
    title: str
    corpus_witnesses: list[str]
    eligibility_requirement: str
    disqualifying_veto: str


TWELVE_ELIGIBLE_ROUTES: tuple[RouteDefinition, ...] = (
    RouteDefinition(
        route_kind="constructive_paradox",
        title="Constructive Paradox",
        corpus_witnesses=["M01 ResNet"],
        eligibility_requirement="A recoverable baseline or justified expectation conflicts with a matched observation.",
        disqualifying_veto="Only test performance deteriorates, or baseline containment is unsupported.",
    ),
    RouteDefinition(
        route_kind="executable_adversarial_game",
        title="Executable Adversarial Game",
        corpus_witnesses=["M03 GAN", "C18 WGAN"],
        eligibility_requirement="Distinct interacting objectives, observable feedback, specified updates, and a meaningful equilibrium concept.",
        disqualifying_veto="Modules merely cooperate, or proposed players have no genuine conflicting objective.",
    ),
    RouteDefinition(
        route_kind="structural_deletion_replacement",
        title="Structural Deletion and Replacement",
        corpus_witnesses=["M02 Attention", "E05 ViT"],
        eligibility_requirement="An identifiable conventional component is removed and its necessary functions are traced to substitutes.",
        disqualifying_veto="The removed component secretly remains, or preserving its function is never demonstrated.",
    ),
    RouteDefinition(
        route_kind="physical_bottleneck_inversion",
        title="Physical Bottleneck Inversion",
        corpus_witnesses=["E03 FlashAttention"],
        eligibility_requirement="A standard cost proxy diverges from measured cost with a physical mechanism connecting them.",
        disqualifying_veto="Only asymptotic FLOPs improve, or timing comparisons silently change workload.",
    ),
    RouteDefinition(
        route_kind="exact_mathematical_reduction",
        title="Exact Mathematical Reduction",
        corpus_witnesses=["E07 DPO", "E34 Flow Matching"],
        eligibility_requirement="The transformed problem preserves a precisely stated mathematical object under explicit assumptions.",
        disqualifying_veto="The transformation is approximate, alters the sampling law, or preserves gradients while claiming loss equality.",
    ),
    RouteDefinition(
        route_kind="constructive_reparameterization",
        title="Constructive Reparameterization",
        corpus_witnesses=["E06 LoRA", "E14 VAE", "E15 DDPM"],
        eligibility_requirement="A change of variables exposes computationally useful structure or a tractable estimator.",
        disqualifying_veto="The advertised advantage relies on a second uncontrolled change.",
    ),
    RouteDefinition(
        route_kind="phenomenon_discovery",
        title="Phenomenon Discovery",
        corpus_witnesses=["C30 Grokking", "N14 Double Descent"],
        eligibility_requirement="A measured trajectory or regime exhibits a distinctive, reproducible pattern with specified axes and protocols.",
        disqualifying_veto="A single selected curve is generalized into a universal law, or an unexplained observation is presented as causal mechanism.",
    ),
    RouteDefinition(
        route_kind="mechanism_discrimination",
        title="Mechanism Discrimination",
        corpus_witnesses=["M06 Lottery Ticket", "M05 Generalization", "C07 ConvNeXt"],
        eligibility_requirement="Plausible competing explanations predict distinguishable outcomes under a controlled intervention.",
        disqualifying_veto="The comparison changes multiple unresolved causes simultaneously.",
    ),
    RouteDefinition(
        route_kind="structural_constraint_representation",
        title="Representation of a Structural Constraint",
        corpus_witnesses=["E41 U-Net", "E12 E(n)-Equivariant GNNs"],
        eligibility_requirement="The task has an explicit geometric or algebraic requirement captured by the architecture.",
        disqualifying_veto="An appealing diagram has no demonstrated mathematical connection to the task requirement.",
    ),
    RouteDefinition(
        route_kind="measurement_and_abstraction",
        title="Measurement and Abstraction",
        corpus_witnesses=["M13 Shannon", "E20 Information Bottleneck"],
        eligibility_requirement="A justified abstraction renders previously disparate systems comparable or measurable.",
        disqualifying_veto="The discarded information materially alters the defined objective.",
    ),
    RouteDefinition(
        route_kind="system_capability_demonstration",
        title="System-Level Capability Demonstration",
        corpus_witnesses=["N24 AlphaFold 2", "C14 Segment Anything"],
        eligibility_requirement="A meaningful capability is evaluated against credible benchmarks with population and metric precisely defined.",
        disqualifying_veto="A curated gallery or headline subset substitutes for properly scoped evaluation.",
    ),
    RouteDefinition(
        route_kind="controlled_incremental_discovery",
        title="Controlled Incremental Discovery (No Manufactured Drama)",
        corpus_witnesses=["C04 VGG", "A08 Missing Score Matching", "N01 AlphaFold-Multimer"],
        eligibility_requirement="A neglected axis is systematically isolated or a practically consequential extension is rigorously demonstrated.",
        disqualifying_veto="The optimizer invents a false historical impossibility or dramatic contradiction to inflate the result.",
    ),
)

ROUTE_BY_KIND: dict[RouteKind, RouteDefinition] = {r.route_kind: r for r in TWELVE_ELIGIBLE_ROUTES}


class PriorBeliefEvidence(Schema):
    belief_statement: str
    support_kind: Literal["mathematical_derivation", "primary_citation", "empirical_baseline", "unsupported_folklore"]
    source_anchor: str = ""


class RouteCandidateProposal(Schema):
    route_kind: RouteKind
    literal_advance_summary: str
    bound_evidence_ids: list[str] = Field(default_factory=list)
    prior_beliefs: list[PriorBeliefEvidence] = Field(default_factory=list)
    strongest_disqualifying_case: str
    disqualification_refuted_by_evidence: bool = False


class EligibilityAuditResult(Schema):
    route_kind: RouteKind
    eligible: bool
    veto_reasons: list[str] = Field(default_factory=list)
    recommended_fallback: RouteKind | None = None


def evaluate_route_eligibility(proposal: RouteCandidateProposal) -> EligibilityAuditResult:
    """Enforce the 6-step anti-fake-drama Scientific Eligibility Gate before drafting."""
    vetoes: list[str] = []
    if len(proposal.literal_advance_summary.strip()) < 20:
        vetoes.append("Missing concrete literal-language summary of the scientific advance.")
    if not proposal.bound_evidence_ids:
        vetoes.append("Route is not bound to any equation, figure, theorem, table, or source evidence ID.")
    if len(proposal.strongest_disqualifying_case.strip()) < 15:
        vetoes.append("Must construct the strongest disqualifying counter-case before accepting a route.")

    # Non-incremental routes that rely on surprising a prior belief MUST have real documentary/math support!
    dramatic_routes: set[RouteKind] = {
        "constructive_paradox",
        "executable_adversarial_game",
        "structural_deletion_replacement",
        "physical_bottleneck_inversion",
        "phenomenon_discovery",
        "mechanism_discrimination",
    }
    if proposal.route_kind in dramatic_routes:
        if not proposal.prior_beliefs:
            vetoes.append(f"Route {proposal.route_kind!r} requires at least one documented prior belief or baseline expectation.")
        elif all(pb.support_kind == "unsupported_folklore" for pb in proposal.prior_beliefs):
            vetoes.append("All stated prior beliefs are unsupported folklore ('everyone assumed X'); cannot stage fake consensus.")
        if not proposal.disqualification_refuted_by_evidence:
            vetoes.append("Strongest disqualifying counter-case has not been refuted by manuscript evidence.")

    if vetoes:
        return EligibilityAuditResult(
            route_kind=proposal.route_kind,
            eligible=False,
            veto_reasons=vetoes,
            recommended_fallback="controlled_incremental_discovery",
        )
    return EligibilityAuditResult(route_kind=proposal.route_kind, eligible=True)


# ---------------------------------------------------------------------------
# Seven Falsifiable Tests for Any Analogy (Default-Off Gate)
# ---------------------------------------------------------------------------

class AnalogyRoleMapping(Schema):
    story_actor_or_object: str
    technical_object: str
    conflates_distinct_objects: bool = False


class AnalogyFalsificationSpec(Schema):
    """Contract required before any analogy may appear in a manuscript rewrite."""

    analogy_title: str
    role_mappings: list[AnalogyRoleMapping] = Field(default_factory=list)
    concrete_transition_execution: str = ""
    counterfactual_perturbation_prediction: str = ""
    derived_failure_regime: str = ""
    equilibrium_or_invariant_conditions: str = ""
    explicit_boundary_disclosures: list[str] = Field(default_factory=list)
    literal_control_ablation_outcome: Literal[
        "untested",
        "analogy_beats_literal_on_transfer",
        "literal_ties_or_beats_analogy",
        "analogy_increases_false_inferences",
    ] = "untested"


class AnalogyGateVerdict(Schema):
    approved: bool
    passed_tests: list[str] = Field(default_factory=list)
    failed_tests: list[str] = Field(default_factory=list)
    action: Literal["retain_analogy", "downgrade_to_literal_exposition"]


def audit_analogy_seven_tests(spec: AnalogyFalsificationSpec) -> AnalogyGateVerdict:
    """Default-OFF gate: an analogy survives ONLY if it clears all 7 falsifiable tests."""
    passed: list[str] = []
    failed: list[str] = []

    # Test 1: Role correspondence
    if len(spec.role_mappings) >= 2 and not any(m.conflates_distinct_objects for m in spec.role_mappings):
        passed.append("1_role_correspondence")
    else:
        failed.append("1_role_correspondence: requires >=2 mapped roles with zero silent conflation.")

    # Test 2: Transition execution
    if len(spec.concrete_transition_execution.strip()) >= 20:
        passed.append("2_transition_execution")
    else:
        failed.append("2_transition_execution: static resemblance without concrete state update.")

    # Test 3: Counterfactual transfer
    if len(spec.counterfactual_perturbation_prediction.strip()) >= 20:
        passed.append("3_counterfactual_transfer")
    else:
        failed.append("3_counterfactual_transfer: must predict technical consequence of perturbing a source condition.")

    # Test 4: Failure prediction
    if len(spec.derived_failure_regime.strip()) >= 20:
        passed.append("4_failure_prediction")
    else:
        failed.append("4_failure_prediction: must derive a genuine failure mode from the mapped mechanism.")

    # Test 5: Equilibrium or invariant
    if len(spec.equilibrium_or_invariant_conditions.strip()) >= 15:
        passed.append("5_equilibrium_or_invariant")
    else:
        failed.append("5_equilibrium_or_invariant: must distinguish observable symptom from sufficient condition.")

    # Test 6: Boundary disclosure
    non_empty_bounds = [b.strip() for b in spec.explicit_boundary_disclosures if len(b.strip()) >= 12]
    if non_empty_bounds:
        passed.append("6_boundary_disclosure")
    else:
        failed.append("6_boundary_disclosure: must state at least one tempting inference the analogy does NOT license.")

    # Test 7: Ablation against literal exposition
    if spec.literal_control_ablation_outcome == "analogy_beats_literal_on_transfer":
        passed.append("7_ablation_vs_literal")
    else:
        failed.append(
            f"7_ablation_vs_literal: outcome is {spec.literal_control_ablation_outcome!r}; "
            "default to precise literal exposition unless analogy measurably improves transfer without false inferences."
        )

    approved = len(failed) == 0
    return AnalogyGateVerdict(
        approved=approved,
        passed_tests=passed,
        failed_tests=failed,
        action="retain_analogy" if approved else "downgrade_to_literal_exposition",
    )
