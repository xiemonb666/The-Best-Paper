"""Paper Studio v10.0 — Proposition-Level Scientific Reconstruction & Anti-Goodhart Engine.

Upgraded from v9.0 with whole-manuscript multi-file coverage, anti-gaming diagnostics,
bidirectional proposition/polarity/scope/quantifier conservation, multi-axis visual contracts,
and Four-Gate Non-Scalar Selection:

- ``baseline_audit``: Layer 0 Whole-Manuscript Multi-File & Asset Deliverability Audit.
- ``claim_graph``: Layer 1 & 4 Proposition DAG, Bidirectional Conservation, Proof Obligations.
- ``visual_spec``: Layer 3 Mathematical Visual Contracts, SVG/TikZ Parsing & Non-Tautological Assertions.
- ``reconstruction``: Layer 2 Four-Gate Anti-Goodhart Selection & 4-Version Factorial Ablation.
- ``semantic_flow``: Layer 2 & 5 Exploratory Distributional Flow, Symbol Forensics & Anti-Gaming Checks.
"""

from __future__ import annotations

from paperstudio.v9.baseline_audit import (
    BaselineAuditReport,
    BaselineDefect,
    CoverageStatus,
    audit_manuscript_baseline,
    expand_latex_includes,
)
from paperstudio.v9.claim_graph import (
    EPISTEMIC_STRENGTH_RANK,
    AtomicClaim,
    ClaimAuditFinding,
    ClaimGraph,
    ClaimGraphAuditReport,
    ConclusionProvenance,
    DebtPayoffLink,
    EpistemicStatus,
    ProofObligation,
    SemanticGenomeSnapshot,
    audit_claim_graph,
    check_epistemic_conservation,
)
from paperstudio.v9.reconstruction import (
    AblationVersion,
    AblationVersionResult,
    CandidateMetrics,
    CandidateRankingDecision,
    CognitiveReaderProfile,
    FourVersionAblationReport,
    StructuralCandidate,
    V10CandidateRecord,
    V10SelectionDecision,
    rank_v9_candidates_constrained,
    score_four_version_ablation,
    select_v10_candidate_four_gate,
)
from paperstudio.v9.semantic_flow import (
    CleanSymbolForensics,
    DistributionalFlowMetrics,
    SubtractionFinding,
    V9SemanticFlowAudit,
    ValidityStatus,
    audit_subtraction_and_voice,
    compute_clean_symbol_forensics,
    compute_distributional_semantic_flow,
    extract_clean_prose_from_tex,
    load_v9_three_layer_laws,
)
from paperstudio.v9.visual_spec import (
    BoundaryAssertion,
    BoundaryCheckOutcome,
    MathVisualSpec,
    VisualSemanticRole,
    VisualVerificationDimensions,
    VisualVerificationReport,
    safe_eval_math_assertion,
    verify_visual_spec,
)

__all__ = [
    # Layer 0
    "CoverageStatus",
    "BaselineDefect",
    "BaselineAuditReport",
    "expand_latex_includes",
    "audit_manuscript_baseline",
    # Layer 1 & 4
    "EpistemicStatus",
    "ConclusionProvenance",
    "EPISTEMIC_STRENGTH_RANK",
    "AtomicClaim",
    "DebtPayoffLink",
    "ProofObligation",
    "SemanticGenomeSnapshot",
    "ClaimGraph",
    "ClaimAuditFinding",
    "ClaimGraphAuditReport",
    "audit_claim_graph",
    "check_epistemic_conservation",
    # Layer 3
    "VisualSemanticRole",
    "BoundaryAssertion",
    "MathVisualSpec",
    "BoundaryCheckOutcome",
    "VisualVerificationDimensions",
    "VisualVerificationReport",
    "safe_eval_math_assertion",
    "verify_visual_spec",
    # Layer 2
    "CandidateMetrics",
    "StructuralCandidate",
    "CandidateRankingDecision",
    "rank_v9_candidates_constrained",
    "CognitiveReaderProfile",
    "V10CandidateRecord",
    "V10SelectionDecision",
    "select_v10_candidate_four_gate",
    "AblationVersion",
    "AblationVersionResult",
    "FourVersionAblationReport",
    "score_four_version_ablation",
    # Layer 2 & 5
    "ValidityStatus",
    "DistributionalFlowMetrics",
    "CleanSymbolForensics",
    "SubtractionFinding",
    "V9SemanticFlowAudit",
    "load_v9_three_layer_laws",
    "extract_clean_prose_from_tex",
    "compute_distributional_semantic_flow",
    "compute_clean_symbol_forensics",
    "audit_subtraction_and_voice",
]
