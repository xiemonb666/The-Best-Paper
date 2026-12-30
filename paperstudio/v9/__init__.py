"""Paper Studio v9.0 — Proposition-Level Scientific Reconstruction Engine.

Five-layer scientific writing & structural verification engine distilled from
the 179-paper (134 verified classics + 45 controls) three-layer empirical study:

- ``baseline_audit``: Layer 0 Whole-Manuscript Baseline Deliverability Audit.
- ``claim_graph``: Layer 1 & 4 Proposition DAG, Epistemic Conservation, Proof Obligations.
- ``visual_spec``: Layer 3 Mathematical Visual Contracts, Safe AST Boundary Assertions & TikZ Checks.
- ``reconstruction``: Layer 2 Constrained Dual-Gate Structural Competition & 4-Version Ablation.
- ``semantic_flow``: Layer 2 & 5 Distributional Semantic Flow, Symbol Forensics & Subtraction Pass.
"""

from __future__ import annotations

from paperstudio.v9.baseline_audit import (
    BaselineAuditReport,
    BaselineDefect,
    audit_manuscript_baseline,
)
from paperstudio.v9.claim_graph import (
    EPISTEMIC_STRENGTH_RANK,
    AtomicClaim,
    ClaimAuditFinding,
    ClaimGraph,
    ClaimGraphAuditReport,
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
    FourVersionAblationReport,
    StructuralCandidate,
    rank_v9_candidates_constrained,
    score_four_version_ablation,
)
from paperstudio.v9.semantic_flow import (
    CleanSymbolForensics,
    DistributionalFlowMetrics,
    SubtractionFinding,
    V9SemanticFlowAudit,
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
    VisualVerificationReport,
    safe_eval_math_assertion,
    verify_visual_spec,
)

__all__ = [
    # Layer 0
    "BaselineDefect",
    "BaselineAuditReport",
    "audit_manuscript_baseline",
    # Layer 1 & 4
    "EpistemicStatus",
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
    "VisualVerificationReport",
    "safe_eval_math_assertion",
    "verify_visual_spec",
    # Layer 2
    "CandidateMetrics",
    "StructuralCandidate",
    "CandidateRankingDecision",
    "rank_v9_candidates_constrained",
    "AblationVersion",
    "AblationVersionResult",
    "FourVersionAblationReport",
    "score_four_version_ablation",
    # Layer 2 & 5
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
