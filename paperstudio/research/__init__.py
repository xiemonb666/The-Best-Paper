"""Paper Studio v16 — Universal Scientific Understanding & Expression Research Engine.

Provides runnable, domain-general, falsifiable workflows that work on ANY paper
(theory, generative models, architecture, empirical/systems, AI4S, PDF-only or LaTeX)
without hardcoding paper-specific keywords, numbers, or templates:
- Science Track (`science_track.py`): Lossless scientific decision & assumption
  reconstruction (zero 18/24/280/320/<4-word caps), denominator/scope-aware
  `check_claim_against_evidence`, full-text independent falsification, non-bypassable
  scientific sufficiency stop-gate, and 8-contribution x 22-domain multi-label tagging.
- Five-Pass Reconstruction (`five_pass.py`): Strict 5-pass closure auditing
  (`audit_five_pass_ledger`, `audit_closure_record`) enforcing non-empty passes 1-5,
  open-gap blocking, delivery pass/fail, and artifact SHA-256 binding.
- Expression Track (`expression_track.py`): Two-pass reader-order modeling,
  whole-paper coherence dependency graph, and upstream evidence freeze propagation.
"""

from .expression_track import (
    analyze_expression_and_coherence,
    build_research_bundle,
    clear_persisted_evidence_freezes,
    get_frozen_anchor_node_ids,
    propagate_evidence_change,
)
from .field_guide import (
    CONTRIBUTION_GUIDE,
    DOMAIN_GUIDE,
    build_domain_and_contribution_guidance,
)
from .five_pass import (
    CommitmentPayoffCheck,
    DeliveredArtifactCheck,
    FivePassReconstructionLedger,
    NarrativeRouteCandidate,
    ObjectionTransitionStep,
    RefutableScientificClaim,
    audit_closure_record,
    audit_five_pass_ledger,
)
from .models import (
    AssumptionCheck,
    DecisionReconstruction,
    DownstreamImpactReport,
    EditorialInterventionRecord,
    ExpressionTrace,
    FalsificationVerdict,
    ProvenanceTag,
    ReaderStateCheckpoint,
    ResearchAnalysisBundle,
    WholePaperCoherenceLink,
)
from .science_track import (
    check_claim_against_evidence,
    check_scientific_sufficiency,
    classify_contributions_and_domains,
    reconstruct_scientific_decision,
    run_independent_falsification,
)

# Backwards-friendly alias
ObjectionResolution = ObjectionTransitionStep

__all__ = [
    "AssumptionCheck",
    "CONTRIBUTION_GUIDE",
    "CommitmentPayoffCheck",
    "DOMAIN_GUIDE",
    "DecisionReconstruction",
    "DeliveredArtifactCheck",
    "DownstreamImpactReport",
    "EditorialInterventionRecord",
    "ExpressionTrace",
    "FalsificationVerdict",
    "FivePassReconstructionLedger",
    "NarrativeRouteCandidate",
    "ObjectionResolution",
    "ObjectionTransitionStep",
    "ProvenanceTag",
    "ReaderStateCheckpoint",
    "RefutableScientificClaim",
    "ResearchAnalysisBundle",
    "WholePaperCoherenceLink",
    "analyze_expression_and_coherence",
    "audit_closure_record",
    "audit_five_pass_ledger",
    "build_domain_and_contribution_guidance",
    "build_research_bundle",
    "check_claim_against_evidence",
    "check_scientific_sufficiency",
    "classify_contributions_and_domains",
    "clear_persisted_evidence_freezes",
    "get_frozen_anchor_node_ids",
    "propagate_evidence_change",
    "reconstruct_scientific_decision",
    "run_independent_falsification",
]
